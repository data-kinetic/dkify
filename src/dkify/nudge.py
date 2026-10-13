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
   - `max_consecutive` nudges in a row were followed by no progress (progress = a new
     commit, a tick, or a passing gate) -> `nudge.handoff` + a notification instead;
   - more than `max_per_hour` nudges in the last hour.
3. Generate with `[nudge] via` (auto = the first configured agent CLI on PATH):
   claude -p, text only (fast lane; Claude Code 2.1.101 or newer, else refused), codex exec
   --json, or OpenRouter. Text only; the prompt is `templates/nudge-prompt.md` (versioned,
   overridable via paths.resolve). The model answers with one instruction (<= 80 words) or
   `NO_NUDGE: <reason>`.
4. Deliver per mode and log to `.dk/runs/nudges.jsonl`:
   {ts, feature, packet_hash, text, via, delivered, mode, head, done_rows, source}.

Exit codes (dkify nudge): 0 a nudge was produced, 1 handed off to a human or the
generator failed, 2 usage (no generator / not a project), 3 nothing to nudge (a rail
held, or the model said NO_NUDGE).
"""

from __future__ import annotations

import argparse
import contextlib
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

from dkify import emit, paths
from dkify.runlog import runs_dir as runs

NUDGE, HANDOFF, USAGE, NOTHING = 0, 1, 2, 3
MAX_WORDS = 80
EXCERPT = 2048


# ----------------------------------------------------------------------------- state


def build_packet(project: Path, fdir: Path | None) -> dict:
    from dkify import report

    stage = report.stage_status(fdir)
    feature = fdir.name if fdir else None
    states = report.task_states(project, fdir)
    failures = []
    for a in reversed(report.load_attempts(project, feature, None)):
        if a.get("outcome") not in report.FAILED:
            continue
        gate = next((g for g in a.get("gates") or [] if not g.get("passed", g.get("exit") == 0)), {})
        log = gate.get("log")
        excerpt = report.tail_text(project / log, EXCERPT) if log else ""
        failures.append({"task": a.get("task"), "attempt": a.get("attempt"), "outcome": a.get("outcome"),
                         "gate": gate.get("name"), "log": log, "excerpt": excerpt})
        if len(failures) >= 3:
            break
    events = [{k: v for k, v in e.items() if k in ("ts", "event", "message", "task", "feature")}
              for e in report.read_jsonl(runs(project) / "events.jsonl")
              if not str(e.get("event", "")).startswith("nudge")][-20:]
    findings = []
    watch_dir = runs(project) / "watch"
    for path in sorted(watch_dir.glob("*.jsonl")) if watch_dir.is_dir() else []:
        for row in report.read_jsonl(path):
            if row.get("event") in ("review_finding", "checks_settled", "ci_completed", "task_state", "blocker_opened"):
                findings.append({"key": row.get("key"), "event": row.get("event"), **(row.get("data") or {})})
    history = [{k: n.get(k) for k in ("ts", "text", "delivered")} for n in load_history(project, feature)][-5:]
    return {
        "schema": "dk.nudge-packet.v1",
        "feature": feature,
        "stage": {k: stage[k] for k in ("pipeline_state", "current_stage", "stage_title", "exit_gate_type")},
        "next_action": stage["next_action"],
        "runnable": [{k: t[k] for k in ("id", "description", "files", "status", "attempts")}
                     for t in states if t["status"] in ("runnable", "failed")][:10],
        "counts": {s: sum(1 for t in states if t["status"] == s) for s in {t["status"] for t in states}},
        "failures": failures,
        "blockers": [b for b in report.blockers(fdir) if b["active"]],
        "events": events,
        "findings": findings[-10:],
        "history": history,
        "_stage_rows": stage["rows"],
        "_signoff_pending": stage["signoff_pending"],
    }


def packet_hash(packet: dict) -> str:
    stable = {k: v for k, v in packet.items() if k not in ("events", "history") and not k.startswith("_")}
    return hashlib.sha256(json.dumps(stable, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ----------------------------------------------------------------------------- history and progress


def load_history(project: Path, feature: str | None = None) -> list[dict]:
    from dkify import report

    return [n for n in report.read_jsonl(runs(project) / "nudges.jsonl")
            if feature is None or n.get("feature") in (None, feature)]


def _done_rows(fdir: Path | None) -> int:
    if fdir is None or not (fdir / "tasks.md").is_file():
        return 0
    from dkify import tasks

    return sum(1 for r in tasks.parse(fdir / "tasks.md").rows if r.done)


def current_state(project: Path, fdir: Path | None) -> dict:
    return {"head": (paths.git(project, "rev-parse", "HEAD") or "").strip() or None, "done_rows": _done_rows(fdir)}


def _passing_between(attempts: list[dict], start: str | None, end: str | None) -> bool:
    from dkify import report

    lo, hi = report.parse_ts(start), report.parse_ts(end)
    for a in attempts:
        ts = report.parse_ts(a.get("ts"))
        if ts is None or (lo and ts <= lo) or (hi and ts > hi):
            continue
        if a.get("outcome") in report.SUCCESS or any(g.get("passed") for g in a.get("gates") or []):
            return True
    return False


def progress_flags(project: Path, nudges: list[dict], state: dict | None = None) -> list[bool | None]:
    """For each nudge: did progress follow it (before the next nudge, or by now)?
    Progress = HEAD moved, more ticked rows, or a passing gate/attempt in between.
    The last nudge compares with `state` (the present) when given, else is None (pending)."""
    from dkify import report

    attempts = report.read_jsonl(runs(project) / "tasks.jsonl")
    flags: list[bool | None] = []
    for i, n in enumerate(nudges):
        nxt = nudges[i + 1] if i + 1 < len(nudges) else state
        if nxt is None:
            flags.append(_passing_between(attempts, n.get("ts"), None) or None)
            continue
        moved = n.get("head") != nxt.get("head") and nxt.get("head") is not None
        ticked = (nxt.get("done_rows") or 0) > (n.get("done_rows") or 0)
        flags.append(bool(moved or ticked or _passing_between(attempts, n.get("ts"), nxt.get("ts"))))
    return flags


def stalled_run(project: Path, history: list[dict], state: dict) -> int:
    """How many of the most recent nudges in a row were followed by no progress."""
    count = 0
    for flag in reversed(progress_flags(project, history, dict(state, ts=None))):
        if flag:
            break
        count += 1
    return count


# ----------------------------------------------------------------------------- rails


def rails(project: Path, packet: dict, cfg: dict, history: list[dict], state: dict) -> tuple[str, str] | None:
    """(kind, reason) when the nudge must not fire; kind is `hold` or `handoff`."""
    from dkify import config, report

    if (runs(project) / "nudge.stop").exists():
        return "hold", "the user ran /dk-stop (.dk/runs/nudge.stop)"
    human = [b for b in packet["blockers"] if b.get("needs_human")]
    if human:
        return "hold", f"blocker {human[0]['id']} needs a human: {human[0]['title']}"
    if packet["_signoff_pending"]:
        return "hold", f"exit gate needs operator sign-off ({', '.join(packet['_signoff_pending'])})"
    stage = packet["stage"]
    rows = packet["_stage_rows"]
    if str(stage.get("pipeline_state") or "").startswith("closing") or (
            rows and all(r["glyph"] in ("✅", "⏸") for r in rows) and stage.get("pipeline_state") != "done"):
        return "hold", f"stage {stage.get('current_stage')} close is pending (needs the exit-gate answer)"
    cap = int(config.get(cfg, "nudge.max_consecutive", 3))
    stalled = stalled_run(project, history, state)
    if stalled >= cap:
        return "handoff", f"{stalled} nudges in a row without progress (max_consecutive={cap})"
    per_hour = int(config.get(cfg, "nudge.max_per_hour", 6))
    hour_ago = report.now() - timedelta(hours=1)
    recent = [n for n in history if n.get("delivered") and (report.parse_ts(n.get("ts")) or hour_ago) > hour_ago]
    if len(recent) >= per_hour:
        return "hold", f"{len(recent)} nudges in the last hour (max_per_hour={per_hour})"
    return None


# ----------------------------------------------------------------------------- generator


class GeneratorError(Exception):
    pass


EGRESS = Path(".dk") / "runs" / "ops" / "egress.json"  # dkify-ops writes it when DK-OS routes model calls (#581)


def egress(project: Path) -> dict | None:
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
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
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


def choose_via(cfg: dict, project: Path | None = None) -> str | None:
    from dkify import config

    via = str(config.get(cfg, "nudge.via", "auto"))
    if via != "auto":
        return via
    for agent in cfg.get("agents") or []:
        if agent in ("claude", "codex") and shutil.which(agent):
            return agent
    direct = os.environ.get("OPENROUTER_API_KEY") or (project and (paths.connection_root(project) / EGRESS).is_file())
    return "openrouter" if direct else None


def render_prompt(project: Path, packet: dict) -> str:
    found = paths.resolve("templates/nudge-prompt.md", project)
    if not found:
        raise GeneratorError("templates/nudge-prompt.md is missing from every share layer")
    public = {k: v for k, v in packet.items() if not k.startswith("_")}
    return found[1].read_text(encoding="utf-8").replace("{{packet}}", json.dumps(public, indent=1, default=str))


#: The oldest Claude Code the generator starts. Before it, `--setting-sources` without `user` made Claude Code's
#: cleanup ignore cleanupPeriodDays and delete conversation history older than 30 days (its changelog, 2.1.101).
CLAUDE_FLOOR = (2, 1, 101)


def claude_floor() -> None:
    """Refuse a Claude Code below CLAUDE_FLOOR, or one whose version cannot be told: the isolation flags are never
    dropped instead. A missing `claude` is `_run`'s to report."""
    floor, fix = ".".join(map(str, CLAUDE_FLOOR)), "Run `claude update`, or set [nudge] via to codex or openrouter"
    if not shutil.which("claude"):
        return
    try:
        out = subprocess.run(["claude", "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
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


def generate(via: str, prompt: str, cfg: dict, project: Path) -> str:
    """Text only: never tools. Returns the model's raw answer."""
    from dkify import config

    timeout = float(config.get(cfg, "nudge.timeout_s", 90))
    eg = egress(project)
    if via == "claude":
        claude_floor()
        model = str(config.get(cfg, "lanes.fast.claude", "haiku"))
        # not --bare: bare mode refuses subscription login (L0 spike 2). These flags keep it text-only.
        argv = ["claude", "-p", "--model", model, "--output-format", "text", "--tools", "",
                "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"]
        # Auto-memory is not a setting source: without this the developer's ~/.claude memory is in the prompt.
        return _run(argv, prompt, timeout, project, {**child_env(via, eg), "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"})
    if via == "codex":
        model = str(config.get(cfg, "lanes.fast.codex", "")) or None
        argv = ["codex", "exec", "--json", "--sandbox", "read-only", "--skip-git-repo-check"]
        argv += ["-m", model] if model else []
        return _codex_final(_run(argv + ["-"], prompt, timeout, project, child_env(via, eg)))
    if via == "openrouter":
        return _openrouter(prompt, cfg, timeout, eg)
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
    """True the first time a feature stalls at this state (head + ticked rows), so a human is told once per
    stall, not on every stop tick (#432); progress changes the state and re-arms it. Durable across sessions."""
    from dkify import runlog

    path = runs(project) / "nudge-escalations.json"
    key = f"{state.get('head')}:{state.get('done_rows')}"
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


def resume_session(project: Path, text: str) -> str | None:
    """Deliver to an idle session headlessly. UNVERIFIED until the L0 spike: `claude -p --resume`
    appending a turn to a session that another interactive client may still hold is not yet
    proven, so the delivery is recorded as `resume-unverified`, and the caller also notifies."""
    session = last_session(project)
    if not session.get("session_id") or session.get("agent", "claude") != "claude" or not shutil.which("claude"):
        return None
    log = runs(project) / f"nudge-resume-{time.strftime('%Y%m%dT%H%M%S')}.log"
    try:
        env = child_env("claude", egress(project))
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


def decide(project: Path, fdir: Path | None, cfg: dict, *, mode: str, source: str, dry_run: bool = False) -> dict:
    """Packet -> rails -> generator. Returns {status: nudge|hold|handoff|none|error|dry-run, ...}
    and logs every generated nudge. Delivery is the caller's job."""
    packet = build_packet(project, fdir)
    digest = packet_hash(packet)
    history = [n for n in load_history(project, packet["feature"]) if n.get("text")]
    state = current_state(project, fdir)
    blocked = rails(project, packet, cfg, history, state)
    if blocked:
        kind, reason = blocked
        if kind == "handoff":
            first = escalate_once(project, packet["feature"], state)
            emit.event("nudge.handoff", f"nudge: handing back to a human — {reason}"
                       + ("" if first else " (already told; quiet until progress)"),
                       feature=packet["feature"], reason=reason, notified=first)
            if first:
                notify(f"dkify needs you: {reason}")
        else:
            emit.event("nudge.hold", f"nudge held: {reason}", feature=packet["feature"], reason=reason)
        return {"status": kind, "reason": reason, "packet_hash": digest}
    via = choose_via(cfg, project)
    if via is None:
        return {"status": "error", "reason": "no generator: install claude or codex, or set OPENROUTER_API_KEY "
                "and [nudge] via = \"openrouter\"", "packet_hash": digest, "usage": True}
    prompt = render_prompt(project, packet)
    if dry_run:
        return {"status": "dry-run", "via": via, "prompt": prompt, "packet": packet, "packet_hash": digest}
    try:
        text, none_reason = clean_answer(generate(via, prompt, cfg, project))
    except GeneratorError as exc:
        emit.event("nudge.error", f"nudge generator failed: {exc}", via=via, reason=str(exc))
        return {"status": "error", "reason": str(exc), "via": via, "packet_hash": digest}
    if text is None:
        emit.event("nudge.none", f"no nudge: {none_reason}", via=via, reason=none_reason)
        _log(project, {"ts": emit._now(), "feature": packet["feature"], "packet_hash": digest, "text": None,
                       "no_nudge": none_reason, "via": via, "delivered": None, "mode": mode, "source": source, **state})
        return {"status": "none", "reason": none_reason, "via": via, "packet_hash": digest}
    record = {"ts": emit._now(), "feature": packet["feature"], "packet_hash": digest, "text": text, "via": via,
              "delivered": None, "mode": mode, "source": source, **state}
    return {"status": "nudge", "text": text, "via": via, "packet_hash": digest, "record": record}


def run(project: Path, feature: str | None, *, send: bool = False, dry_run: bool = False, source: str = "cli") -> int:
    from dkify import config, report

    cfg = config.load(project)[0]
    try:
        mode = config.choice(cfg, "nudge.mode", "suggest")
    except config.ConfigError as exc:  # a misspelt mode is none of them, and never "suggest": no nudge
        emit.event("error", str(exc), log=False)
        return USAGE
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
        delivered = resume_session(project, text) or delivered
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
        mode = config.choice(cfg, "nudge.mode", "suggest")
    except config.ConfigError as exc:  # no nudge, never an error on every stop: said once, and kept
        return config_warned(root, exc)
    if mode != "auto" and not (runs(root) / "nudge.auto").exists():
        return 0
    if mode == "off" or (runs(root) / "nudge.stop").exists():
        return 0
    fdir = report.feature_dir(root, None)
    if fdir is None:
        return 0  # no feature on this branch: nothing to keep spooling, and never guess one
    try:
        result = decide(root, fdir, cfg, mode="auto", source="stop-hook")
    except Exception as exc:  # a broken nudge must never trap the agent, but it is a dkify bug (#552)
        from dkify import feedback

        print(f"dkify nudge skipped: {exc!r}", file=sys.stderr)
        feedback.record("hook_error", "hook stop (nudge)", exc=exc, project=root)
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
    """No nudge on a config error, and no error on every stop: the error and its fix are said once per state
    of the layer files, and kept as a `dkify feedback` incident."""
    from dkify import config, feedback, runlog

    seen = runs(root) / "nudge.config-error.json"
    key = {"error": str(exc), "mtimes": [p.stat().st_mtime_ns for _, p in config.layer_files(root) if p.is_file()]}
    with contextlib.suppress(OSError, ValueError):
        if json.loads(seen.read_text()) == key:
            return 0
    print(f"dkify nudge is off until the config is mended (said once): {exc}", file=sys.stderr)
    feedback.record("friction", "hook stop (nudge)", message=str(exc), project=root)
    with contextlib.suppress(OSError):
        runlog.write_json(seen, key)
    return 0


# ----------------------------------------------------------------------------- CLI


def cmd_nudge(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", "not inside a dkify project (no .dk/config.toml)", log=False)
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
