"""Jev: TypeSafe's System One decision model, over OpenRouter. A negative filter, never an approver.

It does not write text; it answers typed questions about a JSON `state`:
  noul   -> {"type": "noul", "noul": P(yes)}                 criteria {true: ..., false: ...}
  choice -> {"type": "choice", "choice", "confidence", "probabilities"}   criteria {label: text|None}

Wire (from typesafe-sdk 0.7.2, `prepare_system_one`; the SDK is not a dependency):
  POST {base}/v1/systemone   Authorization: Bearer <OPENROUTER_API_KEY>
  {"state": ..., "model": "~typesafe/jev-latest", "questions": {...}}
  -> {"model": ..., "usage": {"input_tokens", "output_tokens"}, "answers": {name: answer}}
A 404 on the model retries once on the fallback model.

Commands: `jev gate` (a task's diff), `jev coverage` (FR -> task rows), `jev kinds` (row kinds).
Modes ([jev] mode, env DK_JEV_MODE): off never builds a request; shadow logs and exits 0;
enforce exits 1 on a `fail` verdict only; auto = shadow when OPENROUTER_API_KEY is set, else off.
Every run, skips included, appends one row to .dk/runs/jev.jsonl.

Stdlib only; urllib is imported inside the transport.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path

from dkify import __version__, emit, paths

BASE_URL = "https://openrouter.ai/api"
SYSTEM_ONE_PATH = "/v1/systemone"
DEFAULT_MODEL = "~typesafe/jev-latest"
FALLBACK_MODEL = "typesafe/jev-1.13"
PRICE_PER_INPUT_TOKEN = 0.042 / 1_000_000  # output is free
HTTP_TIMEOUT_S = 25.0
RETRY_BUDGET_S = 30.0
MODES = ("off", "shadow", "enforce", "auto")

# --- gate budgets and thresholds (ported verbatim from dk_jev.py) ---------------------------
MAX_DIFF_CHARS = 40_000          # 20k tokens at 2 chars/token (#392)
RETRY_DIFF_CHARS = 10_000        # the one retry after max_tokens_exceeded
_HEADER_CAP = 400
_MIN_BODY = 80
ELISION_MARKER = "\n… [{n} chars of this file elided for the Jev context budget] …\n"
TRUNCATION_NOTE = "\n… [diff truncated for the Jev context budget]"
ELIDED_NOTE = ("A line `… [N chars of this file elided for the Jev context budget] …` marks text "
               "removed only to fit the review; it is not part of the change.")
UNNAMED = "(unnamed diff)"
THRESHOLDS = {
    "implements_fail": 0.15,
    "implements_pass": 0.80,
    "scope_out": 0.30,
    "scope_in": 0.70,
    "stub_flag": 0.30,
    "stub_fail": 0.85,
    "completeness_conf": 0.60,
}
EXCLUDED = re.compile(
    r"^(\.dk/|\.claude/|\.goose/|\.codex/|\.omp/|\.agents/)"
    r"|^(AGENTS\.md|CLAUDE\.md|\.gitignore|\.env\.example)$"  # sync-managed; still reviewed when the row lists them
    r"|(^|/)(pnpm-lock\.yaml|yarn\.lock|go\.sum|[^/]*lock\.json|[^/]*\.lock)$"
    r"|\.min\.(js|css)$"
)
_DIFF_PATHS = re.compile(r"diff --git a/(\S+) b/(\S+)")

# --- planning budgets ------------------------------------------------------------------------
PLAN_STATE_Q_TOKENS = 32_000
PLAN_REQUEST_TOKENS = 60_000
PLAN_CHARS_PER_TOKEN = 3.0
PLAN_TOKENS_PER_OPTION = 4
PLAN_OVERHEAD_TOKENS = 400
PLAN_MAX_USD = 0.05
COVERAGE_THRESHOLDS = {"gap": 0.50, "weak": 0.70, "candidates": 3}
KIND_MIN_CONFIDENCE = 0.80
KIND_CRITERIA = {
    "setup": ("Project scaffolding: creating packages, workspace or tool configuration, CI "
              "jobs, infrastructure, dependencies, or copying in a template. It does not "
              "build product behavior."),
    "test": ("The deliverable is tests or verification: writing a test suite, or running "
             "checks and recording pass evidence without changing product code."),
    "docs": ("The deliverable is prose for people: a README, guide, ADR, brief, record, "
             "glossary, plan or work order. Code that contains comments is not docs."),
    "refactor": ("Restructuring existing code without changing what it does: rename, move, "
                 "extract or consolidate."),
    "code": ("Building working product behavior: services, endpoints, packages, UI, database "
             "migrations, workers or scripts. A row that writes code together with its tests "
             "is code."),
}
_EXPLICIT_KIND = re.compile(r"\[kind:[a-zA-Z_-]+\]|\[docs\]|\[intent:verify\]")
_REF_SPAN = re.compile(r"\b(?:FR|SC|NFR)-\d+(?:\s*[–-]\s*(?:(?:FR|SC|NFR)-)?\d+)?")
_REF_PARTS = re.compile(r"\b(FR|SC|NFR)-(\d+)(?:\s*[–-]\s*(?:(?:FR|SC|NFR)-)?(\d+))?")
_REQ_LINE = re.compile(r"^\s*[-*]\s+\*\*(?P<id>(?:FR|SC)-\d+):?\*\*\s*:?\s*(?P<text>\S.*)$")


class JevHTTPError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status, self.body = status, body


class TooLarge(Exception):
    pass


class PlanBudget(Exception):
    pass


# ============================================================================ settings

def settings(project: Path | None, cfg: dict | None = None) -> dict:
    """{mode, model, fallback_model, on_error, key} with env DK_JEV_* over [jev] config.
    mode is resolved: auto becomes shadow or off."""
    if cfg is None:
        from dkify import config
        cfg = config.load(project)[0]
    block = cfg.get("jev") or {}
    out = {
        "mode": os.environ.get("DK_JEV_MODE") or block.get("mode", "auto"),
        "model": os.environ.get("DK_JEV_MODEL") or block.get("model", DEFAULT_MODEL),
        "fallback_model": os.environ.get("DK_JEV_FALLBACK_MODEL") or block.get("fallback_model", FALLBACK_MODEL),
        "on_error": os.environ.get("DK_JEV_ON_ERROR") or block.get("on_error", "open"),
    }
    if out["mode"] not in MODES:
        emit.warn(f"jev.mode {out['mode']!r} is not one of {', '.join(MODES)}; treating it as off")
        out["mode"] = "off"
    if out["on_error"] not in ("open", "block"):
        out["on_error"] = "open"
    out["key"] = api_key(project) if out["mode"] != "off" else None
    out["configured"] = out["mode"]
    if out["mode"] == "auto":
        out["mode"] = "shadow" if out["key"] else "off"
    return out


def api_key(project: Path | None) -> str | None:
    """OPENROUTER_API_KEY from the env, else `.env.local` of the MAIN checkout (worktrees have none)."""
    if key := os.environ.get("OPENROUTER_API_KEY", "").strip():
        return key
    if project is None:
        return None
    roots = [project]
    common = paths.git(project, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if common:
        roots.append(Path(common.strip()).parent)
    for root in roots:
        env_file = root / ".env.local"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                name, _, value = line.partition("=")
                if name.strip().removeprefix("export ").strip() == "OPENROUTER_API_KEY" and value.strip():
                    return value.strip().strip("'\"")
    return None


# ============================================================================ transport

def _post(url: str, body: dict, key: str, timeout: float) -> dict:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "Accept": "application/json", "User-Agent": f"dkify/{__version__}",
                 "X-Title": "dkify"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        raise JevHTTPError(exc.code, exc.read().decode(errors="replace")) from None


def _check_answers(answers: object, questions: dict) -> dict:
    if not isinstance(answers, dict):
        raise ValueError("response has no answers object")
    for name, question in questions.items():
        a = answers.get(name)
        if not isinstance(a, dict):
            raise ValueError(f"no answer for {name}")
        if question["type"] == "noul" and not isinstance(a.get("noul"), (int, float)):
            raise ValueError(f"answer {name} has no noul")
        if question["type"] == "choice" and not (isinstance(a.get("choice"), str)
                                                 and isinstance(a.get("confidence"), (int, float))):
            raise ValueError(f"answer {name} has no choice/confidence")
    return answers


def _system_one(state: dict, questions: dict, model: str, *, key: str,
                fallback_model: str | None = None) -> dict:
    """One System One call. Returns {model, answers, input_tokens, latency_ms}.
    Retries 429/5xx/connection errors within RETRY_BUDGET_S; a 404 moves to the fallback model."""
    url = (os.environ.get("DK_JEV_BASE_URL") or BASE_URL).rstrip("/") + SYSTEM_ONE_PATH
    started = time.monotonic()
    current, attempt = model, 0
    while True:
        try:
            data = _post(url, {"state": state, "model": current, "questions": questions}, key, HTTP_TIMEOUT_S)
            break
        except JevHTTPError as exc:
            if exc.status == 404 and fallback_model and current != fallback_model:
                current = fallback_model
                continue
            retryable = exc.status in (408, 429) or exc.status >= 500
            if not retryable or time.monotonic() - started > RETRY_BUDGET_S or attempt >= 2:
                raise
        except OSError:
            if time.monotonic() - started > RETRY_BUDGET_S or attempt >= 2:
                raise
        attempt += 1
        time.sleep(min(2.0 * attempt, 5.0))
    usage = data.get("usage") or {}
    return {"model": data.get("model") or current, "answers": _check_answers(data.get("answers"), questions),
            "input_tokens": int(usage.get("input_tokens") or 0),
            "latency_ms": int((time.monotonic() - started) * 1000)}


def is_too_large(exc: BaseException) -> bool:
    status = getattr(exc, "status", None)
    if status not in (400, 413):
        return False
    text = str(getattr(exc, "body", exc)).lower()
    return any(m in text for m in ("max_tokens_exceeded", "context_length_exceeded", "maximum context length",
                                   "context window", "too many tokens"))


# ============================================================================ logging

def log(project: Path, record: dict) -> None:
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **record}
    try:
        runs = project / ".dk" / "runs"
        runs.mkdir(parents=True, exist_ok=True)
        with (runs / "jev.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")
    except OSError as exc:
        emit.warn(f"jev: could not write .dk/runs/jev.jsonl: {exc}")


def _skip(project: Path, kind: str, reason: str, human: str, **extra: object) -> None:
    log(project, {"kind": kind, "verdict": "skipped", "skipped": reason, "scores": {}, "model": None,
                  "cost_estimate": 0.0, **extra})
    emit.event("jev.skip", human, kind=kind, skipped=reason, log=False)


# ============================================================================ gate: diff shaping

def collect_diff(root: Path, base: str) -> str:
    """Tracked changes since `base` plus untracked files. Read-only: never touches the index."""
    parts = [paths.git(root, "diff", "--no-color", base) or ""]
    for path in (paths.git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines():
        parts.append(paths.git(root, "diff", "--no-color", "--no-index", "/dev/null", path, ok=(0, 1)) or "")
    return "".join(parts)


def is_listed(path: str, listed: list[str]) -> bool:
    """Decided in code, never asked: the same path, or a directory entry that contains it."""
    path = path.removeprefix("./")
    for entry in listed:
        entry = entry.strip().removeprefix("./")
        if entry and (path == entry or (entry.endswith("/") and path.startswith(entry))):
            return True
    return False


def split_files(diff: str) -> list[tuple[str, str]]:
    out = []
    for section in re.split(r"(?=^diff --git )", diff, flags=re.MULTILINE):
        if section.strip():
            m = _DIFF_PATHS.match(section)
            out.append((m.group(2) if m else UNNAMED, section))
    return out


def reviewable_files(diff: str, listed: list[str]) -> list[tuple[str, str]]:
    return [(p, s) for p, s in split_files(diff) if not EXCLUDED.search(p) or is_listed(p, listed)]


def _allot(sizes: list[int], budget: int) -> list[int]:
    alloc, left = [0] * len(sizes), budget
    for done, i in enumerate(sorted(range(len(sizes)), key=sizes.__getitem__)):
        alloc[i] = min(sizes[i], left // (len(sizes) - done))
        left -= alloc[i]
    return alloc


def _stub(section: str) -> str:
    first = section.split("\n", 1)[0][:_HEADER_CAP]
    return first + ELISION_MARKER.format(n=len(section) - len(first))


def _cut_section(section: str, share: int) -> str:
    """Header whole, then the head and tail of the hunks around an elision marker."""
    at = section.find("\n@@")
    split = at + 1 if at >= 0 else (section.find("\n") + 1 or len(section))
    header, body = section[:split][:_HEADER_CAP], section[split:]
    room = share - len(header) - len(ELISION_MARKER.format(n=len(body)))
    if room < _MIN_BODY:
        return _stub(section)
    head = body[: room * 2 // 3]
    if "\n" in head:
        head = head[: head.rfind("\n") + 1]
    tail = body[len(body) - (room - len(head)):] if room > len(head) else ""
    if "\n" in tail:
        tail = tail[tail.find("\n") + 1:]
    return header + head + ELISION_MARKER.format(n=len(body) - len(head) - len(tail)) + tail


def _shape(sections: list[str], max_chars: int) -> tuple[list[str], bool, bool]:
    if sum(map(len, sections)) <= max_chars:
        return list(sections), False, False
    floors = [min(len(s), len(_stub(s))) for s in sections]
    spare = max_chars - sum(floors)
    if spare < 0:
        return [s if len(s) <= len(_stub(s)) else _stub(s) for s in sections], True, True
    extra = _allot([len(s) - f for s, f in zip(sections, floors)], spare)
    return [s if len(s) <= f + e else _cut_section(s, f + e) for s, f, e in zip(sections, floors, extra)], True, False


def build_state(description: str, listed: list[str], files: list[tuple[str, str]],
                max_chars: int = MAX_DIFF_CHARS) -> tuple[dict, bool]:
    overhead = sum(len(json.dumps({"path": p, "listed_in_task": False, "diff": ""})) + 8 for p, _ in files)
    bodies, truncated, overflow = _shape([s for _, s in files], max(0, max_chars - overhead))
    if overflow:
        bodies = [s if len(s) <= len(_stub(s)) else ELISION_MARKER.format(n=len(s)).strip() for _, s in files]
    changes = {f"F{i}": {"path": p, "listed_in_task": is_listed(p, listed), "diff": b}
               for i, ((p, _), b) in enumerate(zip(files, bodies), 1)}
    state: dict = {"task": {"description": description, "files": list(listed)}, "changes": changes}
    if truncated:
        state["note"] = ELIDED_NOTE
    return state, truncated


def diff_chars(state: dict) -> int:
    return sum(len(c["diff"]) for c in state["changes"].values())


# ============================================================================ gate: questions

def gate_questions(changes: dict) -> dict:
    q: dict = {
        "implements": {"type": "noul",
                       "instructions": "Do the diffs in `changes` make the change that `task.description` asks for?",
                       "criteria": {"true": "Working code or content that does what the task description says is present.",
                                    "false": "The described change is missing, or a different change was made instead."}},
        "completeness": {"type": "choice",
                         "instructions": "How much of `task.description` do the diffs in `changes` accomplish?",
                         "criteria": {"complete": "Everything the task description asks for is done. " + ELIDED_NOTE,
                                      "partial": "Some of the task is done, but part of it is missing or unfinished.",
                                      "unrelated": "The changes do not work on this task at all."}},
    }
    for fid, change in changes.items():
        if not change["listed_in_task"]:
            q[f"scope_{fid}"] = {
                "type": "noul",
                "instructions": f"Does the change in `changes.{fid}.diff` serve the work that `task.description` describes?",
                "criteria": {"true": ("It is part of that work, or a test, export, dependency, configuration or "
                                      "documentation entry the work needs."),
                             "false": "It changes behavior or adds a feature the task description does not ask for."}}
        q[f"stub_{fid}"] = {
            "type": "noul",
            "instructions": f"Does `changes.{fid}.diff` add stub code where `task.description` asks for working logic?",
            "criteria": {"true": ("A function or branch the task asks for has no real body: a TODO or FIXME "
                                  "instead of code, `pass`, `...`, `raise NotImplementedError`, "
                                  "`throw new Error('not implemented')`, an empty body, a skipped or todo "
                                  "test, or a hard-coded return in place of the logic."),
                         "false": ("The logic is implemented, or the file holds no logic the task asks for. "
                                   "A stub or test double the task itself asks for is not a placeholder. " + ELIDED_NOTE)}}
    return q


def decide(answers: dict, changes: dict) -> dict:
    """{verdict: pass|fail|uncertain, reasons, notes} from Jev's answers. Code decides, not Jev."""
    t = THRESHOLDS

    def per_file(prefix: str) -> dict[str, float]:
        return {changes.get(k[len(prefix):], {}).get("path", k): float(v["noul"]) for k, v in answers.items()
                if k.startswith(prefix) and isinstance(v, dict) and "noul" in v}

    implements = float(answers["implements"]["noul"])
    completeness = answers["completeness"]["choice"]
    confidence = float(answers["completeness"]["confidence"])
    stubs, scope = per_file("stub_"), per_file("scope_")
    confidently_partial = completeness == "partial" and confidence >= t["completeness_conf"]
    fail, reasons, notes = [], [], []
    if implements < t["implements_fail"] and not confidently_partial:
        fail.append(f"does not implement the task ({implements:.2f})")
    elif implements < t["implements_pass"]:
        reasons.append(f"implements the task? {implements:.2f}")
    for file, p in stubs.items():
        if p >= t["stub_fail"]:
            fail.append(f"stub in {file} ({p:.2f})")
        elif p >= t["stub_flag"]:
            reasons.append(f"possible stub in {file} ({p:.2f})")
    out = [f for f, p in scope.items() if p < t["scope_out"]]
    unclear = [f for f, p in scope.items() if t["scope_out"] <= p < t["scope_in"]]
    if out:
        reasons.append("unlisted and not for this task: " + ", ".join(out))
    if unclear:
        notes.append("unlisted, relation unclear: " + ", ".join(unclear))
    if completeness != "complete" or confidence < t["completeness_conf"]:
        reasons.append(f"completeness={completeness} ({confidence:.2f})")
    if fail:
        return {"verdict": "fail", "reasons": fail + reasons, "notes": notes}
    return {"verdict": "uncertain" if reasons else "pass", "reasons": reasons, "notes": notes}


def _scores(answers: dict) -> dict:
    return {k: (round(float(v["noul"]), 4) if "noul" in v else
                {"choice": v.get("choice"), "confidence": round(float(v.get("confidence", 0)), 4)})
            for k, v in answers.items() if isinstance(v, dict)}


# ============================================================================ gate: command

def _feature(project: Path, name: str | None) -> Path:
    from dkify import features
    return features.resolve(project, name)


def _flags(answers: dict, changes: dict) -> list[str]:
    """`stub:<path>` and `scope:<path>` for every file Jev flagged (the attempt's `jev.flags`)."""
    flags = []
    for key, answer in answers.items():
        prefix = key.split("_", 1)[0]
        if prefix not in ("stub", "scope") or not isinstance(answer, dict) or "noul" not in answer:
            continue
        path = changes.get(key[len(prefix) + 1:], {}).get("path", key)
        p = float(answer["noul"])
        if (prefix == "stub" and p >= THRESHOLDS["stub_flag"]) or (prefix == "scope" and p < THRESHOLDS["scope_out"]):
            flags.append(f"{prefix}:{path}")
    return flags


def judge(project: Path, st: dict, *, task_id: str, feature: str, description: str, listed: list[str], diff: str,
          run_id: str | None = None) -> dict:
    """Review one task's diff and log one jev.jsonl row. Returns {code, summary, …}, where
    summary is the attempt's `jev` field: {mode, verdict, implements, completeness, flags, reasons}."""
    ctx = {"kind": "gate", "feature": feature, "task": task_id, "mode": st["mode"], "run_id": run_id}
    blocked = st["on_error"] == "block" and st["mode"] == "enforce"
    files = reviewable_files(diff, listed)
    if not files:
        _skip(project, "gate", "no_reviewable_diff", f"jev: skipped — {task_id} has no reviewable diff",
              **{k: v for k, v in ctx.items() if k != "kind"}, diff_chars=len(diff))
        return {"code": 0, "summary": {"mode": st["mode"], "verdict": "skipped", "skipped": "no_reviewable_diff"}}
    state, truncated = build_state(description, listed, files)
    questions = gate_questions(state["changes"])
    record = {**ctx, "diff_chars": diff_chars(state), "truncated": truncated, "retried": False,
              "files": {fid: c["path"] for fid, c in state["changes"].items()}, "questions": len(questions)}
    while True:
        try:
            result = _system_one(state, questions, st["model"], key=st["key"], fallback_model=st["fallback_model"])
            verdict = decide(result["answers"], state["changes"])
            break
        except Exception as exc:  # any network/shape failure is an outage, not a verdict
            error = f"{type(exc).__name__}: {exc}"
            if is_too_large(exc) and not record["retried"]:
                smaller, _ = build_state(description, listed, files, RETRY_DIFF_CHARS)
                if diff_chars(smaller) < diff_chars(state):
                    emit.say(f"jev: {task_id} diff too large at {diff_chars(state)} chars; retrying at {diff_chars(smaller)}")
                    record.update(retried=True, first_error=error, diff_chars=diff_chars(smaller), truncated=True)
                    state = smaller
                    continue
            verdict_name = "skipped_too_large" if is_too_large(exc) else "error"
            log(project, {**record, "verdict": verdict_name, "skipped": verdict_name if verdict_name != "error" else None,
                          "error": error, "scores": {}, "model": st["model"], "cost_estimate": 0.0})
            emit.event("jev.gate", f"jev: {verdict_name} ({error}); {'blocking' if blocked else 'failing open'}",
                       task=task_id, verdict=verdict_name, log=False)
            return {"code": 1 if blocked else 0, "summary": {"mode": st["mode"], "verdict": verdict_name, "error": error}}
    cost = result["input_tokens"] * PRICE_PER_INPUT_TOKEN
    flags = _flags(result["answers"], state["changes"])
    log(project, {**record, "verdict": verdict["verdict"], "reasons": verdict["reasons"], "notes": verdict["notes"],
                  "flags": flags, "scores": _scores(result["answers"]), "model": result["model"],
                  "input_tokens": result["input_tokens"], "cost_estimate": round(cost, 8), "latency_ms": result["latency_ms"]})
    line = (f"jev[{st['mode']}] {task_id}: {verdict['verdict']}"
            + (" (after a smaller retry)" if record["retried"] else "")
            + (f" — {'; '.join(verdict['reasons'])}" if verdict["reasons"] else "")
            + (f" [notes: {'; '.join(verdict['notes'])}]" if verdict["notes"] else ""))
    summary = {"mode": st["mode"], "verdict": verdict["verdict"],
               "implements": round(float(result["answers"]["implements"]["noul"]), 4),
               "completeness": result["answers"]["completeness"]["choice"], "flags": flags,
               "reasons": verdict["reasons"]}
    return {"code": 1 if st["mode"] == "enforce" and verdict["verdict"] == "fail" else 0, "summary": summary,
            "line": line, "payload": {"task": task_id, "feature": feature, **verdict, "mode": st["mode"],
                                      "model": result["model"], "cost_estimate": cost}}


def run_gate(project: Path, st: dict, **task: object) -> int:
    """`jev gate` for one task: judge it, print the verdict as the command's result."""
    found = judge(project, st, **task)
    if "line" in found:
        emit.result(found["payload"], found["line"])
    return found["code"]


def gate_task(project: Path, st: dict, *, task_id: str, feature: str, description: str, listed: list[str],
              base: str, run_id: str) -> dict:
    """`task verify`'s in-process Jev gate over the diff since `base`. A missing key is a
    logged skip (a failure only under enforce + on_error = block), never a crash."""
    if not st["key"]:
        _skip(project, "gate", "no_api_key", "jev: no OPENROUTER_API_KEY; not reviewed",
              feature=feature, task=task_id, run_id=run_id)
        block = st["mode"] == "enforce" and st["on_error"] == "block"
        return {"code": int(block), "summary": {"mode": st["mode"], "verdict": "skipped", "skipped": "no_api_key"}}
    found = judge(project, st, task_id=task_id, feature=feature, description=description, listed=listed,
                  diff=collect_diff(project, base), run_id=run_id)
    if "line" in found:
        emit.event("jev.gate", f"  {found['line']}", task=task_id, run_id=run_id, **found["summary"])
    return found


def _preflight(project: Path, kind: str, **ctx: object) -> dict | int:
    """Settings, or an exit code when Jev will not be called (off / no key)."""
    st = settings(project)
    if st["mode"] == "off":
        if st.get("configured") == "auto":
            _skip(project, kind, "auto_no_key", "jev: auto, and no OPENROUTER_API_KEY (env or .env.local), so "
                  "not run; set the key to run it in shadow mode", **ctx)
        else:
            _skip(project, kind, "off", "jev: off (set [jev] mode = \"auto\", \"shadow\" or \"enforce\")", **ctx)
        return 0
    if not st["key"]:
        _skip(project, kind, "no_api_key", "jev: no OPENROUTER_API_KEY; not reviewed", **ctx)
        return 1 if (kind == "gate" and st["mode"] == "enforce" and st["on_error"] == "block") else 0
    return st


def cmd_gate(args: argparse.Namespace) -> int:
    from dkify import features, tasks

    project = paths.find_project()
    if project is None:
        emit.event("error", "not inside a dkify project", log=False)
        return 2
    task_id = args.task or os.environ.get("DK_TASK_ID")
    feature_name = args.feature or os.environ.get("DK_FEATURE")
    ctx = {"feature": feature_name, "task": task_id}
    st = _preflight(project, "gate", **ctx)
    if isinstance(st, int):
        return st
    if not task_id:
        _skip(project, "gate", "no_task_context", "jev: skipped — no --task (or DK_TASK_ID)", **ctx)
        return 0
    try:
        fdir = _feature(project, feature_name)
    except features.FeatureError as exc:
        _skip(project, "gate", "no_task_context", f"jev: skipped — {exc}", **ctx)
        return 0
    tasks_md = fdir / "tasks.md"
    row = tasks.parse(tasks_md).by_id().get(task_id) if tasks_md.is_file() else None
    if row is None:
        _skip(project, "gate", "task_not_found", f"jev: skipped — {task_id} not in {tasks_md}", **ctx)
        return 0
    since = args.since or os.environ.get("DK_PRE_SHA") or "HEAD"
    diff = collect_diff(project, since)
    return run_gate(project, st, task_id=task_id, feature=fdir.name, description=row.description.strip(" —-,"),
                    listed=row.files, diff=diff, run_id=os.environ.get("DK_RUN_ID") or None)


# ============================================================================ planning

def declared_refs(text: str) -> list[str]:
    out: set[str] = set()
    for m in _REF_PARTS.finditer(text):
        prefix, first, last = m.group(1), m.group(2), m.group(3)
        a = int(first)
        b = int(last) if last else a
        if b < a or b - a > 200:
            b = a
        out.update(f"{prefix}-{i:0{len(first)}d}" for i in range(a, b + 1))
    return sorted(out)


def strip_refs(text: str) -> str:
    """Row text without requirement refs, so Jev cannot read the answer off the row."""
    s = _REF_SPAN.sub("", text)
    s = re.sub(r"\(\s*(?:[,;]\s*)*\)", "", s)
    s = re.sub(r"\(\s*(?:[,;]\s*)+", "(", s)
    s = re.sub(r"(?:\s*[,;])+\s*\)", ")", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def plan_rows(tasks_md: Path) -> list[dict]:
    from dkify import tasks

    rows = []
    for r in tasks.parse(tasks_md).rows:
        text = r.description + (" — " + ", ".join(f"`{f}`" for f in r.files) if r.files else "")
        rows.append({"id": r.id, "phase": r.phase_label or (f"Phase {r.phase}" if r.phase else ""), "done": r.done,
                     "text": strip_refs(text), "explicit_kind": bool(_EXPLICIT_KIND.search(r.raw)),
                     "refs": declared_refs(r.raw)})
    return rows


def parse_requirements(spec_md: str, prefixes: tuple[str, ...] = ("FR",)) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in spec_md.lstrip("﻿").splitlines():
        m = _REQ_LINE.match(line)
        if m and m.group("id").split("-")[0] in prefixes:
            out.setdefault(m.group("id"), m.group("text").strip())
    return out


def est_tokens(obj: object) -> int:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return int(len(text) / PLAN_CHARS_PER_TOKEN) + 1


def q_tokens(question: dict) -> int:
    return est_tokens(question) + PLAN_TOKENS_PER_OPTION * len(question.get("criteria") or {})


def pack(questions: dict, state_tokens: int) -> list[list[str]]:
    batches: list[list[str]] = []
    current: list[str] = []
    used = 0
    for key, question in questions.items():
        cost = q_tokens(question)
        if state_tokens + cost > PLAN_STATE_Q_TOKENS:
            raise TooLarge(f"state ~{state_tokens} tokens + {key} ~{cost} exceeds Jev's {PLAN_STATE_Q_TOKENS}")
        if current and PLAN_OVERHEAD_TOKENS + state_tokens + used + cost > PLAN_REQUEST_TOKENS:
            batches.append(current)
            current, used = [], 0
        current.append(key)
        used += cost
    if current:
        batches.append(current)
    return batches


class Spend:
    def __init__(self, st: dict, max_usd: float):
        self.st, self.max_usd = st, max_usd
        self.calls = self.input_tokens = 0
        self.estimated = 0.0
        self.model = ""

    def ask(self, state: dict, questions: dict) -> dict:
        estimate = (PLAN_OVERHEAD_TOKENS + est_tokens(state) + sum(map(q_tokens, questions.values()))) * PRICE_PER_INPUT_TOKEN
        if self.estimated + estimate > self.max_usd:
            raise PlanBudget(f"the next call (~${estimate:.5f}) would pass --max-usd {self.max_usd}")
        self.estimated += estimate
        result = _system_one(state, questions, self.st["model"], key=self.st["key"],
                             fallback_model=self.st["fallback_model"])
        self.calls += 1
        self.input_tokens += result["input_tokens"]
        self.model = result["model"]
        return result["answers"]

    def as_dict(self) -> dict:
        return {"calls": self.calls, "input_tokens": self.input_tokens,
                "cost_usd": round(self.input_tokens * PRICE_PER_INPUT_TOKEN, 6), "model": self.model}


def coverage_status(score: float) -> str:
    t = COVERAGE_THRESHOLDS
    return "gap" if score < t["gap"] else "weak" if score < t["weak"] else "covered"


def run_coverage(rows: list[dict], requirements: dict[str, str], spend: Spend) -> dict:
    """Stage 1: per FR a choice over row ids. Stage 2: a pair noul for each FR's top 3.
    Score = max pair noul -> gap < .5 <= weak < .7 <= covered."""
    ids = [r["id"] for r in rows]
    state = {"requirements": dict(requirements),
             "rows": {r["id"]: {"phase": r["phase"], "text": r["text"]} for r in rows}}
    stokens = est_tokens(state)
    where_qs = {f"where_{req}": {"type": "choice",
                                 "instructions": f"Which task row in `rows` does the work that requirement "
                                                 f"`requirements.{req}` asks for?",
                                 "criteria": {i: None for i in ids}} for req in requirements}
    where: dict = {}
    for batch in pack(where_qs, stokens):
        where.update(spend.ask(state, {k: where_qs[k] for k in batch}))
    n = int(COVERAGE_THRESHOLDS["candidates"])
    top: dict[str, list[tuple[str, float]]] = {}
    for req in requirements:
        probs = (where.get(f"where_{req}") or {}).get("probabilities") or {}
        if not probs and (where.get(f"where_{req}") or {}).get("choice") in state["rows"]:
            a = where[f"where_{req}"]
            probs = {a["choice"]: a.get("confidence", 0.0)}
        top[req] = sorted(((k, float(v)) for k, v in probs.items() if k in state["rows"]),
                          key=lambda kv: (-kv[1], kv[0]))[:n]
    pair_qs = {f"pair_{req}_{tid}": {
        "type": "noul",
        "instructions": f"Does task row `rows.{tid}` do the work that requirement `requirements.{req}` asks for?",
        "criteria": {"true": "The row builds, configures, tests or documents what the requirement asks for, "
                             "in whole or in a substantial part.",
                     "false": "The row does other work. Touching a related topic or the same component is not enough."}}
        for req in requirements for tid, _ in top[req]}
    pairs: dict = {}
    for batch in (pack(pair_qs, stokens) if pair_qs else []):
        pairs.update(spend.ask(state, {k: pair_qs[k] for k in batch}))
    cited_by: dict[str, list[str]] = {req: [] for req in requirements}
    for r in rows:
        for ref in r["refs"]:
            if ref in cited_by:
                cited_by[ref].append(r["id"])
    report = {}
    for req in requirements:
        cands = [{"row": tid, "where": round(p, 4),
                  "pair": round(float((pairs.get(f"pair_{req}_{tid}") or {}).get("noul", 0.0)), 4)}
                 for tid, p in top[req]]
        score = max((c["pair"] for c in cands), default=0.0)
        report[req] = {"status": coverage_status(score), "covered": score, "candidates": cands,
                       "cited_by": cited_by[req]}
    counts = {s: sum(v["status"] == s for v in report.values()) for s in ("covered", "weak", "gap")}
    return {"requirements": report,
            "summary": {**counts, "total": len(report), "uncited": [q for q, by in cited_by.items() if not by]}}


def run_kinds(rows: list[dict], spend: Spend) -> dict:
    """One kind choice per row; batched so each call's state holds only its batch."""
    out: dict = {}
    batches: list[list[dict]] = []
    current: list[dict] = []
    stokens = used = 0
    for row in rows:
        rtok = est_tokens({row["id"]: {"phase": row["phase"], "text": row["text"]}})
        cost = q_tokens({"criteria": KIND_CRITERIA, "instructions": row["id"] * 8})
        fits = (stokens + rtok + cost <= PLAN_STATE_Q_TOKENS
                and PLAN_OVERHEAD_TOKENS + stokens + rtok + used + cost <= PLAN_REQUEST_TOKENS)
        if current and not fits:
            batches.append(current)
            current, stokens, used = [], 0, 0
        current.append(row)
        stokens += rtok
        used += cost
    if current:
        batches.append(current)
    for batch in batches:
        state = {"rows": {r["id"]: {"phase": r["phase"], "text": r["text"]} for r in batch}}
        questions = {r["id"]: {"type": "choice",
                               "instructions": f"Which kind of work does task row `rows.{r['id']}` ask for?",
                               "criteria": dict(KIND_CRITERIA)} for r in batch}
        answers = spend.ask(state, questions)
        for r in batch:
            a = answers.get(r["id"]) or {}
            if a.get("choice") in KIND_CRITERIA:
                conf = round(float(a.get("confidence", 0.0)), 4)
                out[r["id"]] = {"kind": a["choice"], "confidence": conf, "use": conf >= KIND_MIN_CONFIDENCE}
    return out


def _write_json(path: Path, doc: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _plan_setup(args: argparse.Namespace, kind: str) -> tuple[Path, Path, dict] | int:
    from dkify import features

    project = paths.find_project()
    if project is None:
        emit.event("error", "not inside a dkify project", log=False)
        return 2
    st = _preflight(project, kind, feature=args.feature)
    if isinstance(st, int):
        return 0  # planning pre-passes never fail the caller
    try:
        fdir = _feature(project, args.feature)
    except features.FeatureError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if not (fdir / "tasks.md").is_file():
        _skip(project, kind, "no_tasks", f"jev: skipped — {fdir.name} has no tasks.md", feature=fdir.name)
        return 0
    return project, fdir, st


def _plan_fail(project: Path, kind: str, feature: str, exc: Exception, spend: Spend) -> int:
    reason = "over_budget" if isinstance(exc, PlanBudget) else "too_large" if isinstance(exc, TooLarge) else "error"
    log(project, {"kind": kind, "feature": feature, "verdict": "error", "skipped": reason, "error": str(exc),
                  "scores": {}, "model": spend.model or spend.st["model"],
                  "cost_estimate": spend.as_dict()["cost_usd"]})
    emit.event("jev.skip", f"jev: {kind} not run ({reason}: {exc}); do the manual pass", log=False)
    return 0


def cmd_coverage(args: argparse.Namespace) -> int:
    setup = _plan_setup(args, "coverage")
    if isinstance(setup, int):
        return setup
    project, fdir, st = setup
    spec = fdir / "spec.md"
    reqs = parse_requirements(spec.read_text(encoding="utf-8") if spec.is_file() else "",
                              ("FR", "SC") if args.with_sc else ("FR",))
    rows = plan_rows(fdir / "tasks.md")
    if not reqs or not rows:
        _skip(project, "coverage", "nothing_to_map", f"jev: skipped — {len(reqs)} requirement(s), {len(rows)} row(s)",
              feature=fdir.name)
        return 0
    spend = Spend(st, args.max_usd)
    try:
        doc = run_coverage(rows, reqs, spend)
    except Exception as exc:
        return _plan_fail(project, "coverage", fdir.name, exc, spend)
    doc.update(schema="dk.jev.coverage.v1", feature=fdir.name, thresholds=dict(COVERAGE_THRESHOLDS),
               spend=spend.as_dict())
    _write_json(_cache(project, fdir, "coverage"), doc)
    log(project, {"kind": "coverage", "feature": fdir.name, "verdict": doc["summary"],
                  "scores": {k: v["covered"] for k, v in doc["requirements"].items()},
                  "model": spend.model, "cost_estimate": spend.as_dict()["cost_usd"]})
    width = max(map(len, doc["requirements"]), default=4)
    for req, v in doc["requirements"].items():
        best = max(v["candidates"], key=lambda c: c["pair"], default={"row": "-"})
        emit.say(f"{req:<{width}}  {v['status']:<8} {v['covered']:.2f}  best {best['row']:<6} "
                 f"cited by {','.join(v['cited_by']) or '-'}")
    s = doc["summary"]
    emit.result(doc, f"coverage {fdir.name}: {s['covered']} covered, {s['weak']} weak, {s['gap']} gap of {s['total']}; "
                     f"${spend.as_dict()['cost_usd']:.5f} -> {_cache(project, fdir, 'coverage').relative_to(project)}")
    return 0


def _cache(project: Path, fdir: Path, kind: str) -> Path:
    """Re-computable Jev output: gitignored under .dk/runs/jev/, never in the spec dir."""
    path = project / ".dk" / "runs" / "jev" / f"{fdir.name}.{kind}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def cmd_kinds(args: argparse.Namespace) -> int:
    setup = _plan_setup(args, "kinds")
    if isinstance(setup, int):
        return setup
    project, fdir, st = setup
    tasks_md = fdir / "tasks.md"
    digest = hashlib.sha256(tasks_md.read_bytes()).hexdigest()
    cache = _cache(project, fdir, "kinds")
    try:
        cached = json.loads(cache.read_text()) if cache.is_file() else None
    except ValueError:
        cached = None
    if cached and cached.get("tasks_sha256") == digest:
        kinds, spend_d = cached["kinds"], {"calls": 0, "cached": True}
    else:
        rows = [r for r in plan_rows(tasks_md) if not r["done"] and not r["explicit_kind"]]
        spend = Spend(st, args.max_usd)
        try:
            kinds = run_kinds(rows, spend) if rows else {}
        except Exception as exc:
            return _plan_fail(project, "kinds", fdir.name, exc, spend)
        spend_d = spend.as_dict()
        _write_json(cache, {"schema": "dk.jev.kinds.v1", "feature": fdir.name, "tasks_sha256": digest,
                            "min_confidence": KIND_MIN_CONFIDENCE, "kinds": kinds, "spend": spend_d})
        log(project, {"kind": "kinds", "feature": fdir.name, "verdict": f"{len(kinds)} classified",
                      "scores": {k: v["confidence"] for k, v in kinds.items()},
                      "model": spend_d["model"], "cost_estimate": spend_d["cost_usd"]})
    for tid, v in kinds.items():
        emit.say(f"{tid:<6} {v['kind']:<9} {v['confidence']:.2f}  {'use' if v['use'] else 'ignore (< 0.80)'}")
    used = sum(v["use"] for v in kinds.values())
    emit.result({"feature": fdir.name, "kinds": kinds, "spend": spend_d},
                f"kinds {fdir.name}: {used} of {len(kinds)} row(s) at >= {KIND_MIN_CONFIDENCE} confidence")
    return 0


# ============================================================================ CLI

def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("jev", help="Jev semantic checks (OpenRouter): a negative filter, never an approver")
    jsub = p.add_subparsers(dest="jev_action", metavar="<action>", required=True)

    g = jsub.add_parser("gate", help="does the task's diff do the task? (enforce exits 1 on fail only)")
    g.add_argument("--task", help="task id (default: DK_TASK_ID)")
    g.add_argument("--feature", help="feature (default: DK_FEATURE, else the current branch)")
    g.add_argument("--since", help="diff base (default: DK_PRE_SHA, else HEAD)")
    g.set_defaults(fn=cmd_gate)

    c = jsub.add_parser("coverage", help="map each FR to the task rows that do it (gap < .5 <= weak < .7 <= covered)")
    c.add_argument("--feature", help="feature (default: the current branch)")
    c.add_argument("--with-sc", action="store_true", help="also map success criteria (SC-*)")
    c.add_argument("--max-usd", type=float, default=PLAN_MAX_USD, help="ceiling on estimated spend (default 0.05)")
    c.set_defaults(fn=cmd_coverage)

    k = jsub.add_parser("kinds", help="classify open rows without [kind:]; only >= 0.80 confidence is used")
    k.add_argument("--feature", help="feature (default: the current branch)")
    k.add_argument("--max-usd", type=float, default=PLAN_MAX_USD, help="ceiling on estimated spend (default 0.05)")
    k.set_defaults(fn=cmd_kinds)
