"""TypeSafe Jev — dkify's side of the semantic gate.

The gate itself is `.dk/scripts/typesafe/dk_jev.py` (vendored from DK-OS-v3, shipped from
`templates/scripts/typesafe/`). It runs under `uv run --script` and imports nothing from
dkify, so it reads `.dk/config.yaml`'s `jev:` block itself. This module is everything
dkify does about Jev in-process: the block's defaults (for `init` and `upgrade`), a
lenient reader (for `dkify check`), the gate entry the scaffold ships, and the one-time
migration of the prototype's interim `.dk/jev.yaml`.

Jev is a negative filter, never an approver. `pass` means "no negative signal".
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dkify.config.registry import JEV_MODES, JEV_ON_ERROR

DEFAULT_JEV_MODE = "shadow"
DEFAULT_JEV_MODEL = "~typesafe/jev-latest"
DEFAULT_JEV_FALLBACK_MODEL = "typesafe/jev-1.13"
DEFAULT_JEV_ON_ERROR = "open"

#: Every key `dk_jev.py` reads from the block, with the value it assumes when absent.
#: `init` writes all four and `upgrade` backfills whichever are missing, so the file
#: people edit shows every option (brief item 5).
DEFAULT_JEV_BLOCK: dict[str, str] = {
    "mode": DEFAULT_JEV_MODE,
    "model": DEFAULT_JEV_MODEL,
    "fallback_model": DEFAULT_JEV_FALLBACK_MODEL,
    "on_error": DEFAULT_JEV_ON_ERROR,
}

#: The key Jev needs. Jev reaches TypeSafe through OpenRouter, the same provider the
#: distributor's shipped roster routes to — so `dkify check` names both consumers on one
#: line instead of warning twice about one variable.
JEV_ENV_VAR = "OPENROUTER_API_KEY"
JEV_CONSUMER = "Jev"

JEV_SCRIPT_REL = ".dk/scripts/typesafe/dk_jev.py"
JEV_GATE_NAME = "jev"
#: The stdlib launcher, not `uv run --script` directly: `jev_gate.py` needs only python3,
#: turns "uv missing" and "uv could not resolve typesafe-sdk" into an `on_error` decision
#: (never exit 127), and then runs `uv run --quiet --script dk_jev.py gate`. Neither needs
#: the project venv, so the gate is NOT venv-bound (`gates._venv_bound`).
JEV_LAUNCHER_REL = ".dk/scripts/typesafe/jev_gate.py"
JEV_GATE_COMMAND = f"python3 {JEV_LAUNCHER_REL}"
JEV_GATE_TIMEOUT_S = 90

#: The prototype's interim settings file, superseded by the `jev:` block.
LEGACY_JEV_YAML_REL = ".dk/jev.yaml"


def default_jev_block(mode: str = DEFAULT_JEV_MODE) -> dict[str, str]:
    return {**DEFAULT_JEV_BLOCK, "mode": mode}


def _mode(value: Any) -> str | None:
    # A hand-typed bare `off` is YAML 1.1 False to PyYAML. It still means off.
    if value is False:
        return "off"
    text = str(value).strip().lower() if value is not None else ""
    return text if text in JEV_MODES else None


def jev_settings(project_root_or_config: Path | dict) -> dict[str, str]:
    """The effective `jev:` settings, never raising on a typo.

    Lenient like `execution_mode`: `dkify config validate` is what REPORTS a bad value;
    this falls back to the default for it, which is also what the script does.
    """
    if isinstance(project_root_or_config, dict):
        config = project_root_or_config
    else:
        from dkify.config import read_config

        config = read_config(project_root_or_config)
    block = config.get("jev")
    block = block if isinstance(block, dict) else {}
    mode = _mode(block.get("mode")) or DEFAULT_JEV_MODE
    on_error = str(block.get("on_error") or "").strip().lower()
    model = block.get("model")
    fallback_model = block.get("fallback_model")
    return {
        "mode": mode,
        "model": str(model) if model else DEFAULT_JEV_MODEL,
        "fallback_model": str(fallback_model) if fallback_model else DEFAULT_JEV_FALLBACK_MODEL,
        "on_error": on_error if on_error in JEV_ON_ERROR else DEFAULT_JEV_ON_ERROR,
    }


def ensure_jev_block(config: dict) -> bool:
    """Add a default `jev:` block, or backfill missing keys into an existing one.

    Backfill, not replace — the rule `_ensure_mesh_block` follows. `mode: enforce` is a
    decision somebody made; an upgrade that reset it to `shadow` would silently stop
    blocking bad diffs while looking like nothing happened.
    """
    block = config.get("jev")
    if isinstance(block, dict):
        changed = False
        for key, value in DEFAULT_JEV_BLOCK.items():
            if key not in block:
                block[key] = value
                changed = True
        return changed
    config["jev"] = default_jev_block()
    return True


def jev_key_missing(project_root: Path, config: dict) -> bool:
    """True when Jev is switched on and cannot find its key.

    Resolved the way `dk_jev.load_api_key` resolves it: the process environment, then
    `.env.local`. `off` never needs the key, so it never warns.
    """
    if jev_settings(config)["mode"] == "off":
        return False
    from dkify.scaffold.env import env_set, read_env_local

    return not env_set(JEV_ENV_VAR, read_env_local(project_root))


ENV_EXAMPLE_SECTION = (
    "\n# jev — the TypeSafe Jev semantic gate (the last gate in .dk/gates.yaml), called\n"
    "# through OpenRouter. Needed while `jev.mode` is shadow or enforce; turn the gate\n"
    "# off with `dkify config set jev.mode off` (no API call, no key needed).\n"
    f"{JEV_ENV_VAR}=\n"
)


def ensure_jev_env_example(project_root: Path, config: dict, *, dry_run: bool = False) -> bool:
    """Name Jev's key in the committed `.env.example` while Jev is on. True when it was
    (or, under `dry_run`, would be) added.

    Idempotent: a template that already names the key — from this section, a pack or the
    user — is left alone, and `off` never adds it. The value goes in `.env.local`.
    """
    if jev_settings(config)["mode"] == "off":
        return False
    from dkify.packs import ensure_env_example

    example = project_root / ".env.example"
    text = example.read_text(encoding="utf-8") if example.is_file() else ""
    if any(line.strip().startswith(f"{JEV_ENV_VAR}=") for line in text.splitlines()):
        return False
    if dry_run:
        return True
    example = ensure_env_example(project_root)
    body = example.read_text(encoding="utf-8")
    with example.open("a", encoding="utf-8") as fh:
        fh.write(("" if body.endswith("\n") else "\n") + ENV_EXAMPLE_SECTION)
    return True


# ---------- the gate entry ----------

def gate_entry_yaml(indent: str = "  ") -> str:
    """The `gates:` row the scaffold ships, as it appears in `templates/scaffold/gates.yaml`."""
    return (
        f"{indent}- name: {JEV_GATE_NAME}\n"
        f"{indent}  command: \"{JEV_GATE_COMMAND}\"\n"
        f"{indent}  must_exit: 0\n"
        f"{indent}  timeout_s: {JEV_GATE_TIMEOUT_S}\n"
    )


def is_jev_gate(name: str, command: str) -> bool:
    """A gate named `jev`, or any gate that runs the launcher or `dk_jev.py` itself (the
    prototype's `uv run --script …/dk_jev.py gate` line) — however the project spelled it."""
    return name == JEV_GATE_NAME or "dk_jev.py" in command or "jev_gate.py" in command


def has_jev_gate(project_root: Path) -> bool | None:
    """Whether `.dk/gates.yaml` already runs Jev. `None` when it cannot be read — no file,
    or a file `load_gates` rejects — so a caller says nothing rather than guess."""
    if not (Path(project_root) / ".dk" / "gates.yaml").is_file():
        return None
    from dkify.pipeline.gates import load_gates

    try:
        gates = load_gates(Path(project_root))
    except Exception:  # noqa: BLE001 — bookkeeping; an invalid file is reported elsewhere
        return None
    return any(is_jev_gate(g.name, g.command) for g in gates)


DIRECT_GATE_HINT = (
    f"jev gate runs dk_jev.py directly; change its command to `{JEV_GATE_COMMAND}` "
    "(no uv or network in off mode, never exits 127)"
)


def runs_dk_jev_directly(project_root: Path) -> bool:
    """A Jev gate whose command runs `dk_jev.py` itself rather than through the launcher —
    the prototype's `uv run --quiet --script …/dk_jev.py gate`, kept in a project's own
    gates.yaml. It still works, but keeps every direct-uv failure mode (127 without uv,
    a blocked task when uv cannot resolve its dependency)."""
    if not (Path(project_root) / ".dk" / "gates.yaml").is_file():
        return False
    from dkify.pipeline.gates import load_gates

    try:
        gates = load_gates(Path(project_root))
    except Exception:  # noqa: BLE001 — bookkeeping; an invalid file is reported elsewhere
        return False
    return any(
        is_jev_gate(g.name, g.command) and "dk_jev.py" in g.command
        and "jev_gate.py" not in g.command
        for g in gates
    )


def missing_gate_hint() -> str:
    return (
        "jev: .dk/gates.yaml has no `jev` gate — to enable it, add as the LAST gate: "
        f"`- name: {JEV_GATE_NAME}, command: \"{JEV_GATE_COMMAND}\", "
        f"timeout_s: {JEV_GATE_TIMEOUT_S}, must_exit: 0`"
    )


# ---------- the prototype's `.dk/jev.yaml` ----------

MIGRATED_NOTE = (
    "migrated .dk/jev.yaml into config.yaml `jev:`; the file is no longer read, delete it"
)


def read_legacy_jev_yaml(project_root: Path) -> dict[str, str] | None:
    """The prototype's flat `.dk/jev.yaml`, valid keys only; `None` when there is none."""
    import yaml

    path = Path(project_root) / LEGACY_JEV_YAML_REL
    if not path.is_file():
        return None
    try:
        raw = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key in DEFAULT_JEV_BLOCK:
        if key not in raw or raw[key] is None:
            continue
        value = raw[key]
        if key == "mode":
            value = _mode(value)
        elif key == "on_error":
            value = str(value).strip().lower()
            value = value if value in JEV_ON_ERROR else None
        else:
            value = str(value).strip() or None
        if value is not None:
            out[key] = value
    return out


def migrate_legacy_jev_yaml(project_root: Path, config: dict) -> list[str] | None:
    """Fold `.dk/jev.yaml` into `config["jev"]`. Returns the keys it wrote, or `None` when
    there is no file to migrate.

    config.yaml wins: a key is taken from the old file only where the block lacks it or
    still holds the shipped default — i.e. only where nobody chose a value in config.yaml.
    Invalid values in the old file are dropped, never copied. The file itself is the
    user's and is left in place; the caller tells them it is no longer read.
    """
    legacy = read_legacy_jev_yaml(project_root)
    if legacy is None:
        return None
    block = config.get("jev")
    if not isinstance(block, dict):
        block = {}
        config["jev"] = block
    written: list[str] = []
    for key, value in legacy.items():
        current = block.get(key)
        if current is None or current == DEFAULT_JEV_BLOCK[key]:
            if current != value:
                block[key] = value
                written.append(key)
    return written
