"""`.dk/config.yaml` — one reader, one writer, one place the defaults are stated.

Before v1.0 four modules each did their own `yaml.safe_load` on this file and each
carried its own idea of what a missing key meant. That is survivable while the file has
three keys and fatal once it has a profile in it, because "no profile recorded" and
"profile: dev" have to mean the same thing on an upgraded project or every upgrade
rewrites the command set.

THAT DIAGNOSIS WAS RIGHT AND STOPPED ONE FILE SHORT. It is equally true of the
other fifteen `.dk` config files, none of which had a reader — which is how a
command rename broke `/dk-auto` on 2026-09-19 while `dkify check` and `dkify
doctor` both passed clean. This module is now the package that fixes that:

    registry.py    one declaration per config file: path, owner, scope, schema
    types.py       what a value *is* — `command-id`, `path`, `agent-id`, ...
    resolve.py     the declared precedence, and provenance for `config explain`
    versioning.py  a version gate that degrades in one direction only

THE FUNCTIONS BELOW ARE THE COMPATIBILITY SHIM (T014, plan Phase 1). Twenty-two
modules import `read_config` and friends from `dkify.config`, and they keep
working unchanged: `config.py` became `config/__init__.py` and every name it
exported is still exported from here. The shim is deliberate and it is
temporary — Phase 2 (T020-T027) migrates the ad-hoc loaders onto the registry,
and Phase 2's gate is a tree-wide test that no registered `.dk` path is read by
a bare `yaml.safe_load` outside this package. The shim exists so that migration
can happen in tranches with the suite green between each, which is the risk the
plan actually names; it is not a place for the migration to quietly stop.

`read_config()` keeps its forgiving contract on purpose — see its docstring. The
registry path (`resolve.load`) is the strict one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CONFIG_REL = ".dk/config.yaml"


def config_path(project_root: Path) -> Path:
    return Path(project_root) / CONFIG_REL


def read_config(project_root: Path, *, strict: bool = False) -> dict:
    """The project's config, or `{}` if there is not one.

    Never raises on a malformed file by default: callers are `check`, `doctor` and
    `upgrade`, and a config that will not parse is a thing they should *report*, not die
    on.

    `strict=True` raises `ConfigError` for a file that exists and will not parse, instead
    of flattening it to `{}`. Added for T027, where three callers had hand-rolled their
    own parse *specifically* to keep that distinction — `agents/goose.py` turns it into
    `UnsupportedInvocation("Cannot read .dk/config.yaml Goose settings")`, and
    `upgrades_cli` reports it rather than silently comparing against an empty config.
    Migrating them onto the lenient read would have quietly deleted a real behaviour, so
    the reader learns the distinction instead of the callers keeping their own parsers.

    Note it stays a *parse* check, not a schema check: absence and a partially-filled
    file behave exactly as before. `CONFIG_SCHEMA` requires `name`, so putting these
    callers behind the full typed `load()` would refuse files they accept today.
    """
    p = config_path(project_root)
    if not p.exists():
        return {}
    try:
        data = yaml.safe_load(p.read_text())
    except yaml.YAMLError as exc:
        if strict:
            raise ConfigError(f"{p}: {exc}") from exc
        return {}
    if not isinstance(data, dict):
        if strict:
            raise ConfigError(f"{p} is not a mapping")
        return {}
    return data


def write_config(project_root: Path, config: dict) -> Path:
    from dkify.config.yaml_write import write_yaml

    p = config_path(project_root)
    p.parent.mkdir(parents=True, exist_ok=True)
    # Comments a person added to config.yaml survive (#242).
    return write_yaml(p, config, original=p.read_text() if p.is_file() else None)


def update_config(project_root: Path, **updates) -> dict:
    """Shallow-merge `updates` into the config and write it back."""
    cfg = read_config(project_root)
    cfg.update(updates)
    write_config(project_root, cfg)
    return cfg


def default_telemetry_block() -> dict[str, Any]:
    """Build the canonical `telemetry:` config block.

    Single source of truth for the consent gate (`dkify.telemetry.consent`),
    `dkify init` and `dkify upgrade` so the three never drift. Ships dormant —
    `enabled=False`, no `org_id`, both sinks off — so a project with no
    `telemetry:` block at all gates exactly like one scaffolded yesterday:
    nothing egresses until `dkify telemetry enable` records the three consent
    keys. `otlp.enabled` stays `false` until the OTLP tenancy partition
    (dk-alchemy#1597) lands — `enable` and the consent gate decide at runtime
    when that changes.

    Returns a fresh dict per call; callers backfill and merge freely without
    mutating the canonical shape.
    """
    return {
        "enabled": False,
        "org_id": None,
        "otlp": {"enabled": False, "endpoint": "https://otlp.datakinetic.com"},
        "events": {"enabled": False, "endpoint": "https://api.datakinetic.com"},
    }


def default_execution_block() -> dict[str, Any]:
    """Canonical `execution:` block, at its schema defaults — what `upgrade` backfills.

    Written so every option is visible in the file people edit; `execution_mode()` and
    `dkify.pipeline.escalation.escalation_settings()` apply the same defaults when a key is absent. Escalation is
    `off` here, so an upgrade never makes an existing project spend more: `init` writes
    `escalate: on` for a NEW project (`init_execution_block`). The chain is written either
    way, so turning escalation on is one key.
    """
    from dkify.config.registry import (
        DEFAULT_ESCALATE,
        DEFAULT_ESCALATION_CHAIN,
        DEFAULT_EXECUTION_MODE,
        DEFAULT_MAX_ESCALATIONS,
    )

    return {
        "mode": DEFAULT_EXECUTION_MODE,
        "escalate": DEFAULT_ESCALATE,
        "max_escalations": DEFAULT_MAX_ESCALATIONS,
        "escalation_chain": {k: list(v) for k, v in DEFAULT_ESCALATION_CHAIN.items()},
    }


def init_execution_block(mode: str) -> dict[str, Any]:
    """The `execution:` block a NEW project gets: the defaults, with escalation on."""
    return {**default_execution_block(), "mode": mode, "escalate": "on"}


def default_store_block() -> dict[str, Any]:
    """Canonical `store:` block — per-repo sqlite path and serve settings.

    Fresh dict per call so init/upgrade can merge without mutating the default.
    """
    from dkify.store.db import DEFAULT_STORE_BLOCK

    return {
        "path": DEFAULT_STORE_BLOCK["path"],
        "serve": dict(DEFAULT_STORE_BLOCK["serve"]),
        "models": {"review": dict(DEFAULT_STORE_BLOCK["models"]["review"])},
    }


def resolve_profile(config: dict) -> tuple[str, dict]:
    """The `(profile, overrides)` pair, defaulted.

    A project scaffolded before profiles existed has neither key. It gets `full` rather
    than the `dev` default — it was installed with every command, and an upgrade that
    silently deleted five of them because the default changed underneath would be exactly
    the destruction the manifest engine exists to prevent. New projects get `dev` from
    `init`, which writes the key explicitly.
    """
    from dkify.commands import DEFAULT_PROFILE

    if "profile" not in config:
        return ("full" if config else DEFAULT_PROFILE), (config.get("profile_overrides") or {})
    return str(config["profile"]), (config.get("profile_overrides") or {})


def execution_mode(project_root_or_config) -> str:
    """Which transport a phase runs on. `headless` unless the project opts in.

    `headless` spawns the configured agent CLI per phase or per task — the only transport
    that works in an ARC pod, for a non-Claude agent, or unattended, where a process that
    outlives the caller is the point.

    `interactive` runs the phase body in the CALLING agent's own session. It exists because
    a subprocess starts cold: it re-reads artifacts the caller already holds, cannot share
    the caller's prompt cache, and has no lifecycle the caller can observe. Measured on a
    96-task feature, `/dk-stage` — the one phase that was already a pure in-session skill —
    cost seconds where comparable phases spawning `claude -p` cost 17 minutes.

    Defaulting to `headless` is deliberate and is not a hedge: it is the only value that is
    correct everywhere. A project that never sets the key behaves exactly as it does today.

    Reads through the lenient `read_config`, not the strict `load`: this runs on every
    dispatch, and a typo in one key should not make the project unrunnable. The typed
    declaration in `registry.CONFIG_SCHEMA` is what makes `dkify config validate` and
    `doctor` REPORT the typo; this function only declines to die on it.
    """
    from dkify.config.registry import DEFAULT_EXECUTION_MODE, EXECUTION_MODES

    config = (project_root_or_config if isinstance(project_root_or_config, dict)
              else read_config(project_root_or_config))
    block = config.get("execution")
    mode = (block or {}).get("mode") if isinstance(block, dict) else None
    mode = str(mode or "headless").strip().lower()
    return mode if mode in EXECUTION_MODES else DEFAULT_EXECUTION_MODE


def decisions_mode(project_root_or_config) -> str:
    """Who answers the pipeline's questions by default: `auto` or `human` (#243).

    Lenient like `execution_mode`: absent (every config written before the key existed)
    or unrecognised is `auto`, today's behaviour; `dkify config validate` reports a typo.
    """
    from dkify.config.registry import DECISION_MODES, DEFAULT_DECISIONS

    config = (project_root_or_config if isinstance(project_root_or_config, dict)
              else read_config(project_root_or_config))
    mode = str(config.get("decisions") or DEFAULT_DECISIONS).strip().lower()
    return mode if mode in DECISION_MODES else DEFAULT_DECISIONS


def agent_timeouts(project_root_or_config) -> tuple[int, int | None]:
    """`(wall, idle)` seconds for one headless agent, from `execution:` (#373). 0 = off.

    `idle` is None when the key is not set: the default policy, which arms 900s only for
    an agent with a live signal (see `runtime.invoke`). Lenient like `execution_mode`: a
    missing block or key (every config written before the keys existed) gets the
    default, and so does a value that is not a non-negative integer — `dkify config
    validate` is what REPORTS that; this declines to die on it.
    """
    from dkify.config.registry import DEFAULT_AGENT_TIMEOUT_S

    config = (project_root_or_config if isinstance(project_root_or_config, dict)
              else read_config(project_root_or_config))
    block = config.get("execution")
    block = block if isinstance(block, dict) else {}

    def value(key, default):
        raw = block.get(key, default)
        return raw if type(raw) is int and raw >= 0 else default

    return value("timeout_s", DEFAULT_AGENT_TIMEOUT_S), value("idle_timeout_s", None)


# ---------- the registry (FR-001..FR-006) ----------
#
# Re-exported here so `dkify.config` is one import for both the legacy readers
# above and the typed layer, rather than callers having to know which submodule
# a name lives in.

from dkify.config.registry import (  # noqa: E402
    PRECEDENCE,
    REGISTRY,
    SECRET_RELS,
    ConfigFile,
    UnknownConfigFile,
    entries,
    entry_for,
    is_registered,
)
from dkify.config.resolve import (  # noqa: E402
    Document,
    Resolved,
    env_name,
    load,
    read_raw,
    resolve,
    write_raw,
)
from dkify.config.types import (  # noqa: E402
    ConfigError,
    Context,
    Deprecation,
    FieldError,
    Where,
)
from dkify.config.versioning import VersionError, gate  # noqa: E402

__all__ = [
    # legacy surface, unchanged
    "CONFIG_REL",
    "config_path",
    "read_config",
    "write_config",
    "update_config",
    "default_telemetry_block",
    "default_store_block",
    "resolve_profile",
    "execution_mode",
    "agent_timeouts",
    "decisions_mode",
    # the typed layer
    "PRECEDENCE",
    "REGISTRY",
    "SECRET_RELS",
    "ConfigFile",
    "ConfigError",
    "Context",
    "Deprecation",
    "Document",
    "FieldError",
    "Resolved",
    "UnknownConfigFile",
    "VersionError",
    "Where",
    "entries",
    "entry_for",
    "env_name",
    "gate",
    "is_registered",
    "load",
    "read_raw",
    "resolve",
    "write_raw",
]
