"""Real unpublished Hatch builds with synthetic root/ancestor ignore poisons.

Hook controls use synthetic package data; product tests copy declared source roots.
Build dependencies use public PyPI with isolated homes, caches and configuration.
Full product closure, canonical identity and installed setup are checked below.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tomllib
import zipfile

import pytest

from dkify import proc

ROOT = Path(__file__).resolve().parents[2]
POISON = b"SYNTHETIC-ROOT-IGNORE-POISON-823\n"
RUNTIME = {
    "__init__.py": b'__version__ = "0.0.1"\n',
    "share/data/tag-tests/MEMHY/control/.gitignore": b"synthetic-runtime-control\n",
    "share/data/tag-tests/PLATFORM_PIN/control/.dk/app.toml": b'[app]\nname = "fixture"\n',
}


def isolated_environment(root: Path, uv: str) -> dict[str, str]:
    for name in ("home", "tools", "bin", "cache", "config", "data", "tmp"):
        (root / name).mkdir()
    return {
        "HOME": str(root / "home"), "DKIFY_HOME": str(root / "home/dk"),
        "PATH": os.pathsep.join((str(Path(uv).parent), "/usr/bin", "/bin")),
        "UV_TOOL_DIR": str(root / "tools"), "UV_TOOL_BIN_DIR": str(root / "bin"),
        "UV_CACHE_DIR": str(root / "cache"), "UV_NO_CONFIG": "1",
        "UV_PYTHON_DOWNLOADS": "never", "UV_DEFAULT_INDEX": "https://pypi.org/simple",
        "XDG_CONFIG_HOME": str(root / "config"), "XDG_DATA_HOME": str(root / "data"),
        "XDG_CACHE_HOME": str(root / "cache"), "TMPDIR": str(root / "tmp"),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "PYTHONDONTWRITEBYTECODE": "1",
        "DKIFY_NO_EVENTS": "1",
    }


def run(argv: list[str], cwd: Path, env: dict[str, str]) -> bytes:
    code, out, err, timed = proc.run(argv, cwd=cwd, env=env, timeout=120)
    # Keep each real build's diagnostics, including successful controls, private.
    logs = Path(argv[argv.index("--out-dir") + 1])
    logs.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, data in (("build.stdout", out), ("build.stderr", err)):
        temp = logs / (name + ".tmp")
        temp.write_bytes(data)
        temp.chmod(0o600)
        os.replace(temp, logs / name)
    assert not timed, "build timed out; diagnostics retained in test root"
    assert code == 0, "build failed; diagnostics retained in test root"
    return out


def fixture_source(source: Path, requirement: str) -> str:
    source.mkdir()
    for rel, data in RUNTIME.items():
        dest = source / "src/dkify" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    (source / "README.md").write_text("# Synthetic build fixture\n")
    (source / "LICENSE").write_text("Synthetic fixture license metadata\n")
    (source / "additional.txt").write_text("Retained additional forced data\n")
    shutil.copyfile(ROOT / "hatch_build.py", source / "hatch_build.py")
    # Keep this test scoped to the hook; T012 owns production payload selection.
    candidate = tomllib.loads((ROOT / "pyproject.toml").read_text())
    hook = candidate["tool"]["hatch"]["build"]["targets"]["sdist"]["hooks"]
    assert hook == {"custom": {"path": "hatch_build.py"}}
    assert candidate["tool"]["hatch"]["build"]["targets"]["sdist"]["force-include"] == {
        "hatch_build.py": "hatch_build.py",
    }
    assert "hooks" not in candidate["tool"]["hatch"]["build"]["targets"]["wheel"]
    return f'''[project]
name = "dkify"
version = "0.0.1"
readme = "README.md"
license = "MIT"
license-files = ["LICENSE"]
[build-system]
requires = [{json.dumps(requirement)}]
build-backend = "hatchling.build"
[tool.hatch.build]
ignore-vcs = true
[tool.hatch.build.targets.sdist]
only-include = ["src/dkify"]
[tool.hatch.build.targets.sdist.force-include]
"additional.txt" = "additional.txt"
"hatch_build.py" = "hatch_build.py"
[tool.hatch.build.targets.wheel]
packages = ["src/dkify"]
'''


def build(uv: str, source: Path, target: Path, env: dict[str, str], kind: str) -> Path:
    run([uv, "--no-config", "build", "--no-python-downloads", "--python", sys.executable,
         "--" + kind, "--out-dir", str(target), str(source)], source.parent, env)
    return next(target.glob("*.tar.gz" if kind == "sdist" else "*.whl"))


def source_contents(archive_path: Path) -> dict[str, bytes]:
    with tarfile.open(archive_path, "r:gz") as archive:
        entries = archive.getmembers()
        assert all(item.isfile() or item.isdir() for item in entries)
        names = [Path(item.name) for item in entries]
        assert all(not name.is_absolute() and ".." not in name.parts for name in names)
        assert len({name.parts[0] for name in names}) == 1
        root = names[0].parts[0]
        files = {Path(item.name).relative_to(root).as_posix(): archive.extractfile(item).read()
                 for item in entries if item.isfile()}
        assert len(files) == sum(item.isfile() for item in entries)
        return files


def assert_clean_source(files: dict[str, bytes], source: Path) -> None:
    expected = {"src/dkify/" + rel for rel in RUNTIME} | {
        "pyproject.toml", "hatch_build.py", "README.md", "LICENSE", "additional.txt", "PKG-INFO",
    }
    assert set(files) == expected
    assert all(POISON not in data for data in files.values())
    for rel in expected - {"PKG-INFO"}:
        assert files[rel] == (source / rel).read_bytes()


@pytest.mark.parametrize("requirement", ["hatchling==1.27.0", "hatchling>=1.27.0"],
                         ids=["minimum-backend", "current-backend"])
@pytest.mark.parametrize("boundary", [False, True], ids=["no-vcs", "vcs-boundaries"])
@pytest.mark.parametrize("placement", ["root", "ancestor"])
def test_sdist_ignore_hook_real_backend(tmp_path: Path, requirement: str,
                                       boundary: bool, placement: str) -> None:
    uv = shutil.which("uv")
    assert uv, "uv is required for the existing build backend"
    env = isolated_environment(tmp_path, uv)
    parent = tmp_path / "parent"
    parent.mkdir()
    source = parent / "source"
    config = fixture_source(source, requirement)
    poison_root = source if placement == "root" else parent
    for filename in (".gitignore", ".hgignore"):
        (poison_root / filename).write_bytes(POISON)
    if boundary:
        # Both VCS boundary classes are recognized by Hatch discovery.
        (source / ".git").mkdir()
        (source / ".hg").mkdir()
    project = source / "pyproject.toml"
    project.write_text(config)
    # Real baseline rejection where discovery reaches the ignore inputs.
    # Matching boundaries stop ancestor discovery, but not root-file inclusion.
    baseline = source_contents(build(uv, source, tmp_path / "baseline", env, "sdist"))
    if placement == "ancestor" and boundary:
        assert ".gitignore" not in baseline and ".hgignore" not in baseline
        assert_clean_source(baseline, source)
    else:
        assert baseline[".gitignore"] == POISON
        assert baseline[".hgignore"] == POISON
        with pytest.raises(AssertionError):
            assert_clean_source(baseline, source)
    project.write_text(config + '\n[tool.hatch.build.targets.sdist.hooks.custom]\npath = "hatch_build.py"\n')
    archive_path = build(uv, source, tmp_path / "fixed", env, "sdist")
    fixed = source_contents(archive_path)
    assert_clean_source(fixed, source)
    # Reconstruct the validated regular members without inheriting VCS metadata.
    rebuild_parent = tmp_path / "rebuild-parent"
    rebuild_parent.mkdir()
    for filename in (".gitignore", ".hgignore"):
        (rebuild_parent / filename).write_bytes(POISON)
    extracted = rebuild_parent / "source"
    extracted.mkdir()
    for rel, data in fixed.items():
        dest = extracted / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    assert not (extracted / ".git").exists() and not (extracted / ".hg").exists()
    rebuilt = source_contents(build(uv, extracted, tmp_path / "rebuilt", env, "sdist"))
    assert_clean_source(rebuilt, extracted)
    # Container wheel contexts omit the root build hook: a source-only hook
    # must never be required or loaded by the wheel target.
    (extracted / "hatch_build.py").unlink()
    wheel = build(uv, extracted, tmp_path / "wheel", env, "wheel")
    with zipfile.ZipFile(wheel) as archive:
        members = {item.filename: archive.read(item) for item in archive.infolist() if not item.is_dir()}
    assert "hatch_build.py" not in members
    assert set(name for name in members if name.startswith("dkify/")) == {"dkify/" + rel for rel in RUNTIME}
    for rel, data in RUNTIME.items():
        assert members["dkify/" + rel] == data
    assert any(name.endswith("/licenses/LICENSE") for name in members)
    assert all(POISON not in data for data in members.values())


# Full product closure and installed-identity proofs complement the hook controls.
SHA = "a1" * 20
LICENSES = ("LICENSE", "LICENSES/Apache-2.0.txt", "LICENSES/MIT-0.txt", "NOTICE",
            "LICENSING.md", "THIRD_PARTY_NOTICES.md", "REUSE.toml")
SOURCE_FILES = ("pyproject.toml", "hatch_build.py", "uv.lock", "README.md", *LICENSES)
PAYLOAD_POISON = (".gitignore", ".dk/memory/private.md", ".dk/runs/private.json", ".dk/dkify.sqlite",
          ".github/runners/private.txt", ".github/workflows/private.yml",
          ".agents/skills/private/SKILL.md", ".claude/private.json", ".codex/private.toml",
          ".archify/private.html", "scripts/private/node_modules/private.js",
          "strategic-proposition.md", "LICENSES/unlisted.bin", "unlisted.txt")
MARKER = b"SYNTHETIC-EXCLUDED-PAYLOAD-823\n"
HOST_METADATA = ("dkify/.DS_Store", "dkify/share/.DS_Store")
STAMPS = (
    pytest.param({"sha": SHA, "ref": "v-fixture"}, id="image-ci-stamp"),
    pytest.param({"sha": SHA, "ref": "main", "repository": "https://example.invalid/tool",
                  "producer_extra": "retained"}, id="installer-stamp"),
    pytest.param(None, id="unstamped"),
    pytest.param({"sha": "not-a-full-commit", "ref": "main"}, id="invalid-stamp"),
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def distribution_run(argv: list[str], cwd: Path, env: dict, *, git: bool = False) -> bytes:
    code, out, err, timed = proc.run(argv, cwd=cwd, env=env, timeout=120, watchdog=not git)
    # Keep diagnostic bytes in the isolated test directory rather than echoing
    # inherited paths or an installer's full output into public gate summaries.
    logs = Path(env["TMPDIR"]) / "child-logs"
    logs.mkdir(mode=0o700, exist_ok=True)
    sequence = len(list(logs.glob("*.stdout")))
    for suffix, data in (("stdout", out), ("stderr", err)):
        dest = logs / f"{sequence:03d}.{suffix}"
        temp = dest.with_suffix(dest.suffix + ".tmp")
        temp.write_bytes(data)
        temp.chmod(0o600)
        os.replace(temp, dest)
    assert not timed, "distribution child timed out; diagnostics retained in test root"
    assert code == 0, "distribution child failed; diagnostics retained in test root"
    return out


def source_copy(target: Path, stamp: dict | None) -> dict[str, bytes]:
    target.mkdir()
    runtime: dict[str, bytes] = {}
    # Copy only declared product roots, never the checkout's .dk or ignored runs.
    for path in sorted((ROOT / "src/dkify").rglob("*")):
        rel = path.relative_to(ROOT).as_posix()
        # Finder metadata is an incidental host file, not maintained runtime
        # source. Keep this rule narrow: nested .dk/.gitignore fixtures and
        # intentional new runtime files remain required, regardless of ignores.
        if path.name == ".DS_Store":
            continue
        if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"} or path.name == "_build.json":
            continue
        assert not path.is_symlink(), "runtime closure requires regular source inputs"
        if path.is_file():
            data = path.read_bytes()
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            dest.chmod(path.stat().st_mode & 0o777)
            runtime[rel.removeprefix("src/")] = data
    for rel in SOURCE_FILES:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
    if stamp is not None:
        data = (json.dumps(stamp) + "\n").encode()
        (target / "src/dkify/_build.json").write_bytes(data)
        runtime["dkify/_build.json"] = data
    for rel in PAYLOAD_POISON:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(MARKER)
    return runtime


@pytest.mark.parametrize("stamp", [None, {"sha": SHA, "ref": "main"}],
                         ids=["unstamped", "stamped"])
def test_maintained_source_closure_excludes_host_metadata(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stamp: dict | None) -> None:
    uv = shutil.which("uv")
    assert uv, "uv is a required developer tool for the existing build backend"
    env = isolated_environment(tmp_path, uv)
    maintained = tmp_path / "maintained"
    maintained.mkdir()
    for rel in SOURCE_FILES:
        dest = maintained / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
    original = b'__version__ = "0.0.0"\n'
    required = {"dkify/" + rel: data for rel, data in RUNTIME.items()}
    required["dkify/__init__.py"] = original
    for rel, data in required.items():
        dest = maintained / "src" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    # A real index distinguishes changed working bytes and intentional new
    # runtime inputs from a tracked-only snapshot. No host checkout is mutated.
    distribution_run(["git", "init", "-q", str(maintained)], tmp_path, env, git=True)
    distribution_run(["git", "add", "-f", "."], maintained, env, git=True)
    required["dkify/__init__.py"] = original + b"# Synthetic working-source edit.\n"
    required["dkify/new_runtime.py"] = b"SYNTHETIC_RUNTIME = True\n"
    required["dkify/share/ordinary.txt"] = b"Synthetic ordinary runtime data.\n"
    for rel, data in required.items():
        (maintained / "src" / rel).write_bytes(data)
    (maintained / "src/dkify/new_runtime.py").chmod(0o755)
    (maintained / ".gitignore").write_text(".DS_Store\n_build.json\n")
    for rel in HOST_METADATA:
        (maintained / "src" / rel).write_bytes(MARKER)
    # An inherited producer stamp must not become an expected input accidentally.
    (maintained / "src/dkify/_build.json").write_bytes(b"synthetic stale stamp\n")
    ignored = distribution_run(["git", "check-ignore", *["src/" + rel for rel in HOST_METADATA]],
                               maintained, env, git=True)
    assert set(ignored.decode().splitlines()) == {"src/" + rel for rel in HOST_METADATA}
    monkeypatch.setattr(sys.modules[__name__], "ROOT", maintained)
    source = tmp_path / "source"
    runtime = source_copy(source, stamp)
    if stamp is not None:
        required["dkify/_build.json"] = (json.dumps(stamp) + "\n").encode()
    # Expectations come from independent maintained inputs, never built members.
    assert runtime == required
    for rel in required:
        if rel != "dkify/_build.json":
            assert (source / "src" / rel).stat().st_mode & 0o777 == (
                maintained / "src" / rel).stat().st_mode & 0o777
    assert all(not (source / "src" / rel).exists() for rel in HOST_METADATA)


def wheel_contents(path: Path, runtime: dict[str, bytes], version: str) -> dict:
    with zipfile.ZipFile(path) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist()))
        members = {item.filename: archive.read(item) for item in archive.infolist() if not item.is_dir()}
    expected = set(runtime)
    prefix = f"dkify-{version}.dist-info/"
    metadata = {prefix + name for name in ("METADATA", "WHEEL", "entry_points.txt", "RECORD")}
    licenses = {prefix + "licenses/" + rel for rel in LICENSES}
    assert set(members) == expected | metadata | licenses
    assert {rel: members[rel] for rel in runtime} == runtime
    for rel in LICENSES:
        assert members[prefix + "licenses/" + rel] == (ROOT / rel).read_bytes()
    assert all(MARKER not in data for data in members.values())
    assert b"License-Expression: Apache-2.0 AND MIT-0" in members[prefix + "METADATA"]
    return {"sha256": digest(path.read_bytes()), "files": len(members)}


def extract_source(path: Path, target: Path, runtime: dict[str, bytes]) -> Path:
    target.mkdir()
    with tarfile.open(path, "r:gz") as archive:
        entries = archive.getmembers()
        assert entries and all(item.isfile() or item.isdir() for item in entries)
        names = [Path(item.name) for item in entries]
        assert all(not name.is_absolute() and ".." not in name.parts for name in names)
        assert len({name.parts[0] for name in names}) == 1
        root_name = names[0].parts[0]
        files = {Path(item.name).relative_to(root_name).as_posix(): archive.extractfile(item).read()
                 for item in entries if item.isfile()}
        assert len(files) == sum(item.isfile() for item in entries)
        expected = {"src/" + rel for rel in runtime} | set(SOURCE_FILES) | {"PKG-INFO"}
        assert set(files) == expected
        for rel, data in runtime.items():
            assert files["src/" + rel] == data
        for rel in SOURCE_FILES:
            assert files[rel] == (ROOT / rel).read_bytes()
        assert all(MARKER not in data for data in files.values())
        archive.extractall(target, filter="data")
    source = target / root_name
    assert not (source / ".git").exists()
    return source


def installed_proof(wheel: Path, root: Path, env: dict, uv: str,
                    runtime: dict[str, bytes], version: str, stamp: dict | None) -> dict:
    root.mkdir()
    venv = root / "venv"
    distribution_run([uv, "--no-config", "venv", "--no-python-downloads", "--python", sys.executable, str(venv)], root, env)
    python = str(venv / "bin/python")
    distribution_run([uv, "--no-config", "pip", "install", "--python", python, str(wheel)], root, env)
    code = '''import json, pathlib, dkify, sys
print(json.dumps({"origin": str(pathlib.Path(dkify.__file__).resolve()),
                  "prefix": sys.prefix, "version": dkify.__version__,
                  "receipt": dkify.build_receipt(), "sha": dkify.build_sha()}))'''
    result = json.loads(distribution_run([python, "-I", "-B", "-c", code], root, env))
    package = Path(result["origin"]).parent
    assert package.is_relative_to(venv)
    assert Path(result["prefix"]) == venv
    assert result["version"] == version
    valid = stamp is not None and stamp.get("sha") == SHA
    assert result["receipt"] == (stamp if valid else None if stamp is None else {})
    assert result["sha"] == (SHA if valid else None)
    for rel, data in runtime.items():
        assert (package.parent / rel).read_bytes() == data
    cli = [python, "-I", "-B", "-m", "dkify"]
    reported = distribution_run([*cli, "--version"], root, env).decode().strip()
    assert version in reported
    assert distribution_run([str(venv / "bin/dkify"), "--version"], root, env).decode().strip() == reported
    if valid:
        assert SHA[:12] in reported
    else:
        assert SHA[:12] not in reported
    if stamp is not None and not valid:
        code, _out, err, timed = proc.run([*cli, "setup"], cwd=root, env=env, timeout=30)
        assert not timed and code == 2  # a named refusal, not a bug (#1002)
        assert b"Cannot publish a malformed build stamp" in err
        home = Path(env["DKIFY_HOME"])
        assert not (home / "share").exists()
        assert not any(home.glob(".share-*"))
        assert not any((home / name).exists() for name in ("config.toml", "constitution.md", "projects.json", "bin"))
        for suffix, data in (("stdout", _out), ("stderr", err)):
            dest = root / ("malformed-setup." + suffix)
            temp = dest.with_suffix(dest.suffix + ".tmp")
            temp.write_bytes(data)
            temp.chmod(0o600)
            os.replace(temp, dest)
        return {"setup": "malformed-refused", "exit": code}
    project = root / "project"
    project.mkdir()
    distribution_run(["git", "init", "-q", str(project)], root, env, git=True)
    distribution_run([*cli, "setup"], root, env)
    distribution_run([*cli, "init", "--agents", "claude,codex,omp"], project, env)
    owned = {
        ".dk/memory/lessons.md": b"# User lessons\n\nKeep this exact user memory.\n",
        ".dk/overrides/commands/dk-plan.md": b"# User planning override\n\nPreserve this choice.\n",
    }
    for rel, data in owned.items():
        dest = project / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    distribution_run([*cli, "setup", "--sync-all"], root, env)
    for name in (".agents/skills/dk-plan/SKILL.md", ".claude/skills/dk-plan/SKILL.md",
                 ".omp/skills/dk-plan/SKILL.md"):
        path = project / name
        if path.exists():
            path.unlink()
    distribution_run([*cli, "sync"], project, env)
    distribution_run([*cli, "sync", "--check"], project, env)
    for rel, data in owned.items():
        assert (project / rel).read_bytes() == data
    for rel in (".agents/skills/dk-plan/SKILL.md", ".claude/skills/dk-plan/SKILL.md"):
        assert b"Preserve this choice." in (project / rel).read_bytes()
    assert (project / ".omp/agents/dk-worker-mid.md").is_file()
    return {"setup": "regenerated-user-files-preserved", "exit": 0}


@pytest.mark.parametrize("stamp", STAMPS)
def test_real_direct_and_sdist_rebuilt_payloads(tmp_path: Path, stamp: dict | None) -> None:
    uv = shutil.which("uv")
    assert uv, "uv is a required developer tool for the existing build backend"
    env = isolated_environment(tmp_path, uv)
    source = tmp_path / "source"
    runtime = source_copy(source, stamp)
    # Prove both intentional nested dotfile classes are in the required closure.
    assert "dkify/share/data/tag-tests/MEMHY/control/.gitignore" in runtime
    assert "dkify/share/data/tag-tests/PLATFORM_PIN/control/.dk/app.toml" in runtime
    # Fix expectations before independently poisoning the actual build context.
    # A fixture-only filter cannot satisfy the archive and installed checks.
    for rel in HOST_METADATA:
        assert rel not in runtime
        (source / "src" / rel).write_bytes(MARKER)
    version = tomllib.loads((source / "pyproject.toml").read_text())["project"]["version"]
    direct = tmp_path / "direct"
    distribution_run([uv, "--no-config", "build", "--no-python-downloads", "--python", sys.executable,
         "--wheel", "--out-dir", str(direct), str(source)], tmp_path, env)
    distribution_run([uv, "--no-config", "build", "--no-python-downloads", "--python", sys.executable,
         "--sdist", "--out-dir", str(direct), str(source)], tmp_path, env)
    wheel = next(direct.glob("*.whl"))
    sdist = next(direct.glob("*.tar.gz"))
    direct_proof = wheel_contents(wheel, runtime, version)
    extracted = extract_source(sdist, tmp_path / "extracted", runtime)
    rebuilt = tmp_path / "rebuilt"
    distribution_run([uv, "--no-config", "build", "--no-python-downloads", "--python", sys.executable,
         "--wheel", "--out-dir", str(rebuilt), str(extracted)], tmp_path, env)
    rebuilt_wheel = next(rebuilt.glob("*.whl"))
    rebuilt_proof = wheel_contents(rebuilt_wheel, runtime, version)
    direct_install = installed_proof(wheel, tmp_path / "direct-install", env, uv, runtime, version, stamp)
    rebuilt_install = installed_proof(rebuilt_wheel, tmp_path / "rebuilt-install", env, uv, runtime, version, stamp)
    proof = {"format": "dk.readiness.distribution-case.v1", "version": version,
             "stamp_kind": "missing" if stamp is None else "valid" if stamp.get("sha") == SHA else "invalid",
             "runtime_files": len(runtime), "license_files": len(LICENSES),
             "direct_wheel": direct_proof, "rebuilt_wheel": rebuilt_proof,
             "direct_install": direct_install, "rebuilt_install": rebuilt_install,
             "sdist_sha256": digest(sdist.read_bytes()), "installed_artifacts": 2,
             "malformed_setup_refused": stamp is not None and stamp.get("sha") != SHA}
    dest = tmp_path / "distribution-proof.json"
    temp = dest.with_suffix(".tmp")
    temp.write_text(json.dumps(proof, sort_keys=True) + "\n")
    temp.chmod(0o600)
    os.replace(temp, dest)
