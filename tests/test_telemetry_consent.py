"""`consent.py` — the three-key gate, the defaults, and the `DK_TELEMETRY=0` kill switch.

US-7 / FR-011 / FR-012: telemetry is enabled only when three keys are all
present (`telemetry.enabled` + `telemetry.org_id` + per-sink `enabled`), and
`DK_TELEMETRY=0` suppresses everything — including the detached flush.

The load-bearing test is `test_kill_switch_zero_side_effects` (SC-009): with
the kill switch set, an export-shaped call performs NO outbox write and NO
flush spawn — even though the config grants full consent — and the positive
control proves the same call does write and spawn once the switch is off.

Every config here is written through the real `dkify.config.write_config`
(one test hand-writes YAML for a genuinely malformed block), so the gate is
exercised over the exact `read_config` path `consent.py` consumes — including
the project whose config predates the `telemetry:` backfill, which must gate
identically to a scaffolded one: dormant (`[DETCH]`, `[PRIVY]`).
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from dkify import auth
from dkify.config import default_telemetry_block, write_config
from dkify.telemetry import consent


def _write_config(tmp_path: Path, telemetry_block: dict) -> None:
    """A `.dk/config.yaml` carrying exactly the `telemetry:` block under test."""
    write_config(tmp_path, {"telemetry": telemetry_block})


def _config_text(tmp_path: Path) -> str:
    return (tmp_path / ".dk" / "config.yaml").read_text()


# --- the canonical default block --------------------------------------------


def test_default_telemetry_block_is_dormant_and_fresh():
    """The documented default shape: disabled, no org, both sinks off.

    This is the `[VERSN]` pin for `docs/tech/telemetry.md`'s consent block — the
    gate's in-memory defaults (`config.py`) and the scaffolded block
    (`init`/`upgrade`) are the same function, so they cannot drift.
    """
    block = default_telemetry_block()
    assert block == {
        "enabled": False,
        "org_id": None,
        "otlp": {"enabled": False, "endpoint": "https://otlp.datakinetic.com"},
        "events": {"enabled": False, "endpoint": "https://api.datakinetic.com"},
    }
    # A fresh dict per call — backfill/merge mutates never touch the canonical.
    assert default_telemetry_block() is not block
    block["enabled"] = True
    assert default_telemetry_block()["enabled"] is False


def test_no_config_gates_dormant(tmp_path, monkeypatch):
    """A project with no `.dk/config.yaml` at all is dormant (FR-011)."""
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    assert consent.telemetry_config(tmp_path) == default_telemetry_block()
    assert consent.enabled(tmp_path) is False
    assert consent.enabled(tmp_path, sink="otlp") is False
    assert consent.enabled(tmp_path, sink="events") is False


# --- the three-key gate -----------------------------------------------------


@pytest.mark.parametrize(
    "block",
    [
        pytest.param({}, id="empty block"),
        pytest.param({"enabled": True}, id="enabled but no org_id"),
        pytest.param({"org_id": "acme"}, id="org_id but not enabled"),
        pytest.param(
            {"enabled": True, "org_id": "acme"},
            id="both keys but no sink enabled",
        ),
        pytest.param(
            {"enabled": True, "org_id": "acme", "otlp": {"enabled": False}},
            id="sink explicitly off",
        ),
    ],
)
def test_gate_disabled_without_all_three_keys(tmp_path, monkeypatch, block):
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _write_config(tmp_path, block)
    assert consent.enabled(tmp_path, sink="otlp") is False
    assert consent.enabled(tmp_path) is False


def test_gate_enabled_only_when_all_three_keys_present(tmp_path, monkeypatch):
    """FR-011 positive case: enabled + org_id + the sink's own key, all true."""
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _write_config(
        tmp_path,
        {"enabled": True, "org_id": "acme", "otlp": {"enabled": True}},
    )
    assert consent.enabled(tmp_path, sink="otlp") is True
    # The sibling sink is NOT consented — only the one whose key is set.
    assert consent.enabled(tmp_path, sink="events") is False
    # Unqualified gate: any live sink counts.
    assert consent.enabled(tmp_path) is True


def test_gate_requires_truthy_org_id(tmp_path, monkeypatch):
    """`org_id: null` (the default) is not an org — an empty string is not one."""
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _write_config(tmp_path, {"enabled": True, "org_id": "", "otlp": {"enabled": True}})
    assert consent.enabled(tmp_path, sink="otlp") is False


def test_defaults_backfill_missing_keys_in_memory(tmp_path, monkeypatch):
    """A project that predates the `telemetry:` backfill gates like a fresh one.

    The on-disk backfill (`_ensure_telemetry_block`) may not have run; the gate
    still sees every missing key's dormant default, so a partial block can
    never accidentally enable a sink whose key was never written (FR-011).
    """
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _write_config(tmp_path, {"enabled": True, "org_id": "acme", "otlp": {"enabled": True}})
    block = consent.telemetry_config(tmp_path)
    assert block["enabled"] is True
    assert block["org_id"] == "acme"
    assert block["otlp"] == {"enabled": True, "endpoint": "https://otlp.datakinetic.com"}
    # events was never mentioned: it resolves to its dormant default
    assert block["events"] == {
        "enabled": False,
        "endpoint": "https://api.datakinetic.com",
    }


def test_malformed_block_is_dormant(tmp_path, monkeypatch):
    """`telemetry: true` / `telemetry: "yes"` — not a mapping — is not consent."""
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    (tmp_path / ".dk").mkdir(parents=True)
    (tmp_path / ".dk" / "config.yaml").write_text("telemetry: yes\n")
    assert consent.telemetry_config(tmp_path) == default_telemetry_block()
    assert consent.enabled(tmp_path, sink="otlp") is False


def test_unknown_or_malformed_sink_is_disabled(tmp_path, monkeypatch):
    """A sink not in `SINKS` — or a sink block that is not a mapping — is off."""
    monkeypatch.delenv("DK_TELEMETRY", raising=False)
    _write_config(
        tmp_path,
        {"enabled": True, "org_id": "acme", "otlp": {"enabled": True}, "events": "yes"},
    )
    assert consent.enabled(tmp_path, sink="harness") is False
    assert consent.enabled(tmp_path, sink="events") is False
    assert consent.enabled(tmp_path, sink="otlp") is True


# --- the kill switch (FR-012 / SC-009) ---------------------------------------


def test_kill_switch_on_is_exactly_dk_telemetry_0():
    """The documented contract is the literal value `"0"` — nothing else."""
    assert consent.kill_switch_on({"DK_TELEMETRY": "0"}) is True
    assert consent.kill_switch_on({}) is False
    assert consent.kill_switch_on({"DK_TELEMETRY": "1"}) is False
    assert consent.kill_switch_on({"DK_TELEMETRY": "false"}) is False
    assert consent.kill_switch_on({"DK_TELEMETRY": "0 "}) is False
    assert consent.kill_switch_on() is (os.environ.get("DK_TELEMETRY") == "0")


def test_kill_switch_always_wins_over_full_consent(tmp_path, monkeypatch):
    """All three keys true AND `DK_TELEMETRY=0` → still off (FR-012)."""
    _write_config(tmp_path, {"enabled": True, "org_id": "acme", "otlp": {"enabled": True}})
    monkeypatch.setenv("DK_TELEMETRY", "0")
    assert consent.enabled(tmp_path, sink="otlp") is False
    assert consent.enabled(tmp_path, sink="events") is False
    assert consent.enabled(tmp_path) is False
    # The same config without the switch is fully live — the refuser is the env.
    monkeypatch.delenv("DK_TELEMETRY")
    assert consent.enabled(tmp_path, sink="otlp") is True


def test_kill_switch_wins_before_config_is_read(tmp_path, monkeypatch):
    """The short-circuit precedes the config read — zero side effects begins here.

    If the gate ever read config first, a kill-switched process could still
    stat/open the file; SC-009 requires that it simply not get that far.
    """
    monkeypatch.setenv("DK_TELEMETRY", "0")

    def _spy_read(*_args, **_kwargs):
        raise AssertionError("config read attempted while kill switch is on")

    monkeypatch.setattr(consent, "read_config", _spy_read)
    assert consent.enabled(tmp_path, sink="otlp") is False


def test_kill_switch_zero_side_effects(monkeypatch, tmp_path):
    """SC-009: `DK_TELEMETRY=0` → no outbox write, no flush spawn.

    Exercises the exporter's own discipline from the consent side: gate first,
    and only then an outbox write and a detached `telemetry flush` spawn. With
    the kill switch set, a fully-consented config produces neither side effect;
    the positive control (switch off) proves the guard is what stopped them —
    not a bug in the fixture.
    """
    _write_config(tmp_path, {"enabled": True, "org_id": "acme", "otlp": {"enabled": True}})
    config_before = _config_text(tmp_path)

    spawned: list[list[str]] = []

    def _capture_popen(argv, **_kwargs):
        spawned.append(list(argv))
        return subprocess.Popen  # the spawn's handle is never used (detached)

    monkeypatch.setattr(subprocess, "Popen", _capture_popen)
    outbox = tmp_path / ".dk" / "telemetry" / "outbox"

    def _guarded_export() -> str:
        """The exporter's critical path, in miniature (T020 owns the real one):
        consent first — only a consented sink gets an outbox write and a spawn."""
        if not consent.enabled(tmp_path, sink="otlp"):
            return "skipped"
        outbox.mkdir(parents=True)
        (outbox / "item.json").write_text("{}")
        subprocess.Popen(["dkify", "telemetry", "flush", "--quiet"])
        return "exported"

    monkeypatch.setenv("DK_TELEMETRY", "0")
    assert _guarded_export() == "skipped"
    assert not outbox.exists(), "kill switch must prevent the outbox write"
    assert spawned == [], "kill switch must prevent the flush spawn"
    assert _config_text(tmp_path) == config_before, "kill switch must write nothing"

    # Positive control — the SAME consent and the SAME guard, switch off.
    monkeypatch.delenv("DK_TELEMETRY")
    assert _guarded_export() == "exported"
    assert (outbox / "item.json").exists()
    assert spawned == [["dkify", "telemetry", "flush", "--quiet"]]

# --- credentials: the OTLP basic-auth pair (FR-015 / D007) -------------------

# `auth.py` owns the reader; consent owns the gate that decides when the pair
# is consulted at all. These cases pin FR-015 (the store is machine-level,
# never under `.dk/`), the namespace shape next to `profiles`, and the
# `[NOLOG]` discipline of never printing the pair.


def _write_store(path: Path, data: dict) -> None:
    """A credentials store as a human or a future writer would leave it:
    JSON, user-only mode, outside the project."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")
    path.chmod(0o600)


def test_otlp_credential_reads_the_second_namespace(tmp_path, monkeypatch):
    """FR-015: the pair comes from `telemetry.otlp` beside the bearer
    `profiles`, and the same file still serves `auth.load()`."""
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "creds.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    _write_store(
        tmp_path / "creds.json",
        {
            "version": 1,
            "profiles": {"default": {"org_id": "org_1", "token": "dk_" + "a" * 30}},
            "telemetry": {"otlp": {"username": "org_1", "password": "otlp-shared-secret"}},
        },
    )
    credential = auth.otlp_credential()
    assert credential is not None
    assert credential.username == "org_1"
    assert credential.password == "otlp-shared-secret"
    # D007: the second namespace never disturbs the first.
    bearer = auth.load()
    assert bearer is not None and bearer.org_id == "org_1"


def test_the_credentials_file_with_the_pair_stays_0600(tmp_path, monkeypatch):
    """The store keeps its user-only mode with the second namespace present:
    the canonical writer (`save`) chmods after every write, and a store laid
    down at 0600 stays 0600 for the reader."""
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "creds.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    path = auth.save(auth.Credential(org_id="org_1", token="dk_" + "a" * 30))
    _write_store(
        path,
        {
            "version": 1,
            "profiles": {"default": {"org_id": "org_1", "token": "dk_" + "a" * 30}},
            "telemetry": {"otlp": {"username": "org_1", "password": "otlp-shared-secret"}},
        },
    )
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert auth.otlp_credential() is not None


def test_otlp_credential_reads_only_the_machine_store(tmp_path, monkeypatch):
    """FR-015: a credential planted under the project's `.dk/` is never read —
    the store is machine-level, and everything under `.dk/` is designed to be
    committed."""
    (tmp_path / ".dk").mkdir(parents=True)
    (tmp_path / ".dk" / "credentials.json").write_text(
        json.dumps({"telemetry": {"otlp": {"username": "trap", "password": "trap"}}})
    )
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "none.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    assert auth.otlp_credential() is None


@pytest.mark.parametrize(
    "store",
    [
        pytest.param({}, id="no second namespace"),
        pytest.param({"telemetry": True}, id="namespace not a mapping"),
        pytest.param({"telemetry": {"otlp": "pair"}}, id="pair not a mapping"),
        pytest.param({"telemetry": {"otlp": {"username": "u"}}}, id="password missing"),
        pytest.param({"telemetry": {"otlp": {"password": "p"}}}, id="username missing"),
        pytest.param(
            {"telemetry": {"otlp": {"username": "", "password": "p"}}},
            id="empty username",
        ),
        pytest.param(
            {"telemetry": {"otlp": {"username": "u", "password": ""}}},
            id="empty password",
        ),
    ],
)
def test_otlp_credential_absent_when_not_stored(tmp_path, monkeypatch, store):
    """Absence and malformation both read as None — a "not configured"
    condition, never a crash (the flush will skip, not fail)."""
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "creds.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    _write_store(tmp_path / "creds.json", store)
    assert auth.otlp_credential() is None


def test_otlp_credential_absent_when_store_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "none.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    assert auth.otlp_credential() is None


def test_otlp_credential_redacted_never_prints_the_password(tmp_path, monkeypatch):
    """`[NOLOG]`: what a status line may carry is the username and a
    `password: set` marker — never the secret itself."""
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "creds.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    _write_store(
        tmp_path / "creds.json",
        {"telemetry": {"otlp": {"username": "org_1", "password": "otlp-shared-secret"}}},
    )
    printed = str(auth.otlp_credential().redacted())
    assert "otlp-shared-secret" not in printed
    assert printed == str({"username": "org_1", "password": "set"})
