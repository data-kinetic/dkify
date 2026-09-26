"""dkify distributor — multi-model task dispatcher control surface.

This module is a thin Typer sub-app over the vendored `dkd` runtime that lives
in `<project>/.dk/distributor/`. The sub-app reads/writes the `distributor:`
block in `.dk/config.yaml`, validates env vars, and forwards heavy operations
(allocate, route, run, report) to the bootstrapped venv's `dkd` binary.

Mirrors the structural pattern of `dkify/mesh.py`.

THREE THINGS THIS FILE DOES BEYOND FORWARDING
---------------------------------------------

1. BOOTSTRAP ON DEMAND. Every passthrough used to dead-end at "run
   `bash .dk/scripts/bash/distributor-bootstrap.sh`" when the venv was absent.
   The command knew the exact string to run and made the operator paste it
   back. It now offers to run it — but only when someone is there to answer.
   In a non-TTY the old message is still what happens, because silently
   spending two minutes building a venv inside somebody's CI job is a worse
   failure than a clear error. `--bootstrap` / `--no-bootstrap` decide it for
   the non-interactive case.

2. PRICE STALENESS. `sync-models` probed the providers and left no trace, so
   `.dk/prices.yaml` could be a year old with nothing on any screen saying so
   — and a cost estimate quoted off it would look exactly as confident as a
   correct one. `sync-models` now stamps `_meta.last_synced`, and
   `prices_age_days()` is the predicate `doctor`/`status`/`check` read to
   surface it. See `stamp_prices_synced` for why the stamp is written by text
   surgery rather than a YAML round-trip.

3. `run --estimate`. What a run would cost before any money leaves. It routes
   through the VENDORED `dkd` router (imported from source, not from the venv
   — an estimate you cannot get until after a two-minute install is an
   estimate nobody runs), so the routing rules are the real ones rather than a
   second implementation of them that drifts. Token counts, however, are an
   ASSUMPTION, and every rendering of the number says so beside it. A
   confident wrong number here costs real money.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import typer
import yaml
from rich.console import Console
from rich.table import Table

from dkify.model_flags import ESCALATE_TO_HELP, FORCE_HELP, MODEL_HELP, NO_ESCALATE_HELP
from dkify.output import emit_json

console = Console()

distributor_app = typer.Typer(help="Multi-model task dispatcher (routing, gates, telemetry).")

VALID_MODES = ("off", "on")
VALID_ROUTING_MODES = ("static", "leaderboard", "hybrid")

#: Where `init`/`upgrade` install the venv builder. Relative to the project root, and quoted
#: verbatim in error text so the operator can paste it.
BOOTSTRAP_SCRIPT_REL = ".dk/scripts/bash/distributor-bootstrap.sh"

#: The vendored `dkd` sources, importable WITHOUT the venv: `dkd.config`, `dkd.tasks`,
#: `dkd.router`, `dkd.registry` and `dkd.telemetry.report` are pure stdlib + pyyaml. The rest of
#: the package (providers, agent loop) pulls `openai`/`tiktoken` and is not touched here.
VENDORED_SRC_REL = ".dk/distributor/src"

#: Past this, prices are old enough that a quote off them is a guess about last quarter.
#: 90 days, not the 30 that `dkd report` uses per row: that one flags an individual row's
#: `last_verified`; this one asks whether anyone has swept the file at all.
PRICES_STALE_AFTER_DAYS = 90

DEFAULT_DISTRIBUTOR_BLOCK = {
    "mode": "off",
    "session_start_hook": False,
    "config_path": ".dk/distributor.yaml",
    "prices_path": ".dk/prices.yaml",
    "telemetry_dir": ".dk/telemetry",
    "venv_path": ".dk/distributor/.venv",
}

#: Keys this block used to carry and no longer does (T042). `upgrade` strips them from
#: an existing config, because leaving them would make every project that ever ran
#: `init` fail `dkify config validate` under D104 the moment they stopped being declared.
VESTIGIAL_DISTRIBUTOR_KEYS: tuple[str, ...] = ("gates_path", "last_bootstrapped")

PROVIDER_ENV_VARS = {
    "nvidia": "NVIDIA_API_KEY",
    "openai": "OPENAI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


# ---------- config I/O ----------


def _config_path(project_root: Optional[Path] = None) -> Path:
    return (project_root or Path.cwd()) / ".dk" / "config.yaml"


def _registered(rel: str, project_root: Path) -> dict:
    """One registered `.dk` config file, through the registry (T023).

    Returns `{}` for a file that will not parse, matching what the three call
    sites did with `_yaml.safe_load(...) or {}` — these are read to *report* on
    a project's model and price configuration, and the report is more useful
    than a traceback.
    """
    from dkify.config import ConfigError, load as config_load

    try:
        return config_load(rel, project_root).data or {}
    except ConfigError:
        return {}


def _read_project_config(project_root: Optional[Path] = None) -> dict:
    """T027: one reader. Same contract — absent or unparseable is `{}`."""
    from dkify.config import read_config

    return read_config(project_root or Path.cwd())


def _write_project_config(config: dict, project_root: Optional[Path] = None) -> None:
    # The comment-preserving writer (#255), not `yaml.dump`, which dropped every comment.
    from dkify.config import write_config

    write_config(project_root or Path.cwd(), config)


def distributor_config(project_root: Optional[Path] = None) -> dict:
    """Return the `distributor:` block of `.dk/config.yaml` with defaults applied."""
    cfg = _read_project_config(project_root)
    block = dict(DEFAULT_DISTRIBUTOR_BLOCK)
    user_block = cfg.get("distributor") or {}
    if isinstance(user_block, dict):
        block.update(user_block)
    return block


def set_distributor_config(project_root: Path, **updates) -> None:
    """Merge keys into the `distributor:` block of `.dk/config.yaml`."""
    cfg = _read_project_config(project_root)
    block = dict(cfg.get("distributor") or {})
    block.update(updates)
    cfg["distributor"] = block
    _write_project_config(cfg, project_root)


def ensure_distributor_block(config: dict) -> bool:
    """Add a default `distributor:` block to the config if missing.

    Returns True if the config was modified.
    """
    if "distributor" in config and isinstance(config["distributor"], dict):
        return False
    config["distributor"] = dict(DEFAULT_DISTRIBUTOR_BLOCK)
    return True


# ---------- distributor.yaml introspection ----------


def _read_distributor_yaml(project_root: Optional[Path] = None) -> dict:
    block = distributor_config(project_root)
    path = (project_root or Path.cwd()) / block["config_path"]
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text()) or {}


#: DK-OS PR 4 retired distributor.yaml `gates:`. dkd prints the same sentence
#: (`dkd.config.DEPRECATED_KEYS["gates"]`) whenever it loads a config that still has one.
LEGACY_GATES_WARNING = (
    ".dk/distributor.yaml `gates:` is deprecated and ignored — dkd runs the gates in "
    ".dk/gates.yaml. Move any gate you still need there, then delete the block."
)


def has_legacy_gates(project_root: Optional[Path] = None) -> bool:
    """Does this project's distributor.yaml still carry the retired `gates:` block?

    False for a missing or unparseable file: this only decides whether to print a warning,
    and a broken distributor.yaml is `dkify distributor check`'s finding, not this one's.
    Truthiness, not membership — an empty `gates: []` (like a fresh scaffold under
    `dkd`'s own config loader) stays silent rather than warning about nothing.
    """
    try:
        data = _read_distributor_yaml(project_root)
    except (OSError, yaml.YAMLError):
        return False
    return bool(isinstance(data, dict) and data.get("gates"))


def configured_providers(project_root: Optional[Path] = None) -> list[str]:
    return sorted((_read_distributor_yaml(project_root).get("providers") or {}).keys())


def _roster(project_root: Optional[Path] = None) -> dict:
    """dkd's registry (#414): the `dkd` column of every `.dk/models.yaml` lane, then
    distributor.yaml's own extra `models:` — the same merge dkd applies."""
    from dkify.agents.models import dkd_roster

    return dkd_roster(Path(project_root) if project_root else Path.cwd())[0]


def configured_aliases(project_root: Optional[Path] = None) -> list[str]:
    return sorted(_roster(project_root))


def _providers_in_use(yaml_data: dict, project_root: Optional[Path] = None) -> set[str]:
    """Providers at least one model lane names (`yaml_data`'s own `models:` and the
    lanes' `dkd` column, #414). Only these need a key."""
    bodies = list((yaml_data.get("models") or {}).values())
    try:
        bodies += list(_roster(project_root).values())
    except Exception:  # noqa: BLE001 — an unreadable models file names no provider
        pass
    return {
        str(body["provider"])
        for body in bodies
        if isinstance(body, dict) and body.get("provider")
    }


def _dkd_sees(var: str, env_local: dict[str, str]) -> bool:
    """Would the vendored `dkd` see `var` bound to a non-empty value?

    Mirrors `dkd.dotenv.load_env_local(repo_root / ".env.local")`, which runs before every
    dkd command and never overrides a key the process already has, EVEN AN EMPTY ONE. So a
    key present in the process environment is decided by the process; `.env.local` only
    fills keys the process lacks. `dkify.scaffold.env.env_set` is looser (either source)
    and would report a key dkd cannot see as set.
    """
    if var in os.environ:
        return bool(os.environ[var])
    return bool(env_local.get(var))


def missing_env_vars(project_root: Optional[Path] = None) -> list[str]:
    """Unset keys for providers that at least one model alias uses.

    Resolved from the process environment and the project's `.env.local`, in dkd's order
    (`_dkd_sees`) — the same precedence the vendored `dkd` CLI applies before every command,
    so `status`/`check` never disagree with what a `dkd run` would actually see.

    A declared provider no model names is not a dependency: nothing can be dispatched to it,
    so its key being absent is not a warning. See `optional_env_vars` for those.
    Returns names only: a value is never read into the result, so no caller can print one.
    """
    from dkify.scaffold.env import read_env_local

    root = project_root or Path.cwd()
    env_local = read_env_local(root)
    missing: list[str] = []
    yaml_data = _read_distributor_yaml(root)
    in_use = _providers_in_use(yaml_data, root)
    for provider_name, body in (yaml_data.get("providers") or {}).items():
        if not isinstance(body, dict) or provider_name not in in_use:
            continue
        env_var = body.get("api_key_env") or PROVIDER_ENV_VARS.get(provider_name)
        if env_var and not _dkd_sees(env_var, env_local):
            missing.append(env_var)
    return missing


def optional_env_vars(project_root: Optional[Path] = None) -> list[str]:
    """Unset keys for providers nothing routes to: known opt-ins and declared-but-unused.

    Reported as "optional, not configured", never as a warning. Resolved the same way as
    `missing_env_vars` (`_dkd_sees`), so a key set only in `.env.local` doesn't land here
    either. The shipped scaffold is OpenRouter-only, so NVIDIA_API_KEY and OPENAI_API_KEY
    land here on every fresh project.
    """
    from dkify.scaffold.env import read_env_local

    root = project_root or Path.cwd()
    env_local = read_env_local(root)
    yaml_data = _read_distributor_yaml(root)
    in_use = _providers_in_use(yaml_data, root)
    declared = yaml_data.get("providers") or {}
    out: list[str] = []
    for name in sorted(set(PROVIDER_ENV_VARS) | set(declared)):
        if name in in_use:
            continue
        body = declared.get(name)
        env_var = (body.get("api_key_env") if isinstance(body, dict) else None) or PROVIDER_ENV_VARS.get(name)
        if env_var and not _dkd_sees(env_var, env_local) and env_var not in out:
            out.append(env_var)
    return out


# ---------- price-table freshness ----------
#
# WHY. `sync-models` probes each provider's /v1/models endpoint and prints coverage. It left
# nothing behind. So the only dates in the system were the per-row `last_verified` stamps a
# human typed, and nothing anywhere answered "when did anyone last look at this file?" — which
# is exactly the question a cost estimate depends on. A quote off year-old prices renders
# identically to a correct one.


@dataclass(frozen=True)
class PricesStamp:
    """When the price table was last known to be true, and how we know.

    `source` matters as much as `when`:

        "last_synced"    an actual `dkify distributor sync-models` run stamped it.
        "last_verified"  nobody has ever synced; this is the newest hand-typed row date, which
                         is the honest upper bound on freshness for a file written by hand.
        "missing"        there is no price table, or no date anywhere in it.
    """

    path: Optional[Path]
    when: Optional[date]
    source: str

    @property
    def age_days(self) -> Optional[int]:
        return None if self.when is None else (date.today() - self.when).days

    @property
    def stale(self) -> bool:
        age = self.age_days
        return age is not None and age > PRICES_STALE_AFTER_DAYS


def prices_path(project_root: Optional[Path] = None) -> Optional[Path]:
    """The price table this project actually uses.

    Two files can exist and they are not the same file: `distributor.prices_path` (default
    `.dk/prices.yaml`, installed by `init`) and `.dk/distributor/prices.yaml`, which is what the
    vendored `dkd` reads via `score.load_default_prices`. The configured one wins when present;
    the vendored one is the fallback so a project that only has the vendored copy still gets a
    freshness answer rather than silence.
    """
    root = project_root or Path.cwd()
    configured = root / distributor_config(root)["prices_path"]
    if configured.is_file():
        return configured
    vendored = root / ".dk" / "distributor" / "prices.yaml"
    return vendored if vendored.is_file() else None


def _as_date(value) -> Optional[date]:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def prices_stamp(project_root: Optional[Path] = None) -> PricesStamp:
    """Read the freshness of the price table without loading prices themselves."""
    path = prices_path(project_root)
    if path is None:
        return PricesStamp(None, None, "missing")
    try:
        raw = yaml.safe_load(path.read_text()) or {}
    except (yaml.YAMLError, OSError):
        return PricesStamp(path, None, "missing")
    if not isinstance(raw, dict):
        return PricesStamp(path, None, "missing")

    meta = raw.get("_meta")
    synced = _as_date(meta.get("last_synced")) if isinstance(meta, dict) else None
    if synced is not None:
        return PricesStamp(path, synced, "last_synced")

    # Never synced. The newest hand-typed row date is the most generous defensible answer:
    # taking the OLDEST would report a file as ancient forever because of one stale row, and
    # taking the newest still under-claims nothing — no row is fresher than this.
    verified = [
        d
        for body in raw.values()
        if isinstance(body, dict)
        for d in (_as_date(body.get("last_verified")),)
        if d is not None
    ]
    if verified:
        return PricesStamp(path, max(verified), "last_verified")
    return PricesStamp(path, None, "missing")


def prices_age_days(project_root: Optional[Path] = None) -> Optional[int]:
    """Days since the price table was last confirmed; None when nothing dates it.

    THE INTERFACE `doctor` CONSUMES. Deliberately a plain int so a finding can be phrased
    however `doctor` phrases findings, without importing this module's rendering.
    """
    return prices_stamp(project_root).age_days


def prices_staleness_note(project_root: Optional[Path] = None) -> Optional[str]:
    """One sentence when the prices are too old to quote from, else None."""
    stamp = prices_stamp(project_root)
    if not stamp.stale:
        return None
    origin = "synced" if stamp.source == "last_synced" else "hand-verified"
    return (
        f"prices last {origin} {stamp.when.isoformat()} ({stamp.age_days} days ago) — "
        f"cost figures are quoted off stale rates"
    )


_LAST_SYNCED_LINE = re.compile(r"^(?P<indent>[ \t]*)last_synced:.*$", re.MULTILINE)

_META_BLOCK = """
# Written by `dkify distributor sync-models`. Read by `prices_age_days()`; anything past
# {days} days is reported as stale wherever prices are used.
_meta:
  last_synced: {when}
"""


def stamp_prices_synced(
    project_root: Optional[Path] = None, *, when: Optional[date] = None
) -> Optional[Path]:
    """Record that the price table was just synced. Returns the file written, or None.

    Text surgery, not a YAML round-trip. `prices.yaml` is a hand-maintained file whose header
    comment tells you which three pricing pages to refresh it from, with the pools separated by
    comment banners. `yaml.safe_dump` would silently delete all of that the first time anyone
    ran `sync-models`, which is a bad trade for one date field.
    """
    path = prices_path(project_root)
    if path is None:
        return None
    stamp = (when or date.today()).isoformat()
    text = path.read_text()
    if _LAST_SYNCED_LINE.search(text):
        text = _LAST_SYNCED_LINE.sub(
            lambda m: f"{m.group('indent')}last_synced: {stamp}", text, count=1
        )
    else:
        block = _META_BLOCK.format(days=PRICES_STALE_AFTER_DAYS, when=stamp)
        text = text.rstrip("\n") + "\n" + block
    path.write_text(text)
    return path


# ---------- dkd venv passthrough ----------


def _dkd_binary(project_root: Optional[Path] = None) -> Optional[Path]:
    block = distributor_config(project_root)
    venv = (project_root or Path.cwd()) / block["venv_path"]
    candidate = venv / "bin" / "dkd"
    if candidate.exists():
        return candidate
    fallback = shutil.which("dkd")
    return Path(fallback) if fallback else None


def bootstrap_script(project_root: Optional[Path] = None) -> Path:
    return (project_root or Path.cwd()) / BOOTSTRAP_SCRIPT_REL


def _is_interactive() -> bool:
    """Is a human present to answer a prompt?

    A single seam so the offer-to-bootstrap branch is testable. `typer.confirm` on a closed or
    piped stdin raises `Abort`, which would turn "no venv" into a stack trace in CI.
    """
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):  # detached or closed stream
        return False


def run_bootstrap(project_root: Optional[Path] = None, *, force: bool = False) -> int:
    """Run the vendored bootstrap script. Returns its exit code.

    Output is NOT captured: the script builds a venv and pip-installs, which takes minutes, and
    a silent minutes-long pause is indistinguishable from a hang.
    """
    root = project_root or Path.cwd()
    script = bootstrap_script(root)
    if not script.is_file():
        console.print(
            f"[red]{BOOTSTRAP_SCRIPT_REL} not found.[/red] "
            "Run [cyan]dkify upgrade --distributor on[/cyan] to install it."
        )
        return 1
    console.print(f"[cyan]bootstrapping[/cyan] {BOOTSTRAP_SCRIPT_REL} (this takes a minute) …")
    return subprocess.run(["bash", str(script), *(["--force"] if force else [])], cwd=root, env=_engine_env()).returncode


def validate_runtime_abi(venv: Path) -> None:
    """Never load native provider dependencies built for another Python ABI. [NOLOG]"""
    path = venv / "pyvenv.cfg"
    if path.exists():
        match = re.search(r"^version\s*=\s*(\d+)\.(\d+)", path.read_text(), re.MULTILINE)
        if not match or tuple(map(int, match.groups())) != sys.version_info[:2]:
            raise ValueError("Distributor Python version differs from this engine; run dkify distributor bootstrap --force")


@distributor_app.command("bootstrap")
def bootstrap_command(force: bool = typer.Option(False, "--force")) -> None:
    """Install provider dependencies using the current engine's Python."""
    raise typer.Exit(run_bootstrap(force=force))


def _engine_env() -> dict[str, str]:
    """Run the vendored provider libraries with this exact installed engine. [NOLOG]

    The interpreter's own stdlib and `lib-dynload` (anything under `sys.base_prefix` /
    `sys.base_exec_prefix` that is not a site-packages dir) are NOT exported. Every consumer
    already has them: the bootstrap builds the dkd venv with `DKIFY_PYTHON -m venv` and
    refuses a different ABI, and the direct runtime runs that same venv's python — so the
    entries were redundant there, and poison everywhere else (a 3.13 gate tool loading this
    3.12 stdlib dies with `SRE module mismatch`). Children that run project code also scrub
    whatever is exported here (`gates.project_environment`, dkd's `envscrub.project_env`).
    """
    import json
    import dkify
    engine = str(Path(dkify.__file__).resolve().parent.parent)
    bases = {str(Path(b).resolve()) for b in (sys.base_prefix, sys.base_exec_prefix)}

    def _interpreter_stdlib(path: str) -> bool:
        if "site-packages" in path or "dist-packages" in path:
            return False
        return any(path == b or path.startswith(b + os.sep) for b in bases)

    def _resolve(p: str) -> str:
        try:
            return str(Path(p).resolve())
        except (OSError, RuntimeError, ValueError):
            return p

    resolved = [_resolve(p) for p in sys.path if p and Path(p).is_dir()]
    paths = list(dict.fromkeys([engine, *[p for p in resolved if not _interpreter_stdlib(p)]]))
    # The caller's own PYTHONPATH is on sys.path too, but it is THEIRS: dkd still gets it,
    # and it stays out of DKIFY_ENGINE_PATHS so a gate's scrub keeps it.
    user = {_resolve(p) for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p}
    engine_only = [p for p in paths if p == engine or p not in user]
    return {**os.environ, "DKIFY_PYTHON": sys.executable,
            "DKIFY_ENGINE_PATHS": json.dumps(engine_only),
            "PYTHONPATH": os.pathsep.join(paths)}


def _bootstrap_hint(bootstrap: Optional[bool]) -> None:
    """The failure that was the ONLY behaviour before bootstrap-on-demand existed."""
    console.print(
        "[red]dkd binary not found.[/red] "
        f"Run [cyan]bash {BOOTSTRAP_SCRIPT_REL}[/cyan] to install the venv."
    )
    if bootstrap is None:
        # Reached only in a non-TTY with no flag. Say how to ask for it without a prompt, so
        # the next CI run can opt in rather than rediscovering this message.
        console.print(
            "[dim]non-interactive: pass --bootstrap to build it as part of this command.[/dim]"
        )


def ensure_dkd(
    project_root: Optional[Path] = None, *, bootstrap: Optional[bool] = None
) -> Optional[Path]:
    """Resolve the `dkd` binary, bootstrapping first if that is wanted and possible.

    `bootstrap` is deliberately tri-state:

        True   build it, no questions — the non-interactive opt-in.
        False  never build it; fail with the command, as before.
        None   ask, if there is a TTY. Otherwise fail with the command. NOT "build it
               anyway": a CI job that suddenly spends two minutes compiling a venv it never
               asked for is a regression, however convenient it is on a laptop.
    """
    root = project_root or Path.cwd()
    binary = _dkd_binary(root)
    if binary:
        return binary

    if bootstrap is None:
        if not _is_interactive():
            _bootstrap_hint(bootstrap)
            return None
        console.print(f"[yellow]dkd venv is not bootstrapped[/yellow] ({BOOTSTRAP_SCRIPT_REL})")
        bootstrap = typer.confirm("Build it now?", default=True)

    if not bootstrap:
        _bootstrap_hint(bootstrap)
        return None

    if run_bootstrap(root) != 0:
        console.print("[red]bootstrap failed.[/red] Run the script by hand to see why.")
        return None

    binary = _dkd_binary(root)
    if not binary:
        # The script exited 0 and the binary still is not there — a broken vendored tree, not
        # a missing venv. Naming the venv path is what separates those two for the reader.
        block = distributor_config(root)
        console.print(
            f"[red]bootstrap reported success but no dkd binary is at {block['venv_path']}.[/red]"
        )
    return binary


def _is_foreground_process_group() -> bool:
    """True only when we have a controlling terminal AND are its foreground process group
    — the ordinary interactive case, where a Ctrl-C the user types is delivered by the
    terminal driver to every process in our group, us and a same-group child alike,
    without either of us doing anything.

    Asks the CONTROLLING TERMINAL (`/dev/tty`), never fd 0. Round 3 asked `isatty(0)`:
    with stdin redirected (`</dev/null`, a pipe) but the wrapper still the terminal's
    foreground group, that read "no terminal", so the wrapper forwarded — and the child
    also got the terminal's own SIGINT. Two interrupts for one keypress (dkify #312
    round 4). `O_NOCTTY` so the probe can never make a terminal ours.

    False covers everything else a same-group child cannot count on: no controlling
    terminal at all (`/dev/tty` fails to open: a supervisor, CI, `setsid`), or a
    terminal whose foreground is some other group (we're a background job) — in both,
    `kill -INT <wrapper pid>` is the only SIGINT either process will ever see, and it
    reaches only us; `_passthrough` must then forward it (dkify #312 round 3)."""
    try:
        fd = os.open("/dev/tty", os.O_RDONLY | os.O_NOCTTY)
    except OSError:
        return False  # no controlling terminal: nobody else will deliver a SIGINT
    try:
        return os.tcgetpgrp(fd) == os.getpgrp()
    except OSError:
        return False
    finally:
        os.close(fd)


def _passthrough(
    args: list[str],
    project_root: Optional[Path] = None,
    *,
    bootstrap: Optional[bool] = None,
) -> int:
    from dkify.pin import require

    require(project_root or Path.cwd())
    binary = ensure_dkd(project_root, bootstrap=bootstrap)
    if not binary:
        return 1
    try:
        validate_runtime_abi(binary.parent.parent)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1
    # Spawn FIRST, before touching our own SIGINT disposition. POSIX exec() resets any
    # handler that is not SIG_IGN to SIG_DFL in the new image, so as long as *we* haven't
    # gone to SIG_IGN yet, the child starts at SIG_DFL and Python installs its own default
    # KeyboardInterrupt handler there — same as if we'd done nothing at all. Getting this
    # order backwards (SIG_IGN before spawning) is exactly the fix-round-1 bug: SIG_IGN is
    # the one disposition exec() PRESERVES across exec, so the child would inherit it and
    # never see Ctrl-C again — confirmed with a real child that survived
    # `os.kill(self, SIGINT)` while ignoring it inherited from an already-SIG_IGN parent.
    #
    # (There is still a tiny window here, between the child existing and our handler
    # being installed below, where a signal would fall through to whatever handler we
    # had before this function ran. Accepted: closing it needs blocking the signal at
    # the OS level around the fork/exec itself, and the exposure is a few microseconds
    # of an already rare race, for a CLI wrapper's SIGINT handling.)
    proc = subprocess.Popen([str(binary), *args], cwd=project_root or Path.cwd(), env=_engine_env())
    try:
        same_group = os.getpgid(proc.pid) == os.getpgrp()
    except OSError:  # the child raced us and already exited; nothing left to signal
        same_group = True
    prev_handler = None
    try:
        # Known trade-off (#312 round 4): while we are the terminal's foreground group,
        # a `kill -INT <wrapper pid>` sent from ANOTHER shell is swallowed here — it
        # reaches only us, and we ignore it, because nothing distinguishes it from our
        # copy of a terminal Ctrl-C that the child already got on its own. Forwarding it
        # would double every real Ctrl-C, the bug #312 is about. To stop a foreground
        # walk from elsewhere, signal the `dkd` child (or the whole group) instead.
        if same_group and _is_foreground_process_group():
            # `binary` shares our process group AND we are the terminal's foreground
            # group, so the terminal's Ctrl-C reaches the child directly too and it is
            # responsible for handling its own interrupt (dkify #312). Left alone we
            # would get that SAME Ctrl-C: the default handler would raise
            # KeyboardInterrupt here, and whatever we did about that would pile a second
            # interrupt on top of what the child is already doing about its own.
            # Ignoring SIGINT for the duration of the wait avoids that pile-on.
            prev_handler = signal.signal(signal.SIGINT, signal.SIG_IGN)
        else:
            # Either a different process group (spawned under setsid, or a `kill -INT`
            # aimed only at us), or we share the child's group but are NOT the
            # terminal's foreground one (backgrounded, piped, driven by a supervisor
            # with no controlling terminal on stdin at all) — a same-group child is not
            # exempt from this: `kill -INT <wrapper pid>` alone, the normal way a
            # supervisor stops a background job, delivers to nobody else. Either way the
            # child never gets the terminal's own delivery on its own — forward ours.
            def _forward_sigint(signum: int, frame: object) -> None:
                try:
                    proc.send_signal(signal.SIGINT)
                except ProcessLookupError:
                    pass

            prev_handler = signal.signal(signal.SIGINT, _forward_sigint)
        returncode = proc.wait()
    finally:
        if prev_handler is not None:
            signal.signal(signal.SIGINT, prev_handler)
    if returncode < 0:  # killed by a signal (e.g. its own SIGINT): shell convention, 128+N
        return 128 - returncode
    return returncode


#: Shared by every command that forwards to the venv, so the flag reads the same everywhere.
_BOOTSTRAP_OPTION = typer.Option(
    None,
    "--bootstrap/--no-bootstrap",
    help="Build the dkd venv if absent (default: ask when interactive, fail otherwise).",
)


# ---------- dry-run cost estimate ----------
#
# WHAT THIS IS NOT. It is not a measurement. Nothing here has seen the task, the repository, or
# a tokenizer; the token counts are an assumption stated on screen next to the number so the
# figure is checkable rather than authoritative. What it IS is exact about everything it can be
# exact about: the row set, the routing decision per row, and the price per alias all come from
# the same code and the same files the real run uses.


class EstimateUnavailable(RuntimeError):
    """The estimate cannot be produced. The message is the sentence shown to the operator."""


class EstimateFlagError(EstimateUnavailable):
    """A `--force-model` lane that does not exist: a usage error (exit 2), like dkd's."""


@dataclass(frozen=True)
class TokenAssumption:
    """Every guess in one object, so the renderer can print exactly what it used.

    Defaults are a deliberately ordinary coding task: a few files of context in, a patch out.
    They are round numbers because a round number reads as a stipulation and `7,431` reads as a
    measurement.
    """

    prompt: int = 8_000
    completion: int = 2_000
    #: None → mirror `completion` on aliases declared `thinking: true`, 0 elsewhere. Reasoning
    #: models bill hidden tokens nobody sees in the output; assuming zero of them is the single
    #: easiest way to under-quote a run by half.
    thinking: Optional[int] = None
    attempts: int = 1
    include_reviewer: bool = True

    def for_alias(self, thinking_capable: bool) -> dict:
        thinking = self.thinking
        if thinking is None:
            thinking = self.completion if thinking_capable else 0
        return {"prompt": self.prompt, "completion": self.completion, "thinking": thinking}


@dataclass(frozen=True)
class TaskEstimate:
    task_id: str
    kind: str
    predicate: str
    impl_alias: Optional[str]
    impl_usd: Optional[float]
    reviewer_alias: Optional[str]
    reviewer_usd: Optional[float]
    #: Routing or reviewer-eligibility failure on THIS row. Recorded rather than raised: an
    #: estimate that dies on row 40 because of one typo'd `[model:]` marker tells you less than
    #: one that prices 39 rows and names the typo.
    error: Optional[str] = None

    @property
    def total_usd(self) -> float:
        return (self.impl_usd or 0.0) + (self.reviewer_usd or 0.0)


@dataclass(frozen=True)
class RunEstimate:
    tasks_path: Path
    rows: tuple
    skipped_done: int
    #: Deferred (⏸) or blocked (⛔) rows — never dispatched, and distinct from "already
    #: done": a held row is unfinished work someone chose to skip, not work behind you.
    skipped_held: int
    unpriced_aliases: tuple
    stale_rows: tuple
    routing_mode: str
    budget_usd: Optional[float]
    prices: PricesStamp
    assumption: TokenAssumption

    @property
    def total_usd(self) -> float:
        return sum(r.total_usd for r in self.rows)


def _vendored_dkd(project_root: Path) -> SimpleNamespace:
    """Import the routing/pricing modules straight out of the vendored source tree.

    NOT out of the venv. The whole point of `--estimate` is to answer "what will this cost"
    before committing to the run, and requiring a two-minute pip install first would put the
    answer on the far side of the decision it informs. The modules reached here (`config`,
    `tasks`, `router`, `registry`, `telemetry.report`) are stdlib + pyyaml only; `dkd.cli` and
    `dkd.providers` are not, which is why they are imported one by one rather than via `dkd.cli`.
    """
    src = (project_root / VENDORED_SRC_REL).resolve()
    if not (src / "dkd" / "router.py").is_file():
        raise EstimateUnavailable(
            f"no vendored dkd runtime at {VENDORED_SRC_REL} — "
            "run `dkify upgrade --distributor on` first"
        )

    try:
        return _import_dkd(src, ("config", "tasks", "router", "registry", "report"))
    except ImportError as e:  # a half-vendored or newer-python-only tree
        raise EstimateUnavailable(f"vendored dkd runtime is not importable: {e}") from e


#: `short name -> module` for `_import_dkd`.
_DKD_MODULES = {
    "config": "dkd.config",
    "tasks": "dkd.tasks",
    "router": "dkd.router",
    "registry": "dkd.registry",
    "report": "dkd.telemetry.report",
}


def _dkd_loaded() -> dict:
    return {n: m for n, m in sys.modules.items() if n == "dkd" or n.startswith("dkd.")}


def _from_tree(module, src: Path) -> bool:
    """Whether `module` was loaded from the source tree at `src`."""
    file = getattr(module, "__file__", None)
    return bool(file) and Path(file).resolve().is_relative_to(src)


def _import_dkd(src: Path, names: tuple[str, ...]) -> SimpleNamespace:
    """Import stdlib+pyyaml-only `dkd` modules from the source tree at `src`.

    ALL OR NOTHING. On success every `dkd*` module in `sys.modules` comes from `src`, and
    `src` is first on `sys.path`. On ANY failure — a missing tree, a SyntaxError, a module
    that resolved somewhere else — `sys.modules`' `dkd*` entries and `sys.path` are put
    back exactly as they were, and the error propagates. A failed attempt that left a
    half-imported `dkd` behind would be what the next `import dkd.config` in the process
    got: a fallback, a later command in a long-lived host, or the next test in a worker.
    """
    src = src.resolve()
    saved_modules, saved_path = _dkd_loaded(), list(sys.path)
    try:
        if not (src / "dkd" / "__init__.py").is_file():
            raise ImportError(f"no dkd package under {src}")
        # A `dkd*` module left in sys.modules from another tree would be imported again
        # regardless of sys.path, and would estimate THIS project with THAT project's
        # router. One CLI invocation never hits it; a test session or any long-lived
        # host does. Per module, not just the package: a stale `dkd.x` under a matching
        # `dkd` is the same mistake one level down.
        for name, module in _dkd_loaded().items():
            if not _from_tree(module, src):
                del sys.modules[name]

        # FRONT of sys.path, even if it is already further back, so no other tree on the
        # path can answer first.
        while str(src) in sys.path:
            sys.path.remove(str(src))
        sys.path.insert(0, str(src))
        from importlib import import_module

        loaded = SimpleNamespace(**{name: import_module(_DKD_MODULES[name]) for name in names})
        stray = [n for n, m in _dkd_loaded().items() if not _from_tree(m, src)]
        if stray:
            raise ImportError(f"{', '.join(sorted(stray))} did not load from {src}")
        return loaded
    except BaseException:
        for name in _dkd_loaded():
            del sys.modules[name]
        sys.modules.update(saved_modules)
        sys.path[:] = saved_path
        raise


def dkd_config_modules(project_root: Path) -> SimpleNamespace:
    """`dkd.config`, `dkd.registry` and `dkd.tasks`: the project's vendored copy when it has
    one, else the copy this dkify ships.

    The loader `dkd` itself runs (`DistributorConfig.from_dict`) is THE schema for
    `distributor.yaml`; `dkify config set/validate` call it rather than restate it. The
    vendored copy wins because it is the one that will read the file at run time; the packaged
    one covers a project whose vendored tree is missing, so validation never silently skips.

    A vendored tree that fails to import FOR ANY REASON (a SyntaxError, a half-copied
    package, a module an older dkd never had) falls back to the packaged copy, and the
    returned namespace carries a one-line `note` saying so. Whatever the packaged import
    raises propagates; the caller turns it into a reported failure.
    """
    names = ("config", "registry", "tasks")
    vendored = (project_root / VENDORED_SRC_REL).resolve()
    note = None
    if (vendored / "dkd" / "config.py").is_file():
        try:
            return _import_dkd(vendored, names)
        except Exception as exc:  # noqa: BLE001 — any broken vendored tree falls back
            # `_import_dkd` has already put sys.modules and sys.path back as they were.
            note = (
                f"the vendored dkd in {VENDORED_SRC_REL} does not import "
                f"({type(exc).__name__}: {exc}); checked with the packaged copy dkify ships instead"
            )
    from dkify.scaffold.init import SCAFFOLD_DISTRIBUTOR_DIR, _find_templates_dir

    packaged = (_find_templates_dir() / SCAFFOLD_DISTRIBUTOR_DIR / "src").resolve()
    modules = _import_dkd(packaged, names)
    modules.note = note
    return modules


def _resolve_tasks_file(
    project_root: Path, feature: Optional[str], tasks_file: Optional[Path]
) -> tuple[Path, str]:
    """Locate the tasks.md to price. Mirrors `dkd.cli._find_tasks_file`, including its refusal
    to guess between two features — pricing the wrong feature's run is worse than an error."""
    if tasks_file:
        path = tasks_file if tasks_file.is_absolute() else project_root / tasks_file
        if not path.is_file():
            raise EstimateUnavailable(f"no tasks file at {path}")
        return path, path.parent.name
    specs = project_root / ".dk" / "specs"
    if feature:
        path = specs / feature / "tasks.md"
        if not path.is_file():
            raise EstimateUnavailable(f"no tasks.md at {path}")
        return path, feature
    candidates = sorted(specs.glob("*/tasks.md"))
    if not candidates:
        raise EstimateUnavailable(f"no tasks.md found under {specs}/*/")
    if len(candidates) > 1:
        names = ", ".join(c.parent.name for c in candidates)
        raise EstimateUnavailable(
            f"multiple features found ({names}); pass --feature to pick one"
        )
    return candidates[0], candidates[0].parent.name


def estimate_run(
    project_root: Path,
    *,
    feature: Optional[str] = None,
    tasks_file: Optional[Path] = None,
    assumption: Optional[TokenAssumption] = None,
    model: Optional[str] = None,
) -> RunEstimate:
    """Price a `tasks.md` row by row through the real router and the real price table.

    Skips rows already marked done, exactly as `dkd.agent.scheduler.plan_waves` does — the
    estimate must describe the run you would actually get, not the one you would have got had
    you started from scratch.

    `model`, when given, prices the FORCED plan `dkd run --force-model` would produce:
    every task's alias is overridden, including one carrying an explicit `[model:...]`
    marker — the same override `dkd.cli._replace_marker` applies before routing, done here
    without importing `dkd.cli` (which pulls in typer/openai; `_vendored_dkd` is stdlib +
    pyyaml only, deliberately, so `--estimate` needs no venv). An unknown alias is reported
    the same way every other estimate-breaking config problem is, via `EstimateUnavailable`.
    """
    assumption = assumption or TokenAssumption()
    dkd = _vendored_dkd(project_root)
    block = distributor_config(project_root)

    config_file = project_root / block["config_path"]
    if not config_file.is_file():
        raise EstimateUnavailable(f"no distributor config at {block['config_path']}")
    try:
        config = dkd.config.DistributorConfig.load(config_file)
    except (dkd.registry.RegistryError, yaml.YAMLError) as e:
        raise EstimateUnavailable(f"{block['config_path']}: {e}") from e

    if model:
        try:
            model = config.registry.get(model).alias
        except dkd.registry.RegistryError as e:
            raise EstimateFlagError(f"--force-model: {e}") from e

    tasks_path, resolved_feature = _resolve_tasks_file(project_root, feature, tasks_file)
    try:
        tasks = dkd.tasks.load_tasks_md(tasks_path, feature=resolved_feature)
    except dkd.tasks.TasksParseError as e:
        raise EstimateUnavailable(f"{tasks_path}: {e}") from e
    if model:
        tasks = [replace(t, model_marker=model) for t in tasks]

    prices_file = prices_path(project_root)
    prices = dkd.report.load_prices(prices_file) if prices_file else {}

    rows: list[TaskEstimate] = []
    unpriced: list[str] = []
    stale: list[str] = []
    skipped_done = 0
    skipped_held = 0

    def _price(alias: str) -> Optional[float]:
        """Cost of one call to `alias` under the assumption, or None when it has no price row."""
        row = prices.get(alias)
        if row is None:
            if alias not in unpriced:
                unpriced.append(alias)
            return None
        try:
            thinking_capable = bool(config.registry.get(alias).thinking)
        except dkd.registry.RegistryError:
            thinking_capable = False
        cost, is_stale = dkd.report.estimate_cost(
            assumption.for_alias(thinking_capable), row
        )
        if is_stale and alias not in stale:
            stale.append(alias)
        return None if cost is None else cost * assumption.attempts

    for task in tasks:
        # Held (⏸ deferred / ⛔ blocked) first: a held row's `.done` is always False by
        # construction, but checking held first keeps the two buckets from drifting apart
        # if that ever stops being true.
        if getattr(task, "held", False):
            skipped_held += 1
            continue
        if task.done:
            skipped_done += 1
            continue
        try:
            decision = dkd.router.resolve_for_project(task, config, project_root)
        except dkd.registry.RegistryError as e:
            # Unknown alias in a `[model:...]` marker. Priced as zero and named in the table.
            rows.append(
                TaskEstimate(task.task_id, task.kind, "marker", None, None, None, None, str(e))
            )
            continue

        reviewer_alias: Optional[str] = None
        reviewer_usd: Optional[float] = None
        error: Optional[str] = None
        if assumption.include_reviewer:
            try:
                reviewer = dkd.router.resolve_reviewer(task, decision, config)
                reviewer_alias = reviewer.alias
                reviewer_usd = _price(reviewer_alias)
            except dkd.registry.RegistryError as e:
                # [FAMLY] or a missing reviewer route. The real run would REFUSE this task, so
                # pricing a review here would invent spend on a call that cannot happen.
                error = str(e)

        rows.append(
            TaskEstimate(
                task_id=task.task_id,
                kind=task.kind,
                predicate=decision.predicate,
                impl_alias=decision.alias,
                impl_usd=_price(decision.alias),
                reviewer_alias=reviewer_alias,
                reviewer_usd=reviewer_usd,
                error=error,
            )
        )

    return RunEstimate(
        tasks_path=tasks_path,
        rows=tuple(rows),
        skipped_done=skipped_done,
        skipped_held=skipped_held,
        unpriced_aliases=tuple(unpriced),
        stale_rows=tuple(stale),
        routing_mode=config.routing.mode,
        budget_usd=config.policy.budget_usd_per_run,
        prices=prices_stamp(project_root),
        assumption=assumption,
    )


def _fmt_usd(value: Optional[float]) -> str:
    return "—" if value is None else f"${value:,.4f}"


def render_estimate(estimate: RunEstimate, project_root: Path) -> None:
    """Print the estimate, then everything it cannot know, in that order."""
    a = estimate.assumption
    try:
        where = estimate.tasks_path.relative_to(project_root)
    except ValueError:
        where = estimate.tasks_path

    table = Table(title=f"Estimated cost — {where}", show_lines=False)
    table.add_column("Task", style="bold")
    table.add_column("Kind")
    table.add_column("Implementer")
    table.add_column("Reviewer")
    table.add_column("Est. USD", justify="right")
    for row in estimate.rows:
        if row.impl_alias is None:
            reviewer = "[dim]—[/dim]"
        elif row.reviewer_alias:
            reviewer = row.reviewer_alias
        elif row.error:
            # The full message goes below the table. Inlining it reflows every column to
            # accommodate a paragraph and the costs stop being readable at a glance.
            reviewer = "[red]blocked[/red]"
        else:
            reviewer = "[dim]none[/dim]"
        table.add_row(
            row.task_id,
            row.kind,
            row.impl_alias or "[red]unroutable[/red]",
            reviewer,
            _fmt_usd(row.total_usd),
        )
    console.print(table)

    # Held rows are unfinished work someone chose to skip, not work already behind you —
    # folding them into "already done" hid the deferral from the estimate's own summary
    # line, so a run could look smaller than the outstanding work actually is.
    skip_parts = []
    if estimate.skipped_done:
        skip_parts.append(f"{estimate.skipped_done} already done")
    if estimate.skipped_held:
        skip_parts.append(f"{estimate.skipped_held} held (deferred/blocked)")
    skip_note = f", {', '.join(skip_parts)} and skipped" if skip_parts else ""
    console.print(f"[bold]Estimated total: {_fmt_usd(estimate.total_usd)}[/bold] "
                  f"over {len(estimate.rows)} task(s)" + skip_note)
    if estimate.budget_usd is not None:
        verdict = (
            "[green]within[/green]" if estimate.total_usd <= estimate.budget_usd
            else "[red]OVER[/red]"
        )
        console.print(
            f"policy.budget_usd_per_run = ${estimate.budget_usd:,.2f} → estimate is {verdict}"
        )

    blocked = [r for r in estimate.rows if r.error]
    if blocked:
        console.print(
            "\n[bold red]These rows would not execute as configured[/bold red] "
            "(their cost is understated — the blocked call is not priced):"
        )
        for row in blocked:
            console.print(f"  [red]{row.task_id}[/red]  {row.error}")

    # The honesty block. Every line here is a thing the number above does not know.
    console.print("\n[bold]This is an estimate, not a measurement:[/bold]")
    lines = [
        f"token counts are ASSUMED, not counted: {a.prompt:,} prompt + {a.completion:,} "
        f"completion per model call",
        (
            f"thinking-capable aliases are assumed to add {a.completion:,} reasoning tokens "
            "per call"
            if a.thinking is None
            else f"{a.thinking:,} thinking tokens per call (--thinking-tokens)"
        ),
        (
            f"one implementer call + one reviewer call per task, ×{a.attempts} attempt(s)"
            if a.include_reviewer
            else f"one implementer call per task, ×{a.attempts} attempt(s); reviewer excluded"
        ),
        "a real run takes SEVERAL tool-use turns per task and may escalate to a pricier "
        "alias on failure — treat this as a floor, not a ceiling",
    ]
    if estimate.routing_mode != "static":
        lines.append(
            f"routing.mode is {estimate.routing_mode!r}: the live run consults the telemetry "
            "leaderboard and may pick a different alias than shown here"
        )
    if estimate.unpriced_aliases:
        lines.append(
            "no price row (counted as $0): " + ", ".join(estimate.unpriced_aliases)
        )
    if estimate.stale_rows:
        lines.append(
            "price rows last verified >30 days ago: " + ", ".join(estimate.stale_rows)
        )
    note = prices_staleness_note(project_root)
    if note:
        lines.append(f"{note}; run `dkify distributor sync-models`")
    elif estimate.prices.when:
        lines.append(
            f"prices {'synced' if estimate.prices.source == 'last_synced' else 'hand-verified'} "
            f"{estimate.prices.when.isoformat()} ({estimate.prices.age_days} days ago)"
        )
    for line in lines:
        console.print(f"  [dim]·[/dim] {line}")


# ---------- commands ----------


@distributor_app.command("enable")
def cmd_enable(
    session_start_hook: bool = typer.Option(
        True,
        "--session-start-hook/--no-session-start-hook",
        help="Inject SessionStart hook into Claude settings on next upgrade.",
    ),
):
    """Set distributor.mode=on in .dk/config.yaml."""
    project_root = Path.cwd()
    if not _config_path(project_root).exists():
        console.print("[red].dk/config.yaml not found. Run dkify init first.[/red]")
        raise typer.Exit(1)
    set_distributor_config(
        project_root,
        mode="on",
        session_start_hook=session_start_hook,
    )
    console.print("[green]distributor: on[/green]")


@distributor_app.command("disable")
def cmd_disable():
    """Set distributor.mode=off (preserves config files)."""
    project_root = Path.cwd()
    if not _config_path(project_root).exists():
        console.print("[red].dk/config.yaml not found.[/red]")
        raise typer.Exit(1)
    set_distributor_config(project_root, mode="off", session_start_hook=False)
    console.print("[yellow]distributor: off[/yellow]")


@distributor_app.command("status")
def cmd_status(
    brief: bool = typer.Option(False, "--brief", help="One-line digest (for SessionStart)."),
):
    """Show distributor configuration and runtime status."""
    project_root = Path.cwd()
    block = distributor_config(project_root)
    mode = block.get("mode", "off")

    if mode == "off":
        if not brief:
            console.print("[yellow]distributor: off[/yellow]")
        return

    providers = configured_providers(project_root)
    aliases = configured_aliases(project_root)
    missing = missing_env_vars(project_root)
    binary = _dkd_binary(project_root)

    stamp = prices_stamp(project_root)

    if brief:
        bits = [f"distributor: on ({len(aliases)} aliases, {len(providers)} providers)"]
        if missing:
            bits.append(f"missing env: {', '.join(missing)}")
        if not binary:
            bits.append("venv not bootstrapped")
        if stamp.stale:
            # Only when stale: the SessionStart line is read every session, and a freshness
            # number that is fine is noise that trains people to skip the line.
            bits.append(f"prices {stamp.age_days}d old")
        console.print(" · ".join(bits))
        return

    table = Table(title="Distributor", show_lines=False)
    table.add_column("Property", style="bold")
    table.add_column("Value")
    table.add_row("Mode", mode)
    table.add_row("Providers", ", ".join(providers) or "(none)")
    table.add_row("Aliases", str(len(aliases)))
    table.add_row("Config", block["config_path"])
    table.add_row("Venv", str(binary) if binary else "[red]not bootstrapped[/red]")
    table.add_row(
        "Missing env vars",
        ", ".join(missing) if missing else "[green]all set[/green]",
    )
    table.add_row("Prices", _prices_cell(stamp))
    console.print(table)
    if not binary:
        console.print(
            f"[dim]bootstrap with[/dim] bash {BOOTSTRAP_SCRIPT_REL} "
            "[dim]or[/dim] dkify distributor run --bootstrap"
        )


def _prices_cell(stamp: PricesStamp) -> str:
    """The one-cell rendering of price freshness. Names the SOURCE, because "hand-verified" and
    "synced" are different levels of trust and the operator should not have to guess which."""
    if stamp.when is None:
        return "[yellow]never synced[/yellow]"
    origin = "synced" if stamp.source == "last_synced" else "hand-verified"
    body = f"{origin} {stamp.when.isoformat()} ({stamp.age_days}d ago)"
    if stamp.stale:
        return f"[red]{body} — stale[/red]"
    return body


@distributor_app.command("check")
def cmd_check():
    """Validate distributor configuration and runtime."""
    project_root = Path.cwd()
    block = distributor_config(project_root)
    issues: list[str] = []

    if block.get("mode") == "off":
        console.print("[dim]distributor mode is off — skipping checks[/dim]")
        return

    config_path = project_root / block["config_path"]
    if not config_path.exists():
        issues.append(f"missing {block['config_path']}")
    else:
        try:
            data = yaml.safe_load(config_path.read_text()) or {}
            if not data.get("providers"):
                issues.append(f"{block['config_path']}: no providers configured")
            if not _roster(project_root):
                issues.append(f"{block['config_path']}: no models configured "
                              "(map a lane's `dkd` column in .dk/models.yaml)")
        except yaml.YAMLError as e:
            issues.append(f"{block['config_path']}: invalid YAML ({e})")

    venv_path = project_root / block["venv_path"]
    if not venv_path.exists():
        issues.append(f"venv not bootstrapped at {block['venv_path']}")

    for env_var in missing_env_vars(project_root):
        issues.append(f"env var unset: {env_var}")

    note = prices_staleness_note(project_root)
    if note:
        issues.append(f"{note} — run `dkify distributor sync-models`")

    if issues:
        console.print("[yellow]distributor warnings:[/yellow]")
        for issue in issues:
            console.print(f"  · {issue}")
        # Non-fatal — exit 0, mirrors mesh check semantics
        return

    console.print("[green]distributor: healthy[/green]")


@distributor_app.command("route")
def cmd_route(
    task: str = typer.Option(..., "--task", "-t", help="Task description or [model:..] marker text."),
    bootstrap: Optional[bool] = _BOOTSTRAP_OPTION,
):
    """Resolve which model would execute a task (no execution)."""
    raise typer.Exit(_passthrough(["route", task], bootstrap=bootstrap))


@distributor_app.command("allocate")
def cmd_allocate(
    feature: Optional[str] = typer.Option(None, "--feature", "-f", help="Feature directory under .dk/specs/"),
    tasks_file: Optional[Path] = typer.Option(None, "--tasks", help="Path to tasks.md (overrides --feature)"),
    bootstrap: Optional[bool] = _BOOTSTRAP_OPTION,
):
    """Auto-fill [model:..] markers across a tasks.md."""
    args = ["allocate"]
    if feature:
        args.append(feature)
    if tasks_file:
        args.extend(["--tasks", str(tasks_file)])
    raise typer.Exit(_passthrough(args, bootstrap=bootstrap))


def vendored_dkd_is_stale(project_root: Path) -> bool:
    """Whether the project's vendored dkd source differs from the copy this dkify ships.

    The dkify ENGINE plans the graph and the vendored dkd parses tasks.md; an engine newer
    than the vendored copy can plan rows that copy never reads (#300). Only `src/` is
    compared — the code that runs — and byte-for-byte, as `dkify upgrade` does. A project
    with no vendored dkd, or a dkify with no template, is not stale.
    """
    from dkify.packs import _tree_differs
    from dkify.scaffold.init import SCAFFOLD_DISTRIBUTOR_DIR, _find_templates_dir

    vendored = project_root / VENDORED_SRC_REL
    shipped = _find_templates_dir() / SCAFFOLD_DISTRIBUTOR_DIR / "src"
    if not vendored.is_dir() or not shipped.is_dir():
        return False
    return _tree_differs(shipped, vendored)


@distributor_app.command("run")
def cmd_run(
    task_id: Optional[str] = typer.Option(None, "--task", "-t", help="Single task ID (e.g. T0042)"),
    feature: Optional[str] = typer.Option(None, "--feature", "-f", help="Feature directory under .dk/specs/"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print the plan without executing."),
    estimate: bool = typer.Option(
        False, "--estimate", help="Price the run through the router before spending anything."
    ),
    tasks_file: Optional[Path] = typer.Option(
        None, "--tasks", help="Path to tasks.md (--estimate only)."
    ),
    prompt_tokens: int = typer.Option(
        TokenAssumption.prompt, "--prompt-tokens", help="Assumed prompt tokens per call."
    ),
    completion_tokens: int = typer.Option(
        TokenAssumption.completion,
        "--completion-tokens",
        help="Assumed completion tokens per call.",
    ),
    thinking_tokens: Optional[int] = typer.Option(
        None,
        "--thinking-tokens",
        help="Assumed reasoning tokens per call (default: mirror completion on thinking models).",
    ),
    attempts: int = typer.Option(
        1, "--attempts", help="Assumed attempts per task; escalation retries multiply cost."
    ),
    reviewer: bool = typer.Option(
        True, "--reviewer/--no-reviewer", help="Include the reviewer pass in the estimate."
    ),
    plan_first: bool = typer.Option(
        False, "--plan-first", help="Premium planner assigns [model:] then workers run."
    ),
    parallel: Optional[int] = typer.Option(
        None,
        "--parallel",
        min=1,
        help="Max tasks in flight per wave with --feature (capped by policy.max_parallel).",
    ),
    force_model: Optional[str] = typer.Option(None, "--force-model", help=FORCE_HELP),
    escalate_to: Optional[str] = typer.Option(None, "--escalate-to", help=ESCALATE_TO_HELP),
    no_escalate: bool = typer.Option(False, "--no-escalate", help=NO_ESCALATE_HELP),
    model: Optional[str] = typer.Option(None, "--model", help=MODEL_HELP, hidden=True),
    no_commit: bool = typer.Option(
        False, "--no-commit", help="Leave green work uncommitted in the tree."
    ),
    allow_dirty: bool = typer.Option(
        False, "--allow-dirty", help="Run even when the working tree has uncommitted changes."
    ),
    allow_self_review: bool = typer.Option(
        False,
        "--allow-self-review",
        help="Let a reviewer share the implementer's model family.",
    ),
    bootstrap: Optional[bool] = _BOOTSTRAP_OPTION,
):
    """Dispatch a task or feature through the router."""
    project_root = Path.cwd()
    # #414: the flags go to dkd as given; dkd validates the combination, prints the
    # override and deprecation warnings, and pins or escalates. `--estimate` prices the
    # forced plan when a lane is forced.
    forced = force_model or model
    # The same contradictions dkd refuses, refused here too — before `--estimate` answers
    # in-process and never reaches dkd.
    from dkify.model_flags import contradiction

    problem = contradiction(force_model=force_model, model=model, escalate_to=escalate_to,
                            no_escalate=no_escalate)
    if problem:
        console.print(f"[red]error:[/red] {problem}")
        raise typer.Exit(2)
    if estimate:
        # Handled entirely in-process: no venv, no network, no spend. `--task` is ignored on
        # purpose — pricing a single row is `route`'s job, and silently pricing the whole
        # feature when someone asked for one task would be the wrong number.
        #
        # M6: `--parallel` and `--model` used to be silently dropped here. `--parallel`
        # cannot change what a run costs (it changes wall-clock, not spend), so it is
        # accepted and noted rather than rejected. `--model` DOES change the price, and
        # `estimate_run` can price the forced plan, so it is passed through rather than
        # ignored or refused.
        if parallel is not None:
            console.print("[dim]--parallel does not affect the estimate[/dim]")
        if model:
            # On a real run dkd prints this; the estimate never reaches dkd.
            console.print("[yellow]warning:[/yellow] --model is deprecated and will be "
                          "removed: use --force-model (the same behaviour — every task on "
                          "that lane, pinned).")
        try:
            result = estimate_run(
                project_root,
                feature=feature,
                tasks_file=tasks_file,
                model=forced,
                assumption=TokenAssumption(
                    prompt=prompt_tokens,
                    completion=completion_tokens,
                    thinking=thinking_tokens,
                    attempts=attempts,
                    include_reviewer=reviewer,
                ),
            )
        except EstimateUnavailable as e:
            console.print(f"[red]cannot estimate:[/red] {e}")
            raise typer.Exit(2 if isinstance(e, EstimateFlagError) else 1) from e
        render_estimate(result, project_root)
        raise typer.Exit(0)

    if tasks_file:
        console.print("[red]--tasks is only supported with --estimate.[/red] Use --feature.")
        raise typer.Exit(2)

    args = ["run"]
    if task_id:
        args.append(task_id)
    if feature:
        args.extend(["--feature", feature])
    if dry_run:
        args.append("--dry-run")
    if plan_first:
        args.append("--plan-first")
    if parallel is not None:
        args.extend(["--parallel", str(parallel)])
    if force_model:
        args.extend(["--force-model", force_model])
    if model:
        args.extend(["--model", model])  # deprecated: dkd says so
    if escalate_to:
        args.extend(["--escalate-to", escalate_to])
    if no_escalate:
        args.append("--no-escalate")
    if no_commit:
        args.append("--no-commit")
    if allow_dirty:
        args.append("--allow-dirty")
    if allow_self_review:
        args.append("--allow-self-review")
    if vendored_dkd_is_stale(Path.cwd()):
        console.print(
            "[yellow]warning:[/yellow] the vendored dkd (.dk/distributor/src) differs from "
            "the copy this dkify ships. An older dkd can fail on rows this engine plans — "
            "run `dkify upgrade` to update it."
        )
    raise typer.Exit(_passthrough(args, bootstrap=bootstrap))


@distributor_app.command("report")
def cmd_report(bootstrap: Optional[bool] = _BOOTSTRAP_OPTION):
    """Show telemetry leaderboard and recent run cost summary."""
    raise typer.Exit(_passthrough(["report"], bootstrap=bootstrap))


@distributor_app.command("sync-models")
def cmd_sync_models(
    json_out: bool = typer.Option(False, "--json", help="Emit JSON for tooling."),
    bootstrap: Optional[bool] = _BOOTSTRAP_OPTION,
):
    """Probe each provider's /v1/models endpoint and report alias coverage."""
    args = ["list-models"]
    if json_out:
        args.append("--json")
    project_root = Path.cwd()
    code = _passthrough(args, bootstrap=bootstrap)
    if code == 0:
        # Stamp only on success. A sync that failed against one provider leaves the table no
        # fresher than it was, and a stamp is a claim that somebody looked.
        stamped = stamp_prices_synced(project_root)
        if stamped and not json_out:
            # Silent under --json: that stream is parsed by tooling.
            console.print(f"[dim]stamped last_synced in {stamped.name}[/dim]")
    raise typer.Exit(code)


@distributor_app.command("drift")
def cmd_drift(
    json_out: bool = typer.Option(False, "--json", help="Emit JSON for tooling."),
):
    """Check configured models against the provider catalogue.

    `sync-models` answers "has anyone looked recently" by stamping `_meta.last_synced`.
    This answers the question after it: is what they wrote still true. Three kinds of
    answer — an id the provider has retired (a run fails after you have already paid for
    the agent invocation), a price that disagrees with the live rate, and a dated pin
    with a later sibling.

    Network, on purpose and only here. `doctor` and `check` promise not to reach out.
    """
    import json as _json
    import urllib.request

    import yaml as _yaml

    from dkify.catalogue import compare

    project_root = Path.cwd()
    dist_path = project_root / ".dk" / "distributor.yaml"
    models_path = project_root / ".dk" / "models.yaml"
    if not dist_path.is_file() and not models_path.is_file():
        console.print("[dim]no .dk/distributor.yaml or .dk/models.yaml to check[/dim]")
        raise typer.Exit(0)

    configured: dict[str, str] = {}
    if dist_path.is_file() or models_path.is_file():
        # dkd's registry: each lane's `dkd` column, then distributor.yaml extras (#414).
        models = _roster(project_root)
        configured.update({
            alias: body["id"] for alias, body in models.items()
            if isinstance(body, dict) and body.get("provider") == "openrouter" and body.get("id")
        })
    # Agent aliases reach OpenRouter too, through a goose provider/model mapping.
    if models_path.is_file():
        agent_models = (_registered(".dk/models.yaml", project_root) or {}).get("models") or {}
        for alias, body in agent_models.items():
            goose = (body or {}).get("goose") if isinstance(body, dict) else None
            if isinstance(goose, dict) and goose.get("provider") == "openrouter" and goose.get("model"):
                configured[f"{alias} (goose)"] = goose["model"]

    if not configured:
        console.print("[dim]no OpenRouter-backed models configured[/dim]")
        raise typer.Exit(0)

    prices_file = prices_path(project_root)
    # Found by reading, not by the gate: `prices_path()` returns the path, and a
    # path a function returns is one the scan cannot follow. Noted in the gate's
    # own docstring as a known limit rather than left as a silent gap.
    prices = _registered(".dk/prices.yaml", project_root) if prices_file and prices_file.is_file() else {}
    prices = {k: v for k, v in (prices or {}).items() if isinstance(v, dict) and k != "_meta"}

    try:
        with urllib.request.urlopen("https://openrouter.ai/api/v1/models", timeout=30) as response:
            catalogue = {m["id"]: m for m in _json.loads(response.read())["data"]}
    except Exception as exc:  # noqa: BLE001 — any failure here is "could not check"
        console.print(f"[yellow]could not fetch the OpenRouter catalogue: {exc}[/yellow]")
        raise typer.Exit(2) from exc

    drifts = compare(configured, catalogue, prices)
    if json_out:
        emit_json(_json.dumps([d.__dict__ for d in drifts]))
    elif not drifts:
        console.print(f"[green]{len(configured)} model(s) match the catalogue[/green]")
    else:
        for drift in drifts:
            style = {"retired": "red", "price": "yellow", "newer": "cyan"}[drift.kind]
            console.print(f"[{style}]{drift.kind:<8}[/{style}] {drift.alias} [dim]({drift.model_id})[/dim]")
            console.print(f"         [dim]{drift.detail}[/dim]")
    raise typer.Exit(1 if any(d.kind == "retired" for d in drifts) else 0)


@distributor_app.command("prune-telemetry")
def cmd_prune_telemetry(
    keep_days: int = typer.Option(30, "--keep-days", help="Keep run records newer than N days."),
):
    """Delete telemetry run records older than --keep-days."""
    project_root = Path.cwd()
    block = distributor_config(project_root)
    runs_dir = project_root / block["telemetry_dir"] / "runs"
    if not runs_dir.exists():
        console.print(f"[dim]no telemetry dir at {runs_dir.relative_to(project_root)}[/dim]")
        return
    import time

    cutoff = time.time() - (keep_days * 86400)
    pruned = 0
    for entry in runs_dir.iterdir():
        if entry.is_file() and entry.stat().st_mtime < cutoff:
            entry.unlink()
            pruned += 1
    console.print(f"[green]pruned {pruned} run records older than {keep_days} days[/green]")
