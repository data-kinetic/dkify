"""Conditional public onboarding: synthetic Git boundaries and a real isolated install.

The remote boundary controls stub uv; only the final test proves installation.
No test claims that the currently restricted upstream is anonymously accessible.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tomllib

import pytest

from dkify import proc

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = "https://github.com/data-kinetic/dkify.git"
SOURCE_FILES = ("pyproject.toml", "hatch_build.py", "uv.lock", "README.md", "LICENSE",
                "LICENSES/Apache-2.0.txt", "LICENSES/MIT-0.txt", "NOTICE", "LICENSING.md",
                "THIRD_PARTY_NOTICES.md", "REUSE.toml")
SHA = "a1" * 20


def write(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    temporary.chmod(mode)
    os.replace(temporary, path)


def document(path: Path, value) -> None:
    write(path, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode())


def identity(path: Path) -> dict:
    return {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "mode": path.stat().st_mode & 0o777}


def environment(root: Path) -> dict[str, str]:
    for name in ("home", "tools", "bin", "cache", "config", "data", "tmp", "journal", "commands"):
        (root / name).mkdir(mode=0o700)
    # Construct an allowlist, rather than inheriting Git credentials, private
    # indexes, agent/provider tokens, PYTHONPATH or optional integrations.
    return {
        "HOME": str(root / "home"), "DKIFY_HOME": str(root / "home/dk"),
        "PATH": os.pathsep.join((str(root / "commands"), "/usr/bin", "/bin")),
        "UV_TOOL_DIR": str(root / "tools"), "UV_TOOL_BIN_DIR": str(root / "bin"),
        "UV_CACHE_DIR": str(root / "cache"), "UV_NO_CONFIG": "1",
        "UV_PYTHON_INSTALL_DIR": str(root / "data/python"),
        "UV_DEFAULT_INDEX": "https://pypi.org/simple",
        "XDG_CONFIG_HOME": str(root / "config"), "XDG_DATA_HOME": str(root / "data"),
        "XDG_CACHE_HOME": str(root / "cache"), "TMPDIR": str(root / "tmp"),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.com", "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.com", "PYTHONDONTWRITEBYTECODE": "1",
        "DKIFY_REGISTER_TEMP": "1", "DKIFY_NO_EVENTS": "1",
    }


def run(argv: list[str], root: Path, env: dict, *, cwd: Path | None = None,
        expected: int = 0, git: bool = False) -> bytes:
    journal = root / "journal"
    number = len(list(journal.glob("*.json")))
    code, out, err, timed = proc.run(argv, cwd=cwd or root, env=env, timeout=180, watchdog=not git)
    prefix = journal / f"{number:03d}"
    write(prefix.with_suffix(".stdout"), out)
    write(prefix.with_suffix(".stderr"), err)
    document(prefix.with_suffix(".json"), {"argv": argv, "cwd": str(cwd or root),
                                        "exit": code, "timed_out": timed})
    assert not timed, "onboarding child timed out; journal retained in isolated root"
    assert code == expected, "onboarding child failed; journal retained in isolated root"
    return out


def executable(path: Path, body: str) -> None:
    write(path, (f"#!{sys.executable}\n" + body).encode(), 0o755)


@pytest.mark.parametrize("auth,local", [(None, False), (False, False), (True, False), (True, True)],
                         ids=["no-gh", "gh-auth-fails", "gh-authenticated", "local-never-gh"])
def test_installer_gh_is_optional_and_only_authenticates_remote(tmp_path: Path, auth, local: bool) -> None:
    env = environment(tmp_path)
    commands = tmp_path / "commands"
    # Host gh may live in /usr/bin on Linux. A closed executable directory
    # makes the absent-gh control independent of the runner's installed tools.
    env["PATH"] = str(commands)
    for name in ("mktemp", "rm", "dirname", "cut"):
        actual = shutil.which(name)
        assert actual
        (commands / name).symlink_to(actual)
    journal = tmp_path / "boundaries.jsonl"
    executable(commands / "git", f'''import json,sys
from pathlib import Path
args=sys.argv[1:]
with open({str(journal)!r}, "a") as f: f.write(json.dumps(["git",args])+"\\n")
if "clone" in args:
    Path(args[-1],"src/dkify").mkdir(parents=True)
else: print({SHA!r})
''')
    captured = tmp_path / "stamp.json"
    executable(commands / "uv", f'''import os,sys,shutil
args=sys.argv[1:]
if args[0]=="run": os.execv({sys.executable!r}, [{sys.executable!r},*args[5:]])
elif args[:2]==["tool","install"]: shutil.copyfile(args[-1]+"/src/dkify/_build.json",{str(captured)!r})
else: print({str(tmp_path / 'bin')!r})
''')
    executable(tmp_path / "bin/dkify", 'import sys\nif sys.argv[1:]==["--version"]: print("dkify 3.10.1")\n')
    if auth is not None:
        executable(commands / "gh", f'''import json,sys
with open({str(journal)!r}, "a") as f: f.write(json.dumps(["gh",sys.argv[1:]])+"\\n")
raise SystemExit({0 if auth else 1})
''')
    if auth is None:
        assert shutil.which("gh", path=env["PATH"]) is None
    if local:
        source = tmp_path / "local source"
        source.mkdir()
        env["DKIFY_SOURCE"] = str(source)
    env["DKIFY_REF"] = "fixture-branch"
    run(["/bin/bash", str(ROOT / "install.sh")], tmp_path, env)
    calls = [json.loads(line) for line in journal.read_text().splitlines()]
    gh_calls = [args for name, args in calls if name == "gh"]
    assert gh_calls == ([] if auth is None or local else [["auth", "status"]])
    clone = next(args for name, args in calls if name == "git" and "clone" in args)
    ordinary = ["clone", "--quiet", "--depth", "1", "--branch", "fixture-branch"]
    helper = ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
    assert clone[:-2] == (helper if auth and not local else []) + ordinary
    repository = "file://" + str(source) if local else UPSTREAM
    assert clone[-2] == repository
    assert json.loads(captured.read_text()) == {"sha": SHA, "ref": "fixture-branch", "repository": repository}
    document(tmp_path / "proof.json", {"kind": "stubbed-shell-boundary", "gh_calls": len(gh_calls),
                                       "helper": bool(auth and not local), "stamp": identity(captured)})


def source_fixture(source: Path) -> dict:
    source.mkdir()
    manifest = {}
    for path in sorted((ROOT / "src/dkify").rglob("*")):
        if path.name == ".DS_Store" or "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"} or path.name == "_build.json":
            continue
        assert not path.is_symlink(), "maintained runtime must be regular source"
        if path.is_file():
            dest = source / path.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
            manifest[path.relative_to(ROOT).as_posix()] = identity(dest)
    for rel in SOURCE_FILES:
        dest = source / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest)
        manifest[rel] = identity(dest)
    assert "src/dkify/share/data/tag-tests/MEMHY/control/.gitignore" in manifest
    assert "src/dkify/share/data/tag-tests/PLATFORM_PIN/control/.dk/app.toml" in manifest
    return manifest


def test_real_source_install_new_cli_preserves_user_files_and_refuses_legacy(tmp_path: Path) -> None:
    uv = shutil.which("uv")
    real_git = shutil.which("git")
    assert uv and real_git, "uv and Git are required developer tools"
    env = environment(tmp_path)
    # Expose existing runtime binaries, not the test environment's CLI. uv may
    # provision Python 3.14 into this fixture's private data directory on a
    # matrix runner whose selected test interpreter is 3.12 or 3.13.
    (tmp_path / "commands/uv").symlink_to(uv)
    if sys.version_info[:2] == (3, 14):
        (tmp_path / "commands/python3.14").symlink_to(sys._base_executable)
    source = tmp_path / "source"
    source_inputs = source_fixture(source)
    document(tmp_path / "source-inputs.json", source_inputs)
    for args in (["init", "-q", "-b", "main"], ["add", "-f", "."], ["commit", "-qm", "synthetic source"]):
        run([real_git, *args], tmp_path, env, cwd=source, git=True)
    sha = run([real_git, "rev-parse", "HEAD"], tmp_path, env, cwd=source, git=True).decode().strip()
    home = Path(env["DKIFY_HOME"])
    machine = {"config.toml": b'# User machine choices\nagents = ["claude", "codex", "omp"]\n',
               "constitution.md": b"# User machine constitution\n\nKeep this policy.\n"}
    for rel, data in machine.items():
        write(home / rel, data)
    write(home / "mesh-cache/old.txt", b"Synthetic legacy machine state\n")
    write(home / "custom-state.txt", b"User machine state\n")
    machine_before = {rel: identity(home / rel) for rel in (*machine, "custom-state.txt")}
    env["DKIFY_SOURCE"] = str(source)
    # A gh trap proves even an installed client cannot be consulted for local
    # source; the fixture requires no agent executable or optional integration.
    gh_called = tmp_path / "gh-called"
    executable(tmp_path / "commands/gh", f'from pathlib import Path\nPath({str(gh_called)!r}).touch()\nraise SystemExit(1)\n')
    run([uv, "--version"], tmp_path, env)
    run(["/bin/bash", str(ROOT / "install.sh")], tmp_path, env)
    assert not gh_called.exists()
    assert not (home / "mesh-cache").exists()
    assert {rel: identity(home / rel) for rel in machine_before} == machine_before
    tool = tmp_path / "tools/dkify"
    python = tool / "bin/python"
    launcher = tmp_path / "bin/dkify"
    assert python.exists() and launcher.exists()
    env["PATH"] = str(tmp_path / "bin") + os.pathsep + env["PATH"]
    code = '''import importlib.metadata as m,json,pathlib,sys,dkify
from dkify import upgrade
print(json.dumps({"origin":str(pathlib.Path(dkify.__file__).resolve()),"prefix":sys.prefix,
"python":sys.version,"base_python":sys._base_executable,"version":dkify.__version__,
"stamp":dkify.build_receipt(),"pyyaml":m.version("PyYAML"),"receipt":upgrade.installed_receipt()}))'''
    installed = json.loads(run([str(python), "-I", "-B", "-c", code], tmp_path, env))
    package = Path(installed["origin"]).parent
    assert package.is_relative_to(tool)
    assert Path(installed["prefix"]) == tool
    assert installed["python"].startswith("3.14.")
    assert installed["version"] == tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert installed["stamp"] == {"sha": sha, "ref": "main", "repository": "file://" + str(source)}
    assert installed["receipt"]["source"]["commit"] is None  # local provenance is not trusted upstream
    runtime_files = {p.relative_to(package).as_posix() for p in package.rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts and p.name != "_build.json"}
    assert runtime_files == {rel.removeprefix("src/dkify/") for rel in source_inputs
                             if rel.startswith("src/dkify/")}
    for rel, image in source_inputs.items():
        if rel.startswith("src/dkify/"):
            assert identity(package / rel.removeprefix("src/dkify/")) == image
    for name, path in (("uv-receipt.toml", tool / "uv-receipt.toml"),
                       ("build-stamp.json", package / "_build.json"),
                       ("share-receipt.json", home / "share/.dkify-share.json")):
        write(tmp_path / "journal" / name, path.read_bytes())
    assert json.loads((home / "share/.dkify-share.json").read_text())["commit"] == sha
    metadata = next(package.parent.glob("dkify-*.dist-info"))
    for name in ("METADATA", "WHEEL", "direct_url.json"):
        write(tmp_path / "journal" / name, (metadata / name).read_bytes())
    document(tmp_path / "installed-identity.json", installed)
    version = run([str(launcher), "--version"], tmp_path, env)
    assert sha[:12].encode() in version
    cli = [str(python), "-I", "-B", "-m", "dkify"]
    assert run([*cli, "--version"], tmp_path, env) == version
    # clone --branch accepts branch/tag names, not an arbitrary commit SHA.
    rejection_number = len(list((tmp_path / "journal").glob("*.json")))
    receipt_before_rejection = identity(tool / "uv-receipt.toml")
    run(["/bin/bash", str(ROOT / "install.sh")], tmp_path,
        env | {"DKIFY_REF": sha}, expected=1)
    rejection = (tmp_path / "journal" / f"{rejection_number:03d}.stderr").read_bytes()
    assert f"dkify install: could not fetch '{sha}'".encode() in rejection
    assert identity(tool / "uv-receipt.toml") == receipt_before_rejection
    assert run([*cli, "--version"], tmp_path, env) == version
    run([*cli, "setup"], tmp_path, env)
    project = tmp_path / "project"
    project.mkdir()
    run([real_git, "init", "-q", "-b", "main"], tmp_path, env, cwd=project, git=True)
    user = {".dk/memory/lessons.md": b"# User lessons\n\nPreserve my memory.\n",
            ".dk/overrides/commands/dk-plan.md": b"# User plan\n\nPreserve this override.\n",
            ".claude/settings.json": b'{"permissions":{"allow":["Bash(make:*)"]},"hooks":{"PostToolUse":[{"hooks":[{"type":"command","command":"echo user-hook"}]}]}}\n'}
    for rel, data in user.items():
        write(project / rel, data)
    prose = b"# Team rules\n\nPreserve team prose.\n"
    write(project / "AGENTS.md", prose, 0o644)
    before = {rel: identity(project / rel) for rel in user}
    run([real_git, "add", "-f", "."], tmp_path, env, cwd=project, git=True)
    run([real_git, "commit", "-qm", "synthetic user project"], tmp_path, env, cwd=project, git=True)
    run([*cli, "init", "--agents", "claude,codex,omp"], tmp_path, env, cwd=project)
    assert (home / "projects.txt").read_text().splitlines() == [str(project)]
    agents = project / "AGENTS.md"
    write(agents, agents.read_bytes() + b"\nTrailing team note.\n", 0o644)
    # A missing generated image proves setup actually syncs the registered
    # fixture; the second invocation proves it remains repeatable.
    shared_skill = project / ".agents/skills/dk-plan/SKILL.md"
    shared_skill.unlink()
    run([*cli, "setup", "--sync-all"], tmp_path, env)
    assert b"Preserve this override." in shared_skill.read_bytes()
    run([*cli, "setup", "--sync-all"], tmp_path, env)
    surfaces = (".agents/skills/dk-plan/SKILL.md", ".claude/skills/dk-plan/SKILL.md")
    for rel in (*surfaces, ".omp/agents/dk-worker-mid.md"):
        (project / rel).unlink()
    run([*cli, "sync"], tmp_path, env, cwd=project)
    run([*cli, "sync", "--check"], tmp_path, env, cwd=project)
    assert {rel: identity(project / rel) for rel in user} == before
    assert agents.read_bytes().startswith(prose) and agents.read_bytes().endswith(b"Trailing team note.\n")
    assert agents.read_text().count("<!-- dk:generated:start -->") == 1
    for rel in surfaces:
        assert b"Preserve this override." in (project / rel).read_bytes()
    assert (project / ".omp/agents/dk-worker-mid.md").is_file()
    assert {rel: identity(home / rel) for rel in machine_before} == machine_before
    legacy = tmp_path / "legacy"
    write(legacy / ".dk/manifest.json", b'{"dkify_version":"3.0.0","entries":{}}\n')
    write(legacy / ".dk/config.yaml", b"agents: [claude]\n")
    legacy_before = {p.relative_to(legacy).as_posix(): identity(p) for p in legacy.rglob("*") if p.is_file()}
    refused = run([*cli, "init"], tmp_path, env, cwd=legacy, expected=2)
    assert b"3.x" in refused
    refused = run([*cli, "sync"], tmp_path, env, cwd=legacy, expected=2)
    assert b"migrate it first" in refused
    assert {p.relative_to(legacy).as_posix(): identity(p) for p in legacy.rglob("*") if p.is_file()} == legacy_before
    assert (home / "projects.txt").read_text().splitlines() == [str(project)]
    # Retain actual selected build backend metadata, rather than just the
    # requirement requested in pyproject. uv keeps build environments in cache.
    backends = sorted((tmp_path / "cache").rglob("hatchling-*.dist-info/METADATA"))
    assert backends, "actual Hatchling metadata must be retained for install proof"
    backend = []
    for index, path in enumerate(backends):
        write(tmp_path / "journal" / f"hatchling-{index}.METADATA", path.read_bytes())
        backend.append({"metadata": identity(path), "version": next(line.removeprefix("Version: ") for line in path.read_text().splitlines() if line.startswith("Version: "))})
    document(tmp_path / "proof.json", {"kind": "real-uv-source-install", "source_commit": sha,
             "installed": installed, "backend": backend, "launcher": identity(launcher),
             "launcher_link_target": os.readlink(launcher) if launcher.is_symlink() else None,
             "runtime_files": {rel: identity(package / rel.removeprefix("src/dkify/")) for rel in source_inputs if rel.startswith("src/dkify/")},
             "uv_receipt": identity(tool / "uv-receipt.toml"),
             "build_stamp": identity(package / "_build.json"), "user_files": before,
             "machine_files": machine_before, "legacy_files": legacy_before,
             "registered_fixture_projects": 1, "sync_check": 0})
