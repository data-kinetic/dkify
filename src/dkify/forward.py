"""Auto-forward (#916): a machine moves to the newest build on its channel by itself, at most once a day,
through the one reviewed upgrade path, and only when nothing is in the way.

`dkify upgrade --status` prints the decision as one line — `auto-forward: on; next check at …; last applied …;
rolled back … (reason)` — and `dkify upgrade --auto` is the once-a-day check itself, which the session start
(`dkify hook brief`, detached, under `spawn_lock`) or a scheduled job runs. It never prompts and applies at most
one build a day.

Three things stop it, and each is something a person can read instead of guess:
- the machine opted out (`upgrade.auto = false`) or the repo did (`[dkify] hold = "<reason>"`);
- a row is open here — a `task begin` no verify closed, a `task verify` running, a swarm run not merged;
- a check already ran today: the stamp `~/.dk/auto-forward.json` is the gate, and it is written before the
  attempt, so a failed check is not retried until tomorrow.

The new build proves itself before it counts: `--version` runs and `doctor` reports no error (a warning is not
a reason to roll back). When it does not, the run's own recovery command rolls the build back and the stamp
says why.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dkify import paths

STAMP = "auto-forward.json"
SCHEMA = "dk.auto-forward.v1"
DAY = timedelta(days=1)
APPLY_TIMEOUT_S = 1800
SWARM_CLOSED = ("merged", "aborted")
FAILURES = (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError)


# ----------------------------------------------------------------------------- the stamp

def stamp_path(home: Path | None = None) -> Path:
    return (home or paths.dk_home()) / STAMP


def read_stamp(home: Path | None = None) -> dict:
    """What the last check recorded. A stamp of another shape is no stamp: the next check is due."""
    try:
        document = json.loads(stamp_path(home).read_text())
    except (OSError, ValueError):
        return {}
    return document if isinstance(document, dict) and document.get("schema") == SCHEMA else {}


def write_stamp(document: dict, home: Path | None = None) -> None:
    from dkify import runlog

    runlog.write_json(stamp_path(home), {**document, "schema": SCHEMA})


def _iso(when: datetime) -> str:
    return when.astimezone(timezone.utc).isoformat(timespec="seconds")


def _when(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def next_check(stamp: dict) -> datetime | None:
    """The first moment after the last check that a new one is allowed: a day later, or None before one ran."""
    checked = _when(stamp.get("checked_at"))
    return checked + DAY if checked else None


def _next_text(stamp: dict) -> str:
    when = next_check(stamp)
    return f"next check at {_iso(when)}" if when else "next check: now"


# ----------------------------------------------------------------------------- the decision

def settings(project: Path | None) -> dict:
    """The two keys this policy reads and the layer that set each: `upgrade.auto` (the machine) and
    `dkify.hold` (this repo). A value of the wrong type is refused by name, never guessed past."""
    from dkify import config

    cfg, origin = config.load(project)
    return {"auto": config.choice(cfg, "upgrade.auto", True), "auto_layer": origin.get("upgrade.auto", "packaged"),
            "hold": config.choice(cfg, "dkify.hold", ""), "hold_layer": origin.get("dkify.hold", "packaged")}


def registered() -> list[Path]:
    """`$DKIFY_HOME/projects.txt`, the registry `dkify init` writes. Read here rather than through `scaffold`:
    the session-start hook asks the same question and cannot afford a 22 ms import for one line per project."""
    try:
        lines = (paths.dk_home() / "projects.txt").read_text().splitlines()
        return [Path(line) for line in dict.fromkeys(lines) if line.strip()]
    except (OSError, ValueError):
        return []


def roots(project: Path | None) -> list[Path]:
    """Every tree this machine could have a row open in: the one the command runs in, and the registry's."""
    found: list[Path] = []
    for candidate in ([project] if project is not None else []) + registered():
        try:
            name = Path(candidate).resolve()
        except OSError:
            continue
        if name not in found and name.is_dir():
            found.append(name)
    return found


def current_dir(root: Path) -> Path:
    """Where `task begin` leaves its pointer and `task verify` its marker: the directory `task wait` reads."""
    return root / ".dk" / "runs" / "current"


def pointers(root: Path) -> dict[str, dict]:
    """The open `task begin` pointers (`<T>.json`). One nobody can read still blocks: evidence that cannot be
    read is not evidence that nothing is open (the policy's rule, and what `upgrade` treats as active work)."""
    found: dict[str, dict] = {}
    for path in sorted(current_dir(root).glob("T*.json")):
        try:
            pointer = json.loads(path.read_text())
        except ValueError:
            pointer = {}
        found[path.stem] = pointer if isinstance(pointer, dict) else {}
    return found


def open_work(project: Path | None) -> list[dict]:
    """The rows open on this machine: a `task begin` no verify closed, a `task verify` running, a swarm run
    not merged. A tree whose row evidence cannot be read is named, never ignored: a row may be open in it."""
    found: list[dict] = []
    for root in roots(project):
        current = current_dir(root)
        try:
            open_rows = pointers(root)
        except OSError:
            found.append({"root": str(root)})
            continue
        for task, row in sorted(open_rows.items()):
            found.append({"root": str(root), "task": task, "feature": row.get("feature")})
        for mark in sorted(current.glob("T*.verifying")) if current.is_dir() else []:
            if not any(item.get("root") == str(root) and item.get("task") == mark.stem for item in found):
                found.append({"root": str(root), "task": mark.stem})
        for manifest in sorted((root / ".dk" / "runs").glob("*/swarm.json")):
            try:
                row = json.loads(manifest.read_text())
            except (OSError, ValueError):
                row = None
            if not isinstance(row, dict) or row.get("status") not in SWARM_CLOSED:
                found.append({"root": str(root), "swarm": manifest.parent.name})
    return found


def decision(project: Path | None) -> dict:
    """What the policy says right now: off, held, open, due or wait, with what the status line prints."""
    from dkify import config

    stamp, now = read_stamp(), _now()
    checked = _when(stamp.get("checked_at"))
    due = checked is None or now - checked >= DAY
    entry = {"status": "due", "due": due, "checked_at": stamp.get("checked_at"),
             "next_check": _iso(checked + DAY) if checked and not due else None,
             "applied": stamp.get("applied"), "rolled_back": stamp.get("rolled_back"),
             "last_error": stamp.get("last_error"), "target": stamp.get("target"), "open": [],
             "auto": True, "auto_layer": "packaged", "hold": "", "hold_layer": "packaged", "stamp": stamp}
    try:
        entry.update(settings(project))
    except config.ConfigError as exc:
        entry.update(status="refused", reason=str(exc))
        return entry
    if not entry["auto"]:
        entry["status"] = "off"
    elif entry["hold"]:
        entry["status"] = "held"
    else:
        entry["open"] = open_work(project)
        entry["status"] = "open" if entry["open"] else "due" if due else "wait"
    return entry


def _open_name(item: dict) -> str:
    root = Path(item["root"]).name
    return f"swarm run {item['swarm']} in {root}" if "swarm" in item else f"{item.get('task') or 'a row'} in {root}"


def status_line(entry: dict) -> str:
    if entry["status"] == "refused":
        return f"auto-forward: refused — {entry['reason']}"
    if entry["status"] == "off":
        return f"auto-forward: off (upgrade.auto = false, set in the {entry['auto_layer']} layer)"
    if entry["status"] == "held":
        return f"auto-forward: held ({entry['hold_layer']} dkify.hold = {entry['hold']!r})"
    parts = ["auto-forward: on",
             f"next check at {entry['next_check']}" if entry.get("next_check") else "next check: now"]
    if entry["open"]:
        parts.append("deferred while open: " + ", ".join(_open_name(item) for item in entry["open"]))
    if applied := entry.get("applied"):
        parts.append(f"last applied {applied.get('version')} ({_short(applied.get('commit'))}) at {applied.get('at')}")
    if rolled := entry.get("rolled_back"):
        parts.append(f"rolled back {rolled.get('version')} ({_short(rolled.get('commit'))}) at "
                     f"{rolled.get('at')} — {rolled.get('reason')}")
    if failed := entry.get("last_error"):
        parts.append(f"last check failed at {failed.get('at')}: {failed.get('reason')}")
    return "; ".join(parts)


def _short(commit: object) -> str:
    return str(commit or "")[:7] or "unknown"


def _version(target: dict) -> str:
    source = target.get("source") or {}
    return f"{source.get('version') or 'unknown'} ({_short(source.get('commit'))})"


def _public(entry: dict) -> dict:
    return {key: value for key, value in entry.items() if key != "stamp"}


def _report(project: Path | None, line: str, status: str, code: int, **payload) -> int:
    from dkify import emit

    emit.result({**_public(decision(project)), "status": status, "changed": False, **payload}, line)
    return code


# ----------------------------------------------------------------------------- the command

def status() -> int:
    """`dkify upgrade --status`: the policy's one line, read from the stamp and the config, touching nothing."""
    from dkify import emit

    project = paths.find_project()
    entry = decision(project)
    emit.result({**_public(entry), "project": str(project) if project else None}, status_line(entry))
    return 0 if entry["status"] != "refused" else 2


def run(ref: str | None = None) -> int:
    """`dkify upgrade --auto`: the once-a-day check. One line, never a prompt, at most one build a day."""
    from dkify import emit

    project = paths.find_project()
    entry = decision(project)
    if entry["status"] != "due":
        emit.result({**_public(entry), "changed": False, "applied": False}, status_line(entry))
        return 0 if entry["status"] != "refused" else 2
    stamp = dict(entry["stamp"], checked_at=_iso(_now()))  # the gate, written before the attempt
    write_stamp(stamp)
    return _check(project, ref or "main", stamp)


def _check(project: Path | None, ref: str, stamp: dict) -> int:
    from dkify import upgrade

    try:
        current, target = _target(ref)
        available = upgrade.update_available(current, target)
        if available is None:
            raise ValueError("the installed build has no trusted provenance")
        if not available:
            stamp.pop("last_error", None)
            write_stamp(stamp)
            return _report(project, f"auto-forward: up to date ({_version(target)}); {_next_text(stamp)}",
                           "current", 0, applied=False)
        plan = upgrade.build_plan(current, target, [], select_all=True)
    except FAILURES as exc:  # DiscoveryError is a ValueError
        return _failed(project, stamp, f"the check failed: {exc}")
    stamp["target"] = {"version": (target.get("source") or {}).get("version"),
                       "commit": (target.get("source") or {}).get("commit"), "at": _iso(_now())}
    write_stamp(stamp)
    if blocking := [item for item in plan["findings"] if item.get("severity") == "error"]:
        return _failed(project, stamp, "the plan is blocked: "
                       + "; ".join(f"{item['code']}: {item['what']}" for item in blocking))
    run_id = "upgrade-" + plan["action_digest"].split(":")[1][:24]
    try:
        done = _apply(_write_plan(plan))
    except FAILURES as exc:
        return _failed(project, stamp, f"the upgrade did not run: {exc}")
    journal = _journal(run_id)
    state, runtime = journal.get("state"), journal.get("runtime_status")
    if not journal:
        return _failed(project, stamp, _why(done, "the upgrade did not start"))
    if runtime == "restored":
        return _report(project, f"auto-forward: nothing applied ({_why(done, 'the run was restored')}); "
                                f"{_next_text(stamp)}", "current", 0, applied=False)
    broken = (state in ("failed", "conflict", "recovery-required") or
              runtime in ("recovery-required", "rolling-back", "activating") or
              any(row.get("status") == "failed" for row in journal.get("projects") or []))
    if broken:
        return _rolled_back(project, stamp, run_id, target,
                            f"the upgrade did not complete ({state or runtime or 'unknown state'})")
    if state not in ("complete", "partial"):
        return _failed(project, stamp, _why(done, f"the upgrade did not apply ({state or 'no state'})"))
    ok, why = _validate()
    if not ok:
        return _rolled_back(project, stamp, run_id, target, why)
    stamp["applied"] = {"at": _iso(_now()), "version": (target.get("source") or {}).get("version"),
                        "commit": (target.get("source") or {}).get("commit"), "run_id": run_id}
    stamp.pop("last_error", None)
    write_stamp(stamp)
    return _report(project, f"auto-forward: applied {_version(target)}; {_next_text(stamp)}",
                   "applied", 0, changed=True, applied=True)


def _failed(project: Path | None, stamp: dict, reason: str) -> int:
    stamp["last_error"] = {"at": _iso(_now()), "reason": reason}
    write_stamp(stamp)
    return _report(project, f"auto-forward: {reason}; {_next_text(stamp)}", "failed", 1, applied=False)


def _rolled_back(project: Path | None, stamp: dict, run_id: str, target: dict, reason: str) -> int:
    ok, detail = _rollback(run_id)
    when = _iso(_now())
    if not ok:
        stamp["last_error"] = {"at": when, "reason": f"roll back failed: {detail}; {reason}"}
        write_stamp(stamp)
        return _report(project, f"auto-forward: roll back failed — {detail}; {reason}; the run keeps its own "
                                f"recovery command at {paths.dk_home() / 'upgrades' / run_id / 'recovery-command.txt'}",
                       "failed", 1, changed=True, applied=True)
    stamp["rolled_back"] = {"at": when, "version": (target.get("source") or {}).get("version"),
                            "commit": (target.get("source") or {}).get("commit"), "run_id": run_id, "reason": reason}
    stamp.pop("last_error", None)
    write_stamp(stamp)
    return _report(project, f"auto-forward: rolled back {_version(target)} — {reason}; {_next_text(stamp)}",
                   "rolled-back", 1, changed=True, applied=True)


# ----------------------------------------------------------------------------- the session-start trigger

def check_command() -> list[str]:
    """What a session start starts: the check itself, on the installed binary."""
    return [*_binary(), "upgrade", "--auto"]


@contextlib.contextmanager
def spawn_lock():
    """The lock a detached check holds: exclusive and non-blocking, so two sessions never race. The descriptor
    is handed to the child, so the lock lives as long as the check, not as long as the hook that started it;
    a caller that cannot take it gets None and starts nothing."""
    path = paths.dk_home() / "auto-forward.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        yield None
        return
    try:
        yield descriptor
    finally:
        os.close(descriptor)


# ----------------------------------------------------------------------------- the reviewed upgrade, one path

def _binary() -> list[str]:
    """The installed entry point a person would run: the shim, else the `dkify` on PATH, else this interpreter."""
    shim = paths.dk_home() / "bin" / "dkify"
    if shim.is_file():
        return [str(shim)]
    import shutil

    found = shutil.which("dkify")
    return [found] if found else [sys.executable, "-m", "dkify"]


def _target(ref: str) -> tuple[dict, dict]:
    from dkify import upgrade

    return upgrade.discover(ref)


def _write_plan(plan: dict) -> Path:
    """The plan `mutate` reads: private, complete, replaced atomically; the same document `--plan` writes."""
    from dkify import upgrade_bootstrap as b

    path = paths.dk_home() / "upgrades" / f"auto-{plan['action_digest'].split(':')[1][:24]}.json"
    b.private_directory(path.parent)
    b.durable_json(path, plan)
    return path


def _apply(plan_path: Path) -> subprocess.CompletedProcess:
    """The one reviewed mutation, in a child: `mutate` replaces its own process with the controller."""
    return subprocess.run([*_binary(), "upgrade", "--apply", str(plan_path), "--yes"],
                          capture_output=True, text=True, timeout=APPLY_TIMEOUT_S, env=dict(os.environ))


def _why(done: subprocess.CompletedProcess, fallback: str) -> str:
    """The upgrade's own last line, so the reason a person reads is the one the run gave."""
    lines = [line.strip() for line in (done.stdout or "").splitlines() if line.strip()]
    return f"{fallback}: {lines[-1][:300]}" if lines else fallback


def _journal(run_id: str) -> dict:
    try:
        document = json.loads((paths.dk_home() / "upgrades" / run_id / "run.json").read_text())
    except (OSError, ValueError):
        return {}
    return document if isinstance(document, dict) else {}


def _validate() -> tuple[bool, str]:
    """The installed build proves itself where no project can be blamed: `--version` runs, and `doctor` at
    machine scope reports no error (a warning is not a reason to roll back). A project's own findings are the
    upgrade's business — `upgrade --apply` validates every selected project, and a red repo must not roll back
    a good build."""
    argv = _binary()
    try:
        smoke = subprocess.run([*argv, "--version"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"the installed build did not run: {exc}"
    if smoke.returncode or not smoke.stdout.strip():
        return False, f"the installed build's --version exited {smoke.returncode}"
    try:
        doctor = subprocess.run([*argv, "--json", "doctor"], capture_output=True, text=True,
                                timeout=APPLY_TIMEOUT_S, cwd=paths.dk_home())
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"the installed build's doctor did not run: {exc}"
    errors = _doctor_errors(doctor.stdout)
    if errors is None:
        return False, f"the installed build's doctor gave no answer (exit {doctor.returncode})"
    return (True, "") if not errors else (False, f"doctor: {errors} error(s)")


def _doctor_errors(text: str) -> int | None:
    for line in reversed(text.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("event") == "result" and isinstance(event.get("errors"), int):
            return event["errors"]
    return None


def _rollback(run_id: str) -> tuple[bool, str]:
    """The run's own recovery command — the old interpreter and the retained controller — or the CLI."""
    directory = paths.dk_home() / "upgrades" / run_id
    command = directory / "recovery-command.txt"
    try:
        if command.is_file():
            argv = ["/bin/sh", "-c", command.read_text().strip()]
        else:
            argv = [*_binary(), "upgrade", "--rollback", run_id, "--yes"]
        done = subprocess.run(argv, capture_output=True, text=True, timeout=APPLY_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"the recovery command did not run: {exc}"
    if done.returncode:
        return False, f"the recovery command exited {done.returncode}"
    return True, ""
