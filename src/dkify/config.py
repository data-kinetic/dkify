"""`.dk/config.yaml` — one reader, one writer, one place the defaults are stated.

Before v1.0 four modules each did their own `yaml.safe_load` on this file and each
carried its own idea of what a missing key meant. That is survivable while the file has
three keys and fatal once it has a profile in it, because "no profile recorded" and
"profile: dev" have to mean the same thing on an upgraded project or every upgrade
rewrites the command set.
"""

from __future__ import annotations

from pathlib import Path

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
