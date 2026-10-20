"""dkify#706: decisions are one file each, so two branches that each record one merge without a conflict.

The command is the packaged script `share/scripts/decisions.sh` (research R3, decision D022):
`sh <script> new|list|show`, run with the project as the working directory."""

from __future__ import annotations

import datetime
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import git

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "src" / "dkify" / "share" / "scripts" / "decisions.sh"
FIXTURE = REPO / "tests" / "fixtures" / "decisions" / "numbered-d001-d014.md"


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "LC_ALL": "C", "DKIFY_HOME": "/nonexistent-dkify-home", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["sh", str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, env=env, timeout=60)


def out(res: subprocess.CompletedProcess) -> str:
    return res.stdout + res.stderr


@pytest.fixture
def proj(tmp_path) -> Path:
    root = tmp_path / "proj"
    (root / ".dk" / "memory").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text("agents = []\n")
    return root


def numbered(proj: Path, text: str | None = None) -> Path:
    path = proj / ".dk" / "memory" / "decisions.md"
    path.write_text(FIXTURE.read_text() if text is None else text)
    return path


def tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def decision(proj: Path, name: str, heading: str | None = None) -> Path:
    d = proj / ".dk" / "memory" / "decisions"
    d.mkdir(parents=True, exist_ok=True)
    stem = name.removesuffix(".md")
    (d / name).write_text(f"# {heading or 'D-' + stem + ' — Title ' + stem}\n\n**Decision**: x\n")
    return d / name


# --- new ---


def test_new_writes_the_decision_file(proj):
    res = run(proj, "new", "Context Mode on main", "--date", "2026-10-18")
    assert res.returncode == 0, out(res)
    path = proj / ".dk" / "memory" / "decisions" / "2026-10-18-context-mode-on-main.md"
    text = path.read_text()
    assert text.splitlines()[0] == "# D-2026-10-18-context-mode-on-main — Context Mode on main (2026-10-18)"
    for field in ("**Decision**:", "**Why**:", "**Consequences**:"):
        assert field in text
    assert "D-2026-10-18-context-mode-on-main" in res.stdout and ".dk/memory/decisions/2026-10-18-context-mode-on-main.md" in res.stdout
    assert not [p for p in path.parent.iterdir() if p != path]  # no temp file left behind


def test_new_dates_the_file_today_and_takes_a_slug(proj):
    res = run(proj, "new", "Whatever the title says", "--slug", "my-slug")
    assert res.returncode == 0, out(res)
    assert (proj / ".dk" / "memory" / "decisions" / f"{datetime.date.today().isoformat()}-my-slug.md").is_file()


def test_new_uses_the_projects_template_override(proj):
    override = proj / ".dk" / "overrides" / "templates"
    override.mkdir(parents=True)
    (override / "decision.md").write_text("MINE <id> | <title> | <date>\n")
    assert run(proj, "new", "Slack ids once", "--date", "2026-10-18").returncode == 0
    written = proj / ".dk" / "memory" / "decisions" / "2026-10-18-slack-ids-once.md"
    assert written.read_text() == "MINE D-2026-10-18-slack-ids-once | Slack ids once | 2026-10-18\n"


def test_new_refuses_an_existing_file_and_writes_nothing(proj):
    assert run(proj, "new", "Same day", "--date", "2026-10-18").returncode == 0
    before = tree(proj)
    res = run(proj, "new", "Same day", "--date", "2026-10-18")
    assert res.returncode == 2 and "already exists" in out(res) and "--slug" in out(res)
    assert tree(proj) == before


@pytest.mark.parametrize("args", [("new",), ("new", "!!!"), ("new", "Fine title", "--date", "18-10-2026")])
def test_new_refusals_exit_2_and_write_nothing(proj, args):
    before = tree(proj)
    res = run(proj, *args)
    assert res.returncode == 2, out(res)
    assert tree(proj) == before and not (proj / ".dk" / "memory" / "decisions").exists()


def test_new_works_without_git_and_leaves_the_numbered_file_alone(proj):
    path = numbered(proj)
    assert not (proj / ".git").exists()
    assert run(proj, "new", "Another", "--date", "2026-10-18").returncode == 0
    assert path.read_bytes() == FIXTURE.read_bytes()


def test_outside_a_dkify_project_it_exits_2(tmp_path):
    res = run(tmp_path, "list")
    assert res.returncode == 2 and "not a dkify project" in out(res)


def test_the_script_is_found_through_dkify_path(dk, tmp_path):
    res = dk.ok("path", "--packaged", "scripts/decisions.sh", cwd=tmp_path)
    assert Path(res.stdout.strip()).resolve() == SCRIPT.resolve()


# --- list ---


def test_list_gives_numbered_entries_first_then_files_and_writes_nothing(proj):
    numbered(proj)
    decision(proj, "2026-10-18-zeta.md")
    decision(proj, "2026-10-17-alpha.md")
    before = tree(proj)
    res = run(proj, "list")
    assert res.returncode == 0, out(res)
    ids = [line.split()[0] for line in res.stdout.splitlines() if line.strip()]
    assert ids == [f"D{n:03d}" for n in range(1, 15)] + ["D-2026-10-17-alpha", "D-2026-10-18-zeta"]
    d14 = next(line for line in res.stdout.splitlines() if line.startswith("D014"))
    assert "2026-10-09" in d14 and "dk.run.v3.json" in d14
    assert tree(proj) == before


def test_list_with_no_decisions_says_so_and_exits_0(proj):
    res = run(proj, "list")
    assert res.returncode == 0 and "no decisions yet" in out(res)


def test_list_names_a_misnamed_file_beside_a_control(proj):
    decision(proj, "2026-10-18-fine.md")
    assert run(proj, "list").returncode == 0  # control
    (proj / ".dk" / "memory" / "decisions" / "notes.md").write_text("# nothing\n")
    res = run(proj, "list")
    assert res.returncode == 1 and "notes.md: not named <yyyy-mm-dd>-<slug>.md, so it has no id" in out(res)


def test_list_names_a_heading_that_disagrees_with_its_id_beside_a_control(proj):
    decision(proj, "2026-10-18-a.md")
    assert run(proj, "list").returncode == 0  # control
    decision(proj, "2026-10-18-b.md", heading="D-2026-10-18-other — Wrong")
    res = run(proj, "list")
    assert res.returncode == 1 and "2026-10-18-b.md: its heading does not start with its id D-2026-10-18-b" in out(res)


def test_list_names_a_reused_number_beside_a_control(proj):
    path = numbered(proj)
    assert run(proj, "list").returncode == 0  # control
    path.write_text(path.read_text() + "\n## D014 — Taken twice (2026-10-18)\n**Decision**: x\n")
    res = run(proj, "list")
    assert res.returncode == 1 and "D014 is used twice" in out(res)
    assert ".dk/memory/decisions.md:75" in out(res) and out(res).count(".dk/memory/decisions.md:") >= 2


# --- show ---


@pytest.mark.parametrize("ident", ["D014", "D14", "d014", "d14"])
def test_show_resolves_an_old_number(proj, ident):
    numbered(proj)
    res = run(proj, "show", ident)
    assert res.returncode == 0, out(res)
    first = res.stdout.splitlines()[0]
    assert first == ".dk/memory/decisions.md:75"
    assert "## D014 — `dk.run.v3.json` is main's own file" in res.stdout and "**Decision**" in res.stdout
    assert "## D013" not in res.stdout and "## D015" not in res.stdout


@pytest.mark.parametrize("ident", ["D-2026-10-18-slack-ids", "2026-10-18-slack-ids", "slack-ids"])
def test_show_resolves_a_file_by_full_id_date_slug_or_bare_slug(proj, ident):
    decision(proj, "2026-10-18-slack-ids.md")
    res = run(proj, "show", ident)
    assert res.returncode == 0, out(res)
    assert res.stdout.splitlines()[0] == ".dk/memory/decisions/2026-10-18-slack-ids.md:1"
    assert "# D-2026-10-18-slack-ids" in res.stdout


def test_show_exits_1_for_an_unknown_id_and_2_without_one(proj):
    numbered(proj)
    res = run(proj, "show", "D099")
    assert res.returncode == 1 and "D099: no decision has this id" in out(res)
    assert run(proj, "show").returncode == 2


def test_show_refuses_an_ambiguous_slug_and_a_reused_number(proj):
    decision(proj, "2026-10-17-same.md")
    decision(proj, "2026-10-18-same.md")
    res = run(proj, "show", "same")
    assert res.returncode == 1 and "ambiguous" in out(res)
    assert "2026-10-17-same.md" in out(res) and "2026-10-18-same.md" in out(res)
    assert "name it by its full id (D-<date>-<slug>)" in out(res)
    assert run(proj, "show", "D-2026-10-18-same").returncode == 0  # control: the full id is unique
    path = numbered(proj)
    path.write_text(path.read_text() + "\n## D014 — Taken twice (2026-10-18)\n**Decision**: x\n")
    res = run(proj, "show", "D014")
    assert res.returncode == 1 and "ambiguous" in out(res) and "decisions.md:75" in out(res)


# --- the merge, and this repository ---


def test_two_branches_each_record_a_decision_and_merge_cleanly(proj):
    git(proj, "init", "-q", "-b", "main")
    numbered(proj)
    git(proj, "add", "-A")
    git(proj, "commit", "-qm", "init")
    for branch, title in (("a", "Context Mode on main"), ("b", "Slack ids once")):
        git(proj, "switch", "-q", "-c", branch, "main")
        assert run(proj, "new", title, "--date", "2026-10-18").returncode == 0
        git(proj, "add", "-A")
        git(proj, "commit", "-qm", branch)
    git(proj, "switch", "-q", "a")
    merge = subprocess.run(["git", "merge", "--no-edit", "b"], cwd=proj, capture_output=True, text=True,
                           env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
    assert merge.returncode == 0, merge.stdout + merge.stderr
    assert git(proj, "status", "--porcelain") == ""
    listing = run(proj, "list").stdout
    assert "D-2026-10-18-context-mode-on-main" in listing and "D-2026-10-18-slack-ids-once" in listing


def test_an_old_number_still_resolves_beside_new_records(proj):
    shutil.copy(FIXTURE, proj / ".dk" / "memory" / "decisions.md")
    assert run(proj, "new", "After the freeze", "--date", "2026-10-18").returncode == 0
    assert run(proj, "show", "D014").stdout.splitlines()[0] == ".dk/memory/decisions.md:75"
    ids = [line.split()[0] for line in run(proj, "list").stdout.splitlines() if line.strip()]
    assert ids[0] == "D001" and ids[13] == "D014" and ids[-1] == "D-2026-10-18-after-the-freeze"


def test_this_repositorys_own_decisions_list_cleanly():
    before = (REPO / ".dk" / "memory" / "decisions.md").read_bytes()
    res = run(REPO, "list")
    assert res.returncode == 0, out(res)
    assert res.stdout.splitlines()[0].startswith("D001")
    assert (REPO / ".dk" / "memory" / "decisions.md").read_bytes() == before


def test_the_auto_commit_step_leaves_no_decision_file_behind(proj):
    """/dk-plan records decisions as files; /dk-auto's planning commit must take them with the spec."""
    body = (REPO / "src" / "dkify" / "share" / "commands" / "dk-auto.md").read_text()
    step = next(line for line in body.splitlines() if line.startswith("6. **Commit the plan.**"))
    add = step.split("`git add ", 1)[1].split(" && git commit", 1)[0].replace("<feature>", "001-demo")
    git(proj, "init", "-q")
    git(proj, "add", ".dk/config.toml")
    git(proj, "commit", "-q", "-m", "base")
    spec = proj / ".dk" / "specs" / "001-demo"
    spec.mkdir(parents=True)
    (spec / "plan.md").write_text("# Plan\n")
    assert run(proj, "new", "Pick a store", "--date", "2026-10-20").returncode == 0
    git(proj, "add", *add.split())
    git(proj, "commit", "-q", "-m", "docs(001-demo): spec, plan and tasks")
    assert git(proj, "status", "--porcelain") == ""
