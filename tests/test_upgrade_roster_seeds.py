"""`dkify upgrade` delivers the new roster to a 2.5.1 project, and only to untouched seeds.

The fixtures in tests/fixtures/scaffold-2.5.1/ are byte-identical to what dkify 2.5.1
seeded — the same sha256 DK-OS-v3's manifest recorded for these files at the time. That
match is a starting point, not proof of anything by itself: a manifest entry can be
backfilled from whatever bytes happen to be on disk (a missing/corrupt manifest, or
`init --force` keeping an edited `.dk/models.yaml`), so "recorded == on-disk" alone does
not distinguish dkify's bytes from an edit that simply hasn't been recorded as one yet.
The actual safety property (`refresh.classify`, gated by
`artifacts.REFRESH_UNTOUCHED_SEEDS`) requires the on-disk bytes to ALSO be one of a small
set of hashes dkify is independently known to have shipped for that path — see
`test_a_missing_manifest_never_authorizes_two_upgrades_to_clobber_an_edit` and
`test_init_force_keeping_an_edited_models_yaml_never_authorizes_a_later_upgrade_to_clobber_it`
below for the failure modes this closes.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()

FIXTURES = Path(__file__).parent / "fixtures" / "scaffold-2.5.1"
TEMPLATES = Path(__file__).parent.parent / "templates"
SEEDS = {
    ".dk/distributor.yaml": "distributor.yaml",
    ".dk/prices.yaml": "prices.yaml",
    ".dk/models.yaml": "models.yaml",
}


def _as_2_5_1(project: Path) -> None:
    """Put the 2.5.1 seed bytes on disk and record their hash, as a 2.5.1 init did."""
    m = mf.load(project)
    for rel, name in SEEDS.items():
        data = (FIXTURES / name).read_bytes()
        (project / rel).write_bytes(data)
        m.entries[rel].sha256 = mf.sha256_bytes(data)
    mf.save(project, m, dkify_version="2.5.1")


@pytest.fixture
def old_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    result = runner.invoke(
        app, ["init", "x", "--ai", "claude,goose", "--no-git", "--no-interactive"]
    )
    assert result.exit_code == 0, result.output
    for rel in SEEDS:
        assert mf.load(tmp_path).entries[rel].cls == "seeded", rel
    _as_2_5_1(tmp_path)
    return tmp_path


def _current_models_yaml() -> bytes:
    from dkify.agents.models import render_models_yaml

    return render_models_yaml().encode()


def _payload(text):
    return {k: v for k, v in yaml.safe_load(text).items() if k != "_dk"}


def test_untouched_2_5_1_seeds_preserve_the_legacy_roster(old_project):
    # Task14 replaces refresh authority with behavior-preserving migration.
    from dkify.agents.models import dkd_roster
    before = dkd_roster(old_project)
    prices = _payload((old_project / ".dk/prices.yaml").read_text())
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert dkd_roster(old_project) == before
    assert _payload((old_project / ".dk/prices.yaml").read_text()) == prices
    assert yaml.safe_load((old_project / ".dk/models.yaml").read_text())["_dk"]["inherit"] == "none"


def test_an_edited_seed_is_never_clobbered(old_project):
    dist = old_project / ".dk/distributor.yaml"
    mine = dist.read_text() + "\n# my routes\n"
    dist.write_text(mine)

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    assert dist.read_text() == mine
    # Its untouched neighbour still moves.
    assert _payload((old_project / ".dk/prices.yaml").read_text()) == yaml.safe_load((FIXTURES / "prices.yaml").read_text())


def test_upgrade_check_reports_the_pending_refresh_and_writes_nothing(old_project):
    before = {rel: (old_project / rel).read_bytes() for rel in SEEDS}

    result = runner.invoke(app, ["upgrade", "--check", "-v"])

    assert result.exit_code != 0, result.output
    assert {rel: (old_project / rel).read_bytes() for rel in SEEDS} == before


def test_a_second_upgrade_changes_nothing(old_project):
    runner.invoke(app, ["upgrade"])
    after_first = {rel: (old_project / rel).read_bytes() for rel in SEEDS}

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    assert {rel: (old_project / rel).read_bytes() for rel in SEEDS} == after_first


def test_the_refreshed_project_passes_the_acceptance_check(old_project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-value")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    runner.invoke(app, ["upgrade"])

    result = runner.invoke(app, ["check"])

    warned = [l for l in result.output.splitlines() if "_API_KEY" in l and "WARN" in l]
    assert any("NVIDIA_API_KEY" in line for line in warned), result.output
    # The legacy NVIDIA provider remains configured; upgrade does not change consent.


def test_a_seed_without_a_recorded_hash_is_left_alone(old_project):
    """No record means no proof the bytes are dkify's; treat them as the project's."""
    m = mf.load(old_project)
    m.entries[".dk/prices.yaml"].sha256 = None
    mf.save(old_project, m, dkify_version="2.5.1")
    before = (old_project / ".dk/prices.yaml").read_bytes()

    runner.invoke(app, ["upgrade"])

    assert _payload((old_project / ".dk/prices.yaml").read_text()) == yaml.safe_load(before)


def test_a_seed_whose_bytes_moved_is_left_alone(old_project):
    """dkify's own append (ensure_model_aliases) also moves the bytes off the record. The
    file is then indistinguishable from a hand edit, and the safe answer is to keep it."""
    models = old_project / ".dk/models.yaml"
    moved = models.read_text() + "\n  # Added by dkify 2.4.0: capability bands\n"
    models.write_text(moved)

    runner.invoke(app, ["upgrade"])

    # Kept, not replaced: the project's own line survives. #414's migration still renames
    # its pre-3.0 rows to lanes, in place.
    _assert_kept_with_lane_renames(models.read_text(), moved)


def _assert_kept_with_lane_renames(text: str, mine: str) -> None:
    """`text` is `mine`, edited only by #414's lane migration: every line of `mine` is
    still there with its pre-3.0 row key renamed to its lane (`impl-mid:` -> `mid:`)."""
    renames = {"impl-premium": "premium", "impl-mid": "mid", "docs-cheap": "docs",
               "bulk-mechanical": "fast"}
    for line in mine.splitlines():
        key = line.strip().rstrip(":")
        if line.startswith("  ") and not line.startswith("   ") and key in renames:
            line = line.replace(key, renames[key])
        assert line in text.splitlines(), line
    assert not any(line.strip().rstrip(":") in renames for line in text.splitlines())


# ---- Regressions: "recorded == on-disk" alone is not proof dkify wrote the bytes --------


def test_a_missing_manifest_never_authorizes_two_upgrades_to_clobber_an_edit(old_project):
    """Critical repro. `refresh.apply`'s SEEDED_PRESENT backfill (the "Backfill a row" branch)
    records `sha256_file(path)` for any seeded file with no manifest entry — including an
    edited one, since a missing/corrupt manifest looks exactly like a project that predates
    manifests entirely. First upgrade: no entry, so the file is correctly left alone (and its
    edited hash gets backfilled). Second upgrade: the backfilled hash now equals the on-disk
    hash trivially, and without the allow-list check that used to be read as "untouched" —
    clobbering the edit on the very next run.
    """
    prices = old_project / ".dk/prices.yaml"
    mine = prices.read_text() + "\n# my custom price tweak\n"
    prices.write_text(mine)
    (old_project / ".dk" / "manifest.json").unlink()

    first = runner.invoke(app, ["upgrade"])
    assert first.exit_code == 0, first.output
    assert _payload(prices.read_text()) == yaml.safe_load(mine)
    assert "# my custom price tweak" in prices.read_text()

    second = runner.invoke(app, ["upgrade"])
    assert second.exit_code == 0, second.output
    assert _payload(prices.read_text()) == yaml.safe_load(mine)
    assert "# my custom price tweak" in prices.read_text()


def test_init_force_keeping_an_edited_models_yaml_never_authorizes_a_later_upgrade_to_clobber_it(
    old_project,
):
    """Critical repro. `init --force` only ever writes `.dk/models.yaml` when it is absent
    (see `init._force_overwrite_surface`'s docstring), so an edited copy survives a re-init
    untouched. `_record_initial_manifest` then hashes whatever IS on disk for every planned
    file — the edit — and records it under `cls="seeded"` as if dkify had written it. Without
    the allow-list check, a later `upgrade` sees recorded == on-disk and treats that as proof.
    """
    models = old_project / ".dk/models.yaml"
    mine = models.read_text() + "\n  # my retuned alias\n"
    models.write_text(mine)

    reinit = runner.invoke(
        app, ["init", "x", "--ai", "claude,goose", "--no-git", "--no-interactive", "--force"]
    )
    assert reinit.exit_code == 0, reinit.output
    assert models.read_text() == mine  # init --force itself must not have touched it

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    _assert_kept_with_lane_renames(models.read_text(), mine)


# ---- Regressions: an edited-and-skipped seed is reported, never suggested for deletion --


def _without_deprecated_paragraph(output: str) -> tuple[str, int]:
    """(output minus every blank-line-separated paragraph opening `Deprecated:`, how many)."""
    paragraphs = output.split("\n\n")
    kept = [p for p in paragraphs if not p.lstrip().startswith("Deprecated:")]
    return "\n\n".join(kept), len(paragraphs) - len(kept)


def test_check_preserves_pristine_legacy_distributor_behavior(old_project):
    """The pristine 2.5.1 distributor.yaml still carries the retired `gates:` block, and it
    is listed as `~` updated: a real upgrade replaces it with the template, block and all.
    Telling the operator to move gates out and delete the block by hand is then wrong advice
    for a file dkify is about to rewrite itself."""
    dist = old_project / ".dk/distributor.yaml"
    before = dist.read_bytes()

    result = runner.invoke(app, ["upgrade", "--check", "-v"])

    flat = " ".join(result.output.split())
    assert "~ .dk/distributor.yaml" not in flat, result.output
    assert "will replace this file" not in flat, result.output
    assert "Deprecated:" in flat
    assert dist.read_bytes() == before


def test_upgrade_names_an_edited_seed_with_an_available_update(old_project):
    dist = old_project / ".dk/distributor.yaml"
    mine = dist.read_text() + "\n# my routes\n"
    dist.write_text(mine)

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    # Neutral wording: this line also fires for seeds nobody edited (a pre-2.5.1 render
    # whose hash was never captured), so it must never claim "edited" outright.
    assert dist.read_text() == mine
    assert "kept your edited" not in result.output
    # The whole output, minus exactly one paragraph: the 2.5.1 fixture's distributor.yaml
    # still carries the pre-DK-OS-PR-4 `gates:` block, so `upgrade` ALSO prints its own,
    # unrelated "Deprecated: ... delete the block" warning (DK-OS PR 4 task 4) — a real,
    # separate message about a retired config block, not the seed-reporting regression this
    # guard is about. Anything else suggesting a deletion is.
    rest, deprecated = _without_deprecated_paragraph(result.output)
    assert deprecated == 1, result.output
    assert "delete" not in rest.lower(), rest
    # Points at the INSTALLED template path (resolved via the templates dir this run used),
    # not a repo-relative guess that would be wrong for a wheel install.
    assert "would reduce" not in result.output
    # Rich wraps (and folds) a long installed path — a wheel's site-packages path is long
    # enough to split mid-path — so match it with all whitespace removed; paths have none.
    assert "migrated .dk/prices.yaml to explicit replacement" in result.output


def test_upgrade_says_nothing_extra_for_a_seed_it_just_refreshed(old_project):
    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    for rel in SEEDS:
        assert f"kept your {rel}" not in result.output


def test_upgrade_says_nothing_extra_once_the_seed_already_matches_the_template(old_project):
    runner.invoke(app, ["upgrade"])  # refreshes everything once

    result = runner.invoke(app, ["upgrade"])  # nothing left to say the second time

    assert result.exit_code == 0, result.output
    for rel in SEEDS:
        assert f"kept your {rel}" not in result.output


def test_upgrade_names_a_pristine_seed_without_calling_it_edited(old_project):
    """The note fires whenever an opted-in seed differs from the current render AND wasn't
    authorized to refresh — not only when a human actually edited it. A seed carrying an
    OLDER shipped shape nobody ever touched (its hash was simply never captured for the
    allow-list — e.g. a pre-1ecfa64 render) hits this exact path, so the wording must not
    claim "edited" for it.
    """
    prices = old_project / ".dk/prices.yaml"
    pristine_old = "flash:\n  completion_per_mtok: 999.0\n  last_verified: 2020-01-01\n"
    prices.write_text(pristine_old)
    m = mf.load(old_project)
    m.entries[".dk/prices.yaml"].sha256 = mf.sha256_bytes(pristine_old.encode())
    mf.save(old_project, m, dkify_version="0.9.0")

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    # Left alone — not authorized, correctly — but for #414's rename of the row to its lane.
    assert _payload(prices.read_text()) == yaml.safe_load(pristine_old.replace("flash:", "fast:"))
    assert yaml.safe_load(prices.read_text())["_dk"]["inherit"] == "none"
    assert "migrated .dk/prices.yaml to explicit replacement" in result.output
    assert "kept your edited" not in result.output


# ---- The allow-list must include what THIS PR ships, not only history up to 2.5.1 --------


def test_the_current_shipped_seeds_are_in_the_refresh_allow_list():
    """`REFRESH_UNTOUCHED_SEEDS` is an allow-list of hashes dkify is independently known to
    have shipped. Every template/render change must append ITS hash or every project that
    already refreshed onto it stops receiving future refreshes silently — see the module
    comment above `REFRESH_UNTOUCHED_SEEDS` in `artifacts.py`: append the new hash whenever
    the template changes, never remove old ones. This guards that this PR did.
    """
    from dkify.agents.models import render_models_yaml
    from dkify.scaffold.artifacts import REFRESH_UNTOUCHED_SEEDS

    dist_hash = mf.sha256_bytes((TEMPLATES / "scaffold" / "distributor.yaml").read_bytes())
    prices_hash = mf.sha256_bytes((TEMPLATES / "scaffold" / "prices.yaml").read_bytes())
    models_hash = mf.sha256_bytes(render_models_yaml().encode())

    assert dist_hash in REFRESH_UNTOUCHED_SEEDS[".dk/distributor.yaml"], (
        "templates/scaffold/distributor.yaml changed since REFRESH_UNTOUCHED_SEEDS was last "
        "updated — append the new hash, never remove the old ones"
    )
    assert prices_hash in REFRESH_UNTOUCHED_SEEDS[".dk/prices.yaml"], (
        "templates/scaffold/prices.yaml changed since REFRESH_UNTOUCHED_SEEDS was last "
        "updated — append the new hash, never remove the old ones"
    )
    gates_hash = mf.sha256_bytes((TEMPLATES / "scaffold" / "gates.yaml").read_bytes())
    assert gates_hash in REFRESH_UNTOUCHED_SEEDS[".dk/gates.yaml"], (
        "templates/scaffold/gates.yaml changed since REFRESH_UNTOUCHED_SEEDS was last "
        "updated — append the new hash, never remove the old ones"
    )
    assert models_hash in REFRESH_UNTOUCHED_SEEDS[".dk/models.yaml"], (
        "render_models_yaml() changed since REFRESH_UNTOUCHED_SEEDS was last updated — "
        "append the new hash, never remove the old ones"
    )
