"""Fixtures for harness/plugin/marketplace tests: local marketplaces as real git repos in a
temp dir (never the network, never the real ~/.dk), and dkify projects to install into."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from dkify import config, emit


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def env(tmp_path, monkeypatch):
    """An isolated DKIFY_HOME and git identity; returns the temp root."""
    home = tmp_path / "dkhome"
    gitcfg = tmp_path / "gitconfig"
    gitcfg.write_text("[user]\n\tname = Test\n\temail = t@example.com\n[init]\n\tdefaultBranch = main\n"
                      "[tag]\n\tgpgSign = false\n[commit]\n\tgpgSign = false\n"
                      "[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n")
    monkeypatch.setenv("DKIFY_HOME", str(home))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    emit.configure(json_mode=False, project=None)
    return tmp_path


def skill_md(description: str, body: str = "Do the thing.\n") -> str:
    return f"---\ndescription: {description!r}\n---\n\n{body}"


def plugin_files(name: str, version: str = "1.0.0", verbs=("setup",), *, env_names=("DEMO_KEY",),
                 requires: str = ">=3.5.0,<4", config_example: bool = True, runtime: bool = False,
                 runtime_pyproject: str | None = None) -> dict[str, str]:
    lines = ["schema: dk.plugin.v1", f"name: {name}", f"version: {version}", f"description: {name} integration",
             "requires:", f'  dkify: "{requires}"', f"  env: [{', '.join(env_names)}]"]
    files = {}
    if config_example:
        lines.append(f"config: [config/{name}.example.yaml]")
        files[f"config/{name}.example.yaml"] = "base_url: https://example.invalid\n"
    if runtime:
        lines += ["runtime:", "  path: runtime", f"  entry: dk-{name}"]
        files["runtime/pyproject.toml"] = runtime_pyproject or f'[project]\nname = "dk-{name}"\nversion = "0.1.0"\n'
    files["plugin.yaml"] = "\n".join(lines) + "\n"
    for verb in verbs:
        files[f"skills/{verb}/SKILL.md"] = skill_md(f"{name} {verb} for version {version}")
    return files


def harness_files(name: str, version: str = "1.0.0", verbs=("run",), *, requires_plugins=()) -> dict[str, str]:
    lines = [f"name: {name}", f"version: {version}", "requires:", '  dkify: ">=3.5.0,<4"']
    if requires_plugins:
        lines.append(f"  plugins: [{', '.join(requires_plugins)}]")
    lines.append("skills:")
    for verb in verbs:
        lines += [f"  - verb: {verb}", f"    source: skills/{verb}/SKILL.md"]
    lines.append("rules: RULES.md")
    files = {"harness.yaml": "\n".join(lines) + "\n", "RULES.md": f"# {name} rules\n"}
    for verb in verbs:
        files[f"skills/{verb}/SKILL.md"] = skill_md(f"{name} {verb} at {version}")
    return files


def write_tree(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)


def index_yaml(name: str, visibility: str, entries: list[dict], scope: str | None = None) -> str:
    lines = ["schema: dk.marketplace.v1", f"name: {name}", f"visibility: {visibility}"]
    if scope:
        lines.append(f"scope: {scope}")
    lines.append("entries:" + ("" if entries else " []"))
    for e in entries:
        lines += [f"  - name: {e['name']}", f"    kind: {e['kind']}", f"    path: {e['path']}",
                  f"    version: {e['version']}", f'    requires: {{dkify: "{e.get("requires", ">=3.5.0,<4")}"}}',
                  f"    description: {e['name']} entry"]
    return "\n".join(lines) + "\n"


class Market:
    """A marketplace repo whose entries are released with `release()` (commit + tag)."""

    def __init__(self, root: Path, name: str = "mkt", visibility: str = "private", scope: str | None = None):
        self.root, self.name, self.visibility, self.scope = root, name, visibility, scope
        self.entries: dict[str, dict] = {}
        root.mkdir(parents=True, exist_ok=True)
        git(root, "init", "-q")
        self._write_index()
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "init")

    def _write_index(self) -> None:
        (self.root / "marketplace.yaml").write_text(
            index_yaml(self.name, self.visibility, list(self.entries.values()), self.scope))

    def release(self, name: str, kind: str, files: dict[str, str], version: str, *, tag: bool = True) -> str:
        path = f"{'plugins' if kind == 'plugin' else 'harnesses'}/{name}"
        target = self.root / path
        if target.exists():
            import shutil

            shutil.rmtree(target)
        write_tree(target, files)
        self.entries[name] = {"name": name, "kind": kind, "path": path, "version": version}
        self._write_index()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", f"{name} {version}")
        if tag:
            git(self.root, "tag", f"{name}--v{version}")
        return git(self.root, "rev-parse", "HEAD").strip()


@pytest.fixture
def project(env, tmp_path, monkeypatch):
    from dkify import scaffold

    root = tmp_path / "app"
    root.mkdir()
    git(root, "init", "-q")
    assert scaffold.init(root, ["claude", "codex"]) == 0
    monkeypatch.chdir(root)
    emit.configure(json_mode=False, project=root)
    return root


def use_sources(project: Path, *locations: str) -> None:
    config.set_value(project / ".dk" / "config.toml", "marketplace.sources", list(locations))


def tree(root: Path) -> dict[str, bytes]:
    """Every file under root except .git and runs (the byte-identical tree check)."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for f in filenames:
            p = Path(dirpath) / f
            rel = p.relative_to(root).as_posix()
            if not rel.startswith(".dk/runs/"):
                out[rel] = p.read_bytes()
    return out
