"""`dkify secrets` (intent 930): an app's declared Secrets against a PQ SOPS custody tree, read without decrypting.

The custody fixtures are written here: Kubernetes Secrets whose values carry SOPS's `ENC[` marker and whose `sops`
block names recipients. Nothing in this file is a real ciphertext, key or value.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import cli, emit
from dkify import secrets_store as store

PQ = "age1pq1" + "q" * 20
CLASSICAL = "age1" + "q" * 20
CIPHER = "ENC[AES256_GCM,data:AAAA,iv:BBBB,tag:CCCC,type:str]"


def secret_file(name: str, namespace: str, keys: dict[str, str] | None = None, *, recipients=(PQ,),
                sops: bool = True, section: str = "stringData") -> str:
    import yaml

    doc: dict = {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": name, "namespace": namespace},
                 section: keys if keys is not None else {"password": CIPHER}}
    if sops:
        doc["sops"] = {"age": [{"recipient": r, "enc": "-----BEGIN AGE ENCRYPTED FILE-----\n"} for r in recipients],
                       "lastmodified": "2026-12-20T10:00:00Z", "mac": CIPHER, "version": "3.13.3"}
    return yaml.safe_dump(doc, sort_keys=False)


def custody_tree(root: Path, files: dict[str, str]) -> Path:
    for rel, body in files.items():
        path = root / "secrets" / "edge" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return root


MANIFEST = """schema = "dk.secrets.v1"
target = "edge"

[[secret]]
name = "app-db"
namespaces = ["app-stage", "app-prd"]
keys = ["password", "ca.crt"]
"""


def manifest(tmp_path: Path, text: str = MANIFEST) -> Path:
    path = tmp_path / "secrets.toml"
    path.write_text(text, encoding="utf-8")
    return path


# ----------------------------------------------------------------------------- the declaration


def test_a_declaration_loads_names_namespaces_and_keys(tmp_path):
    loaded = store.load_manifest(manifest(tmp_path))
    assert loaded.target == "edge"
    assert loaded.secrets == (store.Declared("app-db", ("app-stage", "app-prd"), ("password", "ca.crt")),)


@pytest.mark.parametrize("text, pointer", [
    (MANIFEST.replace('schema = "dk.secrets.v1"', 'schema = "x"'), "/schema"),
    (MANIFEST.replace('target = "edge"', 'target = "Edge/x"'), "/target"),
    (MANIFEST + 'value = "hunter2"\n', "/secret/0/value"),
    (MANIFEST.replace('keys = ["password", "ca.crt"]', 'keys = []'), "/secret/0/keys"),
    (MANIFEST.replace('name = "app-db"', 'name = "App_DB"'), "/secret/0/name"),
    (MANIFEST.replace('"app-stage", "app-prd"', '"app-stage", "app-stage"'), "/secret/0/namespaces"),
    ('schema = "dk.secrets.v1"\ntarget = "edge"\nvalue = "x"\n', "/value"),
    ('schema = "dk.secrets.v1"\ntarget = "edge"\n', "/secret"),
])
def test_a_declaration_is_closed_and_refused_by_pointer(tmp_path, text, pointer):
    with pytest.raises(store.ManifestError) as raised:
        store.load_manifest(manifest(tmp_path, text))
    assert str(raised.value).startswith(pointer)
    assert "hunter2" not in str(raised.value)


# ----------------------------------------------------------------------------- the check


def test_a_clean_tree_has_no_finding(tmp_path):
    keys = {"password": CIPHER, "ca.crt": CIPHER}
    custody = custody_tree(tmp_path / "custody", {
        "app-stage/app-db.sops.yaml": secret_file("app-db", "app-stage", keys),
        "app-prd/nested/db.sops.yaml": secret_file("app-db", "app-prd", keys, section="data"),
    })
    assert store.findings(store.load_manifest(manifest(tmp_path)), custody) == []


def test_each_kind_of_problem_is_one_finding(tmp_path):
    custody = custody_tree(tmp_path / "custody", {
        # missing key ca.crt, and a plaintext value
        "app-stage/app-db.sops.yaml": secret_file("app-db", "app-stage", {"password": "plain"}),
        # app-prd/app-db is missing entirely; an undeclared Secret, a classical recipient, a wrong namespace
        "app-prd/other.sops.yaml": secret_file("other", "app-prd", recipients=(PQ, CLASSICAL)),
        "app-prd/moved.sops.yaml": secret_file("moved", "app-stage"),
        "app-prd/twice-a.sops.yaml": secret_file("twice", "app-prd"),
        "app-prd/twice-b.sops.yaml": secret_file("twice", "app-prd"),
        "app-prd/open.sops.yaml": secret_file("open", "app-prd", sops=False),
    })
    found = store.findings(store.load_manifest(manifest(tmp_path)), custody)
    rules = sorted(f.rule for f in found if f.level == "error")
    assert rules == ["secrets.duplicate", "secrets.key", "secrets.missing", "secrets.namespace",
                     "secrets.plaintext", "secrets.plaintext", "secrets.recipient"], found
    assert {f.rule for f in found if f.level == "warn"} == {"secrets.undeclared"}
    text = json.dumps([f.as_dict() for f in found])
    assert "plain\"" not in text and CIPHER not in text  # names only: a value never leaves the scan


def test_folders_outside_the_declared_namespaces_are_not_read(tmp_path):
    keys = {"password": CIPHER, "ca.crt": CIPHER}
    custody = custody_tree(tmp_path / "custody", {
        "app-stage/app-db.sops.yaml": secret_file("app-db", "app-stage", keys),
        "app-prd/app-db.sops.yaml": secret_file("app-db", "app-prd", keys),
        "someone-else/bad.sops.yaml": secret_file("bad", "someone-else", {"x": "plain"}),
    })
    assert store.findings(store.load_manifest(manifest(tmp_path)), custody) == []


def test_the_inventory_is_value_free_and_stable(tmp_path):
    custody = custody_tree(tmp_path / "custody", {
        "app-stage/app-db.sops.yaml": secret_file("app-db", "app-stage", {"password": CIPHER}),
        "app-prd/leak.sops.yaml": secret_file("leak", "app-prd", {"token": "plain-value"}),
    })
    first = store.inventory(custody)
    assert first == store.inventory(custody)
    assert first["schema"] == store.INVENTORY_SCHEMA
    assert [(r["namespace"], r["name"], r["flags"]) for r in first["secrets"]] == [
        ("app-prd", "leak", ["secrets.plaintext"]), ("app-stage", "app-db", [])]
    assert "plain-value" not in json.dumps(first) and CIPHER not in json.dumps(first)


# ----------------------------------------------------------------------------- the command


@pytest.fixture
def app(project, tmp_path):  # noqa: F811
    keys = {"password": CIPHER, "ca.crt": CIPHER}
    custody = custody_tree(tmp_path / "custody", {
        "app-stage/app-db.sops.yaml": secret_file("app-db", "app-stage", keys),
        "app-prd/app-db.sops.yaml": secret_file("app-db", "app-prd", keys),
    })
    (project / store.MANIFEST).write_text(MANIFEST, encoding="utf-8")
    return project, custody


def run(*argv: str, stdin: bytes | None = None, monkeypatch=None) -> int:
    return cli.main(list(argv))


def test_check_is_green_on_a_clean_tree_and_red_on_a_gap(app, capsys):
    project, custody = app
    assert run("secrets", "check", "--custody", str(custody)) == 0
    (custody / "secrets/edge/app-prd/app-db.sops.yaml").unlink()
    assert run("--json", "secrets", "check", "--custody", str(custody)) == 1
    result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert result["ok"] is False and [f["rule"] for f in result["findings"]] == ["secrets.missing"]


def test_check_reads_the_custody_checkout_from_config(app, monkeypatch):
    project, custody = app
    with (project / ".dk" / "config.toml").open("a", encoding="utf-8") as fh:
        fh.write(f'\n[secrets]\ncustody = "{os.path.relpath(custody, project)}"\n')
    assert run("secrets", "check") == 0


def test_check_without_a_custody_checkout_or_a_declaration_is_a_usage_error(app, monkeypatch):
    project, custody = app
    monkeypatch.delenv("DKIFY_SECRETS_CUSTODY", raising=False)
    assert run("secrets", "check") == 2
    (project / store.MANIFEST).unlink()
    assert run("secrets", "check", "--custody", str(custody)) == 2


def test_inventory_write_then_check(app):
    _, custody = app
    assert run("secrets", "inventory", "--custody", str(custody), "--check") == 1
    assert run("secrets", "inventory", "--custody", str(custody), "--write") == 0
    assert run("secrets", "inventory", "--custody", str(custody), "--check") == 0
    doc = json.loads((custody / store.INVENTORY).read_text())
    assert len(doc["secrets"]) == 2


# ----------------------------------------------------------------------------- the operator verbs, against a fake sops

FAKE_SOPS = r'''#!{python}
import json, os, sys
log = os.environ["FAKE_SOPS_LOG"]
data = sys.stdin.buffer.read() if not sys.stdin.isatty() else b""
with open(log, "a") as fh:
    fh.write(json.dumps({{"argv": sys.argv[1:], "stdin_len": len(data)}}) + "\n")
with open(log + ".stdin", "ab") as fh:
    fh.write(data)
if sys.argv[1] in ("set", "rotate"):
    with open(sys.argv[3], "a") as fh:
        fh.write("# changed\n")
if sys.argv[1] == "encrypt":
    out = sys.argv[sys.argv.index("--output") + 1]
    doc = json.loads(data)
    doc["stringData"] = {{k: "ENC[fake]" for k in doc["stringData"]}}
    doc["sops"] = {{"age": [{{"recipient": "age1pq1fake"}}], "lastmodified": "2026-12-20T00:00:00Z"}}
    import yaml
    open(out, "w").write(yaml.safe_dump(doc))
sys.exit(int(os.environ.get("FAKE_SOPS_EXIT", "0")))
'''


@pytest.fixture
def fake_sops(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    sops = bin_dir / "sops"
    sops.write_text(FAKE_SOPS.format(python=sys.executable), encoding="utf-8")
    sops.chmod(sops.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "sops.log"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_SOPS_LOG", str(log))
    return log


class Stdin:
    def __init__(self, data: bytes, tty: bool = False):
        import io

        self.buffer = io.BytesIO(data)
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


VALUE = "s3cr3t-value-for-tests"


def calls(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text().splitlines()]


def test_set_on_an_existing_secret_pipes_the_value_and_never_passes_it(app, fake_sops, monkeypatch, capsys):
    _, custody = app
    monkeypatch.setattr(sys, "stdin", Stdin(VALUE.encode() + b"\n"))
    assert run("secrets", "set", "--custody", str(custody), "app-stage", "app-db", "password") == 0
    (call,) = calls(fake_sops)
    assert call["argv"][:2] == ["set", "--value-stdin"]
    assert call["argv"][-1] == '["stringData"]["password"]'
    assert all(VALUE not in a for a in call["argv"])
    assert Path(str(fake_sops) + ".stdin").read_bytes() == json.dumps(VALUE).encode()  # JSON string, no newline
    out = capsys.readouterr()
    assert VALUE not in out.out + out.err


def test_set_on_a_new_secret_encrypts_from_stdin_into_its_namespace_folder(app, fake_sops, monkeypatch, capsys):
    _, custody = app
    monkeypatch.setattr(sys, "stdin", Stdin(VALUE.encode()))
    assert run("secrets", "set", "--custody", str(custody), "--target", "edge", "app-prd", "new-one", "TOKEN") == 0
    (call,) = calls(fake_sops)
    assert call["argv"][0] == "encrypt" and "--filename-override" in call["argv"]
    written = custody / "secrets/edge/app-prd/new-one.sops.yaml"
    assert written.is_file() and VALUE not in written.read_text()
    assert all(VALUE not in a for a in call["argv"])
    assert VALUE not in "".join(capsys.readouterr())


def test_set_refuses_a_terminal_and_an_empty_value(app, fake_sops, monkeypatch):
    _, custody = app
    monkeypatch.setattr(sys, "stdin", Stdin(b"", tty=True))
    assert run("secrets", "set", "--custody", str(custody), "app-stage", "app-db", "password") == 2
    monkeypatch.setattr(sys, "stdin", Stdin(b"\n"))
    assert run("secrets", "set", "--custody", str(custody), "app-stage", "app-db", "password") == 2
    assert not fake_sops.exists()


def test_set_with_commit_lands_on_a_new_branch(app, fake_sops, monkeypatch):
    _, custody = app
    git(custody, "init", "-q")
    git(custody, "add", "-A")
    git(custody, "commit", "-qm", "seed")
    monkeypatch.setattr(sys, "stdin", Stdin(VALUE.encode()))
    assert run("secrets", "set", "--custody", str(custody), "--commit", "app-stage", "app-db", "password") == 0
    branch = git(custody, "branch", "--show-current").strip()
    assert branch.startswith("secrets/app-stage-app-db-")
    assert "set app-db password" in git(custody, "log", "-1", "--format=%s")


def test_commit_refuses_a_dirty_index_before_touching_the_file(app, fake_sops, monkeypatch):
    _, custody = app
    git(custody, "init", "-q")
    git(custody, "add", "-A")
    git(custody, "commit", "-qm", "seed")
    (custody / "unrelated.txt").write_text("staged\n")
    git(custody, "add", "unrelated.txt")
    monkeypatch.setattr(sys, "stdin", Stdin(VALUE.encode()))
    assert run("secrets", "set", "--custody", str(custody), "--commit", "app-stage", "app-db", "password") == 2
    assert not fake_sops.exists() or calls(fake_sops) == []
    assert git(custody, "log", "-1", "--format=%s").strip() == "seed"


def test_inventory_in_json_mode_is_one_result_line(app, capsys):
    _, custody = app
    assert run("--json", "secrets", "inventory", "--custody", str(custody)) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["schema"] == "dk.secrets-inventory.v1"


def test_rotate_runs_sops_rotate_in_place(app, fake_sops):
    _, custody = app
    assert run("secrets", "rotate", "--custody", str(custody), "app-prd", "app-db") == 0
    (call,) = calls(fake_sops)
    assert call["argv"][:2] == ["rotate", "--in-place"]
    assert call["argv"][2].endswith("secrets/edge/app-prd/app-db.sops.yaml")


def test_a_failing_sops_fails_the_verb(app, fake_sops, monkeypatch):
    _, custody = app
    monkeypatch.setenv("FAKE_SOPS_EXIT", "1")
    assert run("secrets", "rotate", "--custody", str(custody), "app-prd", "app-db") == 1


def test_request_dry_run_names_the_key_and_never_a_value(app, capsys):
    project, _ = app
    assert run("--json", "secrets", "request", "--repo", "acme/custody", "--dry-run", "--reason", "new feature",
               "app-prd", "app-db", "API_TOKEN") == 0
    result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert result["repo"] == "acme/custody"
    assert "API_TOKEN" in result["title"] and "secrets/edge/app-prd/" in result["body"]
    assert "Never paste the value" in result["body"]
    assert "--target edge --commit" in result["body"]


def test_request_without_a_repo_is_a_usage_error(app):
    assert run("secrets", "request", "app-prd", "app-db", "API_TOKEN") == 2

