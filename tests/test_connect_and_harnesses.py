"""`dkify connect gladys`, `auth token`, `auth mcp` — and the secret they must not print.

Three things were each possible and none discoverable: sign in, find out whether the server
will actually talk to you, and get the right config shape into the right file. The middle
step was being done by curl and the last by copying JSON out of a document, which is where
the silent-failure mistakes come from — a wrong key name makes a harness ignore the entry
and show NO error.

The hardest-tested behaviour here is not any of that. It is that `connect` does not print a
bearer token, because its output is exactly what someone pastes into a chat when it did not
work.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify import auth, harnesses
from dkify.cli import app

runner = CliRunner()

# Driven through the real `dkify` app rather than `connect_app` directly. Typer collapses
# a single-command Typer into that command when it is invoked standalone, so
# `invoke(connect_app, ["gladys", ...])` passes "gladys" as a stray argument — and the
# collapse reverses the day a second `connect` subcommand appears. Going through the top
# level is both what a user types and stable either way.

TOKEN = "oat_SECRET_VALUE_XYZ"
BASE = "https://gladys.example.test"


@pytest.fixture()
def store(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "credentials.json"
    monkeypatch.setenv("DK_CREDENTIALS", str(path))
    for name in ("DK_API_TOKEN", "DK_ORG_ID", "DK_API_BASE", "DK_SUBJECT"):
        monkeypatch.delenv(name, raising=False)
    auth.save(
        auth.Credential(
            org_id="org_1", token=TOKEN, label="nick@example.test", source="oauth"
        )
    )
    return path


@pytest.fixture()
def gladys(monkeypatch):
    """A live-looking Gladys: ready, and writes closed — the real deployment's shape."""
    state = {
        "ready": True,
        "version": "0.1.0",
        "rule_data": {"rules_loaded": True, "roster_loaded": True},
        "write_posture": {"effective": False, "withheld_by": "both"},
        "not_ready_because": [],
    }
    monkeypatch.setattr("dkify.connect_cli._get_json", lambda url: state)
    monkeypatch.setattr("dkify.connect_cli._initialize", lambda base, token: (200, "{}"))
    return state


# ───────────────────────────────────────────────────────── the secret, and printing it

def test_connect_does_not_print_the_token_for_a_file_based_client(store, gladys):
    # THE test. This output is what gets pasted into a chat when something did not work.
    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "cursor", "--base", BASE]
    )
    assert result.exit_code == 0, result.output
    assert TOKEN not in result.output
    assert "--write" in result.output and "--show-token" in result.output


def test_show_token_is_required_to_print_one(store, gladys):
    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "cursor", "--base", BASE, "--show-token"]
    )
    assert result.exit_code == 0, result.output
    assert TOKEN in result.output


def test_claude_code_is_safe_to_show_because_it_never_embeds_the_token(store, gladys):
    # A command line is the one shape that can FETCH the secret instead of carrying it,
    # so it stays equally pasteable while leaking nothing.
    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "claude-code", "--base", BASE]
    )
    assert result.exit_code == 0, result.output
    assert TOKEN not in result.output
    assert "$(dkify auth token)" in result.output


def test_vscode_is_safe_to_show_because_the_editor_prompts(store, gladys):
    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "vscode", "--base", BASE]
    )
    assert result.exit_code == 0, result.output
    assert TOKEN not in result.output
    assert "promptString" in result.output


def test_writing_puts_the_token_in_a_0600_file_not_on_the_terminal(store, gladys, tmp_path, monkeypatch):
    target = tmp_path / "cursor" / "mcp.json"
    monkeypatch.setitem(
        harnesses.HARNESSES,
        "cursor",
        harnesses.Harness(
            "cursor", "Cursor", "http", lambda: target, harnesses._json_http(), ""
        ),
    )

    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "cursor", "--base", BASE, "--write"]
    )

    assert result.exit_code == 0, result.output
    assert TOKEN not in result.output
    assert TOKEN in target.read_text()
    assert oct(target.stat().st_mode)[-3:] == "600"


def test_an_existing_config_is_never_overwritten(store, gladys, tmp_path, monkeypatch):
    # These files hold OTHER servers. Overwriting deletes them; merging blind reformats a
    # file someone maintains by hand. Refusing is the only honest option.
    target = tmp_path / "mcp.json"
    target.write_text('{"mcpServers": {"something-else": {}}}')
    monkeypatch.setitem(
        harnesses.HARNESSES,
        "cursor",
        harnesses.Harness(
            "cursor", "Cursor", "http", lambda: target, harnesses._json_http(), ""
        ),
    )

    runner.invoke(app, ["connect", "gladys", "--harness", "cursor", "--base", BASE, "--write"])

    assert "something-else" in target.read_text()


# ───────────────────────────────────────────────────────────── what connect reports

def test_the_write_posture_is_reported_not_just_connectivity(store, gladys):
    # "Connected" and "can do the thing you are about to try" are different answers, and a
    # command that gave the first while implying the second would be worse than none.
    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "claude-code", "--base", BASE]
    )
    assert "writes are OFF" in result.output
    assert "both" in result.output


def test_an_org_api_key_is_diagnosed_rather_than_called_expired(store, gladys, monkeypatch):
    # carbon accepts ak_ and gladys cannot: it verifies by OAuth introspection, where an
    # org key reads inactive. `dkify auth status` says ok, this says no, both are right —
    # and neither message pointed at the other until now.
    auth.save(auth.Credential(org_id="org_1", token="ak_ORGKEY", source="api-key"))
    monkeypatch.setattr("dkify.connect_cli._initialize", lambda base, token: (401, ""))

    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "claude-code", "--base", BASE]
    )

    assert result.exit_code == 1
    assert "ORG API KEY" in result.output
    assert "introspection" in result.output


def test_an_unreachable_gladys_fails_before_spending_the_credential(store, monkeypatch):
    monkeypatch.setattr("dkify.connect_cli._get_json", lambda url: None)
    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "claude-code", "--base", BASE]
    )
    assert result.exit_code == 1
    assert "not answering" in result.output


def test_no_credential_is_a_sentence_not_a_traceback(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "none.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    result = runner.invoke(app, ["connect", "gladys", "--base", BASE])
    assert result.exit_code == 1
    assert "dkify auth login" in result.output


def test_several_detected_clients_are_named_rather_than_one_being_picked(store, gladys, monkeypatch):
    # Configuring the wrong client silently is the confusion this command exists to remove.
    monkeypatch.setattr(
        harnesses, "detect",
        lambda: [harnesses.HARNESSES["cursor"], harnesses.HARNESSES["zed"]],
    )
    result = runner.invoke(app, ["connect", "gladys", "--base", BASE])
    assert result.exit_code == 0
    assert "Cursor" in result.output and "Zed" in result.output
    assert "--harness" in result.output


def test_an_unknown_harness_lists_the_known_ones(store, gladys):
    result = runner.invoke(
        app, ["connect", "gladys", "--harness", "emacs", "--base", BASE]
    )
    assert result.exit_code == 1
    assert "cursor" in result.output


# ───────────────────────────────────────────────────────────────── `auth token`

def test_auth_token_prints_the_token_and_nothing_else(store):
    result = runner.invoke(app, ["auth", "token"])
    assert result.exit_code == 0
    assert result.stdout.strip() == TOKEN


def test_auth_token_without_a_credential_exits_nonzero(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "none.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    assert runner.invoke(app, ["auth", "token"]).exit_code == 1


# ─────────────────────────────────────────────────── the shapes that fail silently

def test_windsurf_uses_serverUrl_not_url():
    # Windsurf ignores an entry with the wrong key and shows no error at all — the server
    # is simply absent. One table means nobody discovers this by losing an evening.
    block = json.loads(harnesses.HARNESSES["windsurf"].render("gladys", "u", "t"))
    entry = block["mcpServers"]["gladys"]
    assert "serverUrl" in entry and "url" not in entry


def test_codex_uses_toml_with_an_underscore():
    block = harnesses.HARNESSES["codex"].render("gladys", "u", "t")
    assert "[mcp_servers.gladys]" in block
    assert "mcpServers" not in block


def test_zed_calls_them_context_servers():
    block = json.loads(harnesses.HARNESSES["zed"].render("gladys", "u", "t"))
    assert "context_servers" in block
    assert "mcpServers" not in block


def test_a_bridge_puts_the_token_in_env_not_argv():
    # Process arguments are readable by every other process on the machine via `ps`.
    block = json.loads(harnesses.HARNESSES["claude-desktop"].render("gladys", "u", "SECRET"))
    entry = block["mcpServers"]["gladys"]
    assert "SECRET" not in " ".join(entry["args"])
    assert entry["env"]["DKIFY_MCP_TOKEN"] == "SECRET"


@pytest.mark.parametrize("key", sorted(harnesses.HARNESSES))
def test_every_harness_renders_something(key):
    assert harnesses.HARNESSES[key].render("gladys", "https://x/mcp", "tok").strip()


@pytest.mark.parametrize("key", sorted(harnesses.HARNESSES))
def test_a_secretless_harness_really_does_not_embed_the_token(key):
    # The flag gates whether `connect` will print a block. If it ever lies, connect prints
    # a live credential.
    harness = harnesses.HARNESSES[key]
    if harness.secretless:
        assert "tok_SENTINEL" not in harness.render("gladys", "https://x/mcp", "tok_SENTINEL")


# [NOLOG] New adoption surface must retain the old alias without leaking credentials.
def test_mcp_is_visible_and_legacy_alias_hidden():
    result = runner.invoke(app, ["connect", "--help"])
    assert result.exit_code == 0
    assert "mcp" in result.output
    assert "gladys" not in result.output


def test_mcp_defaults_to_dkify_server_name(store, gladys):
    result = runner.invoke(app, ["connect", "mcp", "--harness", "cursor", "--base", BASE, "--show-token"])
    assert result.exit_code == 0, result.output
    assert '"dkify"' in result.output
    assert "Data Kinetic MCP accepted" in result.output


def test_org_key_refused_before_default_mcp_network(store, monkeypatch):
    auth.save(auth.Credential(org_id="org_1", token="ak_SECRET", source="api-key"))
    def unexpected(*args):
        pytest.fail("incompatible credential must not trigger a network request")
    monkeypatch.setattr("dkify.connect_cli._get_json", unexpected)
    monkeypatch.setattr("dkify.connect_cli._initialize", unexpected)
    result = runner.invoke(app, ["connect", "mcp"])
    assert result.exit_code == 1, result.output
    assert "introspection" in result.output
    assert "ak_SECRET" not in result.output
    result = runner.invoke(app, ["auth", "mcp", "cursor"])
    assert result.exit_code == 1
    assert "ak_SECRET" not in result.output


def test_connect_existing_config_does_not_leak_token_on_write(store, gladys, tmp_path, monkeypatch):
    target = tmp_path / "mcp.json"
    original = '{"mcpServers": {"other": {}}}'
    target.write_text(original)
    monkeypatch.setitem(harnesses.HARNESSES, "cursor", harnesses.Harness(
        "cursor", "Cursor", "http", lambda: target, harnesses._json_http(), ""))
    result = runner.invoke(app, ["connect", "mcp", "--harness", "cursor", "--base", BASE, "--write"])
    assert result.exit_code == 1
    assert TOKEN not in result.output
    assert target.read_text() == original


@pytest.mark.parametrize("command", [["connect", "mcp", "--harness", "claude-code"], ["auth", "mcp", "claude-code"]])
def test_secretless_config_fetches_selected_profile(store, gladys, command):
    auth.save(auth.Credential(org_id="org_2", token="oauth_other_SECRET", source="oauth"), "mcp")
    result = runner.invoke(app, [*command, "--profile", "mcp"])
    assert result.exit_code == 0, result.output
    assert "$(dkify auth token --profile mcp)" in result.output
    assert "oauth_other_SECRET" not in result.output
