"""Nudge: when work stalls, ask a cheap LLM for the single best next instruction.

    dkify nudge [--feature F] [--dry-run] [--send]
    dkify hook stop            -> on_stop(root, payload)

1. Build a state packet: stage + Next action, runnable tasks, the last failures with gate
   log excerpts (<= 2 KB each), open blockers, the last 20 events, the last CI/watch
   findings, and the nudge history.
2. Check the rails. The nudge never fires when:
   - the user ran /dk-stop (marker `.dk/runs/nudge.stop`);
   - an active blocker needs a human (memory/blockers.md);
   - an exit gate needs sign-off (an operator-sign-off deferral with no signed
     verification/<T>.md) or a stage close is pending (pipeline state `closing`, or every
     row of the current stage is ✅/⏸);
   - a prepared swarm wave of the feature has a lane at work, seen within WAVE_QUIET_S (no notice, not counted);
   - `max_consecutive` nudges (or no-change holds) in a row were followed by no progress
     (progress = a commit that is not only `docs(...)` checkpoints, a change to tasks.md,
     blockers.md, stage-status.md or memory/build.json, or a passing gate or judge verdict)
     -> `nudge.handoff` + one notification per stall instead;
   - more than `max_per_hour` nudges in the last hour;
   - less than `min_interval_s` since the last nudge, doubled for each nudge in a row
     without progress (120, 240, 480 s ...);
   - the packet is the last nudge's and nothing progressed since (`no change`: no model call).
   During a swarm wave the packet and progress also read its worker worktrees; the packet lists its lanes, not its rows.
3. Generate with `[nudge] via` (auto = the first configured agent CLI on PATH):
   claude -p, text only (fast lane; Claude Code 2.1.101 or newer, else refused), codex exec
   --json, or OpenRouter. Text only; the prompt is `templates/nudge-prompt.md` (versioned,
   overridable via paths.resolve). The model answers with one instruction (<= 80 words) or
   `NO_NUDGE: <reason>`.
   `nudge.allowed_via` bounds where the packet may go (default: the configured agents, and an
   explicit via): a set OPENROUTER_API_KEY alone never sends it to OpenRouter. In the Stop hook
   the generator gets at most the hook's timeout less 5 s. Every string of the prompt's packet is
   redacted (secrets, and the project's error-severity tag greps) before it leaves.
4. Deliver per mode and log to `.dk/runs/nudges.jsonl`:
   {ts, feature, packet_hash, text, via, delivered, mode, head, done_rows, source, generator_ms}.

Exit codes (dkify nudge): 0 a nudge was produced, 1 handed off to a human or the
generator failed, 2 usage (no generator / not a project), 3 nothing to nudge (a rail
held, or the model said NO_NUDGE).
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Callable

from dkify import emit, paths, runlog
from dkify.runlog import runs_dir as runs

NUDGE, HANDOFF, USAGE, NOTHING = 0, 1, 2, 3
MAX_WORDS = 80
EXCERPT = 2048
HOOK_MARGIN_S = 5
DOCS_ONLY = re.compile(r"docs(\(.*\))?!?:")
TASK_ID, VERB = re.compile(r"\bT\d{3,}\b"), re.compile(r"(?:dkify |/dk-)([a-z]+)")
STAMP = re.compile(r"(^|_)(ts|at|time|timestamp|updated|date)$")
EVENTS_TAIL = 128 * 1024  # the packet's last 20 events come from the end of events.jsonl, never all of it
WAVE_QUIET_S = 3600  # a swarm lane silent this long is a stall, not a wave in flight (D-20261025-nudge-wave-rail)
generator_seconds = 0.0  # time in the model call, which the hook budget leaves out (hooks.run)


# ----------------------------------------------------------------------------- state


def gate_state(project: Path, fdir: Path | None) -> dict:
    """What the rails read before any packet: stage-status.md, blockers.md and a prepared swarm wave, no git."""
    from dkify import report

    stage = report.stage_status(fdir)
    return {"feature": fdir.name if fdir else None, "wave": live_wave(project, fdir.name) if fdir else None,
            "stage": {k: stage[k] for k in ("pipeline_state", "current_stage", "stage_title", "exit_gate_type")},
            "next_action": stage["next_action"], "blockers": [b for b in report.blockers(fdir) if b["active"]],
            "_stage_rows": stage["rows"], "_signoff_pending": stage["signoff_pending"]}


def build_packet(project: Path, fdir: Path | None, light: dict | None = None) -> dict:
    from dkify import report

    light = light or gate_state(project, fdir)
    feature, wave = light["feature"], light.get("wave")
    in_wave = {lane["task"] for lane in wave["lanes"]} if wave else set()  # a prepared wave's rows are not runnable
    states = [dict(t, status="in_wave") if t["id"] in in_wave else t for t in report.task_states(project, fdir)]
    attempts = [a for a in read_runs(project, "tasks.jsonl") if a.get("feature") == feature]
    latest = {a.get("task"): a.get("outcome") for a in attempts}
    landed = {t["id"] for t in states if t["status"] == "landed"} | {
        t for t, o in latest.items() if o in ("done", "merged", "awaiting_merge")}
    failures = []
    for a in reversed(attempts):
        if a.get("outcome") not in report.FAILED or a.get("task") in landed:  # superseded: it landed since
            continue
        gate = next((g for g in a.get("gates") or [] if not g.get("passed", g.get("exit") == 0)), {})
        log = gate.get("log")  # relative to the tree that ran it: a lane's worktree, or this checkout
        excerpt = report.tail_text(Path(a.get("_root") or project) / log, EXCERPT) if log else ""
        failures.append({"task": a.get("task"), "attempt": a.get("attempt"), "outcome": a.get("outcome"),
                         "gate": gate.get("name"), "log": log, "excerpt": excerpt})
        if len(failures) >= 3:
            break
    events = [{k: v for k, v in e.items() if k in ("ts", "event", "message", "task", "feature")}
              for e in read_runs(project, "events.jsonl", EVENTS_TAIL) if not str(e.get("event", "")).startswith("nudge")
              and not (e.get("event") == "hook.block" and e.get("hook") == "stop")  # its own nudges
              and not (e.get("event") == "incident" and e.get("kind") == "hook_slow")  # its own telemetry
              and e.get("event") != "swarm.stash"][-20:]  # an older dkify's stash advice: dkify never stashes (825)
    findings = []
    watch_dir = runs(project) / "watch"
    for path in sorted(watch_dir.glob("*.jsonl")) if watch_dir.is_dir() else []:
        for row in runlog.read_jsonl_tail(path):
            if row.get("event") in ("review_finding", "checks_settled", "ci_completed", "task_state", "blocker_opened"):
                findings.append({"key": row.get("key"), "event": row.get("event"), **(row.get("data") or {})})
    history = [{k: n.get(k) for k in ("ts", "text", "delivered")} for n in load_history(project, feature)][-5:]
    return {
        "schema": "dk.nudge-packet.v1",
        "feature": feature,
        "stage": light["stage"],
        "next_action": light["next_action"],
        "runnable": [{k: t[k] for k in ("id", "description", "files", "status", "attempts")}
                     for t in states if t["status"] in ("runnable", "failed")][:10],
        "counts": {s: sum(1 for t in states if t["status"] == s) for s in {t["status"] for t in states}},
        "failures": failures,
        "blockers": light["blockers"],
        "events": events,
        "findings": findings[-10:],
        "history": history,
        **({"wave": wave} if wave else {}),
        "_stage_rows": light["_stage_rows"],
        "_signoff_pending": light["_signoff_pending"],
    }


def packet_hash(packet: dict) -> str:
    stable = {k: v for k, v in packet.items() if k not in ("events", "history") and not k.startswith("_")}
    return hashlib.sha256(json.dumps(stable, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _rows(path: Path, tail: int | None) -> list[dict]:
    return runlog.read_jsonl(path) if tail is None else runlog.read_jsonl_tail(path, tail)


def read_runs(project: Path, name: str, tail: int | None = None) -> list[dict]:
    """A `.dk/runs/` log plus the same log in each worker worktree of a swarm run still in flight (swarm.json
    `prepared`; a lane's rows carry `_root`, its worktree): `swarm merge` mirrors those only at the end of the
    wave. In time order, without repeats."""
    rows, lanes = _rows(runs(project) / name, tail), []
    for path in runs(project).glob("*/swarm.json"):
        with contextlib.suppress(OSError, ValueError, AttributeError, TypeError):
            m = json.loads(path.read_text())
            for wt in [path.parent / "worktrees" / t for t in m.get("tasks") or []] if m.get("status") == "prepared" else []:
                lanes += [dict(r, _root=str(wt)) for r in _rows(wt / runs(Path()) / name, tail)]
    if not lanes:
        return rows
    seen = {json.dumps(r, sort_keys=True) for r in rows}
    return sorted(rows + [r for r in lanes if json.dumps({k: v for k, v in r.items() if k != "_root"}, sort_keys=True)
                          not in seen], key=lambda r: str(r.get("ts") or ""))


def live_wave(project: Path, feature: str) -> dict | None:
    """The feature's prepared swarm wave, from read_runs' manifests: {run, wave, lanes: [{task, state, attempts}], live:
    [unfinished lanes seen within WAVE_QUIET_S, by manifest `created`, board or attempt `ts`]}. Any error: None."""
    for path in runs(project).glob("*/swarm.json"):
        with contextlib.suppress(Exception):
            m = json.loads(path.read_text())
            if m.get("status") == "prepared" and m.get("feature") == feature:
                from dkify import report, swarm

                lanes, now = swarm.lanes(project, m), time.time()
                seen = {t: max([m.get("created") or 0, *(s.timestamp() for s in map(report.parse_ts, (
                    e.get("ts"), (e["attempt"] or {}).get("ts"))) if s)]) for t, e in lanes.items()}
                return {"run": m["run"], "wave": m.get("wave"), "lanes": [{"task": t, "state": e["outcome"] or e.get(
                    "status"), "attempts": (e["attempt"] or {}).get("attempt", 0)} for t, e in lanes.items()],
                        "live": [t for t, e in lanes.items() if not e["finished"] and now - seen[t] < WAVE_QUIET_S]}
    return None


# ----------------------------------------------------------------------------- history and progress


def load_history(project: Path, feature: str | None = None) -> list[dict]:
    from dkify import report

    return [n for n in report.read_jsonl(runs(project) / "nudges.jsonl")
            if feature is None or n.get("feature") in (None, feature)]


def _untimed(value: object) -> object:
    if isinstance(value, dict):
        return {k: _untimed(v) for k, v in value.items() if not STAMP.search(str(k))}
    return [_untimed(v) for v in value] if isinstance(value, list) else value


def current_state(project: Path, fdir: Path | None) -> dict:
    """HEAD, ticked rows, and `marks`: a digest of what else is progress, by meaning, not bytes: each row's status,
    each blocker's status, the stage pointer and pipeline state, and memory/build.json without its timestamps."""
    from dkify import report, tasks

    rows = tasks.parse(fdir / "tasks.md").rows if fdir and (fdir / "tasks.md").is_file() else []
    marks = None
    if fdir:
        stage = report.stage_status(fdir)
        try:
            build = json.loads((fdir / "memory" / "build.json").read_text())
        except (OSError, ValueError):
            build = None
        marks = hashlib.sha256(json.dumps([[(r.id, r.glyph, r.done) for r in rows], [(b["id"], b["status"]) for b in
                               report.blockers(fdir)], [stage["current_stage"], stage["pipeline_state"]], _untimed(build)],
                               default=str).encode()).hexdigest()[:12]
    return {"head": (paths.git(project, "rev-parse", "HEAD") or "").strip() or None,
            "done_rows": sum(1 for r in rows if r.done), "marks": marks}


def _passing_between(attempts: list[dict], start: str | None, end: str | None) -> bool:
    """In (start, end]: a successful attempt, a gate that failed in the task's previous attempt and passes now
    (never a gate that was green all along: a lint-green, test-red retry loop is no progress), or a judge
    verdict that is a pass or changes the task's."""
    from dkify import report, runlog

    lo, hi, verdicts, failed = report.parse_ts(start), report.parse_ts(end), {}, {}
    for a in attempts:
        ts = report.parse_ts(a.get("ts"))
        inside = ts is not None and not (lo and ts <= lo) and not (hi and ts > hi)
        judges = a["plugin_gates"] if isinstance(a.get("plugin_gates"), dict) else {}
        for key, v in ((k, j.get("verdict")) for k, j in judges.items() if isinstance(j, dict)):
            if v in runlog.JUDGED:
                if inside and (v == "pass" or verdicts.get((a.get("task"), key), v) != v):
                    return True
                verdicts[(a.get("task"), key)] = v
        gates = a.get("gates") or []
        if inside and (a.get("outcome") in report.SUCCESS or any(
                g.get("passed") and g.get("name") in failed.get(a.get("task"), ()) for g in gates)):
            return True
        failed[a.get("task")] = {g.get("name") for g in gates if not g.get("passed", g.get("exit") == 0)}
    return False


def _moved(project: Path, old: str | None, new: str | None) -> bool:
    """HEAD moved by more than `docs(...)` checkpoint commits: those are bookkeeping, not progress."""
    if new is None or old == new:
        return False
    subjects = paths.git(project, "log", "--format=%s", f"{old}..{new}") if old else None
    return subjects is None or not all(DOCS_ONLY.match(s) for s in subjects.splitlines())


def _progressed(project: Path, n: dict, nxt: dict, attempts: Callable[[], list[dict]]) -> bool:
    """Cheap signals first (ticks, marks), then the attempt log, then git."""
    if (nxt.get("done_rows") or 0) > (n.get("done_rows") or 0) or (
            n.get("marks") and nxt.get("marks") and n["marks"] != nxt["marks"]):
        return True
    return _passing_between(attempts(), n.get("ts"), nxt.get("ts")) or _moved(project, n.get("head"), nxt.get("head"))


def progress_flags(project: Path, nudges: list[dict], state: dict | None = None) -> list[bool | None]:
    """For each nudge: did progress follow it (before the next nudge, or by now)? Progress = HEAD moved (not only
    by docs commits), more ticked rows, a change of `marks`, or a passing gate, attempt or verdict in between.
    The last nudge compares with `state` (the present) when given, else is None (pending)."""
    attempts = functools.cache(lambda: read_runs(project, "tasks.jsonl"))
    return [_progressed(project, n, nxt, attempts) if (nxt := nudges[i + 1] if i + 1 < len(nudges) else state)
            is not None else (_passing_between(attempts(), n.get("ts"), None) or None) for i, n in enumerate(nudges)]


def acted_flags(project: Path, nudges: list[dict]) -> list[bool | None]:
    """For each nudge: was its named target acted on before the next one (a task id it names got an attempt or
    an event; a `dkify <x>` or `/dk-<x>` it names, an `<x>.` event)? None when it names neither."""
    from dkify import report

    attempts, events = read_runs(project, "tasks.jsonl"), read_runs(project, "events.jsonl")
    out: list[bool | None] = []
    for i, n in enumerate(nudges):
        ids, verbs = set(TASK_ID.findall(n.get("text") or "")), set(VERB.findall(n.get("text") or ""))
        verbs = {{"implement": "task", "build": "task"}.get(v, v) + "." for v in verbs}
        lo, hi = report.parse_ts(n.get("ts")), report.parse_ts((nudges[i + 1] if i + 1 < len(nudges) else {}).get("ts"))
        inside = lambda r: (t := report.parse_ts(r.get("ts"))) and (not lo or t > lo) and (not hi or t <= hi)  # noqa: E731
        out.append(None if not (ids or verbs) else any(inside(r) and (r.get("task") in ids or str(
            r.get("event", "")).startswith(tuple(verbs) or ("\0",))) for r in attempts + events))
    return out


def stalled_run(project: Path, history: list[dict], state: dict, cap: int = 10) -> int:
    """How many of the most recent nudges (at most `cap`) in a row were followed by no progress: newest first,
    stopping at the first progress, so the hook reads the attempt log or calls git only when it must."""
    attempts = functools.cache(lambda: read_runs(project, "tasks.jsonl"))
    chain, count = history[-cap:] + [dict(state, ts=None)], 0
    for n, nxt in zip(reversed(chain[:-1]), reversed(chain[1:])):
        if _progressed(project, n, nxt, attempts):
            break
        count += 1
    return count


# ----------------------------------------------------------------------------- rails


def rails(project: Path, packet: dict, cfg: dict, history: list[dict], state: dict,
          continuation: bool = True) -> tuple[str, str, str] | None:
    """(kind, reason, rail) when the nudge must not fire; kind is `hold` or `handoff`. `packet` needs only
    gate_state's keys. max_per_hour holds every stop; min_interval_s only a continuation (`stop_hook_active`,
    or the CLI): a stop that ends the agent's own turn otherwise gets its nudge."""
    from dkify import config, report

    if (runs(project) / "nudge.stop").exists():
        return "hold", "the user ran /dk-stop (.dk/runs/nudge.stop)", "stop"
    human = [b for b in packet["blockers"] if b.get("needs_human")]
    if human:
        return "hold", f"blocker {human[0]['id']} needs a human: {human[0]['title']}", "blocker"
    if packet["_signoff_pending"]:
        return "hold", f"exit gate needs operator sign-off ({', '.join(packet['_signoff_pending'])})", "signoff"
    stage = packet["stage"]
    rows = packet["_stage_rows"]
    if str(stage.get("pipeline_state") or "").startswith("closing") or (
            rows and all(r["glyph"] in ("✅", "⏸") for r in rows) and stage.get("pipeline_state") != "done"):
        return "hold", f"stage {stage.get('current_stage')} close is pending (needs the exit-gate answer)", "close"
    if (wave := packet.get("wave")) and wave["live"]:  # no model call, no history line, no notice (decide)
        return "hold", f"swarm run {wave['run']} (wave {wave['wave']}) in flight: {', '.join(wave['live'])} working", "wave"
    per_hour, cap = int(config.get(cfg, "nudge.max_per_hour", 6)), int(config.get(cfg, "nudge.max_consecutive", 3))
    hour_ago = report.now() - timedelta(hours=1)
    recent = [n for n in history if n.get("delivered") and (report.parse_ts(n.get("ts")) or hour_ago) > hour_ago]
    if len(recent) >= per_hour:  # a ceiling on every agent, continuation or not; the cheapest rail, so first
        left = min(report.parse_ts(n.get("ts")) or hour_ago for n in recent) - hour_ago
        return "hold", (f"{len(recent)} nudges in the last hour (max_per_hour={per_hour}); next allowed in "
                        f"{left.total_seconds() / 60:.0f} min"), "per_hour"
    stalled = stalled_run(project, history, state, cap)
    if stalled >= cap:
        return "handoff", f"{stalled} nudges or no-change holds in a row without progress (max_consecutive={cap})", "stalled"
    base, last = float(config.get(cfg, "nudge.min_interval_s", 120)), history[-1] if history else {}
    wait, since = base * 2 ** (stalled - 1), (report.now() - (report.parse_ts(last.get("ts")) or hour_ago)).total_seconds()
    if continuation and stalled and since < wait:
        return "hold", (f"last one {since:.0f} s ago; next allowed in {wait - since:.0f} s (min_interval_s={base:g}, "
                        f"doubled for each of {stalled} without progress)"), "interval"
    return None


# ----------------------------------------------------------------------------- generator


class GeneratorError(Exception):
    pass


EGRESS = Path(".dk") / "runs" / "ops" / "egress.json"  # dkify-ops writes it when DK-OS routes model calls (#581)


def egress(project: Path, timeout: float = 10) -> dict | None:
    """DK-OS's model egress (seam S-B): {base_url, api_key, headers} from `dkify ops egress --json`, or None
    when no egress.json. Fail closed: present but unresolved is an error, never OPENROUTER_API_KEY. The key
    stays in memory: never logged, never in an error."""
    connection = paths.connection_root(project)  # a task worktree's is its main checkout's
    if not (connection / EGRESS).is_file():
        return None
    shim = paths.dk_home() / "bin" / "dkify"
    hint = "egress is configured (.dk/runs/ops/egress.json) but no key resolves: run `dkify ops model-key`"
    try:
        out = subprocess.run([str(shim) if shim.is_file() else "dkify", "ops", "egress", "--json"], cwd=connection,
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GeneratorError(f"{hint} (`dkify ops egress`: {type(exc).__name__})") from None
    try:
        got = json.loads((out.stdout.strip().splitlines() or ["{}"])[-1]) if out.returncode == 0 else {}
    except ValueError:
        got = {}
    if not isinstance(got, dict) or not got.get("api_key") or not got.get("base_url"):
        raise GeneratorError(f"{hint} (`dkify ops egress` exited {out.returncode})")
    headers = got.get("headers") if isinstance(got.get("headers"), dict) else {}
    return {"base_url": str(got["base_url"]).rstrip("/"), "api_key": str(got["api_key"]),
            "headers": {str(k): str(v) for k, v in headers.items()}}


def gateway(project: Path, cfg: dict, timeout: float = 10) -> dict | None:
    """DK-OS's egress, only when nudge.allowed_via lists `dkos`: without it no call goes through the gateway."""
    return egress(project, timeout) if "dkos" in allowed_via(cfg) else None


def child_env(via: str, eg: dict | None) -> dict:
    """The env for a claude/codex nudge launches: with egress, its base URL and key, and no OpenRouter key."""
    env = {**os.environ, "DKIFY_NUDGE": "1"}
    if eg is None:
        return env
    env.pop("OPENROUTER_API_KEY", None)
    if via == "claude":  # LiteLLM takes the virtual key as Bearer (AUTH_TOKEN); a real Anthropic key must not win
        env.pop("ANTHROPIC_API_KEY", None)
        env.update(ANTHROPIC_BASE_URL=eg["base_url"], ANTHROPIC_AUTH_TOKEN=eg["api_key"])
        if eg["headers"]:
            env["ANTHROPIC_CUSTOM_HEADERS"] = "\n".join(f"{k}: {v}" for k, v in eg["headers"].items())
    else:
        env.update(OPENAI_BASE_URL=eg["base_url"], OPENAI_API_KEY=eg["api_key"])
    return env


def allowed_via(cfg: dict) -> list[str]:
    """Where the packet may go: `nudge.allowed_via`, else the configured agent CLIs and an explicit `via`."""
    from dkify import config

    via, listed = str(config.get(cfg, "nudge.via", "auto")), list(config.choice(cfg, "nudge.allowed_via", []))
    if listed and via != "auto" and via not in listed:  # a via that could never send is a refusal, not a quiet 0
        raise config.ConfigError(config.refusal(cfg, "nudge.allowed_via", f"nudge.via = {via!r} is not in "
                                                f"nudge.allowed_via = {listed!r}: add it there, or pick one of those"))
    return listed or [a for a in (*(cfg.get("agents") or []), via) if a in ("claude", "codex", "openrouter")]


def choose_via(cfg: dict, project: Path | None = None) -> str | None:
    """`via`, or (auto) the first configured agent CLI on PATH, else DK-OS's egress, else OpenRouter, each only when
    allowed: a key in the shell never widens where project text goes on its own (#665). None: no generator."""
    from dkify import config

    via, allowed = str(config.get(cfg, "nudge.via", "auto")), allowed_via(cfg)
    if via != "auto":
        return via if via in allowed else None
    for agent in cfg.get("agents") or []:
        if agent in ("claude", "codex") and agent in allowed and shutil.which(agent):
            return agent
    if project and (paths.connection_root(project) / EGRESS).is_file():  # DK-OS's gateway: `dkos` (or openrouter)
        return "openrouter" if {"dkos", "openrouter"} & set(allowed) else None
    return "openrouter" if "openrouter" in allowed and os.environ.get("OPENROUTER_API_KEY") else None


def scrub(cfg: dict) -> Callable[[object], object]:
    """Redact every string in what is sent: secrets (gates.redact), then each `must = "absent"` grep of an active
    error-severity tag (multiline, so `^` and `$` anchor lines)."""
    from dkify import gates, tags

    found = [re.compile(r["grep"], re.M) for t in tags.load(cfg, strict=False)[0] if t["active"] and t["severity"] == "error"
             for r in t["enforce"] if "grep" in r and r.get("must", "absent") == "absent"]

    def clean(value: object) -> object:
        if isinstance(value, dict):
            return {clean(k): clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if not isinstance(value, str):
            return value
        value = gates.redact(value)
        for pattern in found:
            value = pattern.sub("[redacted by a tag]", value)
        return value
    return clean


def render_prompt(project: Path, packet: dict, cfg: dict | None = None) -> str:
    found = paths.resolve("templates/nudge-prompt.md", project)
    if not found:
        raise GeneratorError("templates/nudge-prompt.md is missing from every share layer")
    public = scrub(cfg or {})({k: v for k, v in packet.items() if not k.startswith("_")})
    return found[1].read_text(encoding="utf-8").replace("{{packet}}", json.dumps(public, indent=1, default=str))


#: The oldest Claude Code the generator starts. Before it, `--setting-sources` without `user` made Claude Code's
#: cleanup ignore cleanupPeriodDays and delete conversation history older than 30 days (its changelog, 2.1.101).
CLAUDE_FLOOR = (2, 1, 101)


def claude_floor(timeout: float = 30) -> None:
    """Refuse a Claude Code below CLAUDE_FLOOR, or one whose version cannot be told: the isolation flags are never
    dropped instead. A missing `claude` is `_run`'s to report."""
    floor, fix = ".".join(map(str, CLAUDE_FLOOR)), "Run `claude update`, or set [nudge] via to codex or openrouter"
    if not shutil.which("claude"):
        return
    try:
        out = subprocess.run(["claude", "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GeneratorError(f"`claude --version` did not run ({type(exc).__name__}), so it cannot be checked "
                             f"against {floor}, the oldest Claude Code a nudge starts. {fix}") from None
    found = re.match(r"\s*(\d+)\.(\d+)\.(\d+)", out.stdout) if out.returncode == 0 else None
    if found is None:
        raise GeneratorError(f"`claude --version` (exit {out.returncode}) printed no version to compare with {floor}, "
                             f"the oldest Claude Code a nudge starts. {fix}")
    if tuple(map(int, found.groups())) < CLAUDE_FLOOR:
        raise GeneratorError(f"Claude Code {found.group().strip()} is older than {floor}: with the isolation flags a "
                             "nudge passes, it deletes conversation history older than 30 days whatever your "
                             f"cleanupPeriodDays. {fix}")


def generate(via: str, prompt: str, cfg: dict, project: Path, timeout: float | None = None) -> str:
    """Text only: never tools. Returns the model's raw answer. `timeout` bounds the whole call (egress lookup,
    version probe and model)."""
    from dkify import config

    deadline = time.monotonic() + (timeout or float(config.get(cfg, "nudge.timeout_s", 90)))
    left = lambda cap=None: max(1.0, min(deadline - time.monotonic(), cap or 1e9))  # noqa: E731
    eg = gateway(project, cfg, left(10))
    if via == "openrouter" and eg is None and (paths.connection_root(project) / EGRESS).is_file():
        raise GeneratorError("connected to DK-OS: a direct call goes only through its egress, and nudge.allowed_via "
                             "does not list \"dkos\"")
    if via == "claude":
        claude_floor(left(30))
        model = str(config.get(cfg, "lanes.fast.claude", "haiku"))
        # not --bare: bare mode refuses subscription login (L0 spike 2). These flags keep it text-only.
        argv = ["claude", "-p", "--model", model, "--output-format", "text", "--tools", "",
                "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"]
        # Auto-memory is not a setting source: without this the developer's ~/.claude memory is in the prompt.
        return _run(argv, prompt, left(), project, {**child_env(via, eg), "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"})
    if via == "codex":
        model = str(config.get(cfg, "lanes.fast.codex", "")) or None
        argv = ["codex", "exec", "--json", "--sandbox", "read-only", "--skip-git-repo-check"]
        argv += ["-m", model] if model else []
        return _codex_final(_run(argv + ["-"], prompt, left(), project, child_env(via, eg)))
    if via == "openrouter":
        return _openrouter(prompt, cfg, left(), eg)
    raise GeneratorError(f"unknown [nudge] via {via!r} (auto, claude, codex, openrouter)")


def _run(argv: list[str], stdin: str, timeout: float, cwd: Path, env: dict) -> str:
    from dkify import proc  # its whole group, on a timeout or a signal to dkify

    if not shutil.which(argv[0]):
        raise GeneratorError(f"`{argv[0]}` is not on PATH")
    code, out, err, late = proc.run(argv, cwd=cwd, env=env, input=stdin.encode(), timeout=timeout)
    if late:
        raise GeneratorError(f"{argv[0]} timed out after {timeout:.0f}s")
    if code != 0:
        raise GeneratorError(f"{argv[0]} exited {code}: {err.decode('utf-8', 'replace').strip()[:300]}")
    return out.decode("utf-8", "replace")


def _codex_final(stdout: str) -> str:
    """codex exec --json prints JSONL events; the answer is the last agent message."""
    final = ""
    for raw in stdout.splitlines():
        try:
            ev = json.loads(raw)
        except ValueError:
            continue
        item = ev.get("item") if isinstance(ev.get("item"), dict) else None
        if item and item.get("type") in ("agent_message", "assistant_message") and item.get("text"):
            final = item["text"]
        elif ev.get("type") == "agent_message" and (ev.get("message") or ev.get("text")):
            final = ev.get("message") or ev.get("text")
        elif isinstance(ev.get("msg"), dict) and ev["msg"].get("type") == "agent_message":
            final = ev["msg"].get("message") or final
    if not final:
        raise GeneratorError("codex exec --json produced no agent message")
    return final


def _openrouter(prompt: str, cfg: dict, timeout: float, eg: dict | None = None) -> str:
    """A direct chat-completions call: to DK-OS's egress when connected (#581), else to OpenRouter."""
    import urllib.request

    from dkify import config

    key = eg["api_key"] if eg else os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise GeneratorError("OPENROUTER_API_KEY is not set")
    url = f"{eg['base_url']}/chat/completions" if eg else "https://openrouter.ai/api/v1/chat/completions"
    body = json.dumps({"model": config.get(cfg, "nudge.openrouter_model"), "max_tokens": 300,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(url, data=body, headers={**(eg["headers"] if eg else {}),
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "dkify-nudge"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
        return data["choices"][0]["message"]["content"] or ""
    except Exception as exc:  # network, HTTP, shape — never the key
        raise GeneratorError(f"{'egress' if eg else 'openrouter'}: {type(exc).__name__}") from None


def clean_answer(text: str) -> tuple[str | None, str | None]:
    """(instruction, no_nudge_reason). Trims to MAX_WORDS."""
    text = (text or "").strip().strip("`").strip()
    if not text:
        return None, "empty answer"
    if text.upper().startswith("NO_NUDGE"):
        return None, text.split(":", 1)[-1].strip() or "no reason given"
    words = text.split()
    if len(words) > MAX_WORDS:
        text = " ".join(words[:MAX_WORDS]) + " …"
    return text, None


# ----------------------------------------------------------------------------- delivery


def escalate_once(project: Path, feature: str | None, state: dict) -> bool:
    """True the first time a feature stalls at this state (head + ticked rows + marks), so a human is told once per
    stall, not on every stop tick (#432); progress changes the state and re-arms it. Durable across sessions."""
    from dkify import runlog

    path = runs(project) / "nudge-escalations.json"
    key = f"{state.get('head')}:{state.get('done_rows')}:{state.get('marks')}"
    try:
        seen = json.loads(path.read_text())
    except (OSError, ValueError):
        seen = {}
    seen = seen if isinstance(seen, dict) else {}
    if seen.get(feature or "") == key:
        return False
    runlog.write_json(path, {**seen, feature or "": key})
    return True


def notify(message: str, title: str = "dkify") -> bool:
    """Desktop notification (macOS osascript). Off with DKIFY_NO_NOTIFY."""
    if os.environ.get("DKIFY_NO_NOTIFY") or sys.platform != "darwin" or not shutil.which("osascript"):
        return False
    script = f"display notification {json.dumps(message[:200])} with title {json.dumps(title)}"
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True


def last_session(project: Path) -> dict:
    try:
        return json.loads((runs(project) / "last-session.json").read_text())
    except (OSError, ValueError):
        return {}


def remember_session(project: Path, payload: dict) -> None:
    """Keep the last hook payload's session id so `nudge --send` can resume it."""
    sid = payload.get("session_id")
    if not sid:
        return
    from dkify import hooks  # the agent whose hook entry called us (`--agent`); OMP sessions are not Claude's

    agent = payload.get("agent") or hooks.AGENT or ("codex" if "codex" in str(payload.get("transcript_path", "")) else "claude")
    record = {"session_id": sid, "transcript_path": payload.get("transcript_path"), "cwd": payload.get("cwd"), "agent": agent,
              "ts": emit._now()}
    target = runs(project) / "last-session.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(".last-session.json.dkify-tmp")
        tmp.write_text(json.dumps(record))
        os.replace(tmp, target)
    except OSError:
        pass


def resume_session(project: Path, text: str, cfg: dict | None = None) -> str | None:
    """Deliver to an idle session headlessly. UNVERIFIED until the L0 spike: `claude -p --resume`
    appending a turn to a session that another interactive client may still hold is not yet
    proven, so the delivery is recorded as `resume-unverified`, and the caller also notifies."""
    session = last_session(project)
    if "claude" not in allowed_via(cfg or {}) or not session.get("session_id") or session.get("agent", "claude") != "claude" or not shutil.which("claude"):
        return None
    log = runs(project) / f"nudge-resume-{time.strftime('%Y%m%dT%H%M%S')}.log"
    try:
        env = child_env("claude", gateway(project, cfg or {}))
    except GeneratorError as exc:
        emit.warn(f"nudge: not resuming the session: {exc}")
        return None
    try:
        with log.open("w") as fh:
            proc = subprocess.Popen(["claude", "-p", "--resume", session["session_id"]], stdin=subprocess.PIPE,
                                    stdout=fh, stderr=subprocess.STDOUT, cwd=project, start_new_session=True, text=True,
                                    env=env)
            proc.stdin.write(text)
            proc.stdin.close()
    except OSError:
        return None
    return "resume-unverified"


def _log(project: Path, record: dict) -> None:
    path = runs(project) / "nudges.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")


# ----------------------------------------------------------------------------- the one flow


def decide(project: Path, fdir: Path | None, cfg: dict, *, mode: str, source: str, dry_run: bool = False,
           continuation: bool = True) -> dict:
    """Rails (no git before the cheap ones) -> packet -> no-change check -> generator. Returns {status:
    nudge|hold|handoff|none|error|dry-run, ...} and logs every generated nudge. Delivery is the caller's job.
    In the Stop hook a hold ends the agent's turn and nothing re-runs it, so a human is told, once per stall."""
    light, state = gate_state(project, fdir), current_state(project, fdir)
    feature, digest = light["feature"], None
    history = [n for n in load_history(project, feature) if n.get("text") or n.get("held")]
    blocked = rails(project, light, cfg, history, state, continuation)
    if not blocked:
        packet = build_packet(project, fdir, light)
        digest = packet_hash(packet)
        if history and history[-1].get("packet_hash") == digest and stalled_run(project, history, state, 1):
            blocked = ("hold" if continuation else "handoff", "no change since the last nudge (same packet, no "
                       "progress): no model call", "no_change")
    if blocked:
        kind, reason, rail = blocked
        tell = kind == "handoff" or (source == "stop-hook" and rail not in ("stop", "wave"))
        first = tell and escalate_once(project, feature, state)
        emit.event(f"nudge.{kind}", (f"nudge: handing back to a human — {reason}" if kind == "handoff" else
                   f"nudge held: {reason}") + (" (already told; quiet until progress)" if tell and not first else ""),
                   feature=feature, reason=reason, notified=first, rail=rail)
        if first:
            notify(f"dkify needs you: {reason}" if kind == "handoff" or rail not in ("interval", "per_hour")
                   else f"dkify paused nudges: {reason}")
        if rail == "no_change":  # counts toward max_consecutive: a stall held this way still reaches the handoff
            _log(project, {"ts": emit._now(), "feature": feature, "packet_hash": digest, "text": None,
                           "held": rail, "delivered": None, "mode": mode, "source": source, **state})
        return {"status": kind, "reason": reason, "packet_hash": digest}
    via = choose_via(cfg, project)
    if via is None and source == "stop-hook":  # the agent waits on a nudge that cannot come: said once per stall
        reason = f"no nudge generator is allowed or installed (nudge.allowed_via: {', '.join(allowed_via(cfg)) or 'none'})"
        first = escalate_once(project, feature, state)
        emit.event("nudge.error", f"nudge: {reason}", feature=feature, reason=reason, rail="no_generator", notified=first)
        if first:
            print(f"dkify nudge: {reason}", file=sys.stderr)
            notify(f"dkify needs you: {reason}")
    if via is None:
        return {"status": "error", "reason": f"no generator allowed (nudge.allowed_via: {', '.join(allowed_via(cfg)) or 'none'}): "
                "install claude or codex, or set OPENROUTER_API_KEY and [nudge] via = \"openrouter\"", "packet_hash": digest, "usage": True}
    prompt = render_prompt(project, packet, cfg)
    if dry_run:
        return {"status": "dry-run", "via": via, "prompt": prompt, "packet": packet, "packet_hash": digest}
    global generator_seconds
    started = time.perf_counter()
    try:
        text, none_reason = clean_answer(generate(via, prompt, cfg, project, timeout_s(cfg, source)))
    except GeneratorError as exc:
        emit.event("nudge.error", f"nudge generator failed: {exc}", via=via, reason=str(exc),
                   generator_ms=round((time.perf_counter() - started) * 1000))
        return {"status": "error", "reason": str(exc), "via": via, "packet_hash": digest}
    finally:
        generator_seconds += time.perf_counter() - started
    ms = round((time.perf_counter() - started) * 1000)
    if text is None:
        emit.event("nudge.none", f"no nudge: {none_reason}", via=via, reason=none_reason)
        _log(project, {"ts": emit._now(), "feature": packet["feature"], "packet_hash": digest, "text": None,
                       "no_nudge": none_reason, "via": via, "delivered": None, "mode": mode, "source": source,
                       "generator_ms": ms, **state})
        return {"status": "none", "reason": none_reason, "via": via, "packet_hash": digest}
    record = {"ts": emit._now(), "feature": packet["feature"], "packet_hash": digest, "text": text, "via": via,
              "delivered": None, "mode": mode, "source": source, "generator_ms": ms, **state}
    return {"status": "nudge", "text": text, "via": via, "packet_hash": digest, "record": record}


def timeout_s(cfg: dict, source: str) -> float:
    """`nudge.timeout_s`; in the Stop hook at most the rendered hook timeout less HOOK_MARGIN_S, since Claude Code
    kills a hook at its timeout and nothing is logged."""
    from dkify import config, context

    wanted = float(config.get(cfg, "nudge.timeout_s", 90))
    return min(wanted, context.HOOK_TIMEOUT_S - HOOK_MARGIN_S) if source == "stop-hook" else wanted


def auto_marker(project: Path, cfg: dict, session: str | None = None) -> str | None:
    """Why `.dk/runs/nudge.auto` is not in force: absent, older than `nudge.auto_ttl_hours` since its claim or the
    last stop, or claimed by another session than `session` (when given), else None. A session that dies before
    /dk-build removes it no longer opts the next one in."""
    from dkify import config

    path = runs(project) / "nudge.auto"
    try:
        age, owner = (time.time() - path.stat().st_mtime) / 3600, path.read_text().strip()
    except OSError:
        return "absent"
    ttl = float(config.get(cfg, "nudge.auto_ttl_hours", 12))
    if age > ttl:
        return f".dk/runs/nudge.auto (session {owner or 'unclaimed'}) is {age:.0f} h old (nudge.auto_ttl_hours = {ttl:g}), so it is ignored"
    if owner and session and owner != session:
        return f".dk/runs/nudge.auto belongs to session {owner}, not {session}, so it is ignored"
    return None


def on_prompt(root: Path, payload: dict) -> int:
    """UserPromptSubmit (Claude Code, Codex): `/dk-build` (`$dk-build`) claims `.dk/runs/nudge.auto` for this session."""
    sid = payload.get("session_id")
    if not sid or not re.match(r"\s*[/$]dk-build\b", str(payload.get("prompt") or "")):
        return 0
    path = runs(root) / "nudge.auto"
    tmp = path.with_name(f".nudge.auto.{os.getpid()}.{time.time_ns()}.tmp")
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(sid)
        os.replace(tmp, path)
    return 0


def doctor_findings(project: Path, cfg: dict) -> list[tuple[str, str, str]]:
    """A stale nudge.auto, or a via that allowed_via refuses (#665), and (info) the generator time the hook allows."""
    from dkify import config

    found = []
    try:
        allowed_via(cfg)
    except config.ConfigError as exc:
        found.append(("error", str(exc), "set nudge.allowed_via to include nudge.via, or change nudge.via"))
    with contextlib.suppress(TypeError, ValueError):
        emit.event("doctor.note", f"info   nudge: the Stop hook gives the generator {timeout_s(cfg, 'stop-hook'):g} s "
                   f"(nudge.timeout_s = {timeout_s(cfg, 'cli'):g}, capped at the hook's timeout less {HOOK_MARGIN_S} s)", log=False)
        why, last = auto_marker(project, cfg), last_session(project)  # its own claim and age first
        owner = "" if why == "absent" else (runs(project) / "nudge.auto").read_text().strip()
        if not why and owner and last.get("session_id") not in (None, owner):
            why = (f".dk/runs/nudge.auto is claimed by Claude Code session {owner}, but the latest session here is "
                   f"{last['session_id']} ({last.get('agent', 'claude')}), whose stops ignore it")
        if why and why != "absent":
            found.append(("warn", why, "remove .dk/runs/nudge.auto; /dk-build writes a fresh one"))
    return found


def run(project: Path, feature: str | None, *, send: bool = False, dry_run: bool = False, source: str = "cli") -> int:
    from dkify import config, report

    cfg = config.load(project)[0]
    config.refuse(cfg, "nudge")  # the rails and the timeout: a wrong type is no number (main() says it, exit 2)
    mode = config.choice(cfg, "nudge.mode", "suggest")  # a misspelt mode is none of them, and never "suggest"
    allowed_via(cfg)  # a misspelt allowed_via widens nothing: it stops here
    if mode == "off" and not dry_run:
        emit.event("nudge.hold", "nudge held: [nudge] mode = off", reason="mode off")
        return NOTHING
    try:
        fdir = report.feature_dir(project, feature)
    except Exception as exc:
        emit.event("error", str(exc), log=False)
        return USAGE
    result = decide(project, fdir, cfg, mode=mode, source=source, dry_run=dry_run)
    status = result["status"]
    if status == "dry-run":
        emit.result({"via": result["via"], "packet_hash": result["packet_hash"], "packet": result["packet"],
                     "prompt": result["prompt"]}, f"[dry run: via {result['via']}, packet {result['packet_hash']}]\n\n"
                    + result["prompt"])
        return NUDGE
    if status in ("hold", "none"):
        return NOTHING
    if status == "handoff":
        return HANDOFF
    if status == "error":
        if result.get("usage"):
            emit.event("error", result["reason"], log=False)
            return USAGE
        return HANDOFF
    record, text = result["record"], result["text"]
    delivered = "printed"
    if send:
        delivered = resume_session(project, text, cfg) or delivered
    if notify(text, "dkify nudge"):
        delivered += "+notified"
    record["delivered"] = delivered
    _log(project, record)
    emit.event("nudge.sent", f"nudge ({result['via']}, {delivered}): {text}", via=result["via"], delivered=delivered,
               text=text, packet_hash=result["packet_hash"], feature=record["feature"])
    return NUDGE


def on_stop(root: Path, payload: dict) -> int:
    """Stop hook. Acts only in auto mode ([nudge] mode = "auto", or the `.dk/runs/nudge.auto`
    marker /dk-swarm and /dk-auto write). Returns 2 with the nudge on stderr — Claude Code and
    Codex feed that back and the agent keeps going — else 0. Never blocks on its own failure."""
    remember_session(root, payload)
    if os.environ.get("DKIFY_NUDGE"):
        return 0  # the generator's own claude/codex session stopping: never recurse
    from dkify import config, report

    try:
        cfg = config.load(root)[0]
        config.refuse(cfg, "nudge")
        mode = config.choice(cfg, "nudge.mode", "suggest")
        allowed_via(cfg)
    except config.ConfigError as exc:  # no nudge, never an error on every stop: said once, and kept
        return config_warned(root, exc)
    if mode != "auto" and auto_marker(root, cfg, payload.get("session_id")):
        return 0
    if mode != "auto":
        with contextlib.suppress(OSError):
            os.utime(runs(root) / "nudge.auto")  # each stop restarts its TTL
    if mode == "off" or (runs(root) / "nudge.stop").exists():
        return 0
    fdir = report.feature_dir(root, None)
    if fdir is None:
        return 0  # no feature on this branch: nothing to keep spooling, and never guess one
    try:
        result = decide(root, fdir, cfg, mode="auto", source="stop-hook",
                        continuation=bool(payload.get("stop_hook_active")))
    except Exception as exc:  # a broken nudge must never trap the agent, but it is a dkify bug (#552)
        from dkify import feedback, hooks

        print(f"dkify nudge skipped: {exc!r}", file=sys.stderr)
        feedback.record("hook_error", "hook stop (nudge)", exc=exc, project=root, agent=hooks.AGENT)
        return 0
    # stop_hook_active means this stop already follows a hook continuation; the
    # max_consecutive-without-progress rail inside decide() is what caps that chain.
    if result["status"] != "nudge":
        return 0
    record = result["record"]
    record["delivered"] = "stop-hook"
    record["stop_hook_active"] = bool(payload.get("stop_hook_active"))
    _log(root, record)
    emit.event("nudge.sent", f"nudge (stop hook): {result['text']}", via=result["via"], delivered="stop-hook",
               text=result["text"], packet_hash=result["packet_hash"], feature=record["feature"])
    print(f"dkify nudge: {result['text']}", file=sys.stderr)
    return 2


def config_warned(root: Path, exc: Exception) -> int:
    """No nudge and no failed stop: the error and its fix said once per state of the files, and a feedback record."""
    from dkify import config, feedback, hooks, runlog

    seen, key = runs(root) / "nudge.config-error.json", {"error": str(exc), "mtimes": [p.stat().st_mtime_ns for _, p in config.layer_files(root) if p.is_file()]}
    with contextlib.suppress(OSError, ValueError):
        if json.loads(seen.read_text()) == key:
            return 0
    print(f"dkify nudge is off until the config is mended (said once): {exc}", file=sys.stderr)
    feedback.record("friction", "hook stop (nudge)", message=str(exc), project=root, agent=hooks.AGENT)
    with contextlib.suppress(OSError):
        runlog.write_json(seen, key)
    return 0


# ----------------------------------------------------------------------------- CLI


def cmd_nudge(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", paths.no_project(), log=False)
        return USAGE
    return run(project, args.feature, send=args.send, dry_run=args.dry_run)


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("nudge", help="ask a cheap LLM for the single best next instruction (rails first)",
                       description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--feature", help="feature name, number or slug (default: this branch's feature)")
    p.add_argument("--dry-run", action="store_true", help="print the state packet and prompt; call no model")
    p.add_argument("--send", action="store_true",
                   help="deliver to the idle session (claude -p --resume <last session>), else print and notify")
    p.set_defaults(fn=cmd_nudge)
