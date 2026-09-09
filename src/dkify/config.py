"""`.dk/config.yaml` — one reader, one writer, one place the defaults are stated.

Before v1.0 four modules each did their own `yaml.safe_load` on this file and each
carried its own idea of what a missing key meant. That is survivable while the file has
three keys and fatal once it has a profile in it, because "no profile recorded" and
"profile: dev" have to mean the same thing on an upgraded project or every upgrade
rewrites the command set.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CONFIG_REL = ".dk/config.yaml"


def config_path(project_root: Path) -> Path:
    return Path(project_root) / CONFIG_REL


def read_config(project_root: Path) -> dict:
    """The project's config, or `{}` if there is not one.

    Never raises on a malformed file: callers are `check`, `doctor` and `upgrade`, and a
    config that will not parse is a thing they should *report*, not die on.
    """
    p = config_path(project_root)
    if not p.exists():
        return {}
    try:
        data = yaml.safe_load(p.read_text())
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def write_config(project_root: Path, config: dict) -> Path:
    p = config_path(project_root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.dump(config, default_flow_style=False, sort_keys=False))
    return p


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
