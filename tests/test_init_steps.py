"""Characterize the init scaffold before sharing its upgrade artifact plan. [NOLOG]"""

import hashlib
import json
import os
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

GOLDEN = Path(__file__).parent / "golden" / "init"
RUNNER = CliRunner()
ALL_AGENTS = "claude,codex,goose"


def snapshot(root: Path) -> dict:
    entries = mf.load(root).entries_digest()
    for rel, entry in mf.load(root).entries.items():
        if entry.volatile:
            entries[rel] = "<volatile>"
    files = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(
            part in {".git", "__pycache__", ".venv"}
            for part in path.relative_to(root).parts
        ):
            continue
        rel = path.relative_to(root).as_posix()
        if rel in {".dk/dkify.sqlite", ".dk/manifest.json"}:
            continue
        content = path.read_bytes().replace(str(root).encode(), b"<PROJECT_ROOT>")
        files[rel] = hashlib.sha256(content).hexdigest()
    return {"files": files, "entries": entries}


@pytest.mark.parametrize("profile", ["dev", "full"])
@pytest.mark.parametrize("agents", ["claude", "three"])
@pytest.mark.parametrize("distributor", ["on", "off"])
def test_init_matches_golden(tmp_path, monkeypatch, profile, agents, distributor):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    selected = ALL_AGENTS if agents == "three" else "claude"
    result = RUNNER.invoke(
        app,
        [
            "init",
            "project",
            "--ai",
            selected,
            "--profile",
            profile,
            "--distributor",
            distributor,
            "--no-runtime",
            "--no-git",
            "--no-github-ci",
            "--no-interactive",
        ],
    )
    assert result.exit_code == 0, result.output
    got = snapshot(root)
    path = GOLDEN / f"{profile}-{agents}-{distributor}.json"
    if os.environ.get("DKIFY_CAPTURE_GOLDEN") == "1":
        path = Path(os.environ.get("DKIFY_GOLDEN_DIR", str(GOLDEN))) / path.name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(got, sort_keys=True, indent=2) + "\n")
    assert got == json.loads(path.read_text())


def test_init_steps_are_named_and_ordered():
    from dkify.scaffold.init_steps import INIT_STEPS

    assert [step.name for step in INIT_STEPS] == [
        "parse_flags",
        "existing_dk",
        "resolve_packs",
        "app_harnesses",
        "resolve_mesh",
        "detect_stack",
        "interactive_walk",
        "write_config",
        "core_plan",
        "vendored_trees",
        "stack_answers",
        "agent_surfaces",
        "mcp",
        "packs",
        "context_files",
        "env_example",
        "git_init",
        "build_system",
        "github_ci",
        "record_manifest",
        "gitignore",
        "runtime",
        "summary",
    ]


def test_init_summary_keeps_all_next_steps(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    result = RUNNER.invoke(
        app,
        [
            "init",
            "project",
            "--ai",
            "claude",
            "--distributor",
            "off",
            "--no-runtime",
            "--no-git",
            "--no-github-ci",
            "--no-interactive",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "1. Run /dk-constitution to establish project conventions" in result.output
    assert "2. Run /dk-specify to create your first feature spec" in result.output
    assert result.output.endswith(
        "3. Or run /dk-auto <brief.md> for autonomous pipeline\n\n"
    )


def test_init_and_upgrade_plan_agree(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    init = RUNNER.invoke(
        app,
        [
            "init",
            "project",
            "--ai",
            "claude",
            "--profile",
            "dev",
            "--distributor",
            "off",
            "--no-runtime",
            "--no-git",
            "--no-github-ci",
            "--no-interactive",
        ],
    )
    assert init.exit_code == 0, init.output
    check = RUNNER.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 0, check.output
    assert "Up to date" in check.output


def test_force_plan_replaces_managed_files_and_keeps_live_seeds(tmp_path, monkeypatch):
    from dkify.scaffold.artifacts import script_files
    from dkify.scaffold.init import _find_templates_dir

    root = tmp_path / "project"
    dk = root / ".dk"
    dk.mkdir(parents=True)
    monkeypatch.chdir(root)
    script_src, script_rel, _ = script_files(_find_templates_dir())[0]
    overwritten = {
        script_rel: b"custom script\n",
        ".dk/memory/lessons.md": b"custom lesson\n",
    }
    preserved = {
        ".dk/commands/dk-plan.md": b"custom command\n",
        ".dk/models.yaml": b"custom models\n",
        ".dk/pipelines/auto.yaml": b"custom pipeline\n",
        ".dk/debug-sweep-config.json": b"custom debug\n",
        ".dk/scripts/bash/local-helper.sh": b"custom helper\n",
    }
    for rel, content in {**overwritten, **preserved}.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    result = RUNNER.invoke(
        app,
        [
            "init",
            "project",
            "--ai",
            "claude",
            "--profile",
            "dev",
            "--distributor",
            "off",
            "--force",
            "--no-runtime",
            "--no-git",
            "--no-github-ci",
            "--no-interactive",
        ],
    )
    assert result.exit_code == 0, result.output
    backup = dk / ".upgrade-backup" / "000"
    for rel, original in {**overwritten, **preserved}.items():
        assert (backup / rel).read_bytes() == original
    assert (root / script_rel).read_bytes() == script_src.read_bytes()
    assert (root / ".dk/memory/lessons.md").read_bytes() != overwritten[
        ".dk/memory/lessons.md"
    ]
    for rel, original in preserved.items():
        assert (root / rel).read_bytes() == original
    for rel in overwritten:
        assert f"{rel}  (will be replaced)" in result.output
    manifest = mf.load(root)
    assert manifest.entries[script_rel].sha256 == mf.sha256_file(root / script_rel)
    assert manifest.entries[".dk/models.yaml"].sha256 is None  # retained user bytes are not a baseline


def test_pack_plane_and_stack_are_applied_before_context_and_makefiles(
    tmp_path, monkeypatch
):
    root = tmp_path / "project"
    root.mkdir()
    (root / "package.json").write_text('{"name":"project","scripts":{"test":"vitest"}}')
    (root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
    monkeypatch.chdir(root)
    result = RUNNER.invoke(
        app,
        [
            "init",
            "project",
            "--ai",
            "claude",
            "--profile",
            "full",
            "--distributor",
            "off",
            "--packs",
            "cap",
            "--plane",
            "--plane-agent",
            "claude",
            "--no-runtime",
            "--no-git",
            "--no-github-ci",
            "--no-interactive",
        ],
    )
    assert result.exit_code == 0, result.output
    assert (root / ".dk/plane/plane-cli").exists()
    assert (root / ".dk/templates/plane-lifecycle-template.yaml").exists()
    assert (root / ".dk/integrations/plane/example-populate.yaml").exists()
    gates = yaml.safe_load((root / ".dk/gates.yaml").read_text())["gates"]
    assert any(row["command"].startswith("pnpm test") for row in gates)
    assert "cap" in (root / "AGENTS.md").read_text()
    assert (root / ".dk/make/plane.mk").exists()
    assert (root / ".dk/make/cap.mk").exists()
    check = RUNNER.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 0, check.output


def test_force_snapshots_diverged_vendored_trees(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    flags = [
        "init",
        "project",
        "--ai",
        "claude",
        "--profile",
        "dev",
        "--distributor",
        "on",
        "--plane",
        "--plane-agent",
        "claude",
        "--no-runtime",
        "--no-git",
        "--no-github-ci",
        "--no-interactive",
    ]
    first = RUNNER.invoke(app, flags)
    assert first.exit_code == 0, first.output
    changed = root / ".dk/distributor/pyproject.toml"
    changed.parent.mkdir(parents=True)
    changed.write_bytes(b"locally edited\n")
    orphan = root / ".dk/plane/notes.txt"
    orphan.write_text("local note\n")
    second = RUNNER.invoke(app, [*flags, "--force"])
    assert second.exit_code == 0, second.output
    backup = root / ".dk/.upgrade-backup/000/.dk"
    assert (backup / "distributor/pyproject.toml").read_bytes() == b"locally edited\n"
    assert (backup / "plane/notes.txt").read_text() == "local note\n"
    assert changed.read_bytes() == b"locally edited\n"
    assert not orphan.exists()


def test_sc006_no_harness_init_is_identical_without_the_app_step(tmp_path, monkeypatch):
    """SC-006 (spec 015 T012): with no `harness/`, init output and scaffold are unchanged."""
    from dkify.scaffold import init_steps as steps

    full = steps.INIT_STEPS
    without = tuple(s for s in full if s.name != "app_harnesses")
    assert len(without) == len(full) - 1
    got = []
    for step_list in (full, without):
        root = tmp_path / str(len(got)) / "project"
        root.mkdir(parents=True)
        monkeypatch.chdir(root)
        monkeypatch.setattr(steps, "INIT_STEPS", step_list)
        result = RUNNER.invoke(app, ["init", "project", "--ai", ALL_AGENTS, "--no-git",
                                     "--no-github-ci", "--no-interactive"])
        assert result.exit_code == 0, result.output
        got.append((result.output.replace(str(root), "<ROOT>"), snapshot(root)))
    assert got[0] == got[1]
