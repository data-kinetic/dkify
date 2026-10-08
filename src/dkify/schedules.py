"""Harness schedules (#560, owner ruling 2026-10-05): a harness's `extensions.dk.schedule:` block
renders, with its other renders, into systemd timers and Kubernetes CronJob manifests.

    extensions:
      dk:
        schedule:
          - {id: o2c-sync, verb: dk-o2c-sync, cron: "5 * * * *", timeout: 20m, timezone: UTC}

`[schedule] targets` picks the outputs ("systemd", "cronjob"; none by default). Each schedule runs
`[exec_prefix] <cli> <verb> <verb_args>`: `dk-o2c-sync` is `dk-o2c sync`, the harness's own CLI.
Per schedule: `<systemd_dir>/dk-schedule-<id>.timer` (OnCalendar converted exactly from the cron line,
Persistent=true) and `.service` (a oneshot), and `<cronjob_dir>/dk-schedule-<id>.yaml`
(concurrencyPolicy Forbid). `<systemd_dir>/<target>.target` wants every timer: start it to run
them all, stop it to suspend them. No secrets are rendered. Ported from dk-harnesses'
deploy/render_schedules.py, with its deploy specifics moved to `[schedule]`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PREFIX = "dk-schedule-"
TARGETS = ("systemd", "cronjob")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,52}$")  # CronJob names are at most 52 chars after the prefix
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")  # systemd's order
_FIELDS = {  # name: (low, high, names[i] = low + i)
    "minute": (0, 59, ()), "hour": (0, 23, ()), "day of month": (1, 31, ()),
    "month": (1, 12, ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")),
    "day of week": (0, 7, ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")),  # 0 and 7 are Sunday
}


class ScheduleError(ValueError):
    """A schedule that cannot be rendered exactly."""


def _value(token: str, field: str, cron: str) -> int:
    low, high, names = _FIELDS[field]
    if token.upper() in names:
        return low + names.index(token.upper())
    if not token.isdigit() or not low <= int(token) <= high:
        raise ScheduleError(f"cron {cron!r}: {token!r} is not a valid {field}")
    return int(token)


def _values(expr: str, field: str, cron: str) -> set[int]:
    low_f, high_f, _ = _FIELDS[field]
    found: set[int] = set()
    for term in expr.split(","):
        span, _, step_s = term.partition("/")
        if not span or (step_s and not step_s.isdigit()):
            raise ScheduleError(f"cron {cron!r}: {term!r} is not a valid {field}")
        if step_s and int(step_s) < 1:
            raise ScheduleError(f"cron {cron!r}: {term!r} has a zero step")
        step = int(step_s or 1)
        if span == "*":
            low, high = low_f, high_f
        elif "-" in span:
            first, _, last = span.partition("-")
            low, high = _value(first, field, cron), _value(last, field, cron)
            if low > high:
                raise ScheduleError(f"cron {cron!r}: {term!r} is an empty range")
        else:
            low = _value(span, field, cron)
            high = high_f if step_s else low
        found.update(range(low, high + 1, step))
    return found


def _numeric(expr: str, field: str, cron: str) -> str:
    if expr == "*":
        return "*"
    if (step := re.fullmatch(r"\*/(\d+)", expr)) and int(step[1]) > 0:
        return f"{_FIELDS[field][0]:02d}/{int(step[1])}"
    return ",".join(f"{v:02d}" for v in sorted(_values(expr, field, cron)))


def _weekdays(days: set[int]) -> str:
    order = sorted({6 if d in (0, 7) else d - 1 for d in days})
    runs: list[list[int]] = []
    for i in order:
        runs[-1].append(i) if runs and runs[-1][-1] == i - 1 else runs.append([i])
    return ",".join(_WEEKDAYS[r[0]] if len(r) == 1 else f"{_WEEKDAYS[r[0]]}..{_WEEKDAYS[r[-1]]}" for r in runs)


def on_calendar(cron: str, timezone: str) -> str:
    """systemd OnCalendar= firing exactly when `cron` does in `timezone`. A line restricting both day of
    month and day of week has no exact equivalent (cron ORs them, systemd ANDs them): refused."""
    fields = cron.split()
    if len(fields) != 5:
        raise ScheduleError(f"cron {cron!r}: expected 5 fields")
    minute, hour, dom, month, dow = (f.replace("?", "*") for f in fields)
    days = _values(dow, "day of week", cron)
    restricts_dow = dow != "*" and days | {0, 7} != set(range(8))
    if dom != "*" and restricts_dow:
        raise ScheduleError(f"cron {cron!r}: restricts both the day of month and the day of week, which cron "
                            "ORs and systemd ANDs; declare two schedules")
    date = f"*-{_numeric(month, 'month', cron)}-{_numeric(dom, 'day of month', cron)}"
    time = f"{_numeric(hour, 'hour', cron)}:{_numeric(minute, 'minute', cron)}:00"
    return f"{_weekdays(days) + ' ' if restricts_dow else ''}{date} {time} {timezone}"


def settings(cfg: dict) -> dict:
    s = dict(cfg.get("schedule") or {})
    s["targets"] = [t for t in s.get("targets") or [] if t in TARGETS]
    return s


def declared(entry, s: dict) -> list[dict]:
    """The entry's schedules, each checked and given `argv`, `timezone` and `unit`."""
    import yaml  # lazy: harness YAML only

    try:
        doc = yaml.safe_load((entry.root / "harness.yaml").read_text()) or {}
    except (OSError, yaml.YAMLError):
        return []
    items = (((doc.get("extensions") or {}).get("dk") or {}).get("schedule") or []) if isinstance(doc, dict) else []
    cli = (entry.cli or (f"dk-{entry.name}",))[0]
    out = []
    for i, item in enumerate(items if isinstance(items, list) else []):
        where = f"harness {entry.name} schedule[{i}]"
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ("id", "verb", "cron")):
            raise ScheduleError(f"{where}: needs id, verb and cron (strings)")
        if not ID.match(item["id"]):
            raise ScheduleError(f"{where}: id {item['id']!r} must be kebab-case, at most 53 chars")
        if not item["verb"].startswith(cli + "-"):
            raise ScheduleError(f"{where}: verb {item['verb']} is not a {cli} verb ({cli}-<verb>)")
        tz = str(item.get("timezone") or s.get("timezone") or "UTC")
        argv = [cli, item["verb"].removeprefix(cli + "-"), *map(str, s.get("verb_args") or [])]
        out.append({**item, "timezone": tz, "argv": argv, "unit": PREFIX + item["id"],
                    "on_calendar": on_calendar(item["cron"], tz)})
    return out


def _unit(sections: list[tuple[str, list[tuple[str, str]]]], comments: list[str]) -> str:
    lines = [f"# {c}" for c in comments]
    for name, entries in sections:
        lines += ["", f"[{name}]", *(f"{k}={v}" for k, v in entries)]
    return "\n".join(lines) + "\n"


def _header(owner: str) -> str:
    return f"Rendered by dkify from {owner}'s schedule: block; do not edit (dkify sync re-renders it)."


def entry_files(owner: str, entry, cfg: dict) -> dict[str, tuple[str, str]]:
    """One harness's schedule renders, labelled `<owner>:harness.yaml`."""
    s = settings(cfg)
    if not s["targets"] or entry.kind != "harness":
        return {}
    files, label = {}, f"{owner}:harness.yaml"
    for d in declared(entry, s):
        if "systemd" in s["targets"]:
            base, target = s.get("systemd_dir") or "deploy/systemd", f"{s.get('target') or 'dk-schedules'}.target"
            files[f"{base}/{d['unit']}.timer"] = (_unit([
                ("Unit", [("Description", f"dk schedule {d['id']}: {d['verb']} at {d['cron']!r} {d['timezone']}"),
                          ("PartOf", target)]),
                ("Timer", [("OnCalendar", d["on_calendar"]), ("Persistent", "true"), ("Unit", f"{d['unit']}.service")]),
            ], [_header(owner), f"cron {d['cron']!r} in {d['timezone']}."]), label)
            service = [("Type", "oneshot")]
            if s.get("working_directory"):
                service.append(("WorkingDirectory", s["working_directory"]))
            service += [("Environment", str(e)) for e in s.get("environment") or []]
            service += [("ExecStart", " ".join(filter(None, (s.get("exec_prefix"), *d["argv"])))),
                        ("TimeoutStartSec", str(s.get("start_timeout_s") or 300))]
            files[f"{base}/{d['unit']}.service"] = (_unit([
                ("Unit", [("Description", f"Run {d['verb']} for dk schedule {d['id']}"),
                          ("Wants", "network-online.target"), ("After", "network-online.target")]),
                ("Service", service),
            ], [_header(owner)] + ([f"The verb's own timeout is {d['timeout']}."] if d.get("timeout") else [])), label)
        if "cronjob" in s["targets"]:
            files[f"{s.get('cronjob_dir') or 'deploy/cronjobs'}/{d['unit']}.yaml"] = (_cronjob(d, s, entry.name, owner),
                                                                                       label)
    return files


def _cronjob(d: dict, s: dict, harness: str, owner: str) -> str:
    """A CronJob manifest. YAML is written as JSON values, which YAML reads as-is (no YAML writer in core)."""
    q = json.dumps
    container = [f"            - name: run", f"              image: {q(s.get('image') or harness)}",
                 f"              command: {q(d['argv'])}"]
    if s.get("secret"):
        container.append(f"              envFrom: [{{secretRef: {{name: {q(s['secret'])}}}}}]")
    return "\n".join([
        f"# {_header(owner)}", "apiVersion: batch/v1", "kind: CronJob", "metadata:", f"  name: {q(d['unit'])}",
        "  labels:", f"    app.kubernetes.io/part-of: {q(harness)}", f"    dk.schedule: {q(d['id'])}", "spec:",
        f"  schedule: {q(d['cron'])}", f"  timeZone: {q(d['timezone'])}", "  concurrencyPolicy: Forbid",
        "  jobTemplate:", "    spec:", f"      activeDeadlineSeconds: {int(s.get('start_timeout_s') or 300)}",
        "      template:", "        spec:", "          restartPolicy: Never", "          containers:", *container,
    ]) + "\n"


def target_file(files: dict[str, tuple[str, str]], cfg: dict) -> dict[str, tuple[str, str]]:
    """`<target>.target` wanting every rendered timer; none when no timer renders."""
    s = settings(cfg)
    timers = sorted(Path(rel).name for rel in files if rel.endswith(".timer") and Path(rel).name.startswith(PREFIX))
    if "systemd" not in s["targets"] or not timers:
        return {}
    name = f"{s.get('target') or 'dk-schedules'}.target"
    body = _unit([("Unit", [("Description", "dkify harness schedules"), *(("Wants", t) for t in timers)]),
                  ("Install", [("WantedBy", "multi-user.target")])],
                 [_header("every harness"), "Start it to run every schedule's timer; stop it to suspend them all."])
    return {f"{s.get('systemd_dir') or 'deploy/systemd'}/{name}": (body, "core:schedule")}
