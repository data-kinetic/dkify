"""DKOSPLAT-64 (3.5 port), black box: the context block is never lost or de-linked silently."""

from __future__ import annotations

import json

from conftest import agents_block

EDIT = "\nHAND EDIT inside the block\n"


def _edit_block(repo) -> None:
    text = (repo / "AGENTS.md").read_text()
    (repo / "AGENTS.md").write_text(text.replace("<!-- dk:generated:end -->", EDIT + "<!-- dk:generated:end -->"))


def test_a_hand_edited_block_is_kept_with_a_warning(dk, make_repo):
    """Planted violation: on 3eb8210 `sync` rewrote the block and the edit vanished without a word."""
    repo = make_repo("python")
    dk.init(repo)
    quiet = dk.ok("sync", cwd=repo)
    assert "edited by hand" not in quiet.stderr  # an unedited block never warns
    _edit_block(repo)
    kept = dk.ok("sync", cwd=repo)
    assert "HAND EDIT" in agents_block(repo) and "edited by hand; kept" in kept.stderr
    assert ".dk/overrides/templates/agents-block.md" in kept.stderr
    forced = dk.ok("sync", "--force", cwd=repo)
    assert "HAND EDIT" not in agents_block(repo), forced.stderr
    backups = list((repo / ".dk" / "runs" / "backup").rglob("AGENTS.md"))
    assert backups and "HAND EDIT" in backups[0].read_text()
    assert "edited by hand" not in dk.ok("sync", cwd=repo).stderr


def test_a_symlinked_context_file_is_never_replaced(dk, make_repo):
    """Planted violation: on 3eb8210 `sync` replaced the link with a regular file."""
    repo = make_repo("python")
    (repo / "docs").mkdir()
    target = repo / "docs" / "AGENTS.shared.md"
    target.write_text("# Shared rules\n")
    (repo / "AGENTS.md").symlink_to("docs/AGENTS.shared.md")
    res = dk.init(repo)
    assert (repo / "AGENTS.md").is_symlink() and target.read_text() == "# Shared rules\n"
    assert "AGENTS.md is a symlink to docs/AGENTS.shared.md" in res.stderr


def test_the_block_hash_is_recorded(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    record = json.loads((repo / ".dk" / ".sync.json").read_text())
    assert set(record["blocks"]) == {"AGENTS.md"} and len(record["blocks"]["AGENTS.md"]) == 64


def test_an_unwired_hook_the_block_claims_is_reported(dk, make_repo):
    """The block claims each agent's plan-gate hook. 3.5 already reports a missing one through the
    render-drift check (`agent surfaces are out of date`), so no second claims check is added; this
    pins that behaviour (green on 3eb8210 too, a regression guard rather than a planted violation)."""
    repo = make_repo("python")
    dk.init(repo, agents="claude,codex")
    assert "agent surfaces are out of date" not in dk("doctor", cwd=repo).stdout
    settings = repo / ".claude" / "settings.local.json"
    data = json.loads(settings.read_text())
    data["hooks"].pop("PreToolUse")
    settings.write_text(json.dumps(data))
    assert "agent surfaces are out of date" in dk("doctor", cwd=repo).stdout


def test_doctor_reports_a_symlinked_context_file(dk, make_repo):
    """Planted violation: on 3eb8210 doctor said nothing about a linked AGENTS.md sync cannot update."""
    repo = make_repo("python")
    (repo / "docs").mkdir()
    (repo / "docs" / "AGENTS.shared.md").write_text("# Shared\n")
    (repo / "AGENTS.md").symlink_to("docs/AGENTS.shared.md")
    dk.init(repo)
    assert "AGENTS.md is a symlink" in dk("doctor", cwd=repo).stdout


def test_the_seeded_rule_with_the_squash_rationale_still_parses(dk, make_repo):
    """T244 (L036): the rationale is prose; run the consumer to prove the rule still reads the same."""
    import subprocess

    dk.home.mkdir(parents=True, exist_ok=True)
    (dk.home / "config.toml").write_text('attribution = "dkify"\n')
    repo = make_repo("python")
    dk.init(repo)
    rule = (repo / ".dk" / "memory" / "attribution.md").read_text()
    assert "squash-merges" in rule and "only lever" in rule
    (repo / "x.txt").write_text("x\n")
    subprocess.run(["git", "add", "x.txt"], cwd=repo, check=True, env=dk.env | {"HOME": str(repo.parent)})
    subprocess.run(["git", "commit", "-q", "-m", "feat: x"], cwd=repo, check=True, env=dk.env | {"HOME": str(repo.parent)})
    body = subprocess.run(["git", "log", "-1", "--format=%B"], cwd=repo, capture_output=True, text=True).stdout
    assert body.endswith("Buy the ticket. Take the ride.\n\nCo-Authored-By: Dkify <dkify@datakinetic.com>\n\n")
