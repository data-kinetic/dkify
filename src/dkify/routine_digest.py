"""dk-routine-digest (dk#722): the day's routine records as one message.

It reads every routine's real (not dry-run) records that started in the last 24 hours, and writes one message: for
each routine, its runs, the writes it made by kind, the causes it found, and then what needs a person (a failed or
refused action, an `unknown` finding, an abandoned run). It prints the message; it sends it only on `[notify]
channels`. The one channel that exists is `stdout`; any other name is refused as unknown and makes the exit 1, so a
typo is seen. Its own records are left out. Tier `read`: it writes only its record. With --from DIR, also read
registry-health.json and registry-checks.json (fresh `dkify --json registry health` and `registry checks` results).
Delivery holds or missing evidence exit 1. [NOLOG]
"""

from __future__ import annotations

import argparse
import calendar
import time
from collections import Counter
from pathlib import Path

from dkify import config, emit, routine

NAME = "digest"
WINDOW_S = 24 * 3600
CHANNELS = ("stdout",)


def _epoch(stamp: str) -> float:
    try:
        return float(calendar.timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return 0.0


def records(project: Path, since: float) -> list[routine.Run]:
    base = routine.store(project)
    out = []
    for d in sorted(p for p in base.iterdir() if p.is_dir() and p.name != NAME) if base.is_dir() else []:
        for path in sorted(d.glob("*.json")):
            try:
                run = routine.Run.load(path)
            except routine.RoutineError:
                continue
            if not run.dry_run and _epoch(run.started) >= since:
                out.append(run)
    return out


def message(runs: list[routine.Run], since: float, delivery_hold: bool = False) -> str:
    day = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(since))
    if not runs and not delivery_hold:
        return f"dk-routine digest since {day}: no routine ran."
    lines = [f"dk-routine digest since {day}: {len(runs)} run(s)."]
    person: list[str] = ["Review the delivery observations below."] if delivery_hold else []
    by: dict[str, list[routine.Run]] = {}
    for run in runs:
        by.setdefault(run.routine, []).append(run)
    for name in sorted(by):
        group = by[name]
        writes = Counter(a["kind"] for r in group for a in r.taken())
        causes = sorted({f["cause"] for r in group for f in r.findings})
        did = ", ".join(f"{n} {k}" for k, n in sorted(writes.items())) or "no writes"
        found = ", ".join(causes) if causes else "nothing"
        lines.append(f"- {name}: {len(group)} run(s); did {did}; found {found}.")
        for r in group:
            if r.state == "abandoned":
                person.append(f"{name} {r.run_id} was abandoned: {r.abandon_reason or 'no reason recorded'}")
            for a in r.actions:
                if a["outcome"] in ("failed", "refused"):
                    person.append(f"{name}: {a['kind']} {a['target']} {a['outcome']} ({a['reason'] or 'no reason'})")
            for f in r.findings:
                if f["class"] == "unknown":
                    person.append(f"{name}: {f['title']}")
    lines.append("Needs a person:" if person else "Needs a person: nothing.")
    lines += [f"- {p}" for p in dict.fromkeys(person)]
    return "\n".join(lines)


def run_digest(project: Path, now: float | None = None, dry_run: bool = False, repo: str | None = None,
               source_dir: Path | None = None) -> tuple[routine.Run, str, list[str]]:
    """(the digest's own record, the message, the configured channels it could not send on)."""
    now = time.time() if now is None else now
    since = now - WINDOW_S
    run = routine.begin(project, NAME, dry_run=dry_run, repo=repo)
    runs = records(project, since)
    run.sources.append({"name": "records", "status": "ok", "detail": f"{len(runs)} since the cut-off"})
    delivery = ""
    if source_dir is not None:
        from dkify import delivery_observation

        delivery = "\n" + delivery_observation.observe(run, project, source_dir, now)
    text = routine.redact(message(runs, since, bool(run.findings)) + delivery)
    channels = [str(c) for c in config.get(config.load(project)[0], "notify.channels", []) or []]
    unknown = [c for c in channels if c not in CHANNELS]
    for c in channels:
        run.sources.append({"name": f"notify:{c}", "status": "ok" if c in CHANNELS else "unavailable",
                            "detail": "sent" if c in CHANNELS else "unknown-channel"})
    return routine.close(project, run, "finished"), text, unknown


def cmd(project: Path, args: argparse.Namespace) -> int:
    folder = getattr(args, "source_dir", None)
    run, text, unknown = run_digest(project, dry_run=args.dry_run, repo=args.repo,
                                    source_dir=Path(folder) if folder is not None else None)
    emit.result({**run.record(), "message": text}, text)
    for c in unknown:
        emit.warn(f"[notify] channel {c!r} is unknown; the only channel is {', '.join(CHANNELS)}")
    return 1 if unknown or run.findings else 0
