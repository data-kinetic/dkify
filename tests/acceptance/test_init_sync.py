"""init and sync on every fixture: exit codes, budgets, idempotence, atomicity, and the
promise that a project's own files are never taken over."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from conftest import (ALL_AGENTS, EXISTING_AGENTS, EXISTING_CLAUDE, EXPECTED_STACK, SLACK, USER_HOOK,
                      agents_block, committable, git, git_env, snapshot)

INIT_BUDGET_S = 1.0
REPO_SHARE = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share"
FILE_BUDGET = 25


@pytest.mark.timing
def test_init_exits_zero_within_budget(dk, repo):
    dk.setup()
    res = dk.ok("init", "--agents", ALL_AGENTS, cwd=repo)
    assert res.elapsed < INIT_BUDGET_S * SLACK, f"init took {res.elapsed:.3f}s (budget {INIT_BUDGET_S}s)"
    assert (repo / ".dk" / "config.toml").is_file()
    for rel in (".claude/skills/dk-specify/SKILL.md", ".agents/skills/dk-specify/SKILL.md",
                ".claude/agents/dk-worker-mid.md", ".codex/agents/dk-worker-mid.toml",
                ".omp/agents/dk-worker-mid.md", ".codex/hooks.json", "AGENTS.md", "CLAUDE.md"):
        assert (repo / rel).is_file(), rel


def test_committed_file_budget(dk, repo):
    dk.init(repo)
    files = committable(repo)
    assert len(files) <= FILE_BUDGET, f"{len(files)} committable files:\n" + "\n".join(files)
    # renders are gitignored, the project layer is not
    assert ".dk/config.toml" in files and "AGENTS.md" in files
    assert not any(f.startswith((".claude/skills/", ".agents/skills/", ".dk/runs/")) for f in files), files


def test_init_force_and_second_sync_change_nothing(dk, repo):
    dk.init(repo)
    before = snapshot(repo)
    dk.ok("init", "--force", "--agents", ALL_AGENTS, cwd=repo)
    assert snapshot(repo) == before
    res = dk.ok("--json", "sync", cwd=repo)
    assert res.result()["changed"] == 0
    assert snapshot(repo) == before


def test_sync_check_clean_after_init(dk, repo):
    dk.init(repo)
    before = snapshot(repo)
    res = dk("sync", "--check", cwd=repo)
    assert res.returncode == 0, res.stdout + res.stderr
    assert snapshot(repo) == before


def test_sync_check_reports_drift_and_writes_nothing(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    (repo / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    before = snapshot(repo)
    res = dk("--json", "sync", "--check", cwd=repo)
    assert res.returncode == 1
    assert res.result()["changed"] > 0
    assert snapshot(repo) == before


def test_stack_detected(dk, repo, kind):
    dk.init(repo)
    record = json.loads((repo / ".dk" / ".sync.json").read_text())
    assert record["stack"] == EXPECTED_STACK[kind]
    assert f"Stack: {EXPECTED_STACK[kind]}." in agents_block(repo)


def test_stack_redetected_on_sync(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    (repo / "go.mod").write_text("module example.com/late\n\ngo 1.22\n")
    dk.ok("sync", cwd=repo)
    assert json.loads((repo / ".dk" / ".sync.json").read_text())["stack"] == "go"
    assert "Stack: go." in agents_block(repo)


def test_existing_repo_content_preserved(dk, make_repo):
    repo = make_repo("existing")
    ci_before = (repo / ".github/workflows/ci.yml").read_bytes()
    lint_before = (repo / "commitlint.config.js").read_bytes()
    settings_before = (repo / ".claude/settings.json").read_bytes()
    dk.init(repo)

    agents = (repo / "AGENTS.md").read_text()
    assert agents.startswith(EXISTING_AGENTS), "own AGENTS.md content must stay, above the block"
    assert agents.count("<!-- dk:generated:start -->") == 1
    claude = (repo / "CLAUDE.md").read_text()
    assert "@AGENTS.md" in claude and EXISTING_CLAUDE in claude
    assert (repo / ".github/workflows/ci.yml").read_bytes() == ci_before
    assert (repo / "commitlint.config.js").read_bytes() == lint_before
    # renders are gitignored, so dkify's hooks go to settings.local.json; settings.json is the user's
    assert (repo / ".claude/settings.json").read_bytes() == settings_before
    local = json.loads((repo / ".claude/settings.local.json").read_text())
    assert "dkify hook plan-gate" in json.dumps(local)
    gitignore = (repo / ".gitignore").read_text()
    assert gitignore.startswith("node_modules/\n")

    # a second sync keeps all of it, and edits outside the markers survive
    (repo / "AGENTS.md").write_text(agents + "\nTrailing team note.\n")
    dk.ok("sync", cwd=repo)
    text = (repo / "AGENTS.md").read_text()
    assert text.startswith(EXISTING_AGENTS) and text.endswith("Trailing team note.\n")


def test_user_hook_preserved_when_dkify_writes_settings_json(dk, make_repo):
    repo = make_repo("existing")
    dk.init(repo)
    dk.ok("config", "set", "commit_renders", "true", cwd=repo)
    dk.ok("sync", cwd=repo)
    settings = json.loads((repo / ".claude/settings.json").read_text())
    assert settings["permissions"] == {"allow": ["Bash(make:*)", "Bash(dkify:*)"]}  # user's rule kept first
    post = [h for group in settings["hooks"]["PostToolUse"] for h in group["hooks"]]
    assert USER_HOOK in post
    assert any(h["command"].endswith('/bin:$PATH" dkify hook tag-gate') for h in post)  # the shim's directory first
    local = repo / ".claude/settings.local.json"
    assert not local.exists() or " hook plan-gate" not in local.read_text()
    # and a second sync does not duplicate dkify's entries
    dk.ok("sync", cwd=repo)
    again = json.loads((repo / ".claude/settings.json").read_text())
    assert again == settings


def test_project_config_is_minimal(dk, repo):
    dk.init(repo)
    text = (repo / ".dk" / "config.toml").read_text()
    assert tomllib.loads(text) == {"agents": ["claude", "codex", "omp"]}
    assert len([l for l in text.splitlines() if l.strip() and not l.startswith("#")]) == 1


def test_init_fault_restores_tree(dk, repo):
    dk.setup()
    before = snapshot(repo)
    res = dk("init", "--agents", ALL_AGENTS, cwd=repo, env={"DKIFY_FAULT": "sync"})
    assert res.returncode == 1, res.stdout + res.stderr
    assert "restored" in res.stdout + res.stderr
    assert snapshot(repo) == before


def test_init_with_directory_at_render_path_restores_tree(dk, make_repo):
    repo = make_repo("python")
    (repo / ".omp" / "agents" / "dk-worker-premium.md").mkdir(parents=True)
    dk.setup()
    before = snapshot(repo)
    res = dk("init", "--agents", ALL_AGENTS, cwd=repo)
    assert res.returncode == 1, res.stdout + res.stderr
    assert snapshot(repo) == before


def test_sync_fault_restores_tree(dk, make_repo):
    repo = make_repo("node")
    dk.init(repo)
    override = repo / ".dk" / "overrides" / "commands" / "dk-specify.md"
    override.parent.mkdir(parents=True)
    override.write_text("---\nname: dk-specify\ndescription: overridden\n---\n\nLocal body.\n")
    (repo / ".claude/skills/dk-specify/SKILL.md").chmod(0o700)  # rewritten, then restored: with its mode (snapshot)
    before = snapshot(repo)
    res = dk("sync", cwd=repo, env={"DKIFY_FAULT": "sync"})
    assert res.returncode == 1, res.stdout + res.stderr
    assert snapshot(repo) == before
    events = (repo / ".dk" / "runs" / "events.jsonl").read_text()
    assert "sync.failed" in events
    # #608: an unexpected failure is a dkify incident with its traceback and the step, not only repr(exc)
    [rec] = [json.loads(p.read_text()) for p in (dk.home / "feedback").glob("*.json")]
    assert rec["command"] == "sync" and rec["exc_type"] == "RuntimeError" and "injected fault" in rec["traceback"]
    assert "Traceback (most recent call last)" in rec["traceback"] and "'step': '.env.example and .gitignore'" in rec["detail"]
    assert f"recorded as {rec['fp']}" in res.stdout and "sync failed (.env.example and .gitignore)" in res.stdout


def test_sync_with_directory_at_render_path_restores_tree(dk, make_repo):
    repo = make_repo("go")
    dk.init(repo)
    override = repo / ".dk" / "overrides" / "commands" / "dk-specify.md"
    override.parent.mkdir(parents=True)
    override.write_text("---\nname: dk-specify\ndescription: overridden\n---\n\nLocal body.\n")
    # a later render (sorted after the skills) is blocked by a directory
    target = repo / ".omp" / "agents" / "dk-worker-premium.md"
    target.unlink()
    target.mkdir()
    before = snapshot(repo)
    res = dk("sync", cwd=repo)
    assert res.returncode == 1, res.stdout + res.stderr
    assert snapshot(repo) == before


def test_reinit_refused_without_force(dk, repo):
    dk.init(repo)
    before = snapshot(repo)
    res = dk("init", "--agents", "claude", cwd=repo)
    assert res.returncode == 2, res.stdout + res.stderr
    assert "--force" in res.stdout + res.stderr or "sync" in res.stdout + res.stderr
    assert snapshot(repo) == before


def test_init_is_offline_and_leaves_git_history_alone(dk, repo):
    head = git(repo, "rev-parse", "HEAD")
    dk.init(repo)  # the socket guard in dk() fails the test on any connect
    assert git(repo, "rev-parse", "HEAD") == head


def test_json_flag_accepted_after_subcommand(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    res = dk("sync", "--json", cwd=repo)
    assert res.returncode == 0


def test_socket_guard_is_armed(dk, tmp_path):
    """The offline assertions mean something only if the guard fires in child Pythons."""
    code = "import socket\ntry:\n    socket.create_connection(('192.0.2.1', 80), timeout=0.1)\nexcept OSError as e:\n    print(e)\n"
    out = subprocess.run([sys.executable, "-c", code], env=dk.env, capture_output=True, text=True, cwd=tmp_path)
    assert "network is forbidden" in out.stdout
    assert dk.socket_log.read_text().strip()
    dk.socket_log.unlink()


def test_init_force_with_new_agents_updates_config(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    dk.ok("init", "--force", "--agents", "claude", cwd=repo)
    assert tomllib.loads((repo / ".dk" / "config.toml").read_text())["agents"] == ["claude"]
    assert not (repo / ".codex" / "agents").exists() and not (repo / ".omp").exists()
    assert dk("sync", "--check", cwd=repo).returncode == 0


def test_dropping_an_agent_unwires_its_hooks(dk, make_repo):
    repo = make_repo("existing")
    dk.init(repo)
    (repo / ".dk" / "config.toml").write_text('agents = ["omp"]\n')
    dk.ok("sync", cwd=repo)
    codex = repo / ".codex" / "hooks.json"
    assert not codex.exists() or "dkify hook" not in codex.read_text()
    local = repo / ".claude" / "settings.local.json"
    assert not local.exists() or "dkify hook" not in local.read_text()
    assert USER_HOOK in json.loads((repo / ".claude" / "settings.json").read_text())["hooks"]["PostToolUse"][0]["hooks"]
    assert not (repo / ".claude" / "skills").exists()
    assert (repo / ".agents" / "skills" / "dk-specify" / "SKILL.md").is_file(), "OMP alone still needs a skill copy"


def test_settings_local_stays_ignored_with_commit_renders(dk, make_repo):
    repo = make_repo("node")
    dk.init(repo)
    dk.ok("config", "set", "commit_renders", "true", cwd=repo)
    dk.ok("sync", cwd=repo)
    files = committable(repo)
    assert ".claude/settings.local.json" not in files, files
    assert ".claude/skills/dk-specify/SKILL.md" in files and ".dk/.sync.json" in files
    renders = [f for f in files if f.startswith((".claude/", ".agents/", ".codex/", ".omp/"))]
    assert len(files) - len(renders) <= FILE_BUDGET, files


def test_fresh_clone_renders_on_first_sync(dk, make_repo, tmp_path):
    repo = make_repo("uv-workspace")
    dk.init(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "dkify init")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(repo), str(clone))
    assert not (clone / ".claude" / "skills").exists()
    assert dk("sync", "--check", cwd=clone).returncode == 1
    dk.ok("sync", cwd=clone)
    files = lambda root: {k: v for k, v in snapshot(root).items() if v != "dir"}  # noqa: E731 — git drops empty dirs
    assert files(clone) == files(repo)
    assert git(clone, "status", "--porcelain") == ""


CI = ".github/workflows/dk.yml"


def test_ci_workflow_is_seeded_only_when_asked_or_github_exists(dk, make_repo):
    template = (REPO_SHARE / "templates" / "github-ci.yml").read_text()
    plain = make_repo("python")
    dk.init(plain)
    assert not (plain / CI).exists()
    assert "no .github/workflows/dk.yml" in dk("doctor", cwd=plain).stdout
    existing = make_repo("existing")  # has .github/
    dk.init(existing)
    assert (existing / CI).read_text() == template
    assert (existing / ".github/workflows/ci.yml").is_file()
    asked = make_repo("empty")
    dk.ok("init", "--ci", "--agents", "claude", cwd=asked)
    assert (asked / CI).read_text() == template
    assert "no .github/workflows/dk.yml" not in dk("doctor", cwd=asked).stdout


def test_ci_workflow_belongs_to_the_project_after_seeding(dk, make_repo):
    repo = make_repo("empty")
    dk.setup()
    dk.ok("init", "--ci", "--agents", "claude", cwd=repo)
    (repo / CI).write_text("# ours now\n")
    dk.ok("sync", cwd=repo)
    dk.ok("sync", "--check", cwd=repo)
    dk.ok("init", "--force", "--ci", cwd=repo)
    assert (repo / CI).read_text() == "# ours now\n"
    assert CI in committable(repo)


def test_memory_is_seeded_once_and_stays_the_projects(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    memory = repo / ".dk" / "memory"
    assert {p.name for p in memory.iterdir()} >= {"principles.md", "lessons.md", "decisions.md"}
    (memory / "lessons.md").write_text("# Lessons\n\n- ours\n")
    dk.ok("sync", cwd=repo)
    dk.ok("init", "--force", cwd=repo)
    assert (memory / "lessons.md").read_text() == "# Lessons\n\n- ours\n"
    assert ".dk/memory/principles.md" in agents_block(repo) and ".dk/memory/lessons.md" in agents_block(repo)


def test_agents_block_tells_the_truth_about_attribution(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    assert "No dkify attribution rule" in agents_block(repo)
    (dk.home / "config.toml").write_text('attribution = "dkify"\n')
    other = make_repo("python")
    dk.init(other)
    block = agents_block(other)
    assert (other / ".dk" / "memory" / "attribution.md").is_file()
    assert "`dkify task verify` writes it into every commit it makes" in block and "commit-msg" not in block


def test_init_writes_env_example_and_ignores_secrets(dk, make_repo):
    repo = make_repo("node")
    (repo / ".env.example").write_text("DATABASE_URL=\n")  # the project's own lines survive
    dk.init(repo)
    text = (repo / ".env.example").read_text()
    assert text.startswith("DATABASE_URL=\n") and "OPENROUTER_API_KEY=" in text
    (repo / ".env.local").write_text("OPENROUTER_API_KEY=sk-secret\n")
    (repo / ".env").write_text("X=1\n")
    ignored = subprocess.run(["git", "check-ignore", ".env", ".env.local"], cwd=repo, capture_output=True, text=True)
    assert ignored.stdout.split() == [".env", ".env.local"]
    assert ".env.example" in committable(repo)
    dk.ok("sync", "--check", cwd=repo)


def test_sync_all_defers_a_project_with_an_open_task(dk, make_repo):
    repo = make_repo("node")
    dk.env["DKIFY_REGISTER_TEMP"] = "1"  # a temp repo is never registered otherwise (#608)
    dk.init(repo)
    (repo / ".dk/runs/current").mkdir(parents=True, exist_ok=True)
    (repo / ".dk/runs/current/T011.json").write_text("{}")
    agents = (repo / "AGENTS.md").read_text()
    (repo / ".dk/overrides/commands").mkdir(parents=True)
    (repo / ".dk/overrides/commands/dk-specify.md").write_text("---\nname: dk-specify\ndescription: x\n---\nbody $ARGUMENTS\n")
    res = dk("sync", "--all", cwd=repo)
    assert "T011 is open" in res.stdout
    assert (repo / "AGENTS.md").read_text() == agents
    assert "body" not in (repo / ".claude/skills/dk-specify/SKILL.md").read_text()


# --- dkify#706: the merge-attributes block in .gitattributes (contracts/gitattributes-block.md) ---

ATTR_BLOCK = (
    "# dk:generated:start\n"
    "# Append-only memory: git keeps both sides' lines on merge (dkify#706)\n"
    ".dk/memory/lessons.md merge=union\n"
    "# dk:generated:end\n"
)
RED_T011 = pytest.mark.xfail(strict=True, reason="red until T011: sync writes no .gitattributes block")


def merge(repo: Path, branch: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "merge", "--no-edit", branch], cwd=repo, capture_output=True, text=True,
                          env=git_env(repo.parent))


@RED_T011
def test_init_writes_the_merge_attributes_block(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    assert (repo / ".gitattributes").read_text() == ATTR_BLOCK
    assert "decisions.md" not in (repo / ".gitattributes").read_text()
    assert ".gitattributes" in committable(repo)


@RED_T011
def test_sync_keeps_the_projects_lines_outside_the_block(dk, make_repo):
    repo = make_repo("python")
    ours = "*.png binary\n.dk/specs/*/memory/blockers.md merge=union\n"
    (repo / ".gitattributes").write_text(ours)
    dk.init(repo)
    text = (repo / ".gitattributes").read_text()
    assert text.startswith(ours) and text.endswith(ATTR_BLOCK)
    before = snapshot(repo)
    dk.ok("sync", cwd=repo)
    assert snapshot(repo) == before


@RED_T011
def test_a_project_line_for_the_lessons_pattern_keeps_the_pattern_out_of_the_block(dk, make_repo):
    repo = make_repo("python")
    (repo / ".gitattributes").write_text(".dk/memory/lessons.md merge=text\n")
    dk.init(repo)
    text = (repo / ".gitattributes").read_text()
    assert text.startswith(".dk/memory/lessons.md merge=text\n") and "merge=union" not in text
    assert "# dk:generated:start" in text and "# dk:generated:end" in text
    dk.ok("sync", "--check", cwd=repo)


@RED_T011
def test_a_symlinked_gitattributes_is_refused(dk, make_repo):
    repo = make_repo("python")
    (repo / "docs").mkdir()
    (repo / "docs" / "attrs").write_text("*.png binary\n")
    (repo / ".gitattributes").symlink_to("docs/attrs")
    res = dk.init(repo)
    assert (repo / ".gitattributes").is_symlink() and (repo / "docs" / "attrs").read_text() == "*.png binary\n"
    assert ".gitattributes is a symlink to docs/attrs" in res.stderr


@RED_T011
def test_sync_check_reports_a_missing_and_a_stale_block_and_passes_after_sync(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    assert dk("sync", "--check", cwd=repo).returncode == 0  # control
    (repo / ".gitattributes").unlink()
    assert dk("sync", "--check", cwd=repo).returncode == 1  # missing
    dk.ok("sync", cwd=repo)
    (repo / ".gitattributes").write_text(ATTR_BLOCK.replace("dkify#706", "an older dkify"))
    assert dk("sync", "--check", cwd=repo).returncode == 1  # stale
    dk.ok("sync", cwd=repo)
    assert (repo / ".gitattributes").read_text() == ATTR_BLOCK
    assert dk("sync", "--check", cwd=repo).returncode == 0


def _commit_all(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


@RED_T011
def test_two_branches_that_each_append_a_lesson_merge_and_keep_both(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    _commit_all(repo, "init")
    lessons = repo / ".dk" / "memory" / "lessons.md"
    for branch, line in (("a", "## one (2026-10-18)\nx\n"), ("b", "## two (2026-10-18)\ny\n")):
        git(repo, "switch", "-q", "-c", branch, "main")
        lessons.write_text(lessons.read_text() + "\n" + line)
        _commit_all(repo, branch)
    git(repo, "switch", "-q", "a")
    res = merge(repo, "b")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "## one (2026-10-18)" in lessons.read_text() and "## two (2026-10-18)" in lessons.read_text()


def test_two_branches_that_each_append_a_numbered_decision_still_conflict(dk, make_repo):
    """FR-012, a control that passes today and after: the numbered file never gets merge=union (research R4, E6)."""
    repo = make_repo("python")
    dk.init(repo)
    numbered = repo / ".dk" / "memory" / "decisions.md"
    numbered.write_text("# Decisions\n\n## D001 — First (2026-10-01)\nx\n")
    _commit_all(repo, "init")
    for branch in ("a", "b"):
        git(repo, "switch", "-q", "-c", branch, "main")
        numbered.write_text(numbered.read_text() + f"\n## D002 — From {branch} (2026-10-18)\nx\n")
        _commit_all(repo, branch)
    git(repo, "switch", "-q", "a")
    res = merge(repo, "b")
    assert res.returncode != 0 and "CONFLICT" in res.stdout
    assert ".gitattributes" not in numbered.read_text()


@pytest.mark.xfail(strict=True, reason="red until T012: init seeds a numbered decisions.md")
def test_a_new_project_gets_no_numbered_decisions_file(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    assert not (repo / ".dk" / "memory" / "decisions.md").exists()
    assert (repo / ".dk" / "memory" / "lessons.md").is_file()
