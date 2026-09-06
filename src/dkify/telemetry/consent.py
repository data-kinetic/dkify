"""`consent.py` — the three-key gate and the `DK_TELEMETRY=0` kill switch.

US-7 / FR-011 / FR-012: nothing egresses until consent says so. Consent is
three keys, ALL required, on the `telemetry:` block of `.dk/config.yaml`:

  * `telemetry.enabled` — the project-level switch, written by
    `dkify telemetry enable`
  * `telemetry.org_id` — the tenant the payload is attributed to; also written
    by `enable`, and `enable` refuses while it is unset
  * the per-sink `enabled` (`telemetry.otlp.enabled`, `telemetry.events.enabled`)
    — a sink acked by the config block still ships nothing until its own key
    is true; `otlp.enabled` stays `false` until dk-alchemy#1597 lands

`DK_TELEMETRY=0` always wins (FR-012): the gate checks the kill switch BEFORE
it reads the config, so a kill-switched process never even opens
`config.yaml` — and, downstream, never writes an outbox item, never spawns the
detached flush, and never journal-notes a delivery (SC-009). The value is the
literal string `"0"` per the documented contract; any other value leaves the
gate to the config — `DK_TELEMETRY=false` cannot invent a kill switch the docs
never promised.

The config is read through `dkify.config.read_config` and the block's defaults
through `dkify.config.default_telemetry_block`, so a project whose `telemetry:`
block predates a key (or has none at all — nothing has been scaffolded or
upgraded) gates exactly like one scaffolded today: dormant. Defaults backfill
missing keys **in memory**, mirroring the on-disk backfill
`_ensure_telemetry_block` performs at upgrade, so the gate never depends on an
upgrade having run.

Tags: `[DETCH]` `[PRIVY]` `[NOLOG]`.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dkify.config import default_telemetry_block, read_config

#: The environment variable that is the hard kill switch. The documented value
#: is exactly `"0"` (FR-012); the consent gate and the exporter's short-circuit
#: both consult `kill_switch_on()`.
KILL_SWITCH_ENV = "DK_TELEMETRY"

#: The sinks named by the `telemetry:` block. `enabled(..., sink=None)`
#: considers telemetry live when ANY of these is on; `sink_enabled()` refuses
#: anything not in this set, so an unrecognized sink name can never egress.
SINKS: tuple[str, ...] = ("otlp", "events")


def kill_switch_on(environ: Mapping[str, str] | None = None) -> bool:
    """`DK_TELEMETRY=0` — the hard kill switch that always wins (FR-012).

    Pure and deterministic: reads `environ` when passed (tests), `os.environ`
    otherwise, and never touches the filesystem or the config. A process that
    is kill-switched is stopped before `config.yaml` is even opened, which is
    what lets SC-009 assert "zero side effects" rather than merely "no egress".
    """
    env = os.environ if environ is None else environ
    return env.get(KILL_SWITCH_ENV) == "0"


def telemetry_config(project_root: Path | None = None) -> dict[str, Any]:
    """The `telemetry:` block with the canonical defaults backfilled in memory.

    Reads via `dkify.config.read_config` (never raises on a missing or
    malformed config — that is a condition to report, not die on) and merges
    over `default_telemetry_block()`: every key a project predating the block
    (or the backfill) lacks resolves to its dormant default, and a block that
    is not a mapping at all (`telemetry: true`) gates as if it were empty.
    The merge mirrors `_ensure_telemetry_block`'s on-disk backfill, so the gate
    behaves identically whether the upgrade has run or not.

    The returned dict is a fresh merge — callers may mutate it without
    affecting the canonical defaults or the file.
    """
    if project_root is None:
        project_root = Path.cwd()
    block = read_config(project_root).get("telemetry")
    if not isinstance(block, dict):
        block = {}
    merged: dict[str, Any] = dict(default_telemetry_block())
    for key, value in block.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def sink_enabled(block: Mapping[str, Any], sink: str) -> bool:
    """Is one named sink's own `enabled` key true?

    The per-sink leg of the three-key gate (FR-011). A sink whose block is
    missing, not a mapping (`otlp: "yes"`), or unknown (`harness`, a typo) is
    disabled — recognizing a sink requires its block to say `enabled: true`,
    so an unrecognized name can never be accidentally live.
    """
    sink_block = block.get(sink)
    return bool(isinstance(sink_block, Mapping) and sink_block.get("enabled"))


def enabled(
    project_root: Path | None = None,
    *,
    sink: str | None = None,
) -> bool:
    """The three-key gate: is telemetry effectively on?

    Effective-on iff `DK_TELEMETRY != "0"` **and** `telemetry.enabled` **and**
    `telemetry.org_id` **and** the per-sink `enabled` for the sink in question
    (`data-model.md` ConsentConfig). With `sink=None`, telemetry counts as on
    when any configured sink is live — the shape `status`/`doctor` want.

    The kill switch is checked first and short-circuits before the config is
    read, so a kill-switched process has zero side effects (SC-009): no config
    read, no outbox write, no flush spawn, no journal append. Every egress path
    (export, flush) consults this function before touching anything.
    """
    if kill_switch_on():
        return False
    block = telemetry_config(project_root)
    if not block.get("enabled") or not block.get("org_id"):
        return False
    if sink is None:
        return any(sink_enabled(block, name) for name in SINKS)
    return sink_enabled(block, sink)