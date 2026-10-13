"""marketplace new/validate/build/publish, and the leak rule and network inventory."""

from __future__ import annotations

import argparse
import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from _entries import Market, env, git, harness_files, plugin_files, write_tree  # noqa: F401
from dkify import leak, marketplace


def _codes(findings):
    return {f["code"] for f in findings}


def _new(root, name="mkt", visibility="private", scope=None):
    return marketplace.cmd_new(argparse.Namespace(dir=str(root), name=name, visibility=visibility, scope=scope))


def _origin(market: Market, tmp_path: Path) -> Path:
    bare = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(market.root), str(bare))
    git(market.root, "remote", "add", "origin", str(bare))
    return bare


# ----------------------------------------------------------------------------- new

def test_new_private_then_validate_clean(env, tmp_path):
    root = tmp_path / "m"
    assert _new(root) == 0
    assert (root / "marketplace.yaml").is_file() and (root / ".github/workflows/marketplace.yml").is_file()
    assert json.loads((root / ".claude-plugin/marketplace.json").read_text())["plugins"] == []
    git(root, "init", "-q")
    findings, _ = marketplace.validate_dir(root, offline=True)
    assert findings == []
    assert _new(root) == 1  # never overwrites


def test_new_customer_scope_has_no_catalog(env, tmp_path):
    root = tmp_path / "c"
    assert _new(root, scope="customer:acme") == 0
    assert not (root / ".claude-plugin").exists() and not (root / ".agents").exists()
    assert "claude-code" not in (root / ".github/workflows/marketplace.yml").read_text()  # no catalog to check
    assert _new(tmp_path / "bad", visibility="public", scope="customer:acme") == 2


@pytest.mark.parametrize("visibility", ["private", "public"])
def test_the_seeded_workflow_runs_claudes_strict_validate_once_an_entry_is_published(env, tmp_path, visibility):
    """#441: the workflow also runs `claude plugin validate --strict` on the Claude catalog. An empty catalog is a
    strict warning, so the step waits for an entry; the seeded description keeps the other warning away."""
    import yaml

    root = tmp_path / "m"
    assert _new(root, visibility=visibility) == 0
    steps = yaml.safe_load((root / ".github/workflows/marketplace.yml").read_text())["jobs"]["validate"]["steps"]
    run = steps[-1]["run"]
    pinned = re.search(r"npx -y @anthropic-ai/claude-code@(\d+\.\d+\.\d+) plugin validate --strict "
                       r"\.claude-plugin/marketplace\.json", run)
    assert pinned and pinned.group(1) == marketplace.CLAUDE_CODE_VERSION  # an exact version, never latest
    assert "dkify marketplace validate" in steps[-2]["run"]
    assert json.loads((root / ".claude-plugin/marketplace.json").read_text())["metadata"]["description"]


@pytest.mark.skipif(not shutil.which("jq") or not shutil.which("bash"), reason="needs jq and bash")
@pytest.mark.parametrize("catalog, code, said", [
    ('{"plugins": []}', 0, "skipped"), ('{"plugins": [{"name": "p"}]}', 0, "NPX plugin validate --strict"),
    ("not json", None, ""), ('{"name": "m"}', None, ""), ('{"plugins": {}}', None, ""), (None, None, ""),
])
def test_the_catalog_step_skips_only_a_valid_empty_catalog(env, tmp_path, catalog, code, said):
    """A catalog jq cannot read, or one without a plugins list, fails the step: never a quiet skip."""
    import yaml

    root = tmp_path / "m"
    assert _new(root) == 0
    run = yaml.safe_load((root / ".github/workflows/marketplace.yml").read_text())["jobs"]["validate"]["steps"][-1]["run"]
    target = root / ".claude-plugin/marketplace.json"
    target.unlink()
    if catalog is not None:
        target.write_text(catalog)
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "npx").write_text('#!/bin/sh\nshift 2\necho NPX "$@"\n')
    (stub / "npx").chmod(0o755)
    import os

    done = subprocess.run(["bash", "-c", run], cwd=root, capture_output=True, text=True,
                          env={**os.environ, "PATH": f"{stub}:{os.environ['PATH']}"})
    assert (done.returncode == 0) if code == 0 else (done.returncode != 0), done
    assert said in done.stdout


def test_new_public_requires_customer_names(env, tmp_path):
    root = tmp_path / "p"
    _new(root, visibility="public")
    assert "customer-names" in (root / ".github/workflows/marketplace.yml").read_text()
    findings, _ = marketplace.validate_dir(root, offline=True)
    assert _codes(findings) == {"MK014"}
    assert marketplace.validate_dir(root, offline=True, customer_names=["Acme"])[0] == []


# ----------------------------------------------------------------------------- validate codes

def test_ignored_and_untracked_files_are_no_mk009(env, tmp_path):
    """dk-harnesses on v3.7.0: an ignored __pycache__ under an entry made MK009 say it changed since its tag."""
    m = Market(tmp_path / "m")
    m.release("clean", "plugin", plugin_files("clean"), "1.0.0")
    (m.root / ".gitignore").write_text("__pycache__/\n")
    (m.root / "plugins/clean/__pycache__").mkdir()
    (m.root / "plugins/clean/__pycache__/x.cpython-314.pyc").write_bytes(b"\x00junk")
    (m.root / "plugins/clean/scratch.txt").write_text("untracked notes\n")
    assert "MK009" not in _codes(marketplace.validate_dir(m.root, offline=True)[0])
    (m.root / "plugins/clean/skills/setup/SKILL.md").write_text("---\ndescription: new\n---\nnew body\n")
    assert "MK009" in _codes(marketplace.validate_dir(m.root, offline=True)[0])  # a tracked edit still is


def test_validate_reports_every_code(env, tmp_path):
    token = "ghp_" + "C" * 36
    m = Market(tmp_path / "pub", visibility="public")
    m.release("good", "plugin", plugin_files("good"), "1.0.0")
    m.release("changed", "plugin", plugin_files("changed"), "1.0.0")
    (m.root / "plugins/changed/skills/setup/SKILL.md").write_text("---\ndescription: new\n---\nnew body\n")
    m.release("untagged", "plugin", plugin_files("untagged"), "1.0.0", tag=False)
    files = plugin_files("leaky")
    files["config/leaky.example.yaml"] = f"token: {token}\n"
    files["skills/setup/SKILL.md"] += "\nBuilt for Acme Corp; see data-kinetic/dkify-marketplace-private.\n"
    m.release("leaky", "plugin", files, "1.0.0", tag=False)
    m.release("ops", "harness", harness_files("ops", requires_plugins=("elsewhere",)), "1.0.0", tag=False)
    m.release("broken", "plugin", {"plugin.yaml": "schema: dk.plugin.v1\n"}, "1.0.0", tag=False)
    m.release("linky", "plugin", plugin_files("linky"), "1.0.0", tag=False)
    (m.root / "plugins/linky/evil").symlink_to("/etc/hosts")
    # committed: an untracked file is not what a tag publishes, so only a tracked symlink is MK015
    subprocess.run(["git", "-C", str(m.root), "add", "plugins/linky/evil"], check=True)
    subprocess.run(["git", "-C", str(m.root), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "link"],
                   check=True)
    index = (m.root / "marketplace.yaml").read_text()
    index = index.replace("  - name: good\n", "  - name: good\n    visibility: public\n", 1)
    index += ("  - name: dk-core\n    kind: plugin\n    path: plugins/dk-core\n    version: 1.0.0\n"
              '    requires: {dkify: "not a range"}\n    description: x\n')
    (m.root / "marketplace.yaml").write_text(index)
    findings, _ = marketplace.validate_dir(m.root, offline=True, customer_names=["Acme Corp"])
    codes = _codes(findings)
    for code in ("MK002", "MK004", "MK005", "MK006", "MK007", "MK009", "MK010", "MK011", "MK012",
                 "MK013", "MK015"):
        assert code in codes, (code, findings)
    text = json.dumps(findings)
    assert token not in text and "Acme" not in text


@pytest.mark.parametrize("named,refused", [
    ("data-kinetic/dk-harnesses", True),                 # where DK's plugins live (the plane plugin, D006)
    ("data-kinetic/dkify-marketplace-private", True),    # where they began; private whether or not archived
    ("Data-Kinetic/DK-Harnesses", True),                 # any case
    ("data-kinetic/dkify-plugins", False),               # the control: a public source may be named
])
def test_a_public_entry_cannot_name_a_dk_private_marketplace(env, tmp_path, named, refused):
    m = Market(tmp_path / "pub", visibility="public")
    files = plugin_files("pointer")
    files["skills/setup/SKILL.md"] += f"\nThe rest is in {named}.\n"
    m.release("pointer", "plugin", files, "1.0.0")
    findings, _ = marketplace.validate_dir(m.root, offline=True, customer_names=["Acme Corp"])
    leaks = [f for f in findings if f["code"] == "MK013"]
    assert [f["entry"] for f in leaks] == (["pointer"] if refused else [])
    assert all(named not in f["message"] for f in leaks)  # the finding never repeats the name


def test_validate_scope_on_public_and_bad_yaml(env, tmp_path):
    root = tmp_path / "x"
    root.mkdir()
    (root / "marketplace.yaml").write_text("schema: dk.marketplace.v1\nname: x\nvisibility: public\n"
                                           "scope: customer:acme\nentries: []\n")
    assert "MK003" in _codes(marketplace.validate_dir(root, offline=True, customer_names=[])[0])
    (root / "marketplace.yaml").write_text("entries: [\n")
    assert _codes(marketplace.validate_dir(root, offline=True)[0]) == {"MK001"}


def test_validate_detects_a_moved_tag_against_origin(env, tmp_path):
    m = Market(tmp_path / "m")
    m.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    _origin(m, tmp_path)
    marketplace.build(m.root)
    git(m.root, "add", "-A")
    git(m.root, "commit", "-q", "-m", "catalog")
    git(m.root, "push", "-q", "origin", "HEAD", "--tags")
    assert marketplace.validate_dir(m.root)[0] == []
    git(m.root, "tag", "-f", "demo--v1.0.0", "HEAD")  # move it locally
    assert "MK008" in _codes(marketplace.validate_dir(m.root)[0])


# ----------------------------------------------------------------------------- build

def test_build_pins_by_tag_and_sha_and_drift_is_mk016(env, tmp_path):
    m = Market(tmp_path / "m")
    sha = m.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    m.release("ops", "harness", harness_files("ops"), "1.0.0")
    assert marketplace.build(m.root)[0] == 2  # no origin and no --repo: cannot pin
    assert "MK016" in _codes(marketplace.validate_dir(m.root, offline=True)[0])
    code, written = marketplace.build(m.root, "data-kinetic/dkify-plugins")
    assert code == 0 and sorted(written) == sorted(marketplace.CATALOGS)
    claude = json.loads((m.root / ".claude-plugin/marketplace.json").read_text())
    demo = next(p for p in claude["plugins"] if p["name"] == "demo")
    assert demo["source"] == {"source": "git-subdir", "url": "https://github.com/data-kinetic/dkify-plugins.git",
                              "path": "plugins/demo", "ref": "demo--v1.0.0", "sha": sha}
    assert (m.root / ".agents/plugins/marketplace.json").read_text() == (m.root / ".claude-plugin/marketplace.json").read_text()
    assert marketplace.build(m.root, "data-kinetic/dkify-plugins") == (0, [])  # deterministic
    assert "MK016" not in _codes(marketplace.validate_dir(m.root, offline=True, repo="data-kinetic/dkify-plugins")[0])


def test_build_refuses_customer_scope(env, tmp_path):
    m = Market(tmp_path / "c", scope="customer:acme")
    m.release("gt", "harness", harness_files("gt"), "1.0.0")
    assert marketplace.build(m.root, "o/r")[0] == 1
    assert not (m.root / ".claude-plugin").exists()
    (m.root / ".claude-plugin").mkdir()
    (m.root / ".claude-plugin/marketplace.json").write_text("{}")
    assert "MK016" in _codes(marketplace.validate_dir(m.root, offline=True)[0])


# ----------------------------------------------------------------------------- publish

def test_publish_bumps_commits_tags_and_refuses_existing_tags(env, tmp_path):
    m = Market(tmp_path / "m")
    m.release("demo", "plugin", plugin_files("demo"), "1.0.0")
    _origin(m, tmp_path)
    marketplace.build(m.root)
    git(m.root, "add", "-A")
    git(m.root, "commit", "-q", "-m", "catalog")
    (m.root / "plugins/demo/skills/setup/SKILL.md").write_text("---\ndescription: better\n---\nbetter\n")
    git(m.root, "commit", "-qam", "improve")
    assert "MK009" in _codes(marketplace.validate_dir(m.root)[0])
    assert marketplace.publish(m.root, "demo", "1.0.0") == 1      # tag exists: immutable
    assert marketplace.publish(m.root, "demo", "0.9.0") == 1      # not higher
    (m.root / "stray").write_text("x")
    assert marketplace.publish(m.root, "demo", "1.1.0") == 1      # dirty tree
    (m.root / "stray").unlink()
    assert marketplace.publish(m.root, "demo", "1.1.0") == 0
    assert "demo--v1.1.0" in git(m.root, "tag", "-l")
    assert "version: 1.1.0" in (m.root / "marketplace.yaml").read_text()
    assert "version: 1.1.0" in (m.root / "plugins/demo/plugin.yaml").read_text()
    assert git(m.root, "status", "--porcelain") == ""
    assert marketplace.validate_dir(m.root, offline=True)[0] == []
    catalog = json.loads((m.root / ".claude-plugin/marketplace.json").read_text())
    assert catalog["plugins"][0]["source"]["ref"] == "demo--v1.1.0"
    assert marketplace.publish(m.root, "demo", "1.1.0") == 1


def test_publish_first_release_of_a_new_entry(env, tmp_path):
    m = Market(tmp_path / "m", scope="customer:acme")
    m.release("gt", "harness", harness_files("gt", version="0.1.0"), "0.1.0", tag=False)
    assert marketplace.publish(m.root, "gt", "0.1.0", offline=True) == 0
    assert "gt--v0.1.0" in git(m.root, "tag", "-l")
    assert not (m.root / ".claude-plugin").exists()


# ----------------------------------------------------------------------------- leak rule

PRIVATE = {"kind": "plugin", "visibility": "private", "scope": None, "source": "data-kinetic/dkify-marketplace-private"}


@pytest.mark.parametrize("record,destination,ok", [
    ("core", "data-kinetic/anything", True),
    ({"kind": "app"}, "data-kinetic/anything", True),
    ({**PRIVATE, "visibility": "public"}, "someone/else", True),
    (PRIVATE, "https://github.com/Data-Kinetic/dkify-marketplace-private.git", True),  # same source
    (PRIVATE, "data-kinetic/dkify-plugins", False),                                    # public destination
    ({**PRIVATE, "scope": "customer:acme", "source": "dkp/stryker-harnesses"}, "data-kinetic/dkify-marketplace-private", False),
    ({**PRIVATE, "visibility": "unknown"}, "data-kinetic/dkify-marketplace-private", False),
    (None, "data-kinetic/anything", False),                                             # fails closed
])
def test_leak_rule(record, destination, ok):
    assert leak.allowed(record, destination).allowed is ok


def test_leak_refusal_names_owner_and_kind_only():
    rec = {**PRIVATE, "scope": "customer:acme", "owner": "harness:gt"}
    verdict = leak.allowed(rec, "data-kinetic/dkify-plugins")
    assert leak.withheld("run-1", "dk-os", rec, verdict) == "withheld run-1 from dk-os: harness:gt (customer:acme scope)"
    assert leak.withheld("run-2", "dk-os", None, leak.allowed(None, "x")) == "withheld run-2 from dk-os: unowned (source unknown)"


def test_leak_classify_from_the_rendered_from_record(tmp_path):
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk/.sync.json").write_text(json.dumps({
        "files": {".claude/skills/demo-setup/SKILL.md": {"sha256": "x", "source": "plugin:demo:skills/setup/SKILL.md"}},
        "owners": {"plugin:demo": {**PRIVATE, "commands": {"demo-setup": "d"}}}}))
    assert leak.classify(tmp_path, command_id="dk-specify") == "core"
    assert leak.classify(tmp_path, command_id="demo-setup")["owner"] == "plugin:demo"
    assert leak.classify(tmp_path, command_id="ghost-run") is None
    assert leak.classify(tmp_path, rel=".dk/plugins/demo/demo.yaml")["visibility"] == "private"
    assert leak.classify(tmp_path, rel=".claude/skills/demo-setup/SKILL.md")["owner"] == "plugin:demo"


def test_every_network_module_is_inventoried():
    """A module under src/dkify that imports a network library must be listed in
    leak.NETWORK_MODULES, so a new outbound path cannot appear unclassified."""
    root = Path(__file__).resolve().parents[2] / "src" / "dkify"
    offenders = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text())
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
        if any(name in leak.NETWORK_IMPORTS or name.split(".")[0] in {"socket", "ssl", "requests", "httpx", "aiohttp", "urllib3"}
               for name in names):
            module = ".".join(path.relative_to(root).with_suffix("").parts)
            if module not in leak.NETWORK_MODULES:
                offenders.append(module)
    assert offenders == [], f"add these to leak.NETWORK_MODULES with their leak-rule classification: {offenders}"
