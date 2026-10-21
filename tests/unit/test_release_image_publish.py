"""scripts/release_image.py: publish, platforms, record, github-release (FR-003, FR-005, SC-005).

A stub `docker` (with a tiny registry) and a stub `gh` (with a tiny release store) stand in for the real tools; a
throwaway git repository supplies the commit. No registry, release or network is touched.
"""

from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

import pytest
from test_release_image_script import A, B, builders, call, calls, repo, ri  # noqa: F401

IMAGE = "ghcr.io/data-kinetic/dkify"
C = "d" * 64
SHA = "c" * 40
SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "dk.release-image.v1.json"

DOCKER = textwrap.dedent('''\
    #!{python}
    import json, os, sys
    d = os.environ["STUB_DIR"]
    args = sys.argv[1:]
    def rec():
        with open(os.path.join(d, "calls.jsonl"), "a") as fh:
            fh.write(json.dumps({{"argv": args}}) + "\\n")
    def load(name, default):
        p = os.path.join(d, name)
        return json.load(open(p)) if os.path.exists(p) else default
    def save(name, value):
        json.dump(value, open(os.path.join(d, name), "w"))
    rec()
    if args[:2] == ["buildx", "create"]:
        b = load("builders", []); b.append(args[args.index("--name") + 1]); save("builders", b); sys.exit(0)
    if args[:2] == ["buildx", "inspect"]:
        sys.exit(0 if args[-1] in load("builders", []) else 1)
    if args[:2] == ["buildx", "rm"]:
        save("builders", [x for x in load("builders", []) if x != args[-1]]); sys.exit(0)
    if args[:2] == ["buildx", "build"]:
        digest = os.environ.get("STUB_PUSH_DIGEST", "sha256:" + "a" * 64)
        open(args[args.index("--metadata-file") + 1], "w").write(json.dumps({{"containerimage.digest": digest}}))
        reg = load("registry.json", {{}}); reg["ghcr.io/data-kinetic/dkify@" + digest] = digest; save("registry.json", reg)
        sys.exit(0)
    if args[:3] == ["buildx", "imagetools", "inspect"]:
        ref = args[3]
        if os.environ.get("STUB_REGISTRY_DOWN"):
            sys.stderr.write("ERROR: failed to authorize: unauthorized\\n"); sys.exit(1)
        if "--raw" in args:
            print(open(os.environ["STUB_INDEX"]).read()); sys.exit(0)
        reg = load("registry.json", {{}})
        if ref in reg:
            print(reg[ref]); sys.exit(0)
        sys.stderr.write("ERROR: " + ref + ": not found\\n"); sys.exit(1)
    if args[:3] == ["buildx", "imagetools", "create"]:
        reg = load("registry.json", {{}})
        source = args[-1]
        digest = os.environ.get("STUB_CREATE_WRONG") or reg.get(source)
        for i, a in enumerate(args):
            if a == "--tag":
                reg[args[i + 1]] = digest
        save("registry.json", reg); sys.exit(0)
    sys.exit(0)
''')

GH = textwrap.dedent('''\
    #!{python}
    import json, os, sys
    d = os.environ["STUB_DIR"]
    args = sys.argv[1:]
    with open(os.path.join(d, "gh.jsonl"), "a") as fh:
        fh.write(json.dumps({{"argv": args}}) + "\\n")
    p = os.path.join(d, "releases.json")
    store = json.load(open(p)) if os.path.exists(p) else {{}}
    def save():
        json.dump(store, open(p, "w"))
    if args[:2] == ["release", "view"]:
        tag = args[2]
        if tag not in store:
            sys.stderr.write("release not found\\n"); sys.exit(1)
        print(json.dumps({{"assets": [{{"name": n}} for n in store[tag]["assets"]]}})); sys.exit(0)
    if args[:2] == ["release", "download"]:
        print(store[args[2]]["assets"]["image.json"], end=""); sys.exit(0)
    if args[:2] == ["release", "create"]:
        tag = args[2]
        rest = args[3:]
        files = [a for i, a in enumerate(rest) if os.path.isfile(a) and (i == 0 or rest[i - 1] not in ("--notes-file", "--title"))]
        store[tag] = {{"assets": {{os.path.basename(f): open(f).read() for f in files}}, "notes": "created"}}
        save(); sys.exit(0)
    if args[:2] == ["release", "upload"]:
        store[args[2]]["assets"][os.path.basename(args[3])] = open(args[3]).read(); save(); sys.exit(0)
    if args[:2] == ["release", "edit"]:
        store[args[2]]["notes"] = "edited"; save(); sys.exit(0)
    sys.exit(0)
''')


@pytest.fixture
def tools(tmp_path, monkeypatch):
    """A stub docker and gh first on PATH; returns the stub state directory."""
    import os
    bin_dir = tmp_path / "pbin"
    bin_dir.mkdir()
    d = tmp_path / "pstub"
    d.mkdir()
    for name, body in (("docker", DOCKER), ("gh", GH)):
        exe = bin_dir / name
        exe.write_text(body.format(python=sys.executable))
        exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("STUB_DIR", str(d))
    for var in ("GITHUB_REF", "GITHUB_OUTPUT", "GITHUB_REPOSITORY", "STUB_PUSH_DIGEST", "STUB_CREATE_WRONG",
                "STUB_REGISTRY_DOWN"):
        monkeypatch.delenv(var, raising=False)
    return d


def registry(d: Path) -> dict:
    p = d / "registry.json"
    return json.loads(p.read_text()) if p.exists() else {}


def docker_calls(d: Path) -> list[list[str]]:
    return [c["argv"] for c in calls(d)]


def kinds(d: Path) -> list[str]:
    out = []
    for a in docker_calls(d):
        if a[:2] == ["buildx", "build"]:
            out.append("build")
        elif a[:3] == ["buildx", "imagetools", "create"]:
            out.append("create")
    return out


# ------------------------------------------------------------------------------------------------ publish

def publish(capsys, *extra: str, expect: str = A):
    return call(capsys, "publish", "--expect", expect, "--tag", "v1.2.3", "--tag", SHA, *extra)


def test_publish_pushes_by_digest_first_then_tags_a_single_source_copy(repo, tools, capsys) -> None:
    code, res, _ = publish(capsys)
    assert code == 0 and res == {"digest": A, "pushed": True, "tags": ["v1.2.3", SHA]}
    assert kinds(tools) == ["build", "create"], "the push by digest comes before any tag"
    push = next(a for a in docker_calls(tools) if a[:2] == ["buildx", "build"])
    out = push[push.index("--output") + 1]
    assert "push-by-digest=true" in out and "name-canonical=true" in out and "push=true" in out
    assert push[push.index("--platform") + 1] == "linux/amd64,linux/arm64"
    create = next(a for a in docker_calls(tools) if a[:3] == ["buildx", "imagetools", "create"])
    assert create[-1] == f"{IMAGE}@{A}" and create.count("--tag") == 2
    reg = registry(tools)
    assert reg[f"{IMAGE}:v1.2.3"] == A and reg[f"{IMAGE}:{SHA}"] == A


def test_publish_is_a_no_op_when_every_tag_already_has_the_digest(repo, tools, capsys) -> None:
    (tools / "registry.json").write_text(json.dumps({f"{IMAGE}:v1.2.3": A, f"{IMAGE}:{SHA}": A}))
    code, res, _ = publish(capsys)
    assert code == 0 and res["pushed"] is False and kinds(tools) == []


def test_publish_refuses_a_tag_that_would_move_and_pushes_nothing(repo, tools, capsys) -> None:
    (tools / "registry.json").write_text(json.dumps({f"{IMAGE}:v1.2.3": B}))
    code, _, err = publish(capsys)
    assert code == 1 and "v1.2.3 already points at" in err and B in err and "never moves" in err
    assert kinds(tools) == [] and registry(tools) == {f"{IMAGE}:v1.2.3": B}


def test_publish_writes_no_tag_when_the_pushed_digest_differs_from_the_reproduced_one(repo, tools, monkeypatch,
                                                                                    capsys) -> None:
    monkeypatch.setenv("STUB_PUSH_DIGEST", B)
    code, _, err = publish(capsys)
    assert code == 1 and "no tag was written" in err and A in err and B in err
    assert kinds(tools) == ["build"]
    assert f"{IMAGE}:v1.2.3" not in registry(tools)


def test_publish_fails_when_a_tag_does_not_resolve_to_the_digest_afterwards(repo, tools, monkeypatch, capsys) -> None:
    monkeypatch.setenv("STUB_CREATE_WRONG", B)
    code, _, err = publish(capsys)
    assert code == 1 and "resolves to" in err


def test_a_retry_after_a_partial_release_adds_only_the_missing_tag(repo, tools, capsys) -> None:
    (tools / "registry.json").write_text(json.dumps({f"{IMAGE}:v1.2.3": A}))
    code, res, _ = publish(capsys)
    assert code == 0 and res["pushed"] is True
    create = next(a for a in docker_calls(tools) if a[:3] == ["buildx", "imagetools", "create"])
    assert [create[i + 1] for i, x in enumerate(create) if x == "--tag"] == [f"{IMAGE}:{SHA}"]


def test_publish_does_not_mistake_a_registry_failure_for_an_absent_tag(repo, tools, monkeypatch, capsys) -> None:
    monkeypatch.setenv("STUB_REGISTRY_DOWN", "1")
    code, _, err = publish(capsys)
    assert code == 1 and "could not resolve" in err and kinds(tools) == []


def test_publish_checks_its_inputs(repo, tools, capsys) -> None:
    assert publish(capsys, expect="sha256:abc")[0] == 2
    assert call(capsys, "publish", "--expect", A)[0] == 2
    assert kinds(tools) == []


# ---------------------------------------------------------------------------------------------- platforms

def index(*manifests: dict) -> str:
    return json.dumps({"schemaVersion": 2, "manifests": list(manifests)})


def plat(arch: str, digest: str, os_: str = "linux") -> dict:
    return {"digest": digest, "platform": {"os": os_, "architecture": arch}}


ATTEST = {"digest": "sha256:" + "9" * 64, "platform": {"os": "unknown", "architecture": "unknown"},
          "annotations": {"vnd.docker.reference.type": "attestation-manifest"}}


def test_platforms_returns_both_digests_and_ignores_attestation_manifests(repo, tools, tmp_path, monkeypatch,
                                                                         capsys) -> None:
    f = tmp_path / "index.json"
    f.write_text(index(plat("amd64", A), plat("arm64", B), ATTEST))
    monkeypatch.setenv("STUB_INDEX", str(f))
    code, res, _ = call(capsys, "platforms", "--image", f"{IMAGE}@{C}")
    assert code == 0 and res["linux/amd64"] == A and res["linux/arm64"] == B and res["amd64"] == A


@pytest.mark.parametrize("manifests", [(plat("amd64", A),), (plat("amd64", A), plat("arm64", B), plat("s390x", C)),
                                       (plat("amd64", A), plat("arm64", B, os_="windows"))])
def test_platforms_fails_unless_exactly_the_two_platforms_are_present(repo, tools, tmp_path, monkeypatch, capsys,
                                                                      manifests) -> None:
    f = tmp_path / "index.json"
    f.write_text(index(*manifests))
    monkeypatch.setenv("STUB_INDEX", str(f))
    code, _, err = call(capsys, "platforms", "--image", f"{IMAGE}@{C}")
    assert code == 1 and "expected linux/amd64 and linux/arm64" in err


# -------------------------------------------------------------------------------------------------- record

SUPPORTED = {"$schema", "$id", "title", "description", "type", "const", "enum", "pattern", "required", "properties",
             "additionalProperties", "items", "minItems", "maxItems", "minimum"}


def check(value, schema: dict, path: str = "$") -> list[str]:
    """A hand-written validator for exactly the keywords the schema uses; any other keyword is an error."""
    import re
    out = [f"{path}: schema keyword {k} is not implemented here" for k in schema if k not in SUPPORTED]
    if "const" in schema and value != schema["const"]:
        out.append(f"{path}: const")
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{path}: enum")
    types = {"object": dict, "array": list, "string": str, "integer": int}
    if "type" in schema and (not isinstance(value, types[schema["type"]]) or isinstance(value, bool)):
        return out + [f"{path}: type"]
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        out.append(f"{path}: pattern")
    if isinstance(value, int) and not isinstance(value, bool) and value < schema.get("minimum", value):
        out.append(f"{path}: minimum")
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            out.append(f"{path}: item count")
        out += [p for i, v in enumerate(value) for p in check(v, schema.get("items", {}), f"{path}[{i}]")]
    if isinstance(value, dict):
        out += [f"{path}: missing {k}" for k in schema.get("required", []) if k not in value]
        for k, v in value.items():
            if k in schema.get("properties", {}):
                out += check(v, schema["properties"][k], f"{path}.{k}")
            elif schema.get("additionalProperties") is False:
                out.append(f"{path}: unexpected {k}")
    return out


def record_args(out: Path, notes: Path, **over) -> list[str]:
    a = {"tag": "v3.9.0", "commit": SHA, "digest": A, "created": "2026-10-20T12:00:00Z", "reproduced": f"{A},{A}",
         "run-url": "https://github.com/data-kinetic/dkify/actions/runs/1", **over}
    argv = ["record"]
    for k, v in a.items():
        argv += [f"--{k}", v]
    argv += ["--platform", f"linux/amd64={B}", "--platform", f"linux/arm64={C and 'sha256:' + C}",
             "--out", str(out), "--notes", str(notes)]
    return argv


def test_the_schema_uses_only_keywords_the_validator_implements() -> None:
    schema = json.loads(SCHEMA.read_text())

    def keywords(node):
        if isinstance(node, dict):
            yield from (k for k in node if k not in ("properties",))
            for k, v in node.items():
                if k == "properties":
                    for sub in v.values():
                        yield from keywords(sub)
                elif k in ("items", "additionalProperties"):
                    yield from keywords(v)
    assert set(keywords(schema)) <= SUPPORTED


def test_record_writes_a_valid_record_and_notes(tmp_path, capsys) -> None:
    out, notes, summary = tmp_path / "image.json", tmp_path / "notes.md", tmp_path / "summary.md"
    summary.write_text("earlier\n")
    code, res, _ = call(capsys, *record_args(out, notes), "--provenance", "https://github.com/x/attestations/1",
                        "--sbom", "linux/amd64=https://github.com/x/attestations/2", "--summary", str(summary))
    assert code == 0 and res["reference"] == f"{IMAGE}@{A}"
    rec = json.loads(out.read_text())
    assert check(rec, json.loads(SCHEMA.read_text())) == []
    assert rec["tags"] == ["v3.9.0", SHA] and rec["version"] == "3.9.0"
    assert [p["platform"] for p in rec["platforms"]] == ["linux/amd64", "linux/arm64"]
    assert rec["reproduced"] == {"builds": 2, "digest": A}
    assert rec["wheel"] == "/dkify/dist/dkify-3.9.0-py3-none-any.whl"
    assert out.read_text().endswith("}\n") and out.read_text() == json.dumps(rec, indent=2, sort_keys=True) + "\n"
    text = notes.read_text()
    assert f"{IMAGE}@{A}" in text and "gh attestation verify oci://" in text and "--source-ref refs/tags/v3.9.0" in text
    assert text in summary.read_text() and summary.read_text().startswith("earlier\n")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["image.json", "notes.md", "summary.md"], "no temp files"


def test_the_record_validator_catches_each_kind_of_violation() -> None:
    schema = json.loads(SCHEMA.read_text())
    good = {"schema": "dk.release-image.v1", "image": IMAGE, "version": "3.9.0", "tag": "v3.9.0", "commit": SHA,
            "digest": A, "reference": f"{IMAGE}@{A}", "tags": ["v3.9.0", SHA],
            "platforms": [{"platform": "linux/amd64", "digest": A}, {"platform": "linux/arm64", "digest": B}],
            "created": "2026-10-20T12:00:00Z", "reproduced": {"builds": 2, "digest": A},
            "wheel": "/dkify/dist/dkify-3.9.0-py3-none-any.whl", "run": "https://x/y"}
    assert check(good, schema) == []
    for mutate in (lambda r: r.update(extra=1), lambda r: r.update(schema="v2"), lambda r: r.update(digest="x"),
                   lambda r: r.pop("run"), lambda r: r.update(platforms=[]), lambda r: r.update(commit="abc"),
                   lambda r: r["reproduced"].update(builds=1), lambda r: r.update(tags=["v3.9.0"])):
        bad = json.loads(json.dumps(good))
        mutate(bad)
        assert check(bad, schema), "the validator should reject the mutated record"


@pytest.mark.parametrize("over,code", [({"digest": "sha256:abc"}, 2), ({"tag": "3.9.0"}, 2), ({"commit": "abc"}, 2),
                                       ({"reproduced": f"{A},sha256:xyz"}, 2), ({"reproduced": f"{A},{B}"}, 1),
                                       ({"created": "yesterday"}, 2), ({"run-url": "not a url"}, 2)])
def test_record_refuses_malformed_input(tmp_path, capsys, over, code) -> None:
    out, notes = tmp_path / "image.json", tmp_path / "notes.md"
    assert call(capsys, *record_args(out, notes, **over))[0] == code
    assert not out.exists() and not notes.exists()


def test_record_needs_both_platforms(tmp_path, capsys) -> None:
    out, notes = tmp_path / "image.json", tmp_path / "notes.md"
    argv = ["record", "--tag", "v3.9.0", "--commit", SHA, "--digest", A, "--created", "2026-10-20T12:00:00Z",
            "--reproduced", f"{A},{A}", "--run-url", "https://x/y", "--platform", f"linux/amd64={B}",
            "--out", str(out), "--notes", str(notes)]
    assert call(capsys, *argv)[0] == 2 and not out.exists()


# ------------------------------------------------------------------------------------------ github-release

def written_record(tmp_path: Path, capsys, digest: str = A) -> tuple[Path, Path]:
    out, notes = tmp_path / "rel" / "image.json", tmp_path / "rel" / "notes.md"
    assert call(capsys, *record_args(out, notes, digest=digest, reproduced=f"{digest},{digest}"))[0] == 0
    return out, notes


def gh_calls(d: Path) -> list[list[str]]:
    p = d / "gh.jsonl"
    return [json.loads(line)["argv"] for line in p.read_text().splitlines()] if p.exists() else []


def writes(d: Path) -> list[list[str]]:
    return [a for a in gh_calls(d) if a[:2] in (["release", "create"], ["release", "upload"], ["release", "edit"])]


def test_github_release_creates_the_release_with_the_notes_and_only_image_json(tmp_path, tools, capsys) -> None:
    out, notes = written_record(tmp_path, capsys)
    code, res, _ = call(capsys, "github-release", "--record", str(out), "--notes", str(notes))
    assert code == 0 and res["action"] == "created"
    (create,) = writes(tools)
    assert create[:3] == ["release", "create", "v3.9.0"] and "--verify-tag" in create
    assert create[create.index("--title") + 1] == "dkify 3.9.0"
    assert create[create.index("--notes-file") + 1] == str(notes)
    assert create[-1] == str(out) and [a for a in create if a.endswith(".json")] == [str(out)]
    assert list(json.loads((tools / "releases.json").read_text())["v3.9.0"]["assets"]) == ["image.json"]


def test_a_second_run_with_the_same_digest_changes_nothing(tmp_path, tools, capsys) -> None:
    out, notes = written_record(tmp_path, capsys)
    call(capsys, "github-release", "--record", str(out), "--notes", str(notes))
    before = len(writes(tools))
    code, res, _ = call(capsys, "github-release", "--record", str(out), "--notes", str(notes))
    assert code == 0 and res["action"] == "unchanged" and len(writes(tools)) == before


def test_a_release_that_records_another_digest_is_never_changed(tmp_path, tools, capsys) -> None:
    out, notes = written_record(tmp_path, capsys)
    call(capsys, "github-release", "--record", str(out), "--notes", str(notes))
    other = tmp_path / "other"
    other.mkdir()
    out2, notes2 = other / "image.json", other / "notes.md"
    call(capsys, *record_args(out2, notes2, digest=B, reproduced=f"{B},{B}"))
    before = len(writes(tools))
    code, _, err = call(capsys, "github-release", "--record", str(out2), "--notes", str(notes2))
    assert code == 1 and "never changes digest" in err and len(writes(tools)) == before


def test_a_release_without_the_record_gets_it_and_the_notes(tmp_path, tools, capsys) -> None:
    out, notes = written_record(tmp_path, capsys)
    (tools / "releases.json").write_text(json.dumps({"v3.9.0": {"assets": {}, "notes": "hand written"}}))
    code, res, _ = call(capsys, "github-release", "--record", str(out), "--notes", str(notes))
    assert code == 0 and res["action"] == "completed"
    assert [a[:3] for a in writes(tools)] == [["release", "upload", "v3.9.0"], ["release", "edit", "v3.9.0"]]
    assert writes(tools)[0][-1] == str(out)


def test_github_release_checks_its_inputs(tmp_path, tools, capsys) -> None:
    out, notes = written_record(tmp_path, capsys)
    renamed = out.with_name("record.json")
    renamed.write_text(out.read_text())
    assert call(capsys, "github-release", "--record", str(renamed), "--notes", str(notes))[0] == 2
    assert call(capsys, "github-release", "--record", str(out), "--notes", str(tmp_path / "missing.md"))[0] == 2
    out.write_text('{"schema": "x"}')
    assert call(capsys, "github-release", "--record", str(out), "--notes", str(notes))[0] == 2
    assert writes(tools) == []
