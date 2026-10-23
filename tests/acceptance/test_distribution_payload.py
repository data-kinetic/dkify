"""Real unpublished Hatch builds with synthetic root/ancestor ignore poisons.

Only synthetic package data and the candidate hook/config enter these archives.
Build dependencies use public PyPI with isolated homes, caches and configuration.
Full dkify payload and installed identity coverage belongs to the packaging task.
"""
from __future__ import annotations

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
