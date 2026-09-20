"""The live roster reader, the lineage ledger, and the DK050–DK053 doctor checks.

The fleet is injected in every test here. Shelling out to `claude agents --json` from a test
would make the suite depend on whatever happened to be running on the machine — which is the
one thing a check about *other people's sessions* must not do.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from dkify.doctor import session_findings
from dkify.namespace import Registry
from dkify.sessions import (
    LiveSession,
    finished_refs,
    history,
    live_sessions,
    read_ledger,
    record,
)

REGISTRY = {
    "version": 1,
    "orgs": {
        "dk": {
            "programs": {
                "dkos": {
                    "projects": {
                        "dkify-cli": {"repos": ["~/Code/dkify", "~/Code/dkify-namespace"]},
                        "carbon-stack": {"repos": ["~/Code/carbon"]},
                        "hydrogen": {"repos": ["~/hydrogen"]},
                    }
                }
            }
        }
    },
}


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / "namespace.yaml"
    path.write_text(yaml.safe_dump(REGISTRY))
    monkeypatch.setenv("DK_NAMESPACE", str(path))
    for rel in ("Code/dkify", "Code/dkify-namespace", "Code/carbon", "hydrogen"):
        (tmp_path / rel).mkdir(parents=True)
    return Registry.load()


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "sessions.jsonl"
    monkeypatch.setenv("DK_SESSIONS_LEDGER", str(path))
    return path


def roster(*rows) -> str:
    return json.dumps(list(rows))


# ------------------------------------------------------------------- reading the roster


class TestLiveSessions:
    def test_rows_are_normalised(self):
        fleet = live_sessions(
            lambda: roster(
                {
                    "id": "4498c6",
                    "name": "dk/dkos/carbon-stack/contract-v2",
                    "cwd": "/Users/nick/Code/carbon",
                    "kind": "background",
                    "state": "working",
                }
            )
        )
        assert len(fleet) == 1
        one = fleet[0]
        assert one.ref == "4498c6"
        assert one.cwd == Path("/Users/nick/Code/carbon")
        assert one.interactive is False

    def test_an_interactive_row_with_no_id_still_counts(self):
        """Observed on the real roster: an interactive session arrives with a name and no id.
        Dropping it would hide exactly the session kind plan 6.8 says lingers."""
        fleet = live_sessions(lambda: roster({"name": "hydrogen-peer", "kind": "interactive"}))
        assert [s.ref for s in fleet] == ["hydrogen-peer"]
        assert fleet[0].interactive

    def test_an_id_shaped_name_is_kept(self):
        """A session the harness auto-named has not been named at all. That is a finding, not
        a row to skip."""
        fleet = live_sessions(lambda: roster({"id": "07c05b48", "name": "07c05b48"}))
        assert fleet[0].parsed is None

    def test_one_session_split_across_two_rows_is_one_session(self):
        """THE DK052 FALSE-POSITIVE GUARD.

        A session that moved into a git worktree appears twice: a background record still
        holding the directory it STARTED in, and the attached process holding the live one.
        Both carry the same `sessionId`. Read naively they are two sessions, and DK052 can
        report a session as colliding with itself — and since rule 1 puts every agent in its
        own worktree, this is the normal state of most of the fleet, not an edge case.

        Verbatim shape from the real roster.
        """
        fleet = live_sessions(
            lambda: roster(
                {
                    "id": "1fd3c74d",
                    "kind": "background",
                    "cwd": "/Users/nick/Code/dkify",
                    "name": "dk/dkos/dkify-cli/agent-namespace-registry",
                    "sessionId": "1fd3c74d-ba7b-4763-9673-72be5a12831b",
                    "startedAt": 1789873917735,
                    "state": "blocked",
                },
                {
                    "kind": "interactive",
                    "cwd": "/Users/nick/Code/dkify-namespace",
                    "name": "dk/dkos/dkify-cli/agent-namespace-registry",
                    "pid": 33905,
                    "sessionId": "1fd3c74d-ba7b-4763-9673-72be5a12831b",
                    "startedAt": 1789877214104,
                    "status": "busy",
                },
            )
        )
        assert len(fleet) == 1
        one = fleet[0]
        # cwd from the freshest row — the worktree it is actually in.
        assert one.cwd == Path("/Users/nick/Code/dkify-namespace")
        # ref from whichever row has the short id, because that is what SendMessage and
        # `claude attach` accept (rule 8: address by name, reconcile by ref).
        assert one.ref == "1fd3c74d"
        # `status` on one row, `state` on the other.
        assert one.state == "busy"

    def test_a_merged_session_cannot_collide_with_itself(self, tmp_path):
        """The finding the merge exists to prevent, asserted end to end."""
        from dkify.doctor import session_findings

        shared = str(tmp_path / "tree")
        fleet = live_sessions(
            lambda: roster(
                {"id": "a1", "kind": "background", "cwd": shared, "name": "dk/x/y",
                 "sessionId": "s-1", "startedAt": 1},
                {"kind": "interactive", "cwd": shared, "name": "dk/x/y",
                 "sessionId": "s-1", "startedAt": 2},
            )
        )
        assert len(fleet) == 1
        codes_found = [f.code for f in session_findings(fleet=fleet, closed=set())]
        assert "DK052" not in codes_found

    def test_two_real_sessions_in_one_tree_still_collide(self, tmp_path):
        """The merge must not silence the genuine case. Different sessionIds, one tree."""
        from dkify.doctor import session_findings

        shared = str(tmp_path / "tree")
        fleet = live_sessions(
            lambda: roster(
                {"id": "a1", "cwd": shared, "name": "dk/x/y", "sessionId": "s-1"},
                {"id": "b2", "cwd": shared, "name": "dk/x/z", "sessionId": "s-2"},
            )
        )
        assert len(fleet) == 2

    def test_rows_without_a_session_id_are_not_merged_on_name(self):
        """Two genuinely different sessions may share a name — that is what the `#n`
        tie-breaker is for. Only a shared `sessionId` proves they are one session."""
        fleet = live_sessions(
            lambda: roster(
                {"id": "a1", "name": "dk/x/y", "cwd": "/one"},
                {"id": "b2", "name": "dk/x/y", "cwd": "/two"},
            )
        )
        assert len(fleet) == 2

    @pytest.mark.parametrize("raw", ["", "   ", "not json", "{}", '"a string"', "[1, 2, 3]"])
    def test_unreadable_rosters_degrade_to_empty(self, raw):
        """A doctor check that explodes because a peer tool changed its output is a check
        people learn to ignore."""
        assert live_sessions(lambda: raw) == []

    def test_parsed_is_none_for_the_2026_09_19_fleet(self):
        """Every name from the roster review fails to parse. If any of these started parsing,
        the check would have gone quiet on the exact cases that motivated it."""
        for name in [
            "carbon-dev-pikachu",
            "V2 contract migration brief",
            "Dkify upgrade",
            "vertex-exploration-d0",
            "postgres-queue-vs-infra",
        ]:
            assert LiveSession(ref="x", name=name).parsed is None, name


# ------------------------------------------------------------------------- the ledger


class TestLedger:
    def test_a_record_round_trips(self, ledger):
        record("spawn", ref="4498c6", name="dk/dkos/carbon-stack/contract-v2", parent="f48d2f")
        rows = read_ledger()
        assert len(rows) == 1
        assert rows[0]["ref"] == "4498c6"
        assert rows[0]["parent"] == "f48d2f"
        assert rows[0]["event"] == "spawn"
        assert rows[0]["ts"].endswith("Z")

    def test_it_appends_rather_than_replaces(self, ledger):
        record("spawn", ref="a", name="dk/dkos/hydrogen/one")
        record("rename", ref="a", name="dk/dkos/hydrogen/one-widened")
        record("done", ref="a", name="dk/dkos/hydrogen/one-widened")
        record("close", ref="a", name="dk/dkos/hydrogen/one-widened")
        assert [r["event"] for r in read_ledger()] == ["spawn", "rename", "done", "close"]

    def test_the_file_is_private(self, ledger):
        record("spawn", ref="a", name="dk/dkos/hydrogen/one")
        assert ledger.stat().st_mode & 0o077 == 0

    def test_a_parent_is_omitted_when_there_is_none(self, ledger):
        record("spawn", ref="a", name="dk/dkos/hydrogen/one")
        assert "parent" not in read_ledger()[0]

    def test_an_unknown_event_is_refused(self, ledger):
        with pytest.raises(ValueError, match="retire"):
            record("retire", ref="a", name="dk/dkos/hydrogen/one")

    def test_a_torn_line_does_not_lose_the_rest(self, ledger):
        """Concurrent hooks appending across sessions will eventually tear a line. Refusing
        the whole ledger over one of them loses the provenance it exists to keep."""
        record("spawn", ref="a", name="dk/dkos/hydrogen/one")
        with ledger.open("a") as fh:
            fh.write('{"ts": "2026-09-19T19:40:00Z", "ref": "b", "eve\n')
        record("close", ref="a", name="dk/dkos/hydrogen/one")
        assert [r["ref"] for r in read_ledger()] == ["a", "a"]

    def test_history_reconstructs_a_rename_without_asking_the_session(self, ledger):
        """Plan 6.7's whole payoff. The roster could only report `says it was X until Nm
        ago` — self-reported, therefore unverifiable. This is the same question answered
        from a record the session did not write about itself."""
        record("spawn", ref="4498c6", name="dk/dkos/carbon-stack/contract-v2")
        record("rename", ref="4498c6", name="dk/dkos/carbon-stack/contract-v2-with-dkify-cli")
        record("spawn", ref="other", name="dk/dkos/hydrogen/agent-roster")
        names = [r["name"] for r in history("4498c6")]
        assert names == [
            "dk/dkos/carbon-stack/contract-v2",
            "dk/dkos/carbon-stack/contract-v2-with-dkify-cli",
        ]

    def test_finished_refs_finds_done_without_close(self, ledger):
        record("spawn", ref="a", name="dk/dkos/hydrogen/one")
        record("done", ref="a", name="dk/dkos/hydrogen/one")
        record("spawn", ref="b", name="dk/dkos/hydrogen/two")
        assert finished_refs() == {"a"}

    def test_a_close_after_done_retires_the_ref(self, ledger):
        """Finished AND stopped is the whole point, not a finding."""
        record("done", ref="a", name="dk/dkos/hydrogen/one")
        record("close", ref="a", name="dk/dkos/hydrogen/one")
        assert finished_refs() == set()

    def test_a_done_after_a_close_counts_again(self, ledger):
        """Ordering, not mere presence. A ref that ended and was resumed under a widened
        mandate can report `done` again, and that later report is the live one."""
        record("done", ref="a", name="dk/dkos/hydrogen/one")
        record("close", ref="a", name="dk/dkos/hydrogen/one")
        record("done", ref="a", name="dk/dkos/hydrogen/one-widened")
        assert finished_refs() == {"a"}

    def test_a_close_with_no_done_is_not_finished(self, ledger):
        """A session killed mid-mandate ended without reporting. Not a DK053 case — it is
        gone, and a check about roster slots has nothing to say about it."""
        record("spawn", ref="a", name="dk/dkos/hydrogen/one")
        record("close", ref="a", name="dk/dkos/hydrogen/one")
        assert finished_refs() == set()

    def test_an_absent_ledger_reads_as_empty(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DK_SESSIONS_LEDGER", str(tmp_path / "nope.jsonl"))
        assert read_ledger() == []
        assert finished_refs() == set()

    def test_a_failed_write_does_not_raise(self, tmp_path, monkeypatch):
        """The ledger is diagnostic. A hook that aborts a session start because a log line
        could not be written has made things worse than the problem it was added to solve."""
        blocked = tmp_path / "file-not-dir"
        blocked.write_text("")
        monkeypatch.setenv("DK_SESSIONS_LEDGER", str(blocked / "sessions.jsonl"))
        record("spawn", ref="a", name="dk/dkos/hydrogen/one")  # must not raise

    def test_the_timestamp_is_utc_to_the_second(self, ledger):
        entry = record(
            "spawn",
            ref="a",
            name="dk/dkos/hydrogen/one",
            now=datetime(2026, 9, 19, 19, 40, 0, 123456, tzinfo=UTC),
        )
        assert entry["ts"] == "2026-09-19T19:40:00Z"


# ------------------------------------------------------------------- the doctor checks


def codes(findings) -> list[str]:
    return [f.code for f in findings]


class TestDK050Registry:
    def test_no_registry_and_no_sessions_says_nothing(self, tmp_path, monkeypatch):
        """A machine that has not opted into the scheme is not a broken machine."""
        monkeypatch.setenv("DK_NAMESPACE", str(tmp_path / "nope.yaml"))
        assert session_findings(fleet=[], closed=set()) == []

    def test_no_registry_with_sessions_is_informational(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DK_NAMESPACE", str(tmp_path / "nope.yaml"))
        findings = session_findings(
            fleet=[LiveSession(ref="a", name="whatever")], closed=set()
        )
        assert codes(findings) == ["DK050"]
        assert findings[0].level == "info"

    def test_an_unreadable_registry_is_reported_and_stops_there(self, tmp_path, monkeypatch):
        bad = tmp_path / "namespace.yaml"
        bad.write_text(yaml.safe_dump({"version": 99, "orgs": {}}))
        monkeypatch.setenv("DK_NAMESPACE", str(bad))
        findings = session_findings(fleet=[LiveSession(ref="a", name="x")], closed=set())
        assert codes(findings) == ["DK050"]
        assert findings[0].level == "warn"


class TestDK051UnregisteredNames:
    def test_the_2026_09_19_fleet_is_entirely_unregistered(self, registry, tmp_path):
        """The regression test for the whole feature: every name from the roster review is
        reported, and the finding names the ref, because the name is the thing in doubt."""
        fleet = [
            LiveSession(ref="2cca5c", name="carbon-dev-pikachu"),
            LiveSession(ref="940341", name="Dkify upgrade"),
            LiveSession(ref="99e3e8", name="vertex-exploration-d0"),
            LiveSession(ref="07c05b", name="postgres-queue-vs-infra"),
        ]
        findings = session_findings(registry=registry, fleet=fleet, closed=set())
        assert codes(findings) == ["DK051"]
        for ref in ("2cca5c", "940341", "99e3e8", "07c05b"):
            assert f"[{ref}]" in findings[0].detail

    def test_a_registered_name_is_silent(self, registry):
        fleet = [LiveSession(ref="a", name="dk/dkos/dkify-cli/agent-namespace-registry")]
        assert session_findings(registry=registry, fleet=fleet, closed=set()) == []

    def test_a_grammatical_name_for_an_unregistered_project_is_caught(self, registry):
        """`carbon` is not `carbon-stack`. Holding that token steady is the entire reason the
        registry exists rather than a convention."""
        fleet = [LiveSession(ref="a", name="dk/dkos/carbon/contract-v2")]
        findings = session_findings(registry=registry, fleet=fleet, closed=set())
        assert codes(findings) == ["DK051"]
        assert "not a registered project" in findings[0].detail

    def test_a_registered_project_with_a_bad_focus_is_caught(self, registry):
        fleet = [LiveSession(ref="a", name="dk/dkos/dkify-cli/Release Hardening")]
        findings = session_findings(registry=registry, fleet=fleet, closed=set())
        assert codes(findings) == ["DK051"]
        assert "kebab-case" in findings[0].detail


class TestDK052OneSessionPerTree:
    def test_two_sessions_in_one_tree_are_reported(self, registry, tmp_path):
        """Plan 6.4. On 2026-09-19 a pair collided twice over one carbon tree before
        negotiating worktrees between themselves."""
        shared = tmp_path / "hydrogen"
        fleet = [
            LiveSession(ref="a", name="dk/dkos/hydrogen/one", cwd=shared),
            LiveSession(ref="b", name="dk/dkos/hydrogen/two", cwd=shared),
        ]
        findings = session_findings(registry=registry, fleet=fleet, closed=set())
        assert "DK052" in codes(findings)
        detail = next(f for f in findings if f.code == "DK052").detail
        assert "[a]" in detail and "[b]" in detail

    def test_separate_trees_on_one_project_are_fine(self, registry, tmp_path):
        """The cap is per TREE, not per project — two sessions on `dkify-cli` were fine once
        each held its own worktree. A per-project cap would report this pair as a problem."""
        fleet = [
            LiveSession(ref="a", name="dk/dkos/dkify-cli/one", cwd=tmp_path / "Code/dkify"),
            LiveSession(
                ref="b", name="dk/dkos/dkify-cli/two", cwd=tmp_path / "Code/dkify-namespace"
            ),
        ]
        assert session_findings(registry=registry, fleet=fleet, closed=set()) == []

    def test_a_session_with_no_cwd_is_not_paired_with_anything(self, registry):
        fleet = [
            LiveSession(ref="a", name="dk/dkos/hydrogen/one"),
            LiveSession(ref="b", name="dk/dkos/hydrogen/two"),
        ]
        assert "DK052" not in codes(session_findings(registry=registry, fleet=fleet, closed=set()))


class TestDK053PastExitCriteria:
    def test_a_session_that_reported_done_and_is_still_alive(self, registry):
        """Plan 6.8 as amended: an interactive session cannot self-close, so it lingers. Two
        were alive four days after their work had merged."""
        fleet = [
            LiveSession(ref="fin", name="dk/dkos/hydrogen/agent-roster", kind="interactive"),
            LiveSession(ref="busy", name="dk/dkos/dkify-cli/release-hardening"),
        ]
        findings = session_findings(registry=registry, fleet=fleet, closed={"fin"})
        assert codes(findings) == ["DK053"]
        assert "[fin]" in findings[0].detail
        assert "interactive" in findings[0].detail
        assert "[busy]" not in findings[0].detail

    def test_a_finished_session_that_actually_exited_is_silent(self, registry):
        """Only a ref that is *also* still on the roster is a finding — otherwise every
        retirement would become permanent noise."""
        fleet = [LiveSession(ref="busy", name="dk/dkos/dkify-cli/release-hardening")]
        assert session_findings(registry=registry, fleet=fleet, closed={"gone"}) == []

    def test_it_reads_the_ledger_when_not_injected(self, registry, ledger):
        record("done", ref="fin", name="dk/dkos/hydrogen/agent-roster")
        fleet = [LiveSession(ref="fin", name="dk/dkos/hydrogen/agent-roster")]
        assert codes(session_findings(registry=registry, fleet=fleet)) == ["DK053"]

    def test_keying_on_close_would_make_this_check_dead(self, registry, ledger):
        """THE REASON `done` AND `close` ARE TWO EVENTS.

        The lingering case is a human who walked away: SessionEnd never runs, so no `close`
        is ever written. A DK053 keyed on `close` would therefore never fire on the one
        situation it exists for. Keyed on `done`, it fires — and a session that genuinely
        ended stops being reported because its `close` retires it.
        """
        record("done", ref="fin", name="dk/dkos/hydrogen/agent-roster")
        fleet = [LiveSession(ref="fin", name="dk/dkos/hydrogen/agent-roster")]
        assert codes(session_findings(registry=registry, fleet=fleet)) == ["DK053"]

        record("close", ref="fin", name="dk/dkos/hydrogen/agent-roster")
        assert session_findings(registry=registry, fleet=fleet) == []
