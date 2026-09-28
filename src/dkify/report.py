"""Reports over the local record of work, and the dashboard.

    dkify report review [--feature F] [--since 24h] [--md|--json]
    dkify report log    [--feature F] [--since 24h] [--md|--json]
    dkify report issue  <run_id> [--dedupe]
    dkify report prune  [--check]
    dkify dashboard     [--feature F] [--serve [--port 8765]] [--open]

Readers only: every number comes from `.dk/runs/tasks.jsonl` (dk.task-attempt.v1),
`.dk/runs/jev.jsonl`, `.dk/runs/nudges.jsonl`, `.dk/runs/events.jsonl`, the swarm
boards (`.dk/runs/*/board.jsonl`), and the feature's tasks.md, stage-status.md and
memory/blockers.md. `report prune` is the one writer, and only deletes what the
`[retention]` config says has expired.

The small readers here (durations, stage-status, blockers, task states) are shared
with `watch` and `nudge`. `task_states` is a deliberately simple stand-in for the task
view that `dkify.state` will own; swap the one function when that lands.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dkify import emit, paths

SUCCESS = {"done", "awaiting_merge", "merged"}
LIFECYCLE = {"awaiting_merge", "merged"}  # may restate an attempt already recorded as done
FAILED = {"gate_failed", "env_failed", "timeout"}
RUN_ID = re.compile(r"^\d{8}T\d{6}-[0-9a-f]+$")

# ----------------------------------------------------------------------------- small readers


def parse_duration(text: str | None) -> float | None:
    """'45m', '24h', '7d', '30s', '90' (seconds) -> seconds. '0' or None -> None."""
    if text is None or str(text).strip() in ("", "0"):
        return None
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([smhdw]?)\s*", str(text))
    if not m:
        raise ValueError(f"not a duration: {text!r} (use 30s, 45m, 24h, 7d)")
    unit = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[m.group(2)]
    return float(m.group(1)) * unit


def parse_ts(text: object) -> datetime | None:
    if not isinstance(text, str) or not text:
        return None
    raw = text.strip().replace("Z", "+00:00")
    raw = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", raw)
    try:
        ts = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def now() -> datetime:
    return datetime.now(timezone.utc)


def since_cutoff(since: str | None) -> datetime | None:
    """--since: a duration back from now, or an ISO date."""
    if not since:
        return None
    try:
        seconds = parse_duration(since)
    except ValueError:
        stamp = parse_ts(since)
        if stamp is None:
            raise
        return stamp
    return now() - timedelta(seconds=seconds) if seconds else None


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(raw)
        except ValueError:
            continue  # a torn line after a crash is never fatal
        if isinstance(row, dict):
            rows.append(row)
    return rows


def runs_dir(project: Path) -> Path:
    return project / ".dk" / "runs"


def tail_text(path: Path, limit: int = 2048) -> str:
    """The last `limit` bytes of a log, starting on a line boundary."""
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - limit))
            data = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    if size > limit and "\n" in data:
        data = data.split("\n", 1)[1]
    return data


def feature_dir(project: Path, name: str | None) -> Path | None:
    """--feature, else the current branch's feature, else None (never a guess)."""
    from dkify import features

    try:
        return features.resolve(project, name)
    except features.FeatureError:
        if name:
            raise
        return None


# --- stage-status.md

_POINTER = re.compile(r"^\*\*Current stage pointer\*\*:\s*Stage\s*(\d+)", re.M)
_STATE = re.compile(r"^\*\*Pipeline state\*\*:\s*(.+)$", re.M)
_STAGE_HEAD = re.compile(r"^##\s+Stage\s+(\d+)\s*[—\-–]\s*(.*?)\s*([✅⏳⏸⛔])?\s*$")
_STAGE_ROW = re.compile(r"^-\s*([✅⏳⏸⛔])\s*(T\d+)\s*(.*)$")


def stage_status(fdir: Path | None) -> dict:
    """Pipeline state, current stage, its rows and exit gate, and the Next action line."""
    out: dict = {"exists": False, "pipeline_state": None, "current_stage": None, "stage_title": None,
                 "exit_gate_type": None, "next_action": None, "rows": [], "signoff_pending": []}
    if fdir is None or not (fdir / "stage-status.md").is_file():
        return out
    text = (fdir / "stage-status.md").read_text(encoding="utf-8", errors="replace")
    out["exists"] = True
    if m := _STATE.search(text):
        out["pipeline_state"] = m.group(1).strip()
    if m := _POINTER.search(text):
        out["current_stage"] = int(m.group(1))
    lines = text.splitlines()
    section: int | None = None
    in_next = False
    for line in lines:
        if line.startswith("**Next action**"):
            out["next_action"] = line.split(":", 1)[-1].strip().strip("*").strip() or out["next_action"]
            continue
        if re.match(r"^##\s+Next action\s*$", line):
            in_next, section = True, None
            continue
        if in_next:
            if line.startswith("#"):
                in_next = False
            elif line.strip() and not out["next_action"]:
                out["next_action"] = line.strip()
            continue
        head = _STAGE_HEAD.match(line)
        if head:
            section = int(head.group(1))
            if section == out["current_stage"]:
                out["stage_title"] = head.group(2).strip()
            continue
        if line.startswith("## "):
            section = None
            continue
        if section is None or section != out["current_stage"]:
            continue
        if line.startswith("**Exit gate type**"):
            out["exit_gate_type"] = line.split(":", 1)[-1].strip()
        row = _STAGE_ROW.match(line.strip())
        if row:
            out["rows"].append({"glyph": row.group(1), "task": row.group(2), "text": row.group(3).strip(" —-")})
            if row.group(1) == "⏸" and "operator-sign-off" in row.group(3):
                proof = fdir / "verification" / f"{row.group(2)}.md"
                signed = proof.is_file() and re.search(r"^\*\*Signed-off-by\*\*:\s*\S", proof.read_text(), re.M)
                if not signed:
                    out["signoff_pending"].append(row.group(2))
    return out


# --- memory/blockers.md

_BLOCKER_HEAD = re.compile(r"^##\s+(?P<id>(?:T\d+-)?B\d+)\s*[—\-–]\s*(?P<title>.+?)\s*$")
_BLOCKER_LINE = re.compile(r"^-\s+(?P<id>(?:T\d+-)?B\d+)\s*[—\-–]\s*(?P<title>.+?)\s*$")
_INACTIVE = {"resolved", "closed", "fixed", "done"}


def blockers(fdir: Path | None) -> list[dict]:
    """Every blocker in the feature's memory/blockers.md.

    Active = status not resolved/closed/fixed/done. An active blocker needs a human unless
    its body says `**Needs**: agent` — the safe default for a rail that stops automation.
    """
    if fdir is None:
        return []
    path = fdir / "memory" / "blockers.md"
    if not path.is_file():
        return []
    found: list[dict] = []
    current: dict | None = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        head = _BLOCKER_HEAD.match(line) or _BLOCKER_LINE.match(line)
        if head:
            current = {"id": head.group("id"), "title": head.group("title"), "status": "Active", "needs": "human",
                       "affects": []}
            found.append(current)
            continue
        if current is None:
            continue
        field = re.match(r"^\*\*(Status|Needs|Affects)\*\*:\s*(.+)$", line.strip())
        if field:
            key, value = field.group(1).lower(), field.group(2).strip()
            current[key] = re.findall(r"T\d+", value) if key == "affects" else value
    by_id: dict[str, dict] = {}
    for b in found:  # a later definition of the same id wins (status updates)
        b["active"] = b["status"].split()[0].lower().strip(".") not in _INACTIVE if b["status"] else True
        b["needs_human"] = b["active"] and b["needs"].lower() != "agent"
        by_id[b["id"]] = b
    return list(by_id.values())


# --- task states (simple local view; dkify.state owns the real one)


def task_states(project: Path, fdir: Path | None) -> list[dict]:
    """Every tasks.md row with a status: landed, awaiting-merge, failed, held, waiting, runnable.

    Latest attempt wins. Ticked or merged/done = landed; awaiting_merge = awaiting-merge;
    gate/env failure or timeout = failed (still re-runnable); ⏸/⛔ rows or a `blocked`
    outcome = held; a row whose [needs:] are not all landed = waiting; else runnable.
    """
    if fdir is None or not (fdir / "tasks.md").is_file():
        return []
    from dkify import runlog, tasks

    parsed = tasks.parse(fdir / "tasks.md")
    latest = runlog.latest_by_task(project, fdir.name)
    counts: dict[str, int] = {}
    for line in attempt_lines(runlog.attempts(project, fdir.name)):
        counts[line["task"]] = counts.get(line["task"], 0) + 1
    status: dict[str, str] = {}
    for row in parsed.rows:
        outcome = (latest.get(row.id) or {}).get("outcome")
        if row.done or outcome in ("done", "merged"):
            status[row.id] = "landed"
        elif outcome == "awaiting_merge":
            status[row.id] = "awaiting-merge"
        elif row.held or outcome == "blocked":
            status[row.id] = "held"
        elif outcome in FAILED:
            status[row.id] = "failed"
    waves = _waves(parsed.rows, latest)
    out = []
    for row in parsed.rows:
        state = status.get(row.id)
        if state is None:
            unmet = [d for d in row.needs if status.get(d) != "landed"]
            state = "waiting" if unmet else "runnable"
        attempt = latest.get(row.id) or {}
        out.append({"id": row.id, "description": row.description, "files": row.files, "needs": row.needs,
                    "status": state, "wave": waves.get(row.id, 1), "phase": row.phase,
                    "lane": attempt.get("lane") or row.model, "outcome": attempt.get("outcome"),
                    "attempts": counts.get(row.id, 0), "done": row.done})
    return out


def _waves(rows: list, latest: dict[str, dict]) -> dict[str, int]:
    """Wave per task: the one a swarm recorded, else dependency depth over [needs:]."""
    by_id = {r.id: r for r in rows}
    depth: dict[str, int] = {}

    def level(task_id: str, trail: frozenset = frozenset()) -> int:
        if task_id in depth:
            return depth[task_id]
        recorded = (latest.get(task_id) or {}).get("wave")
        if isinstance(recorded, int):
            depth[task_id] = recorded
            return recorded
        row = by_id.get(task_id)
        deps = [d for d in (row.needs if row else []) if d in by_id and d not in trail]
        depth[task_id] = 1 + max((level(d, trail | {task_id}) for d in deps), default=0)
        return depth[task_id]

    for r in rows:
        level(r.id)
    return depth


# ----------------------------------------------------------------------------- review


def attempt_lines(lines: list[dict]) -> list[dict]:
    """Lines that are attempts: drop `merged`, and an `awaiting_merge` that restates an attempt
    (same feature, task and attempt number) already on record. A lane whose only line is
    `awaiting_merge` is a successful attempt."""
    seen: set[tuple] = set()
    out = []
    for line in lines:
        key = (line.get("feature"), line.get("task"), line.get("attempt"))
        if line.get("outcome") == "merged" or (line.get("outcome") in LIFECYCLE and line.get("attempt") is not None
                                              and key in seen):
            continue
        seen.add(key)
        out.append(line)
    return out


def load_attempts(project: Path, feature: str | None, since: datetime | None) -> list[dict]:
    rows = read_jsonl(runs_dir(project) / "tasks.jsonl")
    return [r for r in rows if (feature is None or r.get("feature") == feature)
            and (since is None or (parse_ts(r.get("ts")) or now()) >= since)]


def _gates_green(line: dict) -> bool:
    gates = line.get("gates") or []
    if gates:
        return all(g.get("passed", g.get("exit") == 0) for g in gates)
    return line.get("outcome") in SUCCESS


def _verdict(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.lower()
    if value in ("pass", "passed", "ok", "implemented", "yes"):
        return "pass"
    if value in ("fail", "failed", "reject", "rejected", "no"):
        return "fail"
    return "uncertain"


def jev_pairs(attempts: list[dict], jev_rows: list[dict]) -> list[dict]:
    """(verdict, gates_green) per attempt. The attempt's own `jev` field wins; else the
    jev.jsonl row with the same run_id (+ task), else same feature/task/attempt."""
    index: dict[tuple, dict] = {}
    for row in jev_rows:
        for key in ((row.get("run_id"), row.get("task")), (row.get("run_id"), None),
                    (row.get("feature"), row.get("task"), row.get("attempt"))):
            if key[0] is not None:
                index[key] = row
    pairs = []
    for line in attempt_lines(attempts):
        jev = line.get("jev") if isinstance(line.get("jev"), dict) else None
        if jev is None:
            jev = (index.get((line.get("run_id"), line.get("task"))) or index.get((line.get("run_id"), None))
                   if line.get("run_id") else None) or index.get((line.get("feature"), line.get("task"), line.get("attempt")))
        verdict = _verdict((jev or {}).get("verdict"))
        if verdict:
            pairs.append({"feature": line.get("feature"), "task": line.get("task"), "attempt": line.get("attempt"),
                          "verdict": verdict, "gates_green": _gates_green(line), "flags": (jev or {}).get("flags", [])})
    return pairs


def review(project: Path, feature: str | None = None, since: datetime | None = None) -> dict:
    """Everything `report review` prints, as one dict (also the dashboard's metrics)."""
    attempts = load_attempts(project, feature, since)
    tries = attempt_lines(attempts)
    by_task: dict[tuple, list[dict]] = {}
    for a in tries:
        by_task.setdefault((a.get("feature"), a.get("task")), []).append(a)
    for rows in by_task.values():
        rows.sort(key=lambda r: (r.get("attempt") or 0, r.get("ts") or ""))

    first_pass = sum(1 for rows in by_task.values() if rows[0].get("outcome") in SUCCESS)
    histogram: dict[str, int] = {}
    for a in tries:
        for g in a.get("gates") or []:
            if not g.get("passed", g.get("exit") == 0):
                histogram[g.get("name", "?")] = histogram.get(g.get("name", "?"), 0) + 1
    escalations = [{"feature": a.get("feature"), "task": a.get("task"), "from": a.get("escalated_from"),
                    "to": a.get("lane"), "attempt": a.get("attempt")} for a in tries if a.get("escalated_from")]

    lanes: dict[str, dict] = {}
    for a in tries:
        lane = a.get("lane") or "?"
        entry = lanes.setdefault(lane, {"lane": lane, "attempts": 0, "succeeded": 0, "ms": []})
        entry["attempts"] += 1
        entry["succeeded"] += a.get("outcome") in SUCCESS
        if isinstance(a.get("duration_ms"), (int, float)):
            entry["ms"].append(a["duration_ms"])
    lane_rows = []
    for entry in sorted(lanes.values(), key=lambda e: e["lane"]):
        lane_rows.append({"lane": entry["lane"], "attempts": entry["attempts"], "succeeded": entry["succeeded"],
                          "success_rate": _rate(entry["succeeded"], entry["attempts"]),
                          "median_ms": _median(entry["ms"]) if entry["ms"] else None})

    task_ms = [sum(r.get("duration_ms") or 0 for r in rows) for rows in by_task.values()
               if any(isinstance(r.get("duration_ms"), (int, float)) for r in rows)]
    pairs = jev_pairs(attempts, read_jsonl(runs_dir(project) / "jev.jsonl"))
    matrix = {v: {"green": 0, "red": 0} for v in ("pass", "fail", "uncertain")}
    for p in pairs:
        matrix[p["verdict"]]["green" if p["gates_green"] else "red"] += 1
    agree = matrix["pass"]["green"] + matrix["fail"]["red"] + matrix["uncertain"]["red"]

    nudges = [n for n in read_jsonl(runs_dir(project) / "nudges.jsonl")
              if (feature is None or n.get("feature") in (None, feature))
              and (since is None or (parse_ts(n.get("ts")) or now()) >= since)]
    try:
        from dkify import nudge as nudge_mod

        progress = nudge_mod.progress_flags(project, nudges)
    except ImportError:
        progress = [None] * len(nudges)

    open_blockers = []
    features = {feature} if feature else {a.get("feature") for a in attempts if a.get("feature")}
    for name in sorted(f for f in features if f):
        fdir = project / ".dk" / "specs" / name
        open_blockers += [dict(b, feature=name) for b in blockers(fdir) if b["active"]]
    for a in attempts:
        for b in a.get("blockers") or []:
            if isinstance(b, dict) and str(b.get("status", "active")).lower() not in _INACTIVE \
                    and not any(o["id"] == b.get("id") for o in open_blockers):
                open_blockers.append({"feature": a.get("feature"), "id": b.get("id"), "title": b.get("title"),
                                      "status": b.get("status", "Active"), "active": True})

    per_task = []
    for (feat, task), rows in sorted(by_task.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        per_task.append({"feature": feat, "task": task, "attempts": len(rows), "first_outcome": rows[0].get("outcome"),
                         "last_outcome": rows[-1].get("outcome"), "lane": rows[-1].get("lane"),
                         "ms": sum(r.get("duration_ms") or 0 for r in rows), "commit": rows[-1].get("commit")})
    return {
        "schema": "dk.review.v1",
        "feature": feature,
        "since": since.isoformat() if since else None,
        "tasks": len(by_task),
        "attempts": len(tries),
        "first_pass": first_pass,
        "first_pass_rate": _rate(first_pass, len(by_task)),
        "attempts_per_task": round(len(tries) / len(by_task), 2) if by_task else None,
        "escalations": escalations,
        "gate_failures": dict(sorted(histogram.items(), key=lambda kv: (-kv[1], kv[0]))),
        "jev": {
            "judged": len(pairs),
            "matrix": matrix,
            "flagged_but_gates_green": [p for p in pairs if p["verdict"] != "pass" and p["gates_green"]],
            "passed_but_gates_red": [p for p in pairs if p["verdict"] == "pass" and not p["gates_green"]],
            "agreement": _rate(agree, len(pairs)),
        },
        "lanes": lane_rows,
        "median_task_ms": _median(task_ms) if task_ms else None,
        "nudges": {"sent": len(nudges), "delivered": sum(1 for n in nudges if n.get("delivered")),
                   "progress_followed": sum(1 for p in progress if p),
                   "timeline": [dict(n, progress=p) for n, p in zip(nudges, progress)]},
        "blockers": open_blockers,
        "per_task": per_task,
    }


def _median(values: list) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.0f}%"


def _ms(value: float | None) -> str:
    if value is None:
        return "—"
    seconds = value / 1000
    return f"{seconds:.0f}s" if seconds < 120 else f"{seconds / 60:.1f}m"


def review_markdown(data: dict) -> str:
    title = f"dkify review — {data['feature'] or 'all features'}" + (f" since {data['since']}" if data["since"] else "")
    out = [f"## {title}", ""]
    out.append(f"- **Tasks**: {data['tasks']} · **attempts**: {data['attempts']} "
               f"({data['attempts_per_task'] or '—'} per task)")
    out.append(f"- **First-pass rate**: {_pct(data['first_pass_rate'])} ({data['first_pass']}/{data['tasks']})")
    out.append(f"- **Median time per task**: {_ms(data['median_task_ms'])}")
    out.append(f"- **Escalations**: {len(data['escalations'])}"
               + "".join(f"\n  - {e['task']}: {e['from']} → {e['to']}" for e in data["escalations"]))
    out += ["", "### Gate failures", ""]
    out += [f"- `{name}` × {count}" for name, count in data["gate_failures"].items()] or ["- none"]
    j = data["jev"]
    out += ["", "### Jev vs gates", "",
            f"Agreement: **{_pct(j['agreement'])}** over {j['judged']} judged attempts.", "",
            "| Jev \\ gates | green | red |", "|---|---|---|"]
    out += [f"| {v} | {j['matrix'][v]['green']} | {j['matrix'][v]['red']} |" for v in ("pass", "fail", "uncertain")]
    for label, rows in (("Jev flagged, gates passed", j["flagged_but_gates_green"]),
                        ("Jev passed, gates failed", j["passed_but_gates_red"])):
        if rows:
            out.append(f"\n{label}: " + ", ".join(f"{p['task']} (#{p['attempt'] or '?'}, {p['verdict']})" for p in rows))
    out += ["", "### Lanes", "", "| lane | attempts | succeeded | rate | median |", "|---|---|---|---|---|"]
    out += [f"| {l['lane']} | {l['attempts']} | {l['succeeded']} | {_pct(l['success_rate'])} | {_ms(l['median_ms'])} |"
            for l in data["lanes"]] or ["| — | 0 | 0 | — | — |"]
    n = data["nudges"]
    out += ["", "### Nudges", "", f"Sent {n['sent']}, delivered {n['delivered']}, "
            f"followed by progress {n['progress_followed']}."]
    out += ["", "### Open blockers", ""]
    out += [f"- {b.get('feature')}: **{b['id']}** {b.get('title')} ({b.get('status')})" for b in data["blockers"]] or ["- none"]
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------- log (PR digest)


def log_digest(project: Path, feature: str | None, since: datetime | None) -> dict:
    data = review(project, feature, since)
    attempts = load_attempts(project, feature, since)
    failures = []
    for a in attempts:
        if a.get("outcome") in FAILED or a.get("outcome") == "blocked":
            failed = [g for g in a.get("gates") or [] if not g.get("passed", g.get("exit") == 0)]
            failures.append({"ts": a.get("ts"), "task": a.get("task"), "attempt": a.get("attempt"),
                             "outcome": a.get("outcome"), "gates": [g.get("name") for g in failed],
                             "logs": [g.get("log") for g in failed if g.get("log")], "run_id": a.get("run_id")})
    commits = sorted({a["commit"] for a in attempts if a.get("commit") and a.get("outcome") in SUCCESS})
    return {"schema": "dk.log.v1", **{k: data[k] for k in ("feature", "since", "tasks", "attempts", "first_pass_rate",
                                                             "escalations", "gate_failures", "blockers", "per_task")},
            "jev_agreement": data["jev"]["agreement"], "nudges_sent": data["nudges"]["sent"],
            "failures": failures, "commits": commits}


def log_markdown(data: dict) -> str:
    out = [f"### dkify log — {data['feature'] or 'all features'}", ""]
    out.append(f"{data['tasks']} tasks, {data['attempts']} attempts, first-pass {_pct(data['first_pass_rate'])}, "
               f"Jev agreement {_pct(data['jev_agreement'])}, {len(data['escalations'])} escalations, "
               f"{data['nudges_sent']} nudges.")
    out += ["", "| task | attempts | outcome | lane | time | commit |", "|---|---|---|---|---|---|"]
    out += [f"| {t['task']} | {t['attempts']} | {t['last_outcome']} | {t['lane'] or '—'} | {_ms(t['ms'])} | "
            f"{(t['commit'] or '')[:7] or '—'} |" for t in data["per_task"]] or ["| — | | | | | |"]
    if data["failures"]:
        out += ["", "**Failures**", ""]
        out += [f"- {f['task']} #{f['attempt'] or '?'} {f['outcome']}" + (f" — {', '.join(f['gates'])}" if f["gates"] else "")
                + (f" (`{f['logs'][0]}`)" if f["logs"] else "") for f in data["failures"]]
    if data["blockers"]:
        out += ["", "**Open blockers**", ""] + [f"- {b['id']} {b.get('title')}" for b in data["blockers"]]
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------- issue draft


def _bundle_file(bundle: Path, *names: str) -> Path | None:
    for name in names:
        for candidate in (bundle / name, bundle / "capture" / name):
            if candidate.is_file():
                return candidate
    return None


def _invocation(bundle: Path) -> dict:
    path = _bundle_file(bundle, "invocation.json", "argv.json")
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text())
    except ValueError:
        return {}
    return {"argv": data} if isinstance(data, list) else data if isinstance(data, dict) else {}


def _gate_logs(bundle: Path) -> dict[str, Path]:
    logs: dict[str, Path] = {}
    for base in (bundle / "gates", bundle / "capture" / "gates"):
        if base.is_dir():
            for path in sorted(base.iterdir()):
                if path.is_file():
                    logs.setdefault(path.name.split(".", 1)[0], path)
    return logs


def normalise_error(text: str) -> str:
    """The first error-looking line with volatile parts (numbers, hex, paths, times) masked."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    pick = next((l for l in lines if re.search(r"(Error|error:|FAILED|FAIL\b|Traceback|panic|assert)", l)), None)
    pick = pick or (lines[-1] if lines else "")
    pick = re.sub(r"(/[\w.\-]+)+/", "<path>/", pick)
    pick = re.sub(r"\b0x[0-9a-fA-F]+\b", "<hex>", pick)
    pick = re.sub(r"\b[0-9a-f]{7,40}\b", "<hex>", pick)
    pick = re.sub(r"\d+(\.\d+)?", "<n>", pick)
    return re.sub(r"\s+", " ", pick)[:300]


def signature(command: str, outcome: str, error: str, gate: str | None) -> str:
    raw = "\x1f".join([command, outcome, error, gate or ""])
    return "dk-sig-" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def _command_of(argv: list) -> str:
    words = []
    for token in argv[1:] if argv and os.path.basename(str(argv[0])) in ("dkify", "dkify.exe") else argv:
        token = str(token)
        if token.startswith("-"):
            continue
        if re.match(r"^T\d+$", token) or len(words) >= 2:
            break
        words.append(token)
    return " ".join(words) or "unknown"


def diff_stat(patch: str) -> list[tuple[str, int, int]]:
    stats: list[list] = []
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            stats.append([line.split(" b/", 1)[-1], 0, 0])
        elif stats and line.startswith("+") and not line.startswith("+++"):
            stats[-1][1] += 1
        elif stats and line.startswith("-") and not line.startswith("---"):
            stats[-1][2] += 1
    return [tuple(s) for s in stats]


def issue_draft(project: Path, run_id: str) -> dict:
    from dkify import __version__, build_sha

    bundle = runs_dir(project) / run_id
    if not bundle.is_dir():
        raise FileNotFoundError(f"no run bundle at {bundle.relative_to(project)}")
    attempts = [a for a in read_jsonl(runs_dir(project) / "tasks.jsonl") if a.get("run_id") == run_id]
    attempts.sort(key=lambda a: (a.get("attempt") or 0, a.get("ts") or ""))
    last = attempts[-1] if attempts else {}
    invocation = _invocation(bundle)
    argv = invocation.get("argv") or []
    logs = _gate_logs(bundle)
    failed_gate = next((g for g in reversed(last.get("gates") or []) if not g.get("passed", g.get("exit") == 0)), None)
    gate_name = (failed_gate or {}).get("name") or (next(iter(logs)) if logs else None)
    log_path = None
    if failed_gate and failed_gate.get("log") and (project / failed_gate["log"]).is_file():
        log_path = project / failed_gate["log"]
    elif gate_name and gate_name in logs:
        log_path = logs[gate_name]
    excerpt = tail_text(log_path, 3000) if log_path else ""
    error = normalise_error(excerpt or str(last.get("error", "")))
    outcome = last.get("outcome") or "unknown"
    command = _command_of(argv)
    sig = signature(command, outcome, error, gate_name)
    patch_path = _bundle_file(bundle, "diff-at-failure.patch", "diff.patch")
    stat = diff_stat(patch_path.read_text(errors="replace")) if patch_path else []
    config_diff = _bundle_file(bundle, "config.diff.json", "config.snapshot.json", "config-diff.json")
    sha = build_sha()
    feature, task = last.get("feature"), last.get("task")
    title = f"{command}: {task or run_id} {outcome}" + (f" at gate {gate_name}" if gate_name else "")
    rel = lambda p: os.path.relpath(p, project)  # noqa: E731
    body = [f"<!-- {sig} -->", f"## {title}", "",
            "### From", "",
            f"- Project: `{project.name}` · feature `{feature or '—'}` · task `{task or '—'}` · run `{run_id}`",
            f"- Agent: {last.get('agent') or '—'} · lane {last.get('lane') or '—'} · model {last.get('model') or '—'}", "",
            "### Version", "", f"- dkify {__version__}" + (f" ({sha[:12]})" if sha else " (unstamped checkout)"), "",
            "### Repro", "", "```", " ".join(map(str, argv)) or "(argv not captured)", "```"]
    if invocation.get("cwd"):
        body.append(f"cwd: `{invocation['cwd']}`")
    if config_diff:
        body.append(f"Config difference from defaults: `{rel(config_diff)}`")
    body += ["", "### Expected / Actual", "",
             f"- **Expected**: {task or 'the command'} passes its gates.",
             f"- **Actual**: outcome `{outcome}`" + (f", gate `{gate_name}` failed" if gate_name else "")
             + (f": `{error}`" if error else ""), ""]
    if excerpt:
        body += [f"### Failing gate log (`{rel(log_path)}`, last lines)", "", "```", excerpt.strip()[-2500:], "```", ""]
    body += ["### Diff at failure", ""]
    if stat:
        body += [f"- `{name}` +{add} −{rem}" for name, add, rem in stat]
        body.append(f"\nFull patch: `{rel(patch_path)}`")
    else:
        body.append("- no diff captured")
    body += ["", "### Attempts", "", "| # | outcome | lane | failed gates | ms |", "|---|---|---|---|---|"]
    for a in attempts:
        fg = ", ".join(g.get("name", "?") for g in a.get("gates") or [] if not g.get("passed", g.get("exit") == 0))
        body.append(f"| {a.get('attempt') or '?'} | {a.get('outcome')} | {a.get('lane') or '—'} | {fg or '—'} | "
                    f"{a.get('duration_ms') or '—'} |")
    if not attempts:
        body.append("| — | no attempts recorded for this run | | | |")
    body += ["", f"Signature: `{sig}` (sha256 of command, outcome, normalised error, gate)", "",
             "_Draft only: review it, then file it yourself (`gh issue create`)._"]
    return {"run_id": run_id, "title": title, "signature": sig, "command": command, "outcome": outcome,
            "gate": gate_name, "error": error, "body": "\n".join(body) + "\n"}


def find_duplicate(sig: str) -> dict | None:
    try:
        out = subprocess.run(["gh", "issue", "list", "--state", "all", "--search", sig, "--json", "number,title,url,state"],
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    try:
        issues = json.loads(out.stdout or "[]")
    except ValueError:
        return None
    return issues[0] if issues else None


# ----------------------------------------------------------------------------- prune


def prune(project: Path, cfg: dict, check: bool) -> dict:
    from dkify import config

    def days(key: str, default: int) -> float:
        return float(config.get(cfg, f"retention.{key}", default))

    current = now()
    cut_tasks = current - timedelta(days=days("tasks_days", 90))
    cut_fail = current - timedelta(days=days("failures_days", 60))
    cut_ok = current - timedelta(days=days("success_days", 14))
    runs = runs_dir(project)
    tasks_path = runs / "tasks.jsonl"
    lines = tasks_path.read_text(encoding="utf-8").splitlines() if tasks_path.is_file() else []
    keep, dropped = [], 0
    outcomes: dict[str, set] = {}
    for raw in lines:
        try:
            row = json.loads(raw)
        except ValueError:
            keep.append(raw)
            continue
        if row.get("run_id"):
            outcomes.setdefault(row["run_id"], set()).add(row.get("outcome"))
        stamp = parse_ts(row.get("ts"))
        if stamp is not None and stamp < cut_tasks:
            dropped += 1
        else:
            keep.append(raw)
    doomed: list[dict] = []
    if runs.is_dir():
        for path in sorted(runs.iterdir()):
            if not path.is_dir() or not (RUN_ID.match(path.name) or path.name in outcomes):
                continue
            stamp = _run_time(path)
            failed = bool(outcomes.get(path.name, set()) - SUCCESS) or not outcomes.get(path.name)
            if stamp < (cut_fail if failed else cut_ok):
                doomed.append({"path": str(path.relative_to(project)), "kind": "failure" if failed else "success",
                               "age_days": round((current - stamp).total_seconds() / 86400, 1)})
    refs = _old_attempt_refs(project, cut_fail)
    report = {"tasks_lines": dropped, "run_dirs": doomed, "refs": refs, "check": check}
    if check:
        return report
    if dropped:
        tmp = tasks_path.with_name(".tasks.jsonl.dkify-tmp")
        tmp.write_text("".join(l + "\n" for l in keep), encoding="utf-8")
        os.replace(tmp, tasks_path)
    import shutil

    for item in doomed:
        shutil.rmtree(project / item["path"], ignore_errors=True)
    for ref in refs:
        subprocess.run(["git", "update-ref", "-d", ref], cwd=project, capture_output=True, timeout=30)
    return report


def _run_time(path: Path) -> datetime:
    m = re.match(r"^(\d{8}T\d{6})", path.name)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%dT%H%M%S").astimezone(timezone.utc)
        except ValueError:
            pass
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)


def _old_attempt_refs(project: Path, cutoff: datetime) -> list[str]:
    try:
        out = subprocess.run(["git", "for-each-ref", "refs/dkify/attempts", "--format=%(refname) %(committerdate:unix)"],
                             cwd=project, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = []
    for line in out.stdout.splitlines() if out.returncode == 0 else []:
        ref, _, stamp = line.rpartition(" ")
        if stamp.isdigit() and datetime.fromtimestamp(int(stamp), timezone.utc) < cutoff:
            found.append(ref)
    return found


# ----------------------------------------------------------------------------- dashboard


def build_dashboard_data(project: Path, feature: str | None = None) -> dict:
    """The dashboard's data, schema `dk.dashboard.v1` (DK-OS renders the same shape later).

    {
      "schema": "dk.dashboard.v1",
      "generated_at": ISO-8601,
      "project": str,                    # directory name
      "feature": str | null,
      "pipeline": {"state", "current_stage", "stage_title", "exit_gate_type", "next_action"},
      "counts": {status: n},             # landed | awaiting-merge | runnable | waiting | held | failed
      "waves": [{"wave": n, "tasks": [{"id", "description", "status", "lane", "attempts", "outcome", "needs"}]}],
      "board": [{"run": str, "rows": [board.jsonl rows, latest per task]}],
      "failures": [{"ts", "feature", "task", "attempt", "outcome", "run_id",
                    "gates": [{"name", "log", "href"}]}],   # href is relative to the dashboard dir
      "metrics": {"tasks", "attempts", "first_pass_rate", "jev_agreement", "jev_matrix",
                  "first_pass_by_day": [{"day", "rate", "tasks"}]},
      "nudges": [{"ts", "text", "via", "delivered", "mode", "progress"}],
      "blockers": [{"id", "title", "status", "needs_human"}],
      "events": [last 20 events.jsonl rows]
    }
    Additive only: add keys, never rename or remove them.
    """
    fdir = feature_dir(project, feature)
    name = fdir.name if fdir else feature
    runs = runs_dir(project)
    stage = stage_status(fdir)
    states = task_states(project, fdir)
    counts: dict[str, int] = {}
    waves: dict[int, list] = {}
    for t in states:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
        waves.setdefault(t["wave"], []).append({k: t[k] for k in ("id", "description", "status", "lane", "attempts",
                                                                   "outcome", "needs")})
    board = []
    for path in sorted(runs.glob("*/board.jsonl")) if runs.is_dir() else []:
        latest: dict[str, dict] = {}
        for row in read_jsonl(path):
            latest[str(row.get("task") or row.get("worker") or len(latest))] = row
        if latest:
            board.append({"run": path.parent.name, "mtime": path.stat().st_mtime, "rows": list(latest.values())})
    board.sort(key=lambda b: -b.pop("mtime"))
    dash = runs / "dashboard"
    failures = []
    for a in reversed(load_attempts(project, name, None)):
        if a.get("outcome") not in FAILED and a.get("outcome") != "blocked":
            continue
        gates = []
        for g in a.get("gates") or []:
            if not g.get("passed", g.get("exit") == 0):
                log = g.get("log")
                gates.append({"name": g.get("name"), "log": log,
                              "href": os.path.relpath(project / log, dash).replace(os.sep, "/") if log else None})
        failures.append({k: a.get(k) for k in ("ts", "feature", "task", "attempt", "outcome", "run_id")} | {"gates": gates})
        if len(failures) >= 15:
            break
    data = review(project, name, None)
    by_day: dict[str, dict] = {}
    firsts: dict[tuple, dict] = {}
    for a in attempt_lines(load_attempts(project, name, None)):
        key = (a.get("feature"), a.get("task"))
        if key not in firsts or (a.get("attempt") or 0) < (firsts[key].get("attempt") or 0):
            firsts[key] = a
    for a in firsts.values():
        day = (a.get("ts") or "")[:10] or "?"
        entry = by_day.setdefault(day, {"day": day, "tasks": 0, "passed": 0})
        entry["tasks"] += 1
        entry["passed"] += a.get("outcome") in SUCCESS
    series = [{"day": d["day"], "tasks": d["tasks"], "rate": _rate(d["passed"], d["tasks"])}
              for d in sorted(by_day.values(), key=lambda d: d["day"])][-14:]
    events = read_jsonl(runs / "events.jsonl")[-20:]
    return {
        "schema": "dk.dashboard.v1",
        "generated_at": now().isoformat(timespec="seconds"),
        "project": project.name,
        "feature": name,
        "pipeline": {k: stage[k] for k in ("pipeline_state", "current_stage", "stage_title", "exit_gate_type",
                                            "next_action")},
        "counts": counts,
        "waves": [{"wave": w, "tasks": waves[w]} for w in sorted(waves)],
        "board": board,
        "failures": failures,
        "metrics": {"tasks": data["tasks"], "attempts": data["attempts"], "first_pass_rate": data["first_pass_rate"],
                    "jev_agreement": data["jev"]["agreement"], "jev_matrix": data["jev"]["matrix"],
                    "first_pass_by_day": series},
        "nudges": [{k: n.get(k) for k in ("ts", "text", "via", "delivered", "mode", "progress")}
                   for n in data["nudges"]["timeline"]][-30:],
        "blockers": [{k: b.get(k) for k in ("id", "title", "status", "needs_human")} for b in blockers(fdir)
                     if b["active"]],
        "events": events,
    }


def _json_for_script(data: dict) -> str:
    raw = json.dumps(data, default=str)
    return raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def write_dashboard(project: Path, feature: str | None = None) -> tuple[Path, dict]:
    data = build_dashboard_data(project, feature)
    dash = runs_dir(project) / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    found = paths.resolve("templates/dashboard.html", project)
    if not found:
        raise FileNotFoundError("templates/dashboard.html is missing from every share layer")
    page = found[1].read_text(encoding="utf-8").replace("/*DK_DATA*/null", _json_for_script(data))
    for name, content in (("data.json", json.dumps(data, indent=1, default=str)), ("index.html", page)):
        tmp = dash / f".{name}.dkify-tmp"
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, dash / name)
    return dash / "index.html", data


def serve_dashboard(project: Path, feature: str | None, port: int, open_browser: bool) -> int:
    """Localhost-only stdlib server rooted at .dk/runs, so failure-log links resolve.
    GET /dashboard/data.json rebuilds the data on every request; the page polls it."""
    import functools
    import http.server

    runs = runs_dir(project)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/", "/index.html"):
                self.send_response(302)
                self.send_header("Location", "/dashboard/index.html")
                self.end_headers()
                return
            if self.path.split("?", 1)[0] == "/dashboard/data.json":
                try:
                    write_dashboard(project, feature)
                except Exception as exc:  # keep serving the last good data
                    emit.warn(f"dashboard refresh failed: {exc}")
            super().do_GET()

        def end_headers(self) -> None:
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(runs)))
    url = f"http://127.0.0.1:{server.server_address[1]}/dashboard/index.html"
    emit.event("dashboard.serve", f"dashboard at {url} (Ctrl-C stops)", url=url)
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


# ----------------------------------------------------------------------------- CLI


def _project() -> Path:
    project = paths.find_project()
    if project is None:
        emit.event("error", "not inside a dkify project (no .dk/config.toml); run `dkify init`", log=False)
        raise SystemExit(2)
    return project


def _feature_name(project: Path, name: str | None) -> str | None:
    """For reports, --feature narrows; without it, the current feature, else all features."""
    fdir = feature_dir(project, name)
    return fdir.name if fdir else None


def cmd_review(args: argparse.Namespace) -> int:
    project = _project()
    try:
        data = review(project, _feature_name(project, args.feature), since_cutoff(args.since))
    except Exception as exc:  # FeatureError / bad --since
        emit.event("error", str(exc), log=False)
        return 2
    emit.result(data, review_markdown(data))
    return 0 if data["tasks"] else 3


def cmd_log(args: argparse.Namespace) -> int:
    project = _project()
    try:
        data = log_digest(project, _feature_name(project, args.feature), since_cutoff(args.since))
    except Exception as exc:
        emit.event("error", str(exc), log=False)
        return 2
    emit.result(data, log_markdown(data))
    return 0 if data["tasks"] else 3


def cmd_issue(args: argparse.Namespace) -> int:
    project = _project()
    try:
        draft = issue_draft(project, args.run_id)
    except FileNotFoundError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if args.dedupe:
        existing = find_duplicate(draft["signature"])
        if existing:
            emit.event("issue.duplicate", f"already filed: #{existing.get('number')} {existing.get('title')} "
                       f"{existing.get('url', '')} ({draft['signature']})", log=False,
                       signature=draft["signature"], issue=existing)
            emit.result({"duplicate": existing, **{k: draft[k] for k in ("run_id", "signature", "title")}})
            return 0
    emit.result({"duplicate": None, **draft}, draft["body"])
    return 0


def cmd_prune(args: argparse.Namespace) -> int:
    from dkify import config

    project = _project()
    report = prune(project, config.load(project)[0], args.check)
    verb = "would remove" if args.check else "removed"
    for item in report["run_dirs"]:
        emit.event("prune.run", f"{verb} {item['path']} ({item['kind']}, {item['age_days']} days)",
                   log=not args.check, **item)
    for ref in report["refs"]:
        emit.event("prune.ref", f"{verb} {ref}", log=not args.check, ref=ref)
    if report["tasks_lines"]:
        emit.event("prune.tasks", f"{verb} {report['tasks_lines']} expired lines from tasks.jsonl",
                   log=not args.check, lines=report["tasks_lines"])
    total = len(report["run_dirs"]) + len(report["refs"]) + report["tasks_lines"]
    emit.result(report, f"{'nothing to prune' if not total else f'{total} item(s) ' + verb}")
    return 1 if args.check and total else 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    project = _project()
    try:
        page, data = write_dashboard(project, args.feature)
    except Exception as exc:
        emit.event("error", f"dashboard: {exc}", log=False)
        return 2
    emit.event("dashboard.write", f"dashboard: {page.relative_to(project)} ({page.stat().st_size // 1024} KB)",
               path=str(page.relative_to(project)), feature=data["feature"])
    if args.serve:
        return serve_dashboard(project, args.feature, args.port, args.open)
    if args.open:
        import webbrowser

        webbrowser.open(page.as_uri())
    return 0


def _format_flags(p: argparse.ArgumentParser) -> None:
    fmt = p.add_mutually_exclusive_group()
    fmt.add_argument("--md", action="store_true", help="markdown (the default human output)")
    fmt.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="one JSON result line")


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("report", help="review, log, issue drafts and retention over .dk/runs")
    rs = p.add_subparsers(dest="report_command", metavar="<report>", required=True)

    r = rs.add_parser("review", help="first-pass rate, escalations, gate failures, Jev vs gates, lanes, nudges, blockers")
    r.add_argument("--feature", help="feature name, number or slug (default: this branch's feature, else all)")
    r.add_argument("--since", help="window: 24h, 7d, or an ISO date")
    _format_flags(r)
    r.set_defaults(fn=cmd_review)

    r = rs.add_parser("log", help="per-feature or per-window digest, pasteable into a PR")
    r.add_argument("--feature", help="feature name, number or slug (default: this branch's feature, else all)")
    r.add_argument("--since", help="window: 24h, 7d, or an ISO date")
    _format_flags(r)
    r.set_defaults(fn=cmd_log)

    r = rs.add_parser("issue", help="render an issue DRAFT from a run bundle (.dk/runs/<run_id>/); never files it")
    r.add_argument("run_id", help="the run directory name under .dk/runs/")
    r.add_argument("--dedupe", action="store_true", help="search GitHub issues for the signature; print the match instead")
    r.set_defaults(fn=cmd_issue)

    r = rs.add_parser("prune", help="delete expired task lines, run bundles and attempt refs per [retention]")
    r.add_argument("--check", action="store_true", help="delete nothing; list what would go; exit 1 if anything would")
    r.set_defaults(fn=cmd_prune)

    d = sub.add_parser("dashboard", help="write .dk/runs/dashboard/index.html + data.json (self-contained, offline)")
    d.add_argument("--feature", help="feature name, number or slug (default: this branch's feature)")
    d.add_argument("--serve", action="store_true", help="serve it on localhost and refresh data.json on each poll")
    d.add_argument("--port", type=int, default=8765, help="port for --serve (default 8765; 0 picks a free one)")
    d.add_argument("--open", action="store_true", help="open it in the browser")
    d.set_defaults(fn=cmd_dashboard)
