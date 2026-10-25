"""Override conformance: one resolved body per command, written to every agent surface.

project .dk/overrides > machine ~/.dk/overrides > central ~/.dk/share > packaged.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

SKILL = "commands/dk-specify.md"
SURFACES = (".claude/skills/dk-specify/SKILL.md", ".agents/skills/dk-specify/SKILL.md")


def body(marker: str) -> str:
    return f"---\nname: dk-specify\ndescription: {marker} description\n---\n\n{marker} BODY\n"


def surfaces(repo):
    return {rel: (repo / rel).read_text() for rel in SURFACES}


def put(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_project_override_reaches_every_surface(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    put(repo / ".dk" / "overrides", SKILL, body("PROJECT"))
    dk.ok("sync", cwd=repo)
    for rel, text in surfaces(repo).items():
        assert "PROJECT BODY" in text, rel
        assert "specification writer" not in text, rel
    record = json.loads((repo / ".dk" / ".sync.json").read_text())["files"]
    assert all(record[rel]["source"].startswith("project:") for rel in SURFACES)
    res = dk.ok("path", SKILL, cwd=repo)
    assert ".dk/overrides/commands/dk-specify.md" in res.stdout


def test_machine_override_loses_to_project(dk, make_repo):
    repo = make_repo("node")
    dk.init(repo)
    put(dk.home / "overrides", SKILL, body("MACHINE"))
    dk.ok("sync", cwd=repo)
    assert all("MACHINE BODY" in t for t in surfaces(repo).values())

    put(repo / ".dk" / "overrides", SKILL, body("PROJECT"))
    dk.ok("sync", cwd=repo)
    assert all("PROJECT BODY" in t and "MACHINE" not in t for t in surfaces(repo).values())


def test_central_share_beats_packaged(dk, make_repo):
    repo = make_repo("go")
    dk.init(repo)
    put(dk.home / "share", SKILL, body("CENTRAL"))
    dk.ok("sync", cwd=repo)
    assert all("CENTRAL BODY" in t for t in surfaces(repo).values())


def test_removing_overrides_restores_central(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    central = surfaces(repo)
    machine = put(dk.home / "overrides", SKILL, body("MACHINE"))
    project = put(repo / ".dk" / "overrides", SKILL, body("PROJECT"))
    dk.ok("sync", cwd=repo)

    project.unlink()
    dk.ok("sync", cwd=repo)
    assert all("MACHINE BODY" in t for t in surfaces(repo).values())

    machine.unlink()
    dk.ok("sync", cwd=repo)
    assert surfaces(repo) == central
    assert dk("sync", "--check", cwd=repo).returncode == 0


def test_edited_render_is_kept_with_a_warning(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    target = repo / SURFACES[0]
    target.write_text(target.read_text() + "\nmy local tweak\n")
    edited = target.read_text()
    put(repo / ".dk" / "overrides", SKILL, body("PROJECT"))
    res = dk.ok("sync", cwd=repo)
    assert "edited" in res.stderr and SURFACES[0] in res.stderr
    assert target.read_text() == edited, "an edited render must never be overwritten without --force"
    assert "PROJECT BODY" in (repo / SURFACES[1]).read_text(), "the untouched surface still updates"
    # and it stays kept on the next sync, too
    dk.ok("sync", cwd=repo)
    assert target.read_text() == edited


def test_sync_force_backs_up_the_edited_render(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    target = repo / SURFACES[0]
    original = target.read_text()
    target.write_text("hand edited\n")
    dk.ok("sync", "--force", cwd=repo)
    assert target.read_text() == original
    backups = list((repo / ".dk" / "runs" / "backup").rglob("*"))
    saved = [p for p in backups if p.is_file()]
    assert len(saved) == 1 and saved[0].read_text() == "hand edited\n"
    assert saved[0].name == SURFACES[0].replace("/", "__")
    assert dk("sync", "--check", cwd=repo).returncode == 0


def test_hand_made_file_at_render_path_is_never_adopted(dk, make_repo):
    repo = make_repo("node")
    mine = put(repo, SURFACES[0], "---\nname: dk-specify\ndescription: mine\n---\n\nMy own skill.\n")
    dk.setup()
    res = dk.ok("init", "--agents", "claude,codex,omp", cwd=repo)
    assert "not written by dkify" in res.stderr
    assert mine.read_text().endswith("My own skill.\n")
    record = json.loads((repo / ".dk" / ".sync.json").read_text())["files"]
    assert SURFACES[0] not in record
    put(repo / ".dk" / "overrides", SKILL, body("PROJECT"))
    dk.ok("sync", cwd=repo)
    assert mine.read_text().endswith("My own skill.\n")
    assert SURFACES[0] not in json.loads((repo / ".dk" / ".sync.json").read_text())["files"]
    assert "PROJECT BODY" in (repo / SURFACES[1]).read_text()
    # dropping the agent never deletes a file dkify did not write
    (repo / ".dk" / "overrides" / SKILL).unlink()
    (repo / ".dk" / "config.toml").write_text('agents = ["codex"]\n')
    dk.ok("sync", cwd=repo)
    assert mine.is_file() and mine.read_text().endswith("My own skill.\n")


def test_setup_sync_all_names_a_3x_project_and_still_exits_zero(dk, make_repo):
    """#853: one registered project still on 3.x made `setup --sync-all` exit 1, and install.sh died after a good install."""
    dk.env["DKIFY_REGISTER_TEMP"] = "1"
    current, legacy = make_repo("python"), make_repo("go")
    dk.init(current)
    dk.init(legacy)
    (legacy / ".dk" / "manifest.json").write_text('{"dkify_version": "3.4.2", "entries": {}}\n')
    before = (legacy / "AGENTS.md").read_bytes()
    put(dk.home / "overrides", SKILL, body("MACHINE"))
    res = dk.ok("--json", "setup", "--sync-all", cwd=dk.user_home)
    [named] = [e for e in res.events() if e["event"] == "registry.legacy"]
    assert named["legacy"] == [str(legacy.resolve())]
    assert all("MACHINE BODY" in t for t in surfaces(current).values())
    assert (legacy / "AGENTS.md").read_bytes() == before  # never rendered beside 3.x's install


def test_setup_sync_all_reaches_every_registered_project(dk, make_repo):
    dk.env["DKIFY_REGISTER_TEMP"] = "1"  # a temp repo is never registered otherwise (#608)
    first, second = make_repo("python"), make_repo("go")
    dk.init(first)
    dk.init(second)
    put(dk.home / "overrides", SKILL, body("MACHINE"))
    dk.ok("setup", "--sync-all", cwd=dk.user_home)
    for repo in (first, second):
        assert all("MACHINE BODY" in t for t in surfaces(repo).values()), repo
    # a project whose config.toml is missing for now (mid-replace, or being re-made) is kept, said and skipped
    (second / ".dk" / "config.toml").unlink()
    res = dk.ok("--json", "sync", "--all", cwd=dk.user_home)
    [held] = [e for e in res.events() if e["event"] == "registry.unreachable"]
    assert held["kept"] == [str(second.resolve())] and not [e for e in res.events() if e["event"] == "registry.pruned"]
    # one whose directory is there without a .dk/ is no project: dropped, and named
    shutil.rmtree(second / ".dk")
    res = dk.ok("sync", "--all", cwd=dk.user_home)
    assert "dropped 1 registered project(s)" in res.stdout and f"\n  {second.resolve()}" in res.stdout
    assert (dk.home / "projects.txt").read_text() == f"{first.resolve()}\n"
    assert "dropped" not in dk.ok("sync", "--all", cwd=dk.user_home).stdout
    # `dkify sync` in a project registers it again
    (dk.home / "projects.txt").write_text("")
    dk.ok("sync", cwd=first)
    assert (dk.home / "projects.txt").read_text() == f"{first.resolve()}\n"


def test_an_unreachable_project_is_kept_never_dropped(dk, tmp_path):
    """An unmounted volume or a network share that is down is no proof the project is gone."""
    dk.env["DKIFY_REGISTER_TEMP"] = "1"
    dk.setup()
    away = Path("/Volumes/dkify-test-never-mounted/app")
    (dk.home / "projects.txt").write_text(f"{away}\n")
    res = dk.ok("--json", "sync", "--all", cwd=dk.user_home)
    assert [e["kept"] for e in res.events() if e["event"] == "registry.unreachable"] == [[str(away)]]
    assert (dk.home / "projects.txt").read_text() == f"{away}\n"


def test_a_temp_project_is_never_registered_and_old_ones_are_pruned(dk, make_repo):
    """#608: every test's throwaway repo was registered in the real ~/.dk, and `setup --sync-all` walked them all."""
    repo = make_repo("python")
    res = dk.init(repo)
    assert "not registered" in res.stdout and "DKIFY_REGISTER_TEMP=1" in res.stdout
    assert not (dk.home / "projects.txt").exists()
    (dk.home / "projects.txt").write_text(f"{repo}\n{repo.parent / 'gone'}\n")  # registered by an older dkify
    res = dk.ok("--json", "sync", "--all", cwd=dk.user_home)
    assert [e["dropped"] for e in res.events() if e["event"] == "registry.pruned"] == [[str(repo), str(repo.parent / "gone")]]
    assert (dk.home / "projects.txt").read_text() == ""
    dk.ok("sync", cwd=repo)
    assert (dk.home / "projects.txt").read_text() == ""  # sync re-registers, but never a temp project


def test_setup_receipt_survives_legacy_cleanup_and_keeps_entry_cache(dk):
    dk.setup()
    receipt_path = dk.home / "share/.dkify-share.json"
    receipt = json.loads(receipt_path.read_text())
    assert receipt["schema"] == "dk.share.v1"
    assert receipt["content_digest"].startswith("sha256:")
    cache = put(dk.home, "share/entries/local/cache", "mutable cache\n")
    cache.chmod(0o640)
    put(dk.home, "dkify-install.json", "legacy state\n")
    dk.ok("setup", cwd=dk.user_home)
    assert not (dk.home / "dkify-install.json").exists()
    assert json.loads(receipt_path.read_text()) == receipt
    assert cache.read_text() == "mutable cache\n"
    assert cache.stat().st_mode & 0o777 == 0o640
