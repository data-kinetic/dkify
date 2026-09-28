"""Tests for `dk.fleet.v1`.

Every detector gets BOTH cases: one state where it must fire, and one where it must stay
quiet. The positive case alone is not enough — a detector that fires on everything passes
it — and the negative alone is worse, because that is the exact bug this suite exists to
prevent: the shell D9 searched `-maxdepth 2` for files three levels down, matched nothing,
and read as a clean bill of health for two commits. It had no test that could have failed.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from dkify import fleet


def repo(name: str = "r", **kw) -> fleet.RepoState:
    kw.setdefault("path", Path("/tmp") / name)
    return fleet.RepoState(name=name, **kw)


def slugs(findings) -> set[str]:
    return {f.slug for f in findings}


# ------------------------------------------------------------------ Finding contract


def test_a_finding_without_a_slug_is_refused_because_it_cannot_be_deduped():
    with pytest.raises(fleet.FleetError, match="deduped"):
        fleet.Finding("high", "r", "", "t", "e")


def test_an_unknown_severity_is_refused_rather_than_sorted_last():
    with pytest.raises(fleet.FleetError, match="unknown severity"):
        fleet.Finding("catastrophic", "r", "s", "t", "e")


def test_findings_sort_worst_first():
    state = fleet.FleetState(
        queue_depth=3,
        repos=[repo("a", dirty=("x",), mesh_mode="on-git", mesh_tag="dk")],
    )
    found = fleet.run_detectors(state)
    assert [f.severity for f in found] == sorted(
        [f.severity for f in found], key=fleet.SEVERITIES.index
    )
    assert found[0].severity == "high"


# ------------------------------------------------------------------------ mesh drift


def test_a_filesystem_backend_after_the_cutover_is_drift():
    state = fleet.FleetState(repos=[repo("carbon", mesh_mode="on-git", mesh_tag="dk")])
    assert "mesh-mode-drift-carbon" in slugs(fleet.detect_mesh_drift(state))


def test_on_http_under_the_fleet_tag_is_quiet():
    state = fleet.FleetState(repos=[repo("carbon", mesh_mode="on-http", mesh_tag="dk")])
    assert list(fleet.detect_mesh_drift(state)) == []


def test_the_wrong_tag_isolates_a_repo_that_otherwise_reports_health():
    # dk-mcp enrolled under `default`, was the only project there, and `mesh check`
    # said `health ok` while it could see none of its ten peers.
    state = fleet.FleetState(repos=[repo("dk-mcp", mesh_mode="on-http", mesh_tag="default")])
    assert "mesh-tag-drift-dk-mcp" in slugs(fleet.detect_mesh_drift(state))


def test_off_is_a_legitimate_opt_out_when_the_project_is_not_enrolled():
    state = fleet.FleetState(
        repos=[repo("vertex-explore", mesh_mode="off")], enrolled=frozenset({"dkify"})
    )
    assert list(fleet.detect_mesh_drift(state)) == []


def test_off_on_an_ENROLLED_project_is_the_silent_case_and_must_fire():
    # Peers keep seeing a row this checkout will never update again. The status does not
    # vanish, it rots — and a stale row still looks like an answer.
    state = fleet.FleetState(
        repos=[repo("ship-it-2.0", mesh_mode="off")], enrolled=frozenset({"ship-it-2.0"})
    )
    found = list(fleet.detect_mesh_drift(state))
    assert slugs(found) == {"mesh-off-but-enrolled-ship-it-2.0"}
    assert found[0].severity == "high"


def test_a_repo_with_no_mesh_config_at_all_is_not_a_finding():
    state = fleet.FleetState(repos=[repo("unrelated", mesh_mode=None)])
    assert list(fleet.detect_mesh_drift(state)) == []


# ------------------------------------------------------------------------ mesh queue


def test_a_pending_queue_is_high_because_senders_were_told_they_succeeded():
    state = fleet.FleetState(queue_depth=63, queue_dir=Path("/q"))
    found = list(fleet.detect_mesh_queue(state))
    assert found[0].severity == "high"
    assert "63" in found[0].title


def test_an_empty_queue_is_quiet():
    assert list(fleet.detect_mesh_queue(fleet.FleetState(queue_depth=0))) == []


# -------------------------------------------------------------------- name collision


def test_two_writable_checkouts_claiming_one_project_collide():
    state = fleet.FleetState(project_claims={"dk-alchemy": ("/a/.dk/config.yaml", "/b/.dk/config.yaml")})
    assert "mesh-name-collision-dk-alchemy" in slugs(fleet.detect_name_collision(state))


def test_one_claim_per_project_is_quiet():
    state = fleet.FleetState(project_claims={"dk-alchemy": ("/a/.dk/config.yaml",)})
    assert list(fleet.detect_name_collision(state)) == []


# ------------------------------------------------------------------ dkify currency


def test_a_behind_checkout_and_a_stale_install_are_separate_findings():
    state = fleet.FleetState(dkify_checkout_behind=4, dkify_install_drift=9, dkify_repo=Path("/d"))
    assert slugs(fleet.detect_dkify_currency(state)) == {
        "dkify-checkout-behind",
        "dkify-install-stale",
    }


def test_a_current_toolchain_is_quiet():
    state = fleet.FleetState(dkify_checkout_behind=0, dkify_install_drift=0)
    assert list(fleet.detect_dkify_currency(state)) == []


def test_an_uncomparable_install_is_not_reported_as_stale():
    # `None` means there was no uv install to compare against. Reporting that as drift
    # would cry wolf on every machine that installs dkify some other way.
    state = fleet.FleetState(dkify_install_drift=None)
    assert list(fleet.detect_dkify_currency(state)) == []


# -------------------------------------------------------------------- hosted probe


def test_every_endpoint_is_judged_not_just_the_first():
    # The hosted mesh refused every call for a day on a banned User-Agent while the
    # credential was valid. A check that hit one path would have called that healthy.
    state = fleet.FleetState(hosted_probe={"projects?tag=dk": 200, "handoffs?tag=dk": 500})
    found = list(fleet.detect_hosted_mesh(state))
    assert slugs(found) == {"hosted-mesh-handoffs"}


def test_a_broken_projects_endpoint_outranks_a_broken_health_endpoint():
    state = fleet.FleetState(hosted_probe={"projects?tag=dk": 500, "health": 404})
    by_slug = {f.slug: f.severity for f in fleet.detect_hosted_mesh(state)}
    assert by_slug["hosted-mesh-projects"] == "high"
    assert by_slug["hosted-mesh-health"] == "low"


def test_all_200_is_quiet():
    state = fleet.FleetState(hosted_probe={"projects?tag=dk": 200, "handoffs?tag=dk": 200})
    assert list(fleet.detect_hosted_mesh(state)) == []


# ------------------------------------------------------------------------- the rest


def test_alert_noise_fires_only_past_the_threshold():
    loud = fleet.FleetState(repos=[repo("dk-alchemy", open_alert_issues=60)])
    quiet = fleet.FleetState(repos=[repo("dk-alchemy", open_alert_issues=2)])
    assert slugs(fleet.detect_alert_noise(loud)) == {"alert-noise-dk-alchemy"}
    assert list(fleet.detect_alert_noise(quiet)) == []


def test_a_missing_expiry_is_reported_but_an_unknown_one_is_not():
    assert slugs(fleet.detect_credential_expiry(fleet.FleetState(credential_has_expiry=False))) == {
        "credential-no-expiry"
    }
    assert list(fleet.detect_credential_expiry(fleet.FleetState(credential_has_expiry=None))) == []


def test_a_merged_branch_slug_survives_a_slash_in_the_branch_name():
    state = fleet.FleetState(repos=[repo("dkify", merged_branches=("chore/mesh-cutover",))])
    assert "stale-branch-dkify-chore-mesh-cutover" in slugs(fleet.detect_merged_branches(state))


# ---------------------------------------------------------------------- the registry


def test_an_unknown_detector_name_is_refused_rather_than_silently_skipped():
    # A typo that disables a detector is exactly the failure this module exists to catch.
    with pytest.raises(fleet.FleetError, match="unknown detector"):
        fleet.run_detectors(fleet.FleetState(), ["mesh_drfit"])


def test_only_runs_just_the_named_detector():
    state = fleet.FleetState(
        queue_depth=5, repos=[repo("a", mesh_mode="on-git", mesh_tag="dk")]
    )
    assert slugs(fleet.run_detectors(state, ["mesh_queue"])) == {"mesh-queue-pending"}


# -------------------------------------------------------------------------- ledger


def test_a_finding_is_recorded_once_and_keeps_its_first_seen_date(tmp_path):
    path = tmp_path / "findings.tsv"
    finding = fleet.Finding("high", "mesh", "s1", "t", "e")
    book = fleet.Ledger(path)
    assert book.first_seen("s1") is None
    book.record(finding, "2026-09-10T00:00:00Z")
    book.record(finding, "2026-09-11T00:00:00Z")  # a later run must not re-date it
    assert path.read_text().count("\n") == 1

    reopened = fleet.Ledger(path)
    assert reopened.first_seen("s1") == "2026-09-10T00:00:00Z"


def test_a_tab_in_a_field_cannot_shift_every_column_after_it(tmp_path):
    path = tmp_path / "findings.tsv"
    book = fleet.Ledger(path)
    book.record(fleet.Finding("low", "r", "s", "ti\ttle", "ev\nidence"), "2026-09-10T00:00:00Z")
    row = path.read_text().rstrip("\n").split("\t")
    assert len(row) == len(fleet.Ledger.COLUMNS)
    assert row[4] == "ti tle"


def test_the_ledger_reads_a_file_written_by_the_shell_version(tmp_path):
    # The bash watcher's format, so an existing ledger keeps working and findings
    # already recorded there are not re-reported as new.
    path = tmp_path / "findings.tsv"
    path.write_text("2026-09-09T12:00:00Z\tmesh-queue-pending\thigh\tmesh\told title\told evidence\n")
    assert fleet.Ledger(path).first_seen("mesh-queue-pending") == "2026-09-09T12:00:00Z"


# ------------------------------------------------------------------- config reading


def test_mode_off_unquoted_is_a_yaml_boolean_and_is_normalised_back(tmp_path):
    # Writing vertex-explore's exclusion, bare `off` parsed as False and the mode
    # stopped matching anything that compares against the string.
    config = tmp_path / ".dk"
    config.mkdir()
    (config / "config.yaml").write_text("name: x\nmesh:\n  mode: off\n  tag: dk\n")
    assert fleet.read_mesh_config(tmp_path)[0] == "off"


def test_a_quoted_off_reads_the_same_way(tmp_path):
    config = tmp_path / ".dk"
    config.mkdir()
    (config / "config.yaml").write_text("name: x\nmesh:\n  mode: 'off'\n  tag: dk\n")
    assert fleet.read_mesh_config(tmp_path)[0] == "off"


def test_a_repo_with_no_config_reads_as_nothing_rather_than_raising(tmp_path):
    assert fleet.read_mesh_config(tmp_path) == (None, None, False)


def test_project_claims_reach_three_levels_down(tmp_path):
    # `-maxdepth 2` was the bug: <root>/<repo>/.dk/config.yaml is three levels down, so
    # the shell version matched nothing and reported a clean bill of health.
    for name in ("alpha", "beta"):
        d = tmp_path / name / ".dk"
        d.mkdir(parents=True)
        (d / "config.yaml").write_text("name: shared\nmesh:\n  mode: on-http\n  tag: dk\n")
    claims = fleet.find_project_claims(tmp_path)
    assert len(claims.get("shared", ())) == 2


def test_a_read_only_checkout_does_not_count_as_a_claim(tmp_path):
    for name, ro in (("alpha", "false"), ("beta", "true")):
        d = tmp_path / name / ".dk"
        d.mkdir(parents=True)
        (d / "config.yaml").write_text(
            f"name: shared\nmesh:\n  mode: on-http\n  tag: dk\n  read_only: {ro}\n"
        )
    assert len(fleet.find_project_claims(tmp_path).get("shared", ())) == 1


# --------------------------------------------------------------- porcelain columns


def test_porcelain_keeps_the_leading_column_that_encodes_state():
    # `_git()` strips, which eats the leading space of the FIRST porcelain line only —
    # so ` M src/dkify/cli.py` became `M src/dkify/cli.py` and [3:] cut one char too
    # many. The first dirty path in every repo was recorded as `rc/dkify/cli.py`.
    output = " M src/dkify/cli.py\n?? src/dkify/fleet.py\nM  tests/test_fleet.py"
    assert fleet.porcelain_paths(output) == (
        "src/dkify/cli.py",
        "src/dkify/fleet.py",
        "tests/test_fleet.py",
    )


def test_porcelain_skips_the_ignored_prefixes_and_blank_lines():
    output = "?? .cursor/state.json\n\n M .dk/specs/soak.md"
    assert fleet.porcelain_paths(output) == (".dk/specs/soak.md",)


# ---------- branch_is_merged: every strategy, and the one that was broken ----------
#
# `git cherry` compares per-commit patch-ids. A squash merge replaces N commits with
# one whose patch-id matches none of them, so a fully merged branch came back as
# unmerged and the stale-branch finding never fired. This repo squash-merges, so the
# detector was effectively dead in the place it was written for.

import subprocess as _sp


def _repo(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    def git(*args):
        return _sp.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    _sp.run(["git", "init", "-qb", "main", str(root)], capture_output=True)
    git("config", "user.email", "t@e.com")
    git("config", "user.name", "T")
    (root / "f.txt").write_text("base\n")
    git("add", "-A"); git("commit", "-qm", "base")
    return root, git


def test_a_squash_merged_branch_is_recognised(tmp_path):
    """The defect. Both commits come back `+` from a bare `git cherry`."""
    root, git = _repo(tmp_path)
    git("checkout", "-qb", "feature")
    (root / "f.txt").write_text("base\nwork\n")
    git("commit", "-qam", "work 1")
    (root / "f.txt").write_text("base\nwork\nmore\n")
    git("commit", "-qam", "work 2")
    git("checkout", "-q", "main")
    git("merge", "-q", "--squash", "feature")
    git("commit", "-qm", "squashed feature")

    bare = git("cherry", "main", "feature").stdout.splitlines()
    assert all(line.startswith("+") for line in bare if line.strip()), (
        "precondition: a bare `git cherry` calls this unmerged"
    )
    assert fleet.branch_is_merged(root, "main", "feature")


def test_a_squash_merged_branch_is_still_recognised_after_main_moves_on(tmp_path):
    """The realistic shape: other work lands after the squash.

    A tree comparison would fail here — main's tree no longer equals the branch's —
    which is why the check rebuilds the squash against the MERGE BASE instead.
    """
    root, git = _repo(tmp_path)
    git("checkout", "-qb", "feature")
    (root / "f.txt").write_text("base\nwork\n")
    git("commit", "-qam", "work")
    git("checkout", "-q", "main")
    git("merge", "-q", "--squash", "feature")
    git("commit", "-qm", "squashed")
    (root / "later.txt").write_text("unrelated\n")
    git("add", "-A"); git("commit", "-qm", "later work")

    assert fleet.branch_is_merged(root, "main", "feature")


def test_a_genuinely_unmerged_branch_is_not_recognised(tmp_path):
    """The dangerous direction. A false positive advises deleting unmerged work."""
    root, git = _repo(tmp_path)
    git("checkout", "-qb", "wip")
    (root / "novel.txt").write_text("never merged anywhere\n")
    git("add", "-A"); git("commit", "-qm", "novel")
    git("checkout", "-q", "main")

    assert not fleet.branch_is_merged(root, "main", "wip")


def test_a_fast_forward_merge_is_recognised_without_the_squash_probe(tmp_path):
    """The cheap exact path: an ancestor needs no synthetic commit at all."""
    root, git = _repo(tmp_path)
    git("checkout", "-qb", "ff")
    (root / "f.txt").write_text("base\nff\n")
    git("commit", "-qam", "ff work")
    git("checkout", "-q", "main")
    git("merge", "-q", "--ff-only", "ff")

    assert fleet.branch_is_merged(root, "main", "ff")


def test_a_true_merge_commit_is_recognised(tmp_path):
    root, git = _repo(tmp_path)
    git("checkout", "-qb", "topic")
    (root / "t.txt").write_text("topic\n")
    git("add", "-A"); git("commit", "-qm", "topic work")
    git("checkout", "-q", "main")
    (root / "m.txt").write_text("main\n")
    git("add", "-A"); git("commit", "-qm", "main work")
    git("merge", "-q", "--no-ff", "-m", "merge topic", "topic")

    assert fleet.branch_is_merged(root, "main", "topic")


def test_an_unmerged_branch_is_not_recorded_as_a_repo_error(tmp_path):
    """`merge-base --is-ancestor` answers "no" with exit 1.

    Routed through the caller's `probe`, every unmerged branch would append a bogus
    `git merge-base failed` to the repo's error list — a health report full of
    entries that are just the normal answer to a normal question.
    """
    root, git = _repo(tmp_path)
    git("checkout", "-qb", "wip")
    (root / "n.txt").write_text("x\n")
    git("add", "-A"); git("commit", "-qm", "n")
    git("checkout", "-q", "main")

    state = fleet.gather_repo("r", root, fetch=False)

    assert not any("merge-base" in e for e in state.errors), state.errors
    assert "wip" not in state.merged_branches


def test_the_hosted_probe_slug_is_the_one_stored_for_the_credentials_org(tmp_path, monkeypatch):
    """#372 review: a skipped hosted probe is reported, never silent."""
    monkeypatch.delenv("DK_ORG_SLUG", raising=False)

    def repo(name, mesh):
        path = tmp_path / name
        (path / ".dk").mkdir(parents=True)
        (path / ".dk" / "config.yaml").write_text(yaml.safe_dump({"name": name, "mesh": mesh}))
        return path

    a = repo("a", {"mode": "on-http", "org_slug": "acme", "org_id": "org_1"})
    b = repo("b", {"mode": "on-http", "org_slug": "globex", "org_id": "org_2"})
    c = repo("c", {"mode": "on-http", "org_slug": "acme-eu", "org_id": "org_1"})
    assert fleet.fleet_org_slug([a, b], "org_1") == ("acme", "")
    slug, why = fleet.fleet_org_slug([a, b, c], "org_1")
    assert slug == "" and "acme, acme-eu" in why and "DK_ORG_SLUG" in why
    slug, why = fleet.fleet_org_slug([b], "org_1")
    assert slug == "" and "no roster project" in why and "mesh init --mode on-http" in why
    monkeypatch.setenv("DK_ORG_SLUG", "override")
    assert fleet.fleet_org_slug([b], "org_1") == ("override", "")
    [finding] = list(fleet.detect_hosted_mesh(fleet.FleetState(hosted_probe_skipped=why)))
    assert finding.slug == "hosted-mesh-org-slug" and "DK_ORG_SLUG" in finding.evidence
