"""`dkify namespace` — the derive-then-ask-for-one-token surface (plan 5.1)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()

REGISTRY = {
    "version": 1,
    "orgs": {
        "dk": {
            "programs": {
                "dkos": {
                    "projects": {
                        "dkify-cli": {"repos": ["~/Code/dkify"]},
                        "carbon-stack": {"repos": ["~/Code/carbon", "~/Code/carbon-clerk"]},
                    }
                }
            }
        },
        "blai": {"projects": {"vertex": {"repos": ["~/Code/vertex-exploration"]}}},
    },
}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / "namespace.yaml"
    path.write_text(yaml.safe_dump(REGISTRY))
    monkeypatch.setenv("DK_NAMESPACE", str(path))
    monkeypatch.setenv("DK_SESSIONS_LEDGER", str(tmp_path / "sessions.jsonl"))
    for rel in ("Code/dkify", "Code/carbon", "Code/carbon-clerk", "Code/vertex-exploration"):
        (tmp_path / rel).mkdir(parents=True)
    return tmp_path


def invoke(*args, **kwargs):
    return runner.invoke(app, ["namespace", *args], **kwargs)


class TestShow:
    def test_it_lists_projects_and_their_repos(self, home):
        result = invoke("show")
        assert result.exit_code == 0
        assert "dk/dkos/dkify-cli" in result.output
        assert "blai/vertex" in result.output
        assert "5 project" not in result.output  # this fixture has 3

    def test_an_absent_registry_exits_non_zero(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DK_NAMESPACE", str(tmp_path / "nope.yaml"))
        result = invoke("show")
        assert result.exit_code == 1
        assert "No registry" in result.output


class TestResolve:
    def test_a_registered_repo_prints_its_prefix(self, home):
        result = invoke("resolve", str(home / "Code" / "dkify"))
        assert result.exit_code == 0
        assert result.output.strip() == "dk/dkos/dkify-cli"

    def test_a_worktree_prints_the_same_prefix_as_its_main_checkout(self, home):
        main = invoke("resolve", str(home / "Code" / "carbon")).output.strip()
        worktree = invoke("resolve", str(home / "Code" / "carbon-clerk")).output.strip()
        assert main == worktree == "dk/dkos/carbon-stack"

    def test_an_unregistered_repo_offers_a_snippet_with_placeholders(self, home, tmp_path):
        """Plan 4.4 step 3. The snippet must NOT guess the org or the project — filling in
        `dkify` for `~/Code/dkify` would teach exactly the habit the registry exists to break,
        because `dkify` is not `dkify-cli`."""
        stranger = tmp_path / "Code" / "unregistered"
        stranger.mkdir(parents=True)
        result = invoke("resolve", str(stranger))
        assert result.exit_code == 1
        assert "<org>" in result.output and "<project>" in result.output


class TestName:
    def test_focus_is_the_only_thing_it_asks_for(self, home):
        result = invoke("name", "--focus", "release-hardening", "--path", str(home / "Code/dkify"))
        assert result.exit_code == 0
        assert "dk/dkos/dkify-cli/release-hardening" in result.output

    def test_it_prompts_for_focus_on_a_terminal(self, home, monkeypatch):
        """The whole shape of plan 5.1: three segments derived, one asked for."""
        monkeypatch.setattr("dkify.namespace_cli._interactive", lambda: True)
        result = invoke("name", "--path", str(home / "Code/dkify"), input="release-hardening\n")
        assert result.exit_code == 0
        assert "dk/dkos/dkify-cli/release-hardening" in result.output

    def test_without_a_terminal_it_refuses_rather_than_hanging(self, home, monkeypatch):
        """A SessionStart hook has no stdin. Prompting into a closed one would hang the
        session start, which is worse than not naming the session."""
        monkeypatch.setattr("dkify.namespace_cli._interactive", lambda: False)
        result = invoke("name", "--path", str(home / "Code/dkify"))
        assert result.exit_code == 2
        assert "--focus is required" in result.output

    def test_it_refuses_to_guess_an_unregistered_project(self, home, tmp_path):
        stranger = tmp_path / "Code" / "unregistered"
        stranger.mkdir(parents=True)
        result = invoke("name", "--focus", "whatever", "--path", str(stranger))
        assert result.exit_code == 1
        assert "Not guessing" in result.output

    def test_a_focus_that_breaks_the_grammar_is_rejected(self, home):
        result = invoke(
            "name", "--focus", "Release Hardening", "--path", str(home / "Code/dkify")
        )
        assert result.exit_code == 1
        assert "kebab-case" in result.output

    def test_role_and_instance_are_carried(self, home):
        result = invoke(
            "name",
            "--focus",
            "deploy-app",
            "--role",
            "advisor",
            "--path",
            str(home / "Code/vertex-exploration"),
        )
        assert "blai/vertex/deploy-app+advisor" in result.output

    def test_it_does_not_claim_to_have_set_anything(self, home):
        """dkify cannot set a session name — the harness owns it. Saying otherwise would be
        the most damaging possible lie for this feature to tell."""
        result = invoke("name", "--focus", "release", "--path", str(home / "Code/dkify"))
        assert "cannot set this" in result.output


class TestCheck:
    def test_a_registered_name_passes(self, home):
        assert invoke("check", "dk/dkos/dkify-cli/release-hardening").exit_code == 0

    def test_an_unregistered_project_fails(self, home):
        result = invoke("check", "dk/dkos/carbon/contract-v2")
        assert result.exit_code == 1
        assert "not a registered project" in result.output

    @pytest.mark.parametrize(
        "name", ["carbon-dev-pikachu", "Dkify upgrade", "vertex-exploration-d0"]
    )
    def test_the_2026_09_19_names_all_fail(self, home, name):
        assert invoke("check", name).exit_code == 1


class TestLedger:
    def test_record_then_read(self, home):
        assert invoke(
            "record", "spawn", "--ref", "4498c6", "--name", "dk/dkos/dkify-cli/release"
        ).exit_code == 0
        result = invoke("ledger")
        assert "4498c6" in result.output and "spawn" in result.output

    def test_a_bad_event_is_refused(self, home):
        result = invoke("record", "retire", "--ref", "a", "--name", "dk/dkos/dkify-cli/x")
        assert result.exit_code == 1

    def test_close_is_not_recordable_by_hand(self, home):
        """`close` means 'this session ended', which a session cannot observe about itself.
        It belongs to the SessionEnd hook; `done` is how an agent reports completion."""
        result = invoke("record", "close", "--ref", "a", "--name", "dk/dkos/dkify-cli/x")
        assert result.exit_code == 1
        assert "not recordable by hand" in result.output
        assert "done" in result.output
        # The ledger file itself, not the CLI's message — pytest's tmp_path is named after
        # this test, so the word "close" appears in every path it prints.
        assert not (home / "sessions.jsonl").exists()

    def test_done_is_recordable_by_hand(self, home):
        """The one event a session legitimately reports about itself — 6.8 tells it to."""
        assert invoke(
            "record", "done", "--ref", "a", "--name", "dk/dkos/dkify-cli/x"
        ).exit_code == 0
        assert "done" in invoke("ledger").output

    def test_session_end_writes_close(self, home):
        assert invoke("session-end", "--ref", "a", "--name", "dk/dkos/dkify-cli/x").exit_code == 0
        assert "close" in invoke("ledger").output

    def test_session_end_recovers_the_name_from_the_ledger(self, home):
        """A SessionEnd payload carries no display name, and a `close` with no name is a
        record nobody can read."""
        invoke("record", "spawn", "--ref", "a", "--name", "dk/dkos/dkify-cli/release")
        assert invoke("session-end", "--ref", "a").exit_code == 0
        assert "dk/dkos/dkify-cli/release" in invoke("ledger", "--ref", "a").output

    def test_ledger_reconstructs_a_rename_without_asking_the_session(self, home):
        invoke("record", "spawn", "--ref", "a", "--name", "dk/dkos/dkify-cli/one")
        invoke("record", "rename", "--ref", "a", "--name", "dk/dkos/dkify-cli/one-widened")
        result = invoke("ledger", "--ref", "a")
        assert "one" in result.output and "one-widened" in result.output

    def test_a_parent_is_shown(self, home):
        invoke(
            "record", "spawn", "--ref", "kid", "--name", "dk/dkos/dkify-cli/x",
            "--parent", "f48d2f",
        )
        assert "f48d2f" in invoke("ledger").output

    def test_an_empty_ledger_says_so(self, home):
        assert "No records" in invoke("ledger").output

    @pytest.mark.parametrize("ref", ["f48d2f", "kid", "4498c6", "red", "bold", "07c05b48"])
    def test_a_ref_survives_rendering(self, home, ref):
        """Rich reads a bracketed token as a style tag and deletes it. `[f48d2f]` and `[kid]`
        both vanished before this was escaped — and a ref is the identity half of the scheme
        (rule 8: address by name, reconcile by ref), so losing it in the output defeats the
        ledger entirely. `red` and `bold` are here because they are real Rich style names."""
        invoke("record", "spawn", "--ref", ref, "--name", "dk/dkos/dkify-cli/x")
        assert ref in invoke("ledger").output


class TestRoster:
    def test_it_reconciles_the_fleet_against_the_registry(self, home, monkeypatch):
        fleet = json.dumps(
            [
                {"id": "a", "name": "dk/dkos/dkify-cli/release-hardening", "kind": "background"},
                {"id": "b", "name": "carbon-dev-pikachu", "kind": "background"},
            ]
        )
        monkeypatch.setattr("dkify.sessions._claude_roster", lambda: fleet)
        result = invoke("roster")
        assert "ok" in result.output
        assert "not the grammar" in result.output

    def test_no_fleet_is_not_an_error(self, home, monkeypatch):
        monkeypatch.setattr("dkify.sessions._claude_roster", lambda: "")
        result = invoke("roster")
        assert result.exit_code == 0
        assert "No live agent sessions" in result.output
