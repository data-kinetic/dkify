"""Reports over the local record of work, and the dashboard.

    dkify report review [--feature F] [--since 24h] [--md|--json]
    dkify report log    [--feature F] [--since 24h] [--md|--json]
    dkify report issue  <run_id> [--dedupe]
    dkify report prune  [--check] [--landed]
    dkify dashboard     [--feature F] [--serve [--port 8765]] [--open]

Metrics read tasks.jsonl, nudges.jsonl, events.jsonl, run bundles and swarm boards.
State comes from dkify.state, stage-status.md and memory/blockers.md.
Dashboard writes generated HTML/data; prune deletes only expired records per [retention]
and, with --landed, landed attempt refs. The small readers are shared with watch and nudge.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dkify import emit, paths, runlog
from dkify.runlog import read_jsonl, runs_dir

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


# --- stage-status.md (parsed by dkify.stage)


def stage_status(fdir: Path | None) -> dict:
    """Pipeline state, current stage, its rows and exit gate, and the Next action line."""
    from dkify import stage as stages

    out: dict = {"exists": False, "pipeline_state": None, "current_stage": None, "stage_title": None,
                 "exit_gate_type": None, "next_action": None, "rows": [], "signoff_pending": []}
    sf = stages.load(fdir) if fdir is not None else None
    if sf is None:
        return out
    out.update(exists=True, pipeline_state=sf.pipeline_state, current_stage=sf.pointer,
               next_action=sf.next_action or None)
    current = next((st for st in sf.stages if st.number == sf.pointer), None)
    if current is None:
        return out
    out.update(stage_title=current.title, exit_gate_type=current.fields.get("exit_gate_type"))
    for line in sf.lines[current.start + 1:current.end]:
        row = stages.STAGE_ROW.match(line.strip())
        if not row:
            continue
        text = line.strip()[row.end():].strip(" —-–")
        out["rows"].append({"glyph": row.group("glyph"), "task": row.group("id"), "text": text})
        if row.group("glyph") == "⏸" and "operator-sign-off" in text and not stages.signed_off(fdir, row.group("id")):
            out["signoff_pending"].append(row.group("id"))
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


# --- task states (folded by dkify.state, THE task-state reader)


def task_states(project: Path, fdir: Path | None) -> list[dict]:
    """Every tasks.md row with its display status: the `dkify.state` state (landed,
    awaiting_merge, held, waiting, runnable), except that a runnable or waiting row whose
    latest attempt failed shows as `failed` (it is still re-runnable)."""
    if fdir is None or not (fdir / "tasks.md").is_file():
        return []
    from dkify import state

    view = state.view(project, fdir)
    counts = Counter(line["task"] for line in attempt_lines(runlog.attempts(project, fdir.name)))
    latest = {tid: s.attempt or {} for tid, s in view.tasks.items()}
    waves = _waves([s.row for s in view.tasks.values()], latest)
    out = []
    for tid, s in view.tasks.items():
        row, attempt = s.row, latest[tid]
        status = s.state
        if status in (state.RUNNABLE, state.WAITING) and attempt.get("outcome") in FAILED:
            status = "failed"
        out.append({"id": tid, "description": row.description, "files": row.files, "needs": row.needs,
                    "status": status, "reasons": s.reasons, "wave": waves.get(tid, 1), "phase": row.phase,
                    "lane": attempt.get("lane") or row.model, "outcome": attempt.get("outcome"),
                    "attempts": counts.get(tid, 0), "done": row.done,
                    # #883: an `[intent:verify]` row is a person's evidence check, and the nudge must be able to see
                    # that before it advises `task verify` for one.
                    "intent": row.intent})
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
    """Lines that are attempts: drop `merged`, a line `feature rename` carried (`renamed_from`), and an `awaiting_merge`
    that restates an attempt (same feature, task and attempt number) already on record. A lane whose only line is
    `awaiting_merge` is a successful attempt."""
    seen: set[tuple] = set()
    out = []
    for line in lines:
        key = (line.get("feature"), line.get("task"), line.get("attempt"))
        if line.get("outcome") == "merged" or line.get("renamed_from") or (
                line.get("outcome") in LIFECYCLE and line.get("attempt") is not None and key in seen):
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
    """A Jev judgement (pass | fail | uncertain). skipped, error and skipped_too_large are not."""
    return value if value in runlog.JUDGED else None


def not_judged(attempts: list[dict]) -> list[dict]:
    """Each attempt a plugin gate (the jev connector among them) ran on without judging it: skipped, error,
    timeout. Left out of the matrix, so said here."""
    rows = []
    for line in attempt_lines(attempts):
        gates = dict(line["plugin_gates"]) if isinstance(line.get("plugin_gates"), dict) else {}
        rows += [{"feature": line.get("feature"), "task": line.get("task"), "attempt": line.get("attempt"),
                  "gate": gate, "verdict": verdict, "why": why}
                 for gate, (verdict, why) in runlog.unjudged(gates).items()]
    return rows


def jev_pairs(attempts: list[dict]) -> list[dict]:
    """(verdict, gates_green) per attempt, from its `plugin_gates.jev` (the jev connector, #546) alone."""
    pairs = []
    for line in attempt_lines(attempts):
        gates = line.get("plugin_gates") if isinstance(line.get("plugin_gates"), dict) else {}
        jev = gates.get("jev") if isinstance(gates.get("jev"), dict) else None
        verdict = _verdict((jev or {}).get("verdict"))
        if verdict:
            pairs.append({"feature": line.get("feature"), "task": line.get("task"), "attempt": line.get("attempt"),
                          "verdict": verdict, "gates_green": _gates_green(line), "flags": (jev or {}).get("flags", [])})
    return pairs


def compare_gate_lists(local: list[str], ci: list[str]) -> bool:
    """FR-006: the run's gate list, in order, against the local attempt's. Order is part of the claim."""
    return list(local) == list(ci)


def _gh_json(project: Path, *argv: str) -> object | None:
    import subprocess

    done = subprocess.run(["gh", *argv], cwd=project, capture_output=True, timeout=120)
    if done.returncode:
        return None
    try:
        return json.loads(done.stdout.decode(errors="replace") or "null")
    except ValueError:
        return None


def ci_gate_lists(project: Path, commits: list[str]) -> tuple[dict[str, dict], str | None]:
    """{sha: {gates, seconds, run_attempt}} for the commits that have a published `checkset-<sha>` (FR-009).

    The second value is why nothing could be read — no `gh`, no `origin`, a repo with no artifacts — so the caller can
    say "not comparable" instead of "unequal".
    """
    import shutil
    import subprocess
    import tempfile
    import zipfile

    from dkify import gitsrc, paths

    if not shutil.which("gh"):
        return {}, "gh not available"  # the tool first: without it, nothing else about the origin can be read
    url = (paths.git(project, "remote", "get-url", "origin") or "").strip()
    ident = gitsrc.identity(url) if url else ""
    if not ident.startswith("github.com/"):
        return {}, "no GitHub origin to read artifacts from"
    repo = ident.removeprefix("github.com/")
    listing = _gh_json(project, "api", f"repos/{repo}/actions/artifacts?per_page=100")
    if not isinstance(listing, dict):
        return {}, "gh could not list artifacts"
    wanted = set(commits)
    found: dict[str, dict] = {}
    for artifact in listing.get("artifacts") or []:
        sha = str((artifact.get("workflow_run") or {}).get("head_sha") or "")
        if sha in wanted and str(artifact.get("name") or "").startswith("checkset-"):
            found[sha] = {"id": artifact.get("id"), "name": artifact.get("name"), "seconds": None, "run_attempt": None}
    for sha, found_artifact in found.items():
        runs = _gh_json(project, "api", f"repos/{repo}/actions/runs?head_sha={sha}")
        run = ((runs or {}).get("workflow_runs") or [{}])[0] if isinstance(runs, dict) else {}
        created, updated = parse_ts(run.get("created_at")), parse_ts(run.get("updated_at"))
        if created and updated:
            found_artifact["seconds"] = round((updated - created).total_seconds(), 1)
        found_artifact["run_attempt"] = run.get("run_attempt")
        found_artifact["conclusion"] = run.get("conclusion")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "artifact.zip"
            done = subprocess.run(["gh", "api", f"repos/{repo}/actions/artifacts/{found_artifact['id']}/zip"],
                                  cwd=project, capture_output=True, timeout=120)
            if done.returncode:
                continue
            target.write_bytes(done.stdout)
            try:
                with zipfile.ZipFile(target) as bundle:
                    member = next(n for n in bundle.namelist() if n.endswith(".json"))
                    payload = [json.loads(line) for line in bundle.read(member).decode().splitlines()
                               if line.strip().startswith("{")]
            except (zipfile.BadZipFile, StopIteration, ValueError):
                continue
        gates = (payload[-1] if payload else {}).get("gates") or []
        found_artifact["gates"] = [str(g.get("name")) for g in gates]
    return {sha: value for sha, value in found.items() if value.get("gates")}, (None if found else "no checkset artifact for these commits")


def review(project: Path, feature: str | None = None, since: datetime | None = None,
           ci: bool = False) -> dict:
    """Everything `report review` prints, as one dict (also the dashboard's metrics)."""
    attempts = load_attempts(project, feature, since)
    tries = attempt_lines(attempts)
    by_task: dict[tuple, list[dict]] = {}
    for a in tries:
        by_task.setdefault((a.get("feature"), a.get("task")), []).append(a)
    for rows in by_task.values():
        rows.sort(key=lambda r: (r.get("attempt") or 0, r.get("ts") or ""))

    first_pass = sum(1 for rows in by_task.values() if rows[0].get("outcome") in SUCCESS)
    histogram = Counter(g.get("name", "?") for a in tries for g in a.get("gates") or []
                        if not g.get("passed", g.get("exit") == 0))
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
    lane_rows = [{"lane": e["lane"], "attempts": e["attempts"], "succeeded": e["succeeded"],
                  "success_rate": _rate(e["succeeded"], e["attempts"]), "median_ms": _median(e["ms"]) if e["ms"] else None}
                 for e in sorted(lanes.values(), key=lambda e: e["lane"])]

    task_ms = [sum(r.get("duration_ms") or 0 for r in rows) for rows in by_task.values()
               if any(isinstance(r.get("duration_ms"), (int, float)) for r in rows)]
    pairs = jev_pairs(attempts)
    matrix = {v: {"green": 0, "red": 0} for v in ("pass", "fail", "uncertain")}
    for p in pairs:
        matrix[p["verdict"]]["green" if p["gates_green"] else "red"] += 1
    # agreement is measured on decisive verdicts only: "uncertain" is Jev declining to call it
    agree = matrix["pass"]["green"] + matrix["fail"]["red"]
    decisive = sum(matrix[v]["green"] + matrix[v]["red"] for v in ("pass", "fail"))

    nudges = [n for n in read_jsonl(runs_dir(project) / "nudges.jsonl")
              if (feature is None or n.get("feature") in (None, feature)) and not n.get("held")
              and (since is None or (parse_ts(n.get("ts")) or now()) >= since)]
    from dkify import nudge as nudge_mod

    progress, acted = nudge_mod.progress_flags(project, nudges), nudge_mod.acted_flags(project, nudges)
    rails = [e for e in read_jsonl(runs_dir(project) / "events.jsonl") if e.get("event") in ("nudge.hold", "nudge.handoff")
             and (feature is None or e.get("feature") in (None, feature))
             and (since is None or (parse_ts(e.get("ts")) or now()) >= since)]
    held = dict(Counter(e.get("rail") or "other" for e in rails if e["event"] == "nudge.hold"))
    timed = [n["generator_ms"] for n in nudges if isinstance(n.get("generator_ms"), (int, float))]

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

    per_task = [{"feature": feat, "task": task, "attempts": len(rows), "first_outcome": rows[0].get("outcome"),
                 "last_outcome": rows[-1].get("outcome"), "lane": rows[-1].get("lane"),
                 "ms": sum(r.get("duration_ms") or 0 for r in rows), "commit": rows[-1].get("commit")}
                for (feat, task), rows in sorted(by_task.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1])))]
    gate_lists: list[dict] = []
    ci_block: dict = {"runs": 0, "median_seconds": None, "first_pass_green": None, "not_comparable": None}
    if ci:
        local: dict[str, list[str]] = {}
        for a in tries:  # the newest attempt per commit is the one a person ran
            sha, names = a.get("commit"), [str(g.get("name")) for g in a.get("gates") or []]
            if sha and names:
                local[str(sha)] = names
        published, why = ci_gate_lists(project, sorted(local))
        for sha, names in local.items():
            theirs = published.get(sha)
            gate_lists.append({"sha": sha, "local": names, "ci": (theirs or {}).get("gates"),
                               "equal": compare_gate_lists(names, theirs["gates"]) if theirs else None,
                               "why": None if theirs else (why or "no published gate list for this commit")})
        durations = [v["seconds"] for v in published.values() if v.get("seconds")]
        if durations:
            durations.sort()
            middle = len(durations) // 2
            ci_block["median_seconds"] = (durations[middle] if len(durations) % 2
                                          else round((durations[middle - 1] + durations[middle]) / 2, 1))
        first = [v for v in published.values() if v.get("run_attempt") == 1]
        if first:
            ci_block["first_pass_green"] = _rate(sum(1 for v in first if (v.get("conclusion") or "") == "success"),
                                                 len(first))
        ci_block["runs"] = len(published)
        if not published:
            ci_block["not_comparable"] = why
    return {
        "schema": "dk.review.v1",
        "feature": feature,
        "ci": ci_block,
        "gate_lists": gate_lists,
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
            "agreement": _rate(agree, decisive),
            "decisive": decisive,
            "uncertain": matrix["uncertain"]["green"] + matrix["uncertain"]["red"],
            "not_judged": not_judged(attempts),
        },
        "lanes": lane_rows,
        # #795: an attempt records the lane it was dispatched to; a fallback it ran on is not in the record, so every
        # lane number here is the declared one and the report says so rather than implying it measured dispatch.
        "lane_source": "declared",
        "median_task_ms": _median(task_ms) if task_ms else None,
        "nudges": {"sent": len(nudges), "delivered": sum(1 for n in nudges if n.get("delivered")),
                   "progress_followed": sum(1 for p in progress if p), "held": held,
                   "handed_off": sum(1 for e in rails if e["event"] == "nudge.handoff"),
                   "calls_avoided": sum(1 for e in rails if e.get("rail") == "no_change"), "median_generator_ms": _median(timed) if timed else None,
                   "named_target": sum(1 for a in acted if a is not None), "target_acted": sum(1 for a in acted if a),
                   "timeline": [dict(n, progress=p, acted=a) for n, p, a in zip(nudges, progress, acted)]},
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
    rows = data.get("gate_lists") or []
    if rows:
        block = data.get("ci") or {}
        out += ["", "### Gate lists: local vs the commit's replay", ""]
        for row in rows:
            if row.get("equal") is True:
                state = "equal"
            elif row.get("equal") is False:
                state = "**differs**"
            else:
                state = "not comparable"
            out.append(f"- `{str(row.get('sha'))[:12]}`: {state}"
                       + (f" — {row['why']}" if row.get("why") else ""))
            if row.get("equal") is False:
                out.append(f"  - local: {', '.join(row.get('local') or [])}")
                out.append(f"  - replay: {', '.join(row.get('ci') or [])}")
        if block.get("runs"):
            out.append("")
            out.append(f"- **Replay median**: {block.get('median_seconds')}s over {block['runs']} run(s) · "
                       f"**first-pass green**: {_pct(block.get('first_pass_green'))}")
    j = data["jev"]
    out += ["", "### Jev vs gates", "",
            f"Agreement: **{_pct(j['agreement'])}** over {j['decisive']} decisive verdict(s) "
            f"({j['uncertain']} uncertain, {j['judged']} judged in all).", "",
            "| Jev \\ gates | green | red |", "|---|---|---|"]
    out += [f"| {v} | {j['matrix'][v]['green']} | {j['matrix'][v]['red']} |" for v in ("pass", "fail", "uncertain")]
    for label, rows in (("Jev flagged, gates passed", j["flagged_but_gates_green"]),
                        ("Jev passed, gates failed", j["passed_but_gates_red"])):
        if rows:
            out.append(f"\n{label}: " + ", ".join(f"{p['task']} (#{p['attempt'] or '?'}, {p['verdict']})" for p in rows))
    if j.get("not_judged"):
        out.append("\nDid not judge: " + ", ".join(
            f"{r['task']} (#{r['attempt'] or '?'}, {r['gate']}: {r['verdict']}" + (f", {r['why']}" if r["why"] else "")
            + ")" for r in j["not_judged"]))
    out += ["", "### Lanes (declared: the lane each attempt was dispatched to, not a fallback it ran on)", "",
            "| lane | attempts | succeeded | rate | median |", "|---|---|---|---|---|"]
    out += [f"| {l['lane']} | {l['attempts']} | {l['succeeded']} | {_pct(l['success_rate'])} | {_ms(l['median_ms'])} |"
            for l in data["lanes"]] or ["| — | 0 | 0 | — | — |"]
    n = data["nudges"]
    out += ["", "### Nudges", "", f"Sent {n['sent']}, delivered {n['delivered']}, "
            f"followed by progress {n['progress_followed']}; named target acted on {n['target_acted']} of "
            f"{n['named_target']}; handed off {n.get('handed_off', 0)}; "
            f"held {sum(n.get('held', {}).values())}" + "".join(f", {k} {v}" for k, v in sorted(n.get("held", {}).items()))
            + f"; model calls avoided (no change) {n.get('calls_avoided', 0)}; median generator {_ms(n.get('median_generator_ms'))}."]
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
            "failures": failures, "commits": commits, "not_judged": data["jev"]["not_judged"]}


def log_markdown(data: dict) -> str:
    out = [f"### dkify log — {data['feature'] or 'all features'}", ""]
    out.append(f"{data['tasks']} tasks, {data['attempts']} attempts, first-pass {_pct(data['first_pass_rate'])}, "
               f"Jev agreement {_pct(data['jev_agreement'])}, {len(data['escalations'])} escalations, "
               f"{data['nudges_sent']} nudges.")
    out += ["", "| task | attempts | outcome | lane | wall (begin→verify) | commit |", "|---|---|---|---|---|---|"]
    out += [f"| {t['task']} | {t['attempts']} | {t['last_outcome']} | {t['lane'] or '—'} | {_ms(t['ms'])} | "
            f"{(t['commit'] or '')[:7] or '—'} |" for t in data["per_task"]] or ["| — | | | | | |"]
    if data["failures"]:
        out += ["", "**Failures**", ""]
        out += [f"- {f['task']} #{f['attempt'] or '?'} {f['outcome']}" + (f" — {', '.join(f['gates'])}" if f["gates"] else "")
                + (f" (`{f['logs'][0]}`)" if f["logs"] else "") for f in data["failures"]]
    if data.get("not_judged"):
        out += ["", "**Not judged by a plugin gate**", ""] + [
            f"- {r['task']} #{r['attempt'] or '?'} {r['gate']}: {r['verdict']}" + (f" ({r['why']})" if r["why"] else "")
            for r in data["not_judged"]]
    if data["blockers"]:
        out += ["", "**Open blockers**", ""] + [f"- {b['id']} {b.get('title')}" for b in data["blockers"]]
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------- issue draft


def _invocation(bundle: Path) -> dict:
    return paths.json_doc(bundle / runlog.INVOCATION) or {}


def _gate_logs(bundle: Path) -> dict[str, Path]:
    base = bundle / "gates"
    return {p.name.removesuffix(".log"): p for p in sorted(base.glob("*.log"))} if base.is_dir() else {}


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
    patch_path = bundle / runlog.DIFF if (bundle / runlog.DIFF).is_file() else None
    stat = diff_stat(patch_path.read_text(errors="replace")) if patch_path else []
    config_diff = invocation.get("config_diff") or {}
    recorded = invocation.get("dkify") or {}
    version, sha = recorded.get("version") or __version__, recorded.get("sha") or build_sha()
    feature, task = last.get("feature"), last.get("task")
    title = f"{command}: {task or run_id} {outcome}" + (f" at gate {gate_name}" if gate_name else "")
    rel = lambda p: os.path.relpath(p, project)  # noqa: E731
    body = [f"<!-- {sig} -->", f"## {title}", "",
            "### From", "",
            f"- Project: `{project.name}` · feature `{feature or '—'}` · task `{task or '—'}` · run `{run_id}`",
            f"- Agent: {last.get('agent') or '—'} · lane {last.get('lane') or '—'} · model {last.get('model') or '—'}", "",
            "### Version", "", f"- dkify {version}" + (f" ({sha[:12]})" if sha else " (unstamped checkout)"), "",
            "### Repro", "", "```", " ".join(map(str, argv)) or "(argv not captured)", "```"]
    if invocation.get("cwd"):
        body.append(f"cwd: `{invocation['cwd']}`")
    spans = read_jsonl(bundle / runlog.SPANS)
    if spans:
        body.append("Timings: " + ", ".join(f"{sp.get('phase')} {(sp.get('ms') or 0) / 1000:.1f}s" for sp in spans))
    if config_diff:
        body.append("Config difference from defaults: " + ", ".join(
            f"`{k} = {json.dumps(v.get('value') if isinstance(v, dict) else v, default=str)}`"
            + (f" ({v['layer']})" if isinstance(v, dict) and v.get("layer") else "") for k, v in sorted(config_diff.items())))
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


def find_duplicate(sig: str, repo: str) -> dict | None:
    """The first issue in `repo` (OWNER/NAME) carrying `sig`: always an explicit repo, never the cwd's (#547)."""
    try:
        out = subprocess.run(["gh", "issue", "list", "--repo", repo, "--state", "all", "--search", sig,
                              "--json", "number,title,url,state"],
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


def prune(project: Path, cfg: dict, check: bool, landed: bool = False) -> dict:
    from dkify import config

    def days(key: str, default: int) -> float:
        return float(config.get(cfg, f"retention.{key}", default))

    config.refuse(cfg, "retention")  # `true` is 1 to Python: one day, and everything older would go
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
    refs += [r for r in _landed_attempt_refs(project) if r not in refs] if landed else []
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
    from dkify import proc

    report["failed"] = {}
    for ref in refs:  # update-ref runs the reference-transaction hook
        code, _, err, late = proc.run(["git", "update-ref", "-d", ref], cwd=project, timeout=30, watchdog=False)
        if code or late:
            report["failed"][ref] = err.decode(errors="replace").strip() or ("timed out" if late else f"exit {code}")
    report["refs"] = [r for r in refs if r not in report["failed"]]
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
    out = paths.git(project, "for-each-ref", "refs/dkify/attempts", "--format=%(refname) %(committerdate:unix)")
    found = []
    for line in (out or "").splitlines():
        ref, _, stamp = line.rpartition(" ")
        if stamp.isdigit() and datetime.fromtimestamp(int(stamp), timezone.utc) < cutoff:
            found.append(ref)
    return found


def _landed_attempt_refs(project: Path) -> list[str]:
    """Attempt refs whose task `state.view` calls landed: its row ticked, or its done commit in HEAD (a lane's
    mirrored `done` whose merge conflicted is awaiting_merge, and keeps its refs). A ref no record names (its
    run's lines pruned, a hand-made ref) or whose feature cannot be read cannot be verified, so it is kept."""
    from dkify import features, state

    rows = runlog.attempts(project)
    owner = {r.get("attempt_ref") or f"refs/dkify/attempts/{r.get('run_id')}/{r.get('task')}": (r.get("feature"), r.get("task"))
             for r in rows if r.get("run_id") or r.get("attempt_ref")}
    refs = [ref for ref in (paths.git(project, "for-each-ref", "refs/dkify/attempts", "--format=%(refname)") or "").split()
            if ref in owner]
    known, landed = set(features.all_features(project)), {}
    for feature in {owner[ref][0] for ref in refs} & known:
        try:
            landed[feature] = state.view(project, features.specs_dir(project) / feature).landed
        except (OSError, UnicodeDecodeError, ValueError):
            pass
    return [ref for ref in refs if owner[ref][1] in landed.get(owner[ref][0], ())]


# ----------------------------------------------------------------------------- dashboard


def build_dashboard_data(project: Path, feature: str | None = None) -> dict:
    """The dashboard's data, schema `dk.dashboard.v1` (DK-OS renders the same shape later).

    {
      "schema": "dk.dashboard.v1",
      "generated_at": ISO-8601,
      "project": str,                    # directory name
      "feature": str | null,
      "pipeline": {"state", "current_stage", "stage_title", "exit_gate_type", "next_action"},
      "counts": {status: n},             # dkify.state states + failed (a re-runnable failed row)
      "waves": [{"wave": n, "tasks": [{"id", "description", "status", "lane", "attempts", "outcome", "needs"}]}],
      "board": [{"run": str, "rows": [board.jsonl rows, latest per task]}],
      "failures": [{"ts", "feature", "task", "attempt", "outcome", "run_id",
                    "gates": [{"name", "log", "href"}]}],   # href is relative to the dashboard dir
      "metrics": {"tasks", "attempts", "first_pass_rate", "jev_agreement", "jev_matrix",
                  "not_judged": {"count", "latest": [last 5 `not_judged()` rows]},
                  "first_pass_by_day": [{"day", "rate", "tasks"}]},
      "nudges": [{"ts", "text", "via", "delivered", "mode", "progress", "acted"}],
      "nudge_funnel": {"sent", "delivered", "progress_followed", "held", "handed_off", "calls_avoided",
                       "median_generator_ms", "named_target", "target_acted"},
      "blockers": [{"id", "title", "status", "needs_human"}],
      "events": [last 20 events.jsonl rows],
      ... and the Status UI's (FR-026), each null / [] when its file is absent or malformed: "versions",
      "assumptions", "lane_benchmarks": {"local", "baseline"}, "context_hygiene", "healed_runs", "advisories",
      "tag_dictionary", "constitution_scores" (shapes: `_status` and its readers)
    }
    Additive only: add keys, never rename or remove them.
    """
    fdir = feature_dir(project, feature)
    name = fdir.name if fdir else feature
    runs = runs_dir(project)
    stage = stage_status(fdir)
    states = task_states(project, fdir)
    counts = dict(Counter(t["status"] for t in states))
    waves: dict[int, list] = {}
    for t in states:
        waves.setdefault(t["wave"], []).append({k: t[k] for k in ("id", "description", "status", "lane", "attempts",
                                                                   "outcome", "needs")})
    board = []
    for path in sorted(runs.glob("*/board.jsonl")) if runs.is_dir() else []:
        latest: dict[str, dict] = {}
        for row in read_jsonl(path):
            latest[str(row.get("task") or row.get("worker") or len(latest))] = row
        if latest:
            manifest = paths.json_doc(path.parent / "swarm.json") or {}  # #666: a merged wave that is not green on the full gates says so
            board.append({"run": path.parent.name, "mtime": path.stat().st_mtime, "rows": list(latest.values()),
                          "unverified": manifest.get("status") == "unverified", "full_gates": manifest.get("full_gates")})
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
    all_events, skipped = read_jsonl(runs / "events.jsonl"), data["jev"]["not_judged"]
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
                    "not_judged": {"count": len(skipped), "latest": skipped[-5:]}, "first_pass_by_day": series},
        "nudges": [{k: n.get(k) for k in ("ts", "text", "via", "delivered", "mode", "progress", "acted")}
                   for n in data["nudges"]["timeline"]][-30:],
        "nudge_funnel": {k: v for k, v in data["nudges"].items() if k != "timeline"},
        "blockers": [{k: b.get(k) for k in ("id", "title", "status", "needs_human")} for b in blockers(fdir)
                     if b["active"]],
        "events": all_events[-20:],
    } | _status(project, fdir, runs, all_events)


def _safe(fn, default):
    try:
        return fn()
    except Exception:  # noqa: BLE001 — one Status UI reader never breaks the dashboard: its panel shows the gap
        return default


def advisories(project: Path) -> list[dict]:
    """DK-OS's advisories for incident fingerprints, newest first, or []: ops_dir/advisories.json is a
    `dk.incident.advisories.v1` whose `advisories` maps each fingerprint to one `dk.incident.advisory.v1`
    `{fingerprint, status: open|fixed|wontfix, fixed_in: the first dkify release with the fix, hint, advised_at}` (seam D165)."""
    from dkify import config

    rows = (paths.json_doc(config.ops_dir(project) / "advisories.json", "dk.incident.advisories.v1") or {}).get("advisories")
    rows = [a for a in rows.values() if isinstance(a, dict) and isinstance(a.get("fingerprint"), str)] if isinstance(rows, dict) else []
    return sorted(rows, key=lambda a: str(a.get("advised_at") or ""), reverse=True)[:50]


def assumptions(fdir: Path | None) -> list[dict]:
    """The spec's assumptions: `## Clarifications` bullets marked `(source: assumption…)`, every `## Assumptions` bullet."""
    out = []
    for section in re.split(r"^## ", (fdir / "spec.md").read_text() if fdir else "", flags=re.M)[1:]:
        title, _, body = section.partition("\n")
        kind = title.strip().lower()
        for item in re.split(r"^\s*[-*] ", body, flags=re.M)[1:] if kind.startswith(("clarifications", "assumptions")) else []:
            item = " ".join(item.split("\n#")[0].split())
            if kind.startswith("assumptions") or "(source: assumption" in item:
                out.append({"text": item[:400], "source": f"spec.md § {title.strip()}"})
    return out[:20]


def _versions(project: Path, cfg: dict) -> dict:
    import platform

    from dkify import __version__, build_sha, config, install, validate

    harness = [{"id": p.parent.name, "verified": None} for p in sorted(paths.harness_base(project).glob(f"*/{validate.HARNESS_FILE}"))]
    harness += _safe(lambda: [{"id": r["name"], "verified": r["state"] == "ok"} for r in install.list_rows(project, "harness")], [])
    ops = config.ops_dir(project)
    return {"dkify_version": __version__, "dkify_sha": build_sha(), "python_version": platform.python_version(),
            "stack": cfg.get("stack"), "harness": harness, "dkos_connected": ops.is_dir(),
            "telemetry": _safe(lambda: (paths.json_doc(ops / "community.json") or {}).get("telemetry"), None)}


def _hygiene(events: list[dict]) -> dict:
    rows = [e for e in events if e.get("event") == "task.usage" and isinstance(e.get("tokens"), dict)]
    tok = lambda k: sum(r["tokens"].get(k) or 0 for r in rows)  # noqa: E731
    seen = [r["compactions"] for r in rows if isinstance(r.get("compactions"), list)]
    return {"measured": len(rows), "cache_hit_rate": _rate(tok("cache_read"), tok("prompt") + tok("cache_read") + tok("cache_write")),
            "compactions_per_task": round(sum(map(len, seen)) / len(seen), 2) if seen else None,
            "rereads": sum(c.get("rereads_after") or 0 for s in seen for c in s if isinstance(c, dict))}


def _baseline(doc: dict | None, stack: str) -> dict | None:
    """DK-OS's `dk.benchmarks.v1` for this repo's stack: per lane the cohort with the most contributors, the headline
    rates weighted by contributors. None when no cohort is of this stack (DK-OS publishes one only above `threshold`)."""
    rows = [c for c in (doc or {}).get("cohorts") or () if isinstance(c, dict) and c.get("stack") == stack and c.get("lane")]
    lanes: dict[str, dict] = {}
    for c in sorted(rows, key=lambda c: -(c.get("contributors") or 0)):
        lanes.setdefault(c["lane"], {"model": c.get("model"), "contributors": c.get("contributors"), "median_ms": c.get("median_ms"),
                                     "first_pass_rate": c.get("first_pass_rate"), "cost_usd": c.get("cost_usd_per_task")})

    def mean(key: str) -> float | None:
        have = [(c[key], c.get("contributors") or 0) for c in rows if isinstance(c.get(key), (int, float))]
        return round(sum(v * n for v, n in have) / w, 4) if (w := sum(n for _, n in have)) else None

    return {"cohort": stack, "generated_at": doc.get("generated_at"), "window": doc.get("window"), "threshold": doc.get("threshold"),
            "baseline": {"lanes": lanes, **{k: mean(k) for k in ("first_pass_rate", "cache_hit_rate", "compactions_per_task")}}
            } if rows else None


def _tag_dictionary(cfg: dict) -> list[dict]:
    from dkify import tags

    shipped, mine = tags.catalog(), {t["id"]: t["active"] for t in tags.load(cfg, strict=False)[0]}
    return [{"id": i, "title": (shipped.get(i) or (cfg.get("tags") or {}).get(i) or {}).get("title", ""),
             "active": bool(mine.get(i)), "configured": i in mine, "source": "dictionary" if i in shipped else "custom"}
            for i in sorted(set(shipped) | set(mine))]


def _status(project: Path, fdir: Path | None, runs: Path, events: list[dict]) -> dict:
    """The Status UI's keys (FR-026). Every reader degrades on its own; no tag self-test (too slow for a poll)."""
    from dkify import config, constitution, stack

    cfg = _safe(lambda: config.load(project)[0], {})
    whole = _safe(lambda: review(project), {})
    heal = _safe(lambda: sorted(runs.glob("*/heal.json"), key=lambda p: -p.stat().st_mtime)[:40], [])
    keys = ("id", "title", "binding", "active", "score", "fleet_score")
    return {"versions": _safe(lambda: _versions(project, cfg), None),
            "assumptions": _safe(lambda: assumptions(fdir), []),
            "lane_benchmarks": {"local": {"lanes": whole.get("lanes") or [], "first_pass_rate": whole.get("first_pass_rate")},
                                "baseline": _safe(lambda: _baseline(paths.json_doc(config.ops_dir(project) / "benchmarks.json",
                                                                              "dk.benchmarks.v1"), stack.effective(project, cfg.get("stack"))), None)},
            "context_hygiene": _safe(lambda: _hygiene(events), None),
            "healed_runs": [{k: v for k, v in d.items() if k != "redacted_patch"}  # up to 64 KB each: the page stays small
                            for d in (paths.json_doc(p, "dk.heal.patch.v1") for p in heal) if d][:10],
            "tag_dictionary": _safe(lambda: _tag_dictionary(cfg), []),
            "constitution_scores": _safe(lambda: [{k: p.get(k) for k in keys} for p in
                                                  (constitution.build(project, scores=True) or {}).get("principles") or []], []),
            "advisories": _safe(lambda: advisories(project), [])}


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

    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(runs)))
    except OSError as exc:
        emit.event("error", f"dashboard: cannot listen on 127.0.0.1:{port}: {exc}; "
                   "retry with `dkify dashboard --serve --open --port 0` to pick a free port", log=False)
        return 2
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


def _feature_name(project: Path, name: str | None) -> str | None:
    """For reports, --feature narrows; without it, the current feature, else all features."""
    fdir = feature_dir(project, name)
    return fdir.name if fdir else None


def cmd_review(args: argparse.Namespace) -> int:
    project = paths.require_project()
    try:
        data = review(project, _feature_name(project, args.feature), since_cutoff(args.since),
                      ci=getattr(args, "ci", False))
    except Exception as exc:  # FeatureError / bad --since
        emit.event("error", str(exc), log=False)
        return 2
    emit.result(data, review_markdown(data))
    if getattr(args, "ci", False):
        rows = data.get("gate_lists") or []
        comparable = [r for r in rows if r["equal"] is not None]
        if not comparable:
            return 3  # nothing to compare: no artifact, no gh, no GitHub origin
        return 0 if all(r["equal"] for r in comparable) else 1
    return 0 if data["tasks"] else 3


def cmd_log(args: argparse.Namespace) -> int:
    project = paths.require_project()
    try:
        data = log_digest(project, _feature_name(project, args.feature), since_cutoff(args.since))
    except Exception as exc:
        emit.event("error", str(exc), log=False)
        return 2
    emit.result(data, log_markdown(data))
    return 0 if data["tasks"] else 3


def cmd_issue(args: argparse.Namespace) -> int:
    project = paths.require_project()
    if args.dedupe and not args.repo:
        emit.event("error", "--dedupe needs --repo OWNER/NAME: the repo whose issues to search", log=False)
        return 2
    try:
        draft = issue_draft(project, args.run_id)
    except FileNotFoundError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if args.dedupe:
        existing = find_duplicate(draft["signature"], args.repo)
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

    project = paths.require_project()
    report = prune(project, config.load(project)[0], args.check, args.landed)
    verb = "would remove" if args.check else "removed"
    for item in report["run_dirs"]:
        emit.event("prune.run", f"{verb} {item['path']} ({item['kind']}, {item['age_days']} days)",
                   log=not args.check, **item)
    for ref in report["refs"]:
        emit.event("prune.ref", f"{verb} {ref}", log=not args.check, ref=ref)
    for ref, why in report.get("failed", {}).items():
        emit.event("prune.ref_failed", f"could not remove {ref}: {why}", ref=ref, error=why)
    if report["tasks_lines"]:
        emit.event("prune.tasks", f"{verb} {report['tasks_lines']} expired lines from tasks.jsonl",
                   log=not args.check, lines=report["tasks_lines"])
    total = len(report["run_dirs"]) + len(report["refs"]) + report["tasks_lines"]
    failed = f"; {len(report['failed'])} ref(s) could not be removed" if report.get("failed") else ""
    emit.result(report, f"{'nothing to prune' if not total else f'{total} item(s) ' + verb}{failed}")
    return 1 if (args.check and total) or report.get("failed") else 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    project = paths.require_project()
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
    p.add_argument("--md", action="store_true", help="markdown, the default human output (--json: one JSON result line)")


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("report", help="review, log, issue drafts and retention over .dk/runs")
    rs = p.add_subparsers(dest="report_command", metavar="<report>", required=True)

    r = rs.add_parser("review", help="first-pass rate, escalations, gate failures, Jev vs gates, lanes, nudges, blockers")
    r.add_argument("--feature", help="feature name, number or slug (default: this branch's feature, else all)")
    r.add_argument("--since", help="window: 24h, 7d, or an ISO date")
    r.add_argument("--ci", action="store_true",
                   help="compare each commit's published `checkset-<sha>` gate list with the local attempt's (exit 3: "
                        "nothing comparable)")
    _format_flags(r)
    r.set_defaults(fn=cmd_review)

    r = rs.add_parser("log", help="per-feature or per-window digest, pasteable into a PR")
    r.add_argument("--feature", help="feature name, number or slug (default: this branch's feature, else all)")
    r.add_argument("--since", help="window: 24h, 7d, or an ISO date")
    _format_flags(r)
    r.set_defaults(fn=cmd_log)

    r = rs.add_parser("issue", help="render an issue DRAFT from a run bundle (.dk/runs/<run_id>/); never files it")
    r.add_argument("run_id", help="the run directory name under .dk/runs/")
    r.add_argument("--dedupe", action="store_true", help="search --repo's issues for the signature; print the match instead")
    r.add_argument("--repo", metavar="OWNER/NAME", help="the GitHub repo --dedupe searches (required with it)")
    r.set_defaults(fn=cmd_issue)

    r = rs.add_parser("prune", help="delete expired task lines, run bundles and attempt refs per [retention]")
    r.add_argument("--check", action="store_true", help="delete nothing; list what would go; exit 1 if anything would")
    r.add_argument("--landed", action="store_true", help="also delete attempt refs whose task's latest attempt record "
                   "is done or merged, whatever their age (a ref no record names is kept)")
    r.set_defaults(fn=cmd_prune)

    d = sub.add_parser("dashboard", help="write .dk/runs/dashboard/index.html + data.json (self-contained, offline)")
    d.add_argument("--feature", help="feature name, number or slug (default: this branch's feature)")
    d.add_argument("--serve", action="store_true", help="serve it on localhost and refresh data.json on each poll")
    d.add_argument("--port", type=int, default=8765, help="port for --serve (default 8765; 0 picks a free one)")
    d.add_argument("--open", action="store_true", help="open it in the browser")
    d.set_defaults(fn=cmd_dashboard)
