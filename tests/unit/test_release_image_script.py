"""scripts/release_image.py: context, build, verify-reproducible, smoke, reproduce, cleanup (FR-004, 009, 010, 012, 013).

The script runs in-process against a throwaway git repository and a stub `docker` first on PATH. The stub records
every call and plays scripted results, so no Docker, registry or network is touched.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "release_image.py"
spec = importlib.util.spec_from_file_location("release_image", SCRIPT)
ri = importlib.util.module_from_spec(spec)
sys.modules["release_image"] = ri
spec.loader.exec_module(ri)

A, B = "sha256:" + "a" * 64, "sha256:" + "b" * 64
PIN1 = "moby/buildkit:v0.33.1@sha256:" + "1" * 64
PIN2 = "moby/buildkit:v0.34.0@sha256:" + "2" * 64
BINFMT = "tonistiigi/binfmt:qemu-v10@sha256:" + "3" * 64

STUB = textwrap.dedent('''\
    #!{python}
    """A stand-in for docker: records argv, keeps a builder list, plays scripted digests and run results."""
    import json, os, sys
    d = os.environ["STUB_DIR"]
    args = sys.argv[1:]
    def rec(extra=None):
        with open(os.path.join(d, "calls.jsonl"), "a") as fh:
            fh.write(json.dumps({{"argv": args, "env": {{"SOURCE_DATE_EPOCH": os.environ.get("SOURCE_DATE_EPOCH")}}, **(extra or {{}})}}) + "\\n")
    def builders():
        p = os.path.join(d, "builders")
        return open(p).read().split() if os.path.exists(p) else []
    def save(b):
        open(os.path.join(d, "builders"), "w").write("\\n".join(b))
    if args[:2] == ["buildx", "create"]:
        rec(); b = builders(); b.append(args[args.index("--name") + 1]); save(b); sys.exit(0)
    if args[:2] == ["buildx", "inspect"]:
        rec(); sys.exit(0 if args[-1] in builders() else 1)
    if args[:2] == ["buildx", "rm"]:
        rec(); save([x for x in builders() if x != args[-1]]); sys.exit(0)
    if args[:2] == ["buildx", "build"]:
        ctx = args[-1]
        listing = sorted(os.path.relpath(os.path.join(r, f), ctx) for r, _, fs in os.walk(ctx) for f in fs)
        rec({{"context_files": listing}})
        digests = [x for x in os.environ.get("STUB_DIGESTS", "").split(",") if x]
        n = os.path.join(d, "nbuild")
        i = int(open(n).read()) if os.path.exists(n) else 0
        open(n, "w").write(str(i + 1))
        digest = digests[min(i, len(digests) - 1)] if digests else "sha256:" + "a" * 64
        if os.environ.get("STUB_BUILD_FAILS"):
            sys.exit(3)
        open(args[args.index("--metadata-file") + 1], "w").write(json.dumps({{"containerimage.digest": digest}}))
        sys.exit(0)
    if args[:1] == ["run"]:
        rec()
        fault = os.environ.get("STUB_FAULT", "")
        version, commit = os.environ["STUB_VERSION"], os.environ["STUB_COMMIT"]
        user = "--user" in args
        ep = args[args.index("--entrypoint") + 1] if "--entrypoint" in args else None
        rest = args[args.index(next(a for a in args if a.startswith("img"))) + 1:]
        if ep is None and rest == ["--version"]:
            print("dkify 0.0.0 (000000000000)" if fault == "version" else f"dkify {{version}} ({{commit[:12]}})")
        elif ep is None and not rest:
            print("" if fault == "help" else "usage: dkify [-h] ...")
        elif ep == "id":
            print("0" if fault == "user" else "10001")
        elif ep == "sh":
            if (fault == "init-default-user" and not user) or (fault == "init-any-uid" and user):
                sys.exit(1)
        elif ep == "python3" and any("listdir" in a for a in rest):
            names = [f"dkify-{{version}}-py3-none-any.whl"]
            if fault == "two-wheels":
                names.append("dkify-0.0.1-py3-none-any.whl")
            print("\\n".join(names))
        elif ep == "python3":
            print(json.dumps({{"sha": "f" * 40 if fault == "wrong-sha" else commit, "ref": "v" + version}}))
        sys.exit(0)
    rec(); sys.exit(0)
''')


def calls(stub: Path) -> list[dict]:
    p = stub / "calls.jsonl"
    return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


def builders(stub: Path) -> list[str]:
    p = stub / "builders"
    return p.read_text().split() if p.exists() else []


def g(repo: Path, *args: str, when: str = "2026-01-02T03:04:05Z") -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True, text=True, capture_output=True).stdout.strip()


def commit(repo: Path, message: str, files: dict[str, str | None], when: str = "2026-01-02T03:04:05Z") -> str:
    for rel, text in files.items():
        path = repo / rel
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", message, when=when)
    return g(repo, "rev-parse", "HEAD")


def pyproject(version: str) -> str:
    return f'[project]\nname = "dkify"\nversion = "{version}"\n'


def builder_toml(pin: str = PIN1) -> str:
    return f'buildkit = "{pin}"\nbinfmt = "{BINFMT}"\n'


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    g(r, "init", "-q", "-b", "main")
    commit(r, "first", {"pyproject.toml": pyproject("1.2.3"), "image/Dockerfile": "FROM scratch\n",
                        "image/builder.toml": builder_toml(), "README.md": "r\n",
                        "image/Dockerfile.dockerignore": "*\n", "image/build-constraints.txt": "build==1\n",
                        "image/README.md": "Container guide\n"})
    monkeypatch.chdir(r)
    for var in ("GITHUB_REF", "GITHUB_OUTPUT", "GITHUB_REPOSITORY"):  # a GitHub runner sets these
        monkeypatch.delenv(var, raising=False)
    return r


@pytest.fixture
def stub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    d = tmp_path / "stub"
    d.mkdir()
    exe = bin_dir / "docker"
    exe.write_text(STUB.format(python=sys.executable))
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("STUB_DIR", str(d))
    monkeypatch.delenv("GITHUB_REF", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("DKIFY_IMAGE_BUILDER_PREFIX", raising=False)
    return d


def call(capsys: pytest.CaptureFixture, *argv: str) -> tuple[int, dict | None, str]:
    capsys.readouterr()
    code = ri.main(list(argv))
    out = capsys.readouterr()
    return code, (json.loads(out.out) if out.out.strip() else None), out.err


# ----------------------------------------------------------------------------------------------- context

def test_context_reports_the_commit_the_version_and_the_pins(repo, capsys) -> None:
    sha = g(repo, "rev-parse", "HEAD")
    code, res, _ = call(capsys, "context")
    assert code == 0
    assert res["commit"] == sha and res["version"] == "1.2.3" and res["tag"] is None
    assert res["created"] == "2026-01-02T03:04:05Z" and res["epoch"] == 1767323045
    assert res["buildkit"] == PIN1 and res["binfmt"] == BINFMT and res["image"] == "ghcr.io/data-kinetic/dkify"


def test_context_takes_the_ref_from_the_one_tag_at_the_commit(repo, capsys) -> None:
    g(repo, "tag", "v1.2.3")
    _, res, _ = call(capsys, "context")
    assert res["ref"] == "v1.2.3" and res["tag"] == "v1.2.3"


def test_context_writes_github_output(repo, tmp_path, monkeypatch, capsys) -> None:
    out = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    call(capsys, "context")
    lines = out.read_text().splitlines()
    assert "version=1.2.3" in lines and any(ln.startswith("binfmt=tonistiigi/binfmt") for ln in lines)


def release_ready(repo: Path) -> None:
    g(repo, "tag", "v1.2.3")
    g(repo, "update-ref", "refs/remotes/origin/main", "HEAD")


def test_a_releasable_tag_passes(repo, capsys) -> None:
    release_ready(repo)
    code, res, _ = call(capsys, "context", "--release", "--ref", "refs/tags/v1.2.3")
    assert code == 0 and res["tag"] == "v1.2.3"


@pytest.mark.parametrize("ref,why", [("refs/heads/main", "not a release tag"), ("main", "not a release tag"),
                                     ("v1.2", "not a release tag"), ("refs/tags/v1.2.3-rc1", "not a release tag")])
def test_release_refuses_a_ref_that_is_not_a_tag(repo, capsys, ref, why) -> None:
    release_ready(repo)
    code, _, err = call(capsys, "context", "--release", "--ref", ref)
    assert code == 2 and why in err


def test_release_refuses_a_tag_that_differs_from_the_version(repo, capsys) -> None:
    g(repo, "tag", "v9.9.9")
    g(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    code, _, err = call(capsys, "context", "--release", "--ref", "refs/tags/v9.9.9")
    assert code == 2 and "does not match" in err and "1.2.3" in err


def test_release_refuses_an_older_tag(repo, capsys) -> None:
    release_ready(repo)
    commit(repo, "later", {"README.md": "later\n"})
    g(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    code, _, err = call(capsys, "context", "--release", "--ref", "refs/tags/v1.2.3")
    assert code == 2 and "points at" in err


def test_release_refuses_a_commit_that_is_not_on_main(repo, capsys) -> None:
    g(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    commit(repo, "off main", {"pyproject.toml": pyproject("1.2.4")})
    g(repo, "tag", "v1.2.4")
    code, _, err = call(capsys, "context", "--release", "--ref", "refs/tags/v1.2.4")
    assert code == 2 and "not on main" in err


def test_release_names_a_missing_origin_main_instead_of_passing(repo, capsys) -> None:
    g(repo, "tag", "v1.2.3")
    code, _, err = call(capsys, "context", "--release", "--ref", "refs/tags/v1.2.3")
    assert code == 2 and "origin/main is not present" in err


def test_release_refuses_a_commit_without_an_image_definition(repo, capsys) -> None:
    commit(repo, "no image", {"image/Dockerfile": None})
    release_ready(repo)
    code, _, err = call(capsys, "context", "--release", "--ref", "refs/tags/v1.2.3")
    assert code == 2 and "missing or malformed image/Dockerfile" in err


# ------------------------------------------------------------------------------------------------ build

def build_calls(stub: Path) -> list[dict]:
    return [c for c in calls(stub) if c["argv"][:2] == ["buildx", "build"]]


def opt(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1]


def test_build_creates_a_builder_from_the_pinned_image_and_removes_it(repo, stub, capsys) -> None:
    code, res, _ = call(capsys, "build", "--platform", "linux/arm64", "--load", "dkify:t", "--cpuset", "0-1")
    assert code == 0 and res["output"] == "load" and res["digest"] == A
    create = next(c["argv"] for c in calls(stub) if c["argv"][:2] == ["buildx", "create"])
    assert "image=" + PIN1 in create and "cpuset-cpus=0-1" in create and "docker-container" in create
    assert builders(stub) == [], "the builder a command creates for itself is removed by its exact name"
    rm = [c["argv"] for c in calls(stub) if c["argv"][:2] == ["buildx", "rm"]]
    assert rm == [["buildx", "rm", create[create.index("--name") + 1]]]


def test_build_flags_env_and_context(repo, stub, capsys) -> None:
    sha = g(repo, "rev-parse", "HEAD")
    (repo / "untracked.txt").write_text("never in a build\n")
    (repo / ".dockerignore-test").write_text("x")
    call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "o.tar"))
    (b,) = build_calls(stub)
    argv = b["argv"]
    assert "--provenance=false" in argv and "--sbom=false" in argv and "--no-cache" not in argv
    assert b["env"]["SOURCE_DATE_EPOCH"] == "1767323045"
    args = [argv[i + 1] for i, a in enumerate(argv) if a == "--build-arg"]
    assert {"SOURCE_DATE_EPOCH=1767323045", f"DKIFY_SOURCE_SHA={sha}", f"DKIFY_REF={sha}", "DKIFY_VERSION=1.2.3",
            "DKIFY_CREATED=2026-01-02T03:04:05Z"} <= set(args)
    assert "untracked.txt" not in b["context_files"] and ".dockerignore-test" not in b["context_files"]
    assert "image/Dockerfile" in b["context_files"] and "README.md" in b["context_files"]


def test_a_tag_build_names_the_tag_as_its_ref(repo, stub, capsys) -> None:
    g(repo, "tag", "v1.2.3")
    call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "o.tar"), "--no-cache")
    (b,) = build_calls(stub)
    assert "DKIFY_REF=v1.2.3" in b["argv"] and "--no-cache" in b["argv"]


def test_exporter_options_on_every_oci_and_push_output(repo, stub, capsys) -> None:
    call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "o.tar"))
    call(capsys, "build", "--platform", "linux/amd64,linux/arm64", "--push-by-digest")
    oci, push = (opt(b["argv"], "--output") for b in build_calls(stub))
    for out in (oci, push):
        assert "oci-mediatypes=true" in out and "rewrite-timestamp=true" in out
    assert oci.startswith("type=oci,dest=")
    assert "push-by-digest=true" in push and "name-canonical=true" in push and "name=ghcr.io/data-kinetic/dkify," in push


def test_the_description_annotation_is_on_multi_platform_builds_only(repo, stub, capsys) -> None:
    call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "a.tar"))
    call(capsys, "build", "--platform", "linux/amd64,linux/arm64", "--oci", str(repo / "b.tar"))
    single, multi = (b["argv"] for b in build_calls(stub))
    assert "--annotation" not in single
    assert opt(multi, "--annotation").startswith("index:org.opencontainers.image.description=dkify:")


def test_load_takes_exactly_one_platform_and_one_output_is_required(repo, stub, capsys) -> None:
    assert call(capsys, "build", "--platform", "linux/amd64,linux/arm64", "--load", "x")[0] == 2
    assert call(capsys, "build", "--platform", "linux/arm64")[0] == 2
    assert call(capsys, "build", "--platform", "linux/arm64", "--load", "x", "--oci", "y")[0] == 2
    assert call(capsys, "build", "--platform", "linux/s390x", "--load", "x")[0] == 2
    assert build_calls(stub) == []


def test_pins_come_from_the_archived_tree_not_from_the_checkout(repo, stub, capsys) -> None:
    old = g(repo, "rev-parse", "HEAD")
    commit(repo, "move the pin", {"image/builder.toml": builder_toml(PIN2)})
    call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "o.tar"), "--commit", old)
    create = next(c["argv"] for c in calls(stub) if c["argv"][:2] == ["buildx", "create"])
    assert "image=" + PIN1 in create and "image=" + PIN2 not in create


def test_a_commit_without_an_image_definition_is_a_precondition_failure(repo, stub, capsys) -> None:
    commit(repo, "no image", {"image/Dockerfile": None})
    code, _, err = call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "o.tar"))
    assert code == 2 and "no image definition" in err and calls(stub) == []


def test_a_named_builder_is_created_once_reused_and_never_removed_by_build(repo, stub, capsys) -> None:
    for _ in range(2):
        call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "o.tar"), "--builder", "mine")
    creates = [c for c in calls(stub) if c["argv"][:2] == ["buildx", "create"]]
    assert len(creates) == 1 and builders(stub) == ["mine"]
    assert [c for c in calls(stub) if c["argv"][:2] == ["buildx", "rm"]] == []


def test_a_failed_build_exits_1_and_still_removes_its_builder(repo, stub, monkeypatch, capsys) -> None:
    monkeypatch.setenv("STUB_BUILD_FAILS", "1")
    code, _, err = call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "o.tar"))
    assert code == 1 and "exited 3" in err and builders(stub) == []


def test_a_missing_docker_is_exit_2(repo, monkeypatch, capsys) -> None:
    monkeypatch.setenv("PATH", "")
    code, _, err = call(capsys, "build", "--platform", "linux/arm64", "--load", "x")
    assert code == 2 and "not installed" in err


def test_the_prefix_env_names_the_builders_a_command_creates(repo, stub, monkeypatch, capsys) -> None:
    monkeypatch.setenv("DKIFY_IMAGE_BUILDER_PREFIX", "dkify-675")
    call(capsys, "build", "--platform", "linux/arm64", "--oci", str(repo / "o.tar"))
    create = next(c["argv"] for c in calls(stub) if c["argv"][:2] == ["buildx", "create"])
    assert create[create.index("--name") + 1].startswith("dkify-675-")


# ------------------------------------------------------------------------------------ verify-reproducible

def test_verify_reproducible_passes_on_equal_digests_and_uses_two_fresh_builders(repo, stub, monkeypatch, capsys) -> None:
    monkeypatch.setenv("STUB_DIGESTS", f"{A},{A}")
    code, res, _ = call(capsys, "verify-reproducible", "--platform", "linux/amd64")
    assert code == 0 and res == {"digest": A, "digests": [A, A], "equal": True}
    bs = build_calls(stub)
    assert len(bs) == 2 and all("--no-cache" in b["argv"] for b in bs)
    builders_used = [opt(b["argv"], "--builder") for b in bs]
    assert builders_used[0] != builders_used[1]
    assert builders(stub) == []


def test_verify_reproducible_fails_naming_both_digests(repo, stub, monkeypatch, capsys) -> None:
    monkeypatch.setenv("STUB_DIGESTS", f"{A},{B}")
    code, res, err = call(capsys, "verify-reproducible", "--platform", "linux/amd64")
    assert code == 1 and res["equal"] is False and A in err and B in err
    assert builders(stub) == []


def test_keep_builder_keeps_the_second_builder_for_the_caller(repo, stub, monkeypatch, capsys) -> None:
    monkeypatch.setenv("STUB_DIGESTS", f"{A},{A}")
    call(capsys, "verify-reproducible", "--platform", "linux/amd64", "--keep-builder", "kept-one")
    assert builders(stub) == ["kept-one"]
    code, _, _ = call(capsys, "cleanup", "--builder", "kept-one")
    assert code == 0 and builders(stub) == []


def test_cleanup_removes_only_the_exact_name_and_tolerates_absence(repo, stub, capsys) -> None:
    (stub / "builders").write_text("dkify-image-1-1\ndkify-image-1-10\n")
    assert call(capsys, "cleanup", "--builder", "dkify-image-1-1")[0] == 0
    assert builders(stub) == ["dkify-image-1-10"]
    assert call(capsys, "cleanup", "--builder", "never-existed")[0] == 0
    assert builders(stub) == ["dkify-image-1-10"]


# ------------------------------------------------------------------------------------------------ smoke

COMMIT = "c" * 40
CHECKS = ["version", "help", "user", "init-default-user", "init-any-uid", "wheel-depot"]


def smoke(capsys, monkeypatch, fault: str = ""):
    monkeypatch.setenv("STUB_FAULT", fault)
    monkeypatch.setenv("STUB_VERSION", "1.2.3")
    monkeypatch.setenv("STUB_COMMIT", COMMIT)
    return call(capsys, "smoke", "--image", "img:t", "--platform", "linux/arm64", "--version", "1.2.3",
                "--commit", COMMIT)


def test_smoke_passes_a_healthy_image_and_each_check_is_its_own_docker_run(repo, stub, monkeypatch, capsys) -> None:
    code, res, _ = smoke(capsys, monkeypatch)
    assert code == 0 and [c["name"] for c in res["checks"]] == CHECKS and all(c["ok"] for c in res["checks"])
    runs = [c["argv"] for c in calls(stub) if c["argv"][0] == "run"]
    assert len(runs) == 7 and all(r[:4] == ["run", "--rm", "--platform", "linux/arm64"] for r in runs)
    assert any("--user" in r and "1001:1001" in r for r in runs)


@pytest.mark.parametrize("fault,failing", [("version", "version"), ("help", "help"), ("user", "user"),
                                           ("init-default-user", "init-default-user"),
                                           ("init-any-uid", "init-any-uid"), ("two-wheels", "wheel-depot"),
                                           ("wrong-sha", "wheel-depot")])
def test_each_smoke_fault_fails_its_check_and_every_check_still_runs(repo, stub, monkeypatch, capsys,
                                                                     fault, failing) -> None:
    code, res, err = smoke(capsys, monkeypatch, fault)
    assert code == 1 and f"smoke checks failed: {failing}" in err
    assert [c["name"] for c in res["checks"]] == CHECKS
    assert [c["name"] for c in res["checks"] if not c["ok"]] == [failing]


def test_smoke_reports_every_failed_check(repo, stub, monkeypatch, capsys) -> None:
    monkeypatch.setenv("STUB_FAULT", "version")
    monkeypatch.setenv("STUB_VERSION", "9.9.9")  # the stub prints 0.0.0 under the version fault
    monkeypatch.setenv("STUB_COMMIT", COMMIT)
    code, res, err = call(capsys, "smoke", "--image", "img:t", "--platform", "linux/arm64", "--version", "1.2.3",
                          "--commit", "d" * 40)
    failed = [c["name"] for c in res["checks"] if not c["ok"]]
    assert code == 1 and "version" in failed and "wheel-depot" in failed and len(failed) >= 2
    assert all(name in err for name in failed)


# -------------------------------------------------------------------------------------------- reproduce

def test_reproduce_exits_0_when_the_rebuild_equals_the_release(repo, stub, monkeypatch, capsys) -> None:
    sha = g(repo, "rev-parse", "HEAD")
    g(repo, "tag", "v1.2.3")
    commit(repo, "later", {"README.md": "later\n"})  # HEAD moves on; the tag's own commit is what is built
    monkeypatch.setenv("STUB_DIGESTS", A)
    code, res, _ = call(capsys, "reproduce", "--tag", "v1.2.3", "--expect", A)
    assert code == 0 and res["equal"] is True and res["commit"] == sha
    (b,) = build_calls(stub)
    argv = b["argv"]
    assert "--no-cache" in argv and opt(argv, "--platform") == "linux/amd64,linux/arm64"
    assert opt(argv, "--output").startswith("type=oci,dest=")
    args = [argv[i + 1] for i, a in enumerate(argv) if a == "--build-arg"]
    assert f"DKIFY_SOURCE_SHA={sha}" in args and "DKIFY_REF=v1.2.3" in args
    assert builders(stub) == [], "the fresh builder is removed by its exact name"


def test_reproduce_exits_1_naming_both_digests_when_they_differ(repo, stub, monkeypatch, capsys) -> None:
    g(repo, "tag", "v1.2.3")
    monkeypatch.setenv("STUB_DIGESTS", B)
    code, res, err = call(capsys, "reproduce", "--tag", "v1.2.3", "--expect", A)
    assert code == 1 and res["equal"] is False and A in err and B in err and builders(stub) == []


def test_reproduce_exits_2_for_a_tag_that_does_not_exist_here(repo, stub, capsys) -> None:
    code, _, err = call(capsys, "reproduce", "--tag", "v9.9.9", "--expect", A)
    assert code == 2 and "v9.9.9" in err and build_calls(stub) == []


def test_reproduce_exits_2_when_the_registry_has_no_digest_to_compare(repo, stub, capsys) -> None:
    g(repo, "tag", "v1.2.3")
    code, _, err = call(capsys, "reproduce", "--tag", "v1.2.3")  # the stub registry answers with nothing
    assert code == 2 and "cannot resolve" in err and build_calls(stub) == []


def test_reproduce_rejects_a_malformed_tag_or_digest(repo, stub, capsys) -> None:
    g(repo, "tag", "v1.2.3")
    assert call(capsys, "reproduce", "--tag", "1.2.3", "--expect", A)[0] == 2
    assert call(capsys, "reproduce", "--tag", "v1.2.3", "--expect", "sha256:abc")[0] == 2


def test_reproduce_removes_its_builder_when_the_build_fails(repo, stub, monkeypatch, capsys) -> None:
    g(repo, "tag", "v1.2.3")
    monkeypatch.setenv("STUB_BUILD_FAILS", "1")
    code, _, _ = call(capsys, "reproduce", "--tag", "v1.2.3", "--expect", A)
    assert code == 1 and builders(stub) == []


# Both layouts remain supported; HEAD and checkout bytes cannot select an older target's inputs.
def modernize(repo: Path) -> str:
    changes = {}
    for name in ri.IMAGE_INPUTS:
        changes[f"containers/dkify/{name}"] = (repo / "image" / name).read_text()
        changes[f"image/{name}"] = None
    changes["containers/dkify/builder.toml"] = builder_toml(PIN2)
    return commit(repo, "relocate container", changes)


@pytest.mark.parametrize("historical", [False, True])
def test_target_commit_controls_context_release_and_build_layout(repo, stub, capsys, historical):
    old = g(repo, "rev-parse", "HEAD")
    new = modernize(repo)
    target, layout, pin = (old, "image", PIN1) if historical else (new, "containers/dkify", PIN2)
    g(repo, "tag", "v1.2.3", target)
    g(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    # A dirty modern pin and an untracked legacy directory must not enter either target.
    (repo / "containers/dkify/builder.toml").write_text("broken = [")
    (repo / "image").mkdir(exist_ok=True)
    (repo / "image/builder.toml").write_text("broken = [")
    code, res, _ = call(capsys, "context", "--release", "--commit", target, "--ref", "v1.2.3")
    assert code == 0 and res["buildkit"] == pin and "layout" not in res
    assert set(res) == {"image", "version", "commit", "epoch", "created", "ref", "tag", "buildkit", "binfmt"}
    code, _, _ = call(capsys, "build", "--commit", target, "--platform", "linux/amd64,linux/arm64",
                      "--oci", str(repo / "out.tar"))
    assert code == 0
    (built,) = build_calls(stub)
    assert opt(built["argv"], "-f") == str(Path(built["argv"][-1]) / layout / "Dockerfile")
    assert f"{layout}/Dockerfile.dockerignore" in built["context_files"]
    create = next(c["argv"] for c in calls(stub) if c["argv"][:2] == ["buildx", "create"])
    assert "image=" + pin in create
    assert builders(stub) == []


@pytest.mark.parametrize("historical", [False, True])
def test_reproduce_both_layouts_uses_two_platforms_without_cache(repo, stub, capsys, historical):
    old = g(repo, "rev-parse", "HEAD")
    new = modernize(repo)
    g(repo, "tag", "v1.2.3", old if historical else new)
    code, result, _ = call(capsys, "reproduce", "--tag", "v1.2.3", "--expect", A)
    assert code == 0 and result["equal"] is True
    (built,) = build_calls(stub)
    assert "--no-cache" in built["argv"]
    assert opt(built["argv"], "--platform") == "linux/amd64,linux/arm64"
    layout = "image" if historical else "containers/dkify"
    assert opt(built["argv"], "-f").endswith(f"/{layout}/Dockerfile")
    assert builders(stub) == []


@pytest.mark.parametrize("layout", ri.LAYOUTS)
@pytest.mark.parametrize("missing", ri.IMAGE_INPUTS)
def test_each_missing_input_refuses_context_and_build_before_docker(repo, stub, capsys, layout, missing):
    if layout == "containers/dkify":
        modernize(repo)
    commit(repo, "remove input", {f"{layout}/{missing}": None})
    assert call(capsys, "context")[0] == 2
    assert call(capsys, "build", "--platform", "linux/arm64", "--load", "x")[0] == 2
    assert calls(stub) == []


@pytest.mark.parametrize("extra", ["partial", "complete"])
def test_modern_layout_never_falls_back_to_legacy(repo, stub, capsys, extra):
    changes = {"containers/dkify/Dockerfile": "FROM scratch\n"}
    if extra == "complete":
        changes.update({f"containers/dkify/{n}": (repo / "image" / n).read_text() for n in ri.IMAGE_INPUTS})
    commit(repo, "ambiguous", changes)
    assert call(capsys, "context")[0] == 2
    assert call(capsys, "build", "--platform", "linux/arm64", "--load", "x")[0] == 2
    assert calls(stub) == []


@pytest.mark.parametrize("layout", ri.LAYOUTS)
@pytest.mark.parametrize("bad", ['buildkit = [', 'buildkit = 42', 'buildkit = ["x"]',
                                  'buildkit = "moby/buildkit@sha256:123"',
                                  'buildkit = "moby/buildkit@sha256:' + '1' * 64 + 'trailing"',
                                  'binfmt = true'])
def test_malformed_builder_refused_before_docker(repo, stub, capsys, layout, bad):
    if layout == "containers/dkify":
        modernize(repo)
    commit(repo, "bad builder", {f"{layout}/builder.toml": bad})
    assert call(capsys, "context")[0] == 2
    assert call(capsys, "build", "--platform", "linux/arm64", "--load", "x")[0] == 2
    assert calls(stub) == []


@pytest.mark.parametrize("bad", ['[project', 'project = 1', '[project]\nversion = 123', '[project]\nname="dkify"'])
def test_malformed_project_metadata_is_precondition_failure(repo, stub, capsys, bad):
    commit(repo, "bad version", {"pyproject.toml": bad})
    assert call(capsys, "context")[0] == 2
    assert calls(stub) == []


def test_symlink_definition_is_refused_before_docker(repo, stub, capsys):
    target = repo / "image/Dockerfile"
    target.unlink()
    target.symlink_to("README.md")
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "invalid symlink")
    assert call(capsys, "build", "--platform", "linux/arm64", "--load", "x")[0] == 2
    assert calls(stub) == []


def test_modern_reproducibility_uses_selected_layout_and_pins(repo, stub, capsys):
    modernize(repo)
    assert call(capsys, "verify-reproducible", "--platform", "linux/amd64,linux/arm64")[0] == 0
    bs = build_calls(stub)
    assert len(bs) == 2
    assert all(opt(b["argv"], "-f").endswith("/containers/dkify/Dockerfile") for b in bs)
    assert all("--no-cache" in b["argv"] for b in bs)
    assert builders(stub) == []


def test_archive_pins_cannot_diverge_from_selected_context(repo):
    ctx = ri.resolve_context()
    with ri.archived(ctx.commit) as tree:
        (tree / ctx.layout / "builder.toml").write_text(builder_toml(PIN2))
        with pytest.raises(ri.Fail) as exc:
            ri.pins_of(tree, ctx)
        assert exc.value.code == 2


@pytest.mark.parametrize("key", ["buildkit", "binfmt"])
@pytest.mark.parametrize("value", ['true', '42', '["invalid"]', '"unpinned:latest"',
                                    '"repo@sha256:' + '1' * 63 + '"'])
def test_each_builder_pin_requires_a_string_and_full_digest(repo, stub, capsys, key, value):
    other = f'binfmt = "{BINFMT}"' if key == "buildkit" else f'buildkit = "{PIN1}"'
    commit(repo, "bad individual pin", {"image/builder.toml": f"{key} = {value}\n{other}\n"})
    assert call(capsys, "build", "--platform", "linux/arm64", "--load", "x")[0] == 2
    assert calls(stub) == []


@pytest.mark.parametrize("layout", ri.LAYOUTS)
def test_no_supported_definition_refuses_before_docker(repo, stub, capsys, layout):
    if layout == "containers/dkify":
        modernize(repo)
    commit(repo, "remove definition", {f"{layout}/{name}": None for name in ri.IMAGE_INPUTS})
    assert call(capsys, "context")[0] == 2
    assert call(capsys, "build", "--platform", "linux/arm64", "--load", "x")[0] == 2
    assert calls(stub) == []


@pytest.mark.parametrize("metadata", ["image/builder.toml", "containers/dkify/builder.toml", "pyproject.toml"])
def test_committed_non_utf8_metadata_refuses_before_docker(repo, stub, capsys, metadata):
    if metadata.startswith("containers/"):
        modernize(repo)
    (repo / metadata).write_bytes(b"\xff\xfeinvalid TOML\n")
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "invalid encoding")
    for args in [("context",), ("build", "--platform", "linux/arm64", "--load", "x")]:
        code, _, err = call(capsys, *args)
        assert code == 2 and "metadata is not valid UTF-8" in err
    assert calls(stub) == []


@pytest.mark.parametrize("valid_layout", ri.LAYOUTS)
@pytest.mark.parametrize("malformed_kind", ["blob", "symlink"])
def test_exact_alternate_layout_root_refuses_fallback(repo, stub, capsys, valid_layout, malformed_kind):
    if valid_layout == "containers/dkify":
        modernize(repo)
    alternate = "image" if valid_layout == "containers/dkify" else "containers/dkify"
    path = repo / alternate
    if path.is_dir():
        path.rmdir()
    path.parent.mkdir(parents=True, exist_ok=True)
    if malformed_kind == "symlink":
        path.symlink_to(os.path.relpath(repo / valid_layout, path.parent), target_is_directory=True)
    else:
        path.write_text("malformed layout root\n")
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "malformed alternate layout root")
    mode = g(repo, "ls-tree", "HEAD", "--", alternate).split()[0]
    assert mode == ("120000" if malformed_kind == "symlink" else "100644")
    assert call(capsys, "context")[0] == 2
    assert call(capsys, "build", "--platform", "linux/arm64", "--load", "x")[0] == 2
    assert calls(stub) == []
