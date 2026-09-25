# /// script
# requires-python = ">=3.10"
# dependencies = ["typesafe-sdk>=0.7.1"]
# ///
"""dk_jev — TypeSafe Jev as a semantic acceptance gate for dkify tasks.

Jev is a System One decision model: it answers typed questions (noul = P(yes),
choice = option + confidence) about a `state`; it does not generate code. Here it
judges whether a task's diff does what the task row says. Deterministic gates
(ruff/mypy/pytest) run first; this gate goes LAST in `.dk/gates.yaml`.

Usage as a gate (dkify >= 1ecfa64 exports DK_TASK_ID / DK_FEATURE / DK_PRE_SHA / DK_RUN_ID),
through the stdlib launcher that keeps a missing or failing uv from ever exiting 127:
    python3 .dk/scripts/typesafe/jev_gate.py
which runs:
    uv run --quiet --script .dk/scripts/typesafe/dk_jev.py gate

Manual / calibration:
    dk_jev.py gate --task-id T004 --feature 001-probe --base <sha>
    dk_jev.py gate --task-text "Implement …" --diff-file change.diff
    dk_jev.py calibrate .dk/scripts/typesafe/cases

Settings (per key: DK_JEV_* env > the `jev:` block of .dk/config.yaml > default). The
block is read straight from the file — no dkify import, no `dkify` on PATH — and is
what `dkify config set jev.<key>` writes (`dkify init` writes it with every default):
    mode            off (exit 0 at once, no API call, no SDK import) | shadow (default:
                    log only, always exit 0) | enforce (exit 1 on a confident fail)
    on_error        open (default: Jev unreachable -> exit 0) | block (-> exit 1)
    model           default ~typesafe/jev-latest
    fallback_model  default typesafe/jev-1.13
    OPENROUTER_API_KEY  read from the environment or .env.local

Jev is a negative filter, never an approver: `pass` means "no negative signal", not
"correct". In the first live walk it passed a test with a real hole that the LLM judge
caught (T004), consistent with Jev's documented weakness on multi-hop semantics.

Diffs are cut per file to MAX_DIFF_CHARS. A diff Jev still rejects as too large
(400 `max_tokens_exceeded`) is retried once at RETRY_DIFF_CHARS; a second rejection is
logged as `skipped_too_large`, distinct from an outage (`error`). `on_error` decides both.

Every run past `mode: off` leaves one row in .dk/telemetry/jev/gate.jsonl — a verdict,
`error`, `skipped_too_large`, or `skipped` with a `reason` (no task context, task not
found, no reviewable diff, no API key) — so a gate that did not review looks different from
one that was never wired. jev_gate.py writes the row when this script never got to run.

Exit 127 is deliberately never used: dkify treats it as `gate_unavailable` and parks
the task as pending, so a Jev outage would stall the pipeline. Any unexpected failure of
the gate itself is handled like an outage: `on_error` decides, 0 or 1.

Vendored into dkify from DK-OS-v3 (`.dk/scripts/typesafe/`, 413393a) and shipped to every
project at `.dk/scripts/typesafe/`. dkify's copy lives at `templates/scripts/typesafe/`;
its tests (`test_dk_jev.py`, alongside) run in dkify's own suite with Jev faked.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

DEFAULT_MODEL = "~typesafe/jev-latest"
FALLBACK_MODEL = "typesafe/jev-1.13"
OPENROUTER_BASE_URL = "https://openrouter.ai/api"
PRICE_PER_INPUT_TOKEN = 0.042 / 1_000_000  # jev-1.13: $0.042/Mtok input, output free
#: The diff's share of Jev's context, in tokens. jev-1.13 allows 32k tokens for state +
#: longest question; the task row, the JSON wrapping and the question text need the rest.
MAX_DIFF_TOKENS = 20_000
#: Chars per token for a diff, deliberately pessimistic. The old 80k-char cap assumed ~3.5
#: (prose); a real 71,820-char diff overflowed 32k tokens (dkify#392), so diffs run at
#: under ~2.2. At 2.0 the budget is 40k chars: under 56% of the size that failed.
CHARS_PER_TOKEN = 2.0
MAX_DIFF_CHARS = int(MAX_DIFF_TOKENS * CHARS_PER_TOKEN)
#: The one retry after a `max_tokens_exceeded` 400: a quarter of the first budget.
RETRY_DIFF_CHARS = MAX_DIFF_CHARS // 4
#: Longest per-file header (`diff --git`, `index`, `---`, `+++`) truncation keeps whole.
_HEADER_CAP = 400
#: Bounds on one Jev call, so the gate finishes inside jev_gate.py's 80s deadline (and the
#: gate's 90s timeout): each HTTP request gives up after HTTP_TIMEOUT_S, and the SDK stops
#: retrying once RETRY_BUDGET_S has passed. The fallback model is only asked after a fast
#: NotFound, so one slow call is the worst case: about RETRY_BUDGET_S + HTTP_TIMEOUT_S.
HTTP_TIMEOUT_S = 25.0
RETRY_BUDGET_S = 30.0

#: Last line of every run that got as far as a subcommand. See `main` and `jev_gate.py`.
SENTINEL = "jev: done"
TRUNCATION_NOTE = "\n… [diff truncated for the Jev context budget]"
#: Stands in for the middle of one file's hunks when that file is cut to its share.
ELISION_MARKER = "\n… [{n} chars of this file elided for the Jev context budget] …\n"
#: A file whose share cannot hold header, marker and some body is cut to its `diff --git`
#: line and this: still named, so Jev sees every file the task touched.
STUB_MARKER = "\n… [{n} chars of this file elided]\n"
#: The least hunk text worth sending; below it a file is a stub instead.
_MIN_BODY = 80
#: A row's `decision` when the diff overflows Jev's context even at RETRY_DIFF_CHARS: the
#: task went unreviewed because it is too big, not because Jev was down (`error`).
SKIPPED_TOO_LARGE = "skipped_too_large"
#: A row's `decision` when the gate returned before asking Jev; `reason` says why
#: (SKIP_REASONS). dkify#357: every gate run leaves a row, reviewed or not.
SKIPPED = "skipped"
SKIP_REASONS = ("no_task_context", "task_not_found", "no_reviewable_diff", "no_api_key")

# Paths whose changes are pipeline bookkeeping, not the task's work.
_EXCLUDED = re.compile(
    r"^(\.dk/|\.claude/|\.goose/|.*\.lock$|.*lock\.json$|.*\.min\.(js|css)$)"
)
_ROW = re.compile(r"^- \[[ xX]\] (?P<id>T\d+)\b(?P<rest>.*)$", re.MULTILINE)
_MARKER = re.compile(r"\[[^\]]*\]")
_PATH = re.compile(r"`([^`]+)`")


# --- task rows -------------------------------------------------------------------

@dataclass(frozen=True)
class TaskRow:
    task_id: str
    description: str
    files: list[str] = field(default_factory=list)


def parse_task_row(tasks_md: str, task_id: str) -> TaskRow | None:
    for m in _ROW.finditer(tasks_md):
        if m.group("id") != task_id:
            continue
        rest = m.group("rest")
        files = _PATH.findall(rest)
        text = _PATH.sub("", _MARKER.sub("", rest))
        description = re.sub(r"\s+", " ", text).strip(" —-,")
        return TaskRow(task_id, description, files)
    return None


# --- diff shaping ------------------------------------------------------------------

def filter_diff(diff: str) -> str:
    """Drop file sections for pipeline state, agent config, lockfiles, minified assets."""
    sections = re.split(r"(?=^diff --git )", diff, flags=re.MULTILINE)
    kept = []
    for section in sections:
        m = re.match(r"diff --git a/(\S+) b/", section)
        if m and _EXCLUDED.match(m.group(1)):
            continue
        kept.append(section)
    return "".join(kept)


def _allot(sizes: list[int], budget: int) -> list[int]:
    """Split `budget` across sections by water-filling: small ones keep everything, and
    whatever they leave over goes to the rest in equal shares."""
    alloc = [0] * len(sizes)
    left = budget
    order = sorted(range(len(sizes)), key=sizes.__getitem__)
    for done, i in enumerate(order):
        alloc[i] = min(sizes[i], left // (len(sizes) - done))
        left -= alloc[i]
    return alloc


def _stub(section: str) -> str:
    """The least a cut file keeps: its `diff --git` line and how much was elided."""
    first = section.split("\n", 1)[0][:_HEADER_CAP]
    return first + STUB_MARKER.format(n=len(section) - len(first))


def _cut_section(section: str, share: int) -> str:
    """One file's diff in at most `share` chars: its header whole, then the head and tail
    of its hunks around an elision marker, both cut on line boundaries. When `share` cannot
    hold that with some body, the file's stub (see `truncate`, which reserves room for it)."""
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
    elided = len(body) - len(head) - len(tail)
    return header + head + ELISION_MARKER.format(n=elided) + tail


def truncate(text: str, max_chars: int = MAX_DIFF_CHARS) -> tuple[str, bool]:
    """`text` in at most about `max_chars`, cut per file rather than at one offset.

    Every file keeps its header and the head and tail of its hunks, so a large task's
    later files are still in front of Jev instead of dropped. Each file's floor — its stub
    (`diff --git` line + elided count), or the whole file when that is smaller — is
    reserved first and only the rest is shared out, so the output stays within
    `max_chars` and names every file. Only when the stubs alone overflow (hundreds of
    files at a tight budget) does it fall back to one cut, marked by TRUNCATION_NOTE.
    """
    if len(text) <= max_chars:
        return text, False
    sections = [s for s in re.split(r"(?=^diff --git )", text, flags=re.MULTILINE) if s]
    floors = [min(len(s), len(_stub(s))) for s in sections]
    spare = max_chars - sum(floors)
    if spare < 0:
        out = "".join(s if len(s) <= len(_stub(s)) else _stub(s) for s in sections)
        return out[: max(0, max_chars - len(TRUNCATION_NOTE))] + TRUNCATION_NOTE, True
    extra = _allot([len(s) - f for s, f in zip(sections, floors)], spare)
    out = "".join(s if len(s) <= f + e else _cut_section(s, f + e)
                  for s, f, e in zip(sections, floors, extra))
    return out, True


def is_too_large(exc: BaseException) -> bool:
    """Jev refused the request for its size: a 400 (or 413) whose body says the context
    was exceeded, e.g. TypeSafeBadRequestError `400 {"detail":{"error_type":
    "max_tokens_exceeded"}}`. Anything else — outage, auth, a 5xx — is not."""
    status = getattr(exc, "status", None) or getattr(exc, "status_code", None)
    if status is not None and status not in (400, 413):
        return False
    body = getattr(exc, "body", None)
    text = f"{exc} {json.dumps(body, default=str) if body is not None else ''}".lower()
    if status is None and not re.search(r"\b(400|413)\b", text):
        return False
    return any(marker in text for marker in (
        "max_tokens_exceeded", "context_length_exceeded", "maximum context length",
        "context window", "too many tokens"))


def collect_diff(root: Path, base: str) -> str:
    """The task's change since `base`: tracked edits plus untracked new files.

    Read-only: never stages anything (`git add -N` would mutate the index that
    dkify's commit/rollback relies on).
    """
    def git(*args: str, ok: tuple[int, ...] = (0,)) -> str:
        proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        if proc.returncode not in ok:
            raise RuntimeError(f"git {' '.join(args)}: {proc.stderr.strip()}")
        return proc.stdout

    parts = [git("diff", "--no-color", base)]
    for path in git("ls-files", "--others", "--exclude-standard").splitlines():
        # --no-index exits 1 when files differ, which is always the case here.
        parts.append(git("diff", "--no-color", "--no-index", "/dev/null", path, ok=(0, 1)))
    return "".join(parts)


# --- questions & decision -------------------------------------------------------------

def build_questions() -> dict[str, dict[str, Any]]:
    """Literal, single-hop questions (see Jev 1.13 jaggedness: literal reading, indirection)."""
    return {
        "implements": {
            "type": "noul",
            "instructions": "Does `diff` make the change that `task.description` asks for?",
            "criteria": {
                "true": "The diff contains working code or content that does what the task description says.",
                "false": "The diff is missing the described change, or makes a different change instead.",
            },
        },
        "only_task": {
            "type": "noul",
            "instructions": "Is every change in `diff` needed for `task.description`?",
            "criteria": {
                "true": "All changed lines serve the task.",
                "false": "The diff also changes behavior, files, or features that the task does not mention.",
            },
        },
        "placeholder": {
            "type": "noul",
            "instructions": (
                "Does `diff` use a placeholder where `task.description` asks for working logic?"
            ),
            # Boundary case in the criteria, not the instruction (Jev reads literally): a
            # scaffold task that asks for a stub must not be flagged for delivering one.
            "criteria": {
                "true": (
                    "Logic the task asks for is replaced by a TODO comment, `pass`, "
                    "`raise NotImplementedError`, or a hard-coded return value."
                ),
                "false": (
                    "The logic the task asks for is implemented. A stub or skeleton that "
                    "`task.description` itself asks for is not a placeholder."
                ),
            },
        },
        "completeness": {
            "type": "choice",
            "instructions": "How much of `task.description` does `diff` accomplish?",
            "criteria": {
                "complete": "Everything the task description asks for is done.",
                "partial": "Some of the task is done, but part of it is missing or unfinished.",
                "unrelated": "The diff does not work on this task at all.",
            },
        },
    }


@dataclass(frozen=True)
class Verdict:
    decision: str  # pass | fail | uncertain
    reasons: list[str]


# Provisional thresholds; shadow-mode data calibrates them before enforce mode.
FAIL_IMPLEMENTS_BELOW = 0.15
FAIL_PLACEHOLDER_ABOVE = 0.85
PASS_IMPLEMENTS_AT_LEAST = 0.80
PASS_ONLY_TASK_AT_LEAST = 0.60
PASS_PLACEHOLDER_BELOW = 0.30
MIN_CHOICE_CONFIDENCE = 0.60


def decide(answers: dict[str, dict[str, Any]]) -> Verdict:
    implements = answers["implements"]["noul"]
    only_task = answers["only_task"]["noul"]
    placeholder = answers["placeholder"]["noul"]
    completeness = answers["completeness"]["choice"]
    confidence = answers["completeness"]["confidence"]

    # Jev reads "does the diff make the change" literally, so incomplete work scores low on
    # `implements`. When it is confident the work is *partial*, that is a finish-it signal,
    # not a wrong-change signal: a gate failure would roll the work back, the reviewer keeps it.
    confidently_partial = completeness == "partial" and confidence >= MIN_CHOICE_CONFIDENCE

    fail = []
    if implements < FAIL_IMPLEMENTS_BELOW and not confidently_partial:
        fail.append(f"P(implements task)={implements:.2f}")
    if completeness == "unrelated" and confidence >= MIN_CHOICE_CONFIDENCE:
        fail.append(f"completeness=unrelated (confidence {confidence:.2f})")
    if placeholder > FAIL_PLACEHOLDER_ABOVE:
        fail.append(f"P(placeholder code)={placeholder:.2f}")
    if fail:
        return Verdict("fail", fail)

    if (implements >= PASS_IMPLEMENTS_AT_LEAST and only_task >= PASS_ONLY_TASK_AT_LEAST
            and placeholder < PASS_PLACEHOLDER_BELOW and completeness == "complete"
            and confidence >= MIN_CHOICE_CONFIDENCE):
        return Verdict("pass", [])

    return Verdict("uncertain", [
        f"implements={implements:.2f} only_task={only_task:.2f} placeholder={placeholder:.2f} "
        f"completeness={completeness} ({confidence:.2f})"
    ])


# --- settings ----------------------------------------------------------------------------

MODES = ("off", "shadow", "enforce")
ON_ERROR = ("open", "block")


@dataclass(frozen=True)
class Settings:
    mode: str = "shadow"
    on_error: str = "open"
    model: str = DEFAULT_MODEL
    fallback_model: str = FALLBACK_MODEL


_ENV_KEYS = {"mode": "DK_JEV_MODE", "on_error": "DK_JEV_ON_ERROR",
             "model": "DK_JEV_MODEL", "fallback_model": "DK_JEV_FALLBACK_MODEL"}
_ALLOWED = {"mode": MODES, "on_error": ON_ERROR}


# --- the `jev:` block parser: IDENTICAL in dk_jev.py and jev_gate.py (a test compares) ---

PARSE_NOTE = "jev: could not parse the `jev:` block in .dk/config.yaml; using the defaults"


def _strip_comment(text):
    """`text` without a trailing `# comment`. A `#` opens a comment at the start or after
    whitespace, and never inside quotes (`model: 'a#b'` keeps its `#`)."""
    quote = None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (i == 0 or text[i - 1] in " \t"):
            return text[:i].rstrip()
    return text.rstrip()


def _scalar(raw):
    """One YAML scalar as text: comment dropped, surrounding quotes removed."""
    raw = _strip_comment(raw).strip()
    if len(raw) >= 2 and raw[0] in ("'", '"') and raw[-1] == raw[0]:
        return raw[1:-1]
    return raw


def _flow_mapping(text):
    """`{mode: off, on_error: block}` as a dict of strings; None when it is not one flat,
    single-line flow mapping of scalars."""
    if not (text.startswith("{") and text.endswith("}")):
        return None
    inner = text[1:-1]
    pieces, current, quote = [], "", None
    for ch in inner:
        if quote:
            quote = None if ch == quote else quote
        elif ch in ("'", '"'):
            quote = ch
        elif ch in "{}[]":
            return None
        elif ch == ",":
            pieces.append(current)
            current = ""
            continue
        current += ch
    if quote:
        return None
    pieces.append(current)
    values = {}
    for piece in pieces:
        if not piece.strip():
            continue
        key, sep, value = piece.partition(":")
        if not sep or not key.strip():
            return None
        values[key.strip()] = _scalar(value)
    return values


def _parse_jev_block(lines):
    """(values, unparseable) for the top-level `jev:` key of config.yaml's lines.

    Handles what dkify writes and what a person plausibly types: a block of flat
    `key: value` lines, a comment after `jev:`, a one-line flow mapping, `null`/`{}`.
    Keys of a nested sub-mapping are skipped, never mistaken for the block's own.
    Anything else under `jev:` (a list, a bare scalar, a broken flow) is unparseable.
    """
    for index, line in enumerate(lines):
        if not line.strip() or line[:1] in (" ", "\t") or line.lstrip().startswith("#"):
            continue
        key, sep, rest = line.partition(":")
        if key.strip() != "jev" or not sep:
            continue
        rest = _strip_comment(rest).strip()
        if rest in ("null", "~", "{}"):
            return {}, False
        if rest:
            flow = _flow_mapping(rest)
            return ({}, True) if flow is None else (flow, False)
        values, child = {}, None
        for sub in lines[index + 1:]:
            if not sub.strip() or sub.lstrip().startswith("#"):
                continue
            indent = len(sub) - len(sub.lstrip(" \t"))
            if indent == 0:
                break
            if child is None:
                child = indent
            if indent > child:
                continue  # inside a nested sub-mapping
            if indent < child:
                return {}, True
            sub_key, sub_sep, value = sub.strip().partition(":")
            if not sub_sep or not sub_key.strip() or sub_key.startswith("-"):
                return {}, True
            value = _scalar(value)
            if value:  # an empty value opens a nested sub-mapping: not a key of ours
                values[sub_key.strip()] = value
        return values, False
    return {}, False


def _normalise(values):
    """Case-insensitive `mode`/`on_error`; YAML 1.1's false spellings of mode mean off."""
    out = dict(values)
    for key in ("mode", "on_error"):
        if out.get(key):
            out[key] = out[key].strip().lower()
    if out.get("mode") in ("false", "no"):
        out["mode"] = "off"
    return out


def read_config_block(root):
    """The `jev:` block of `root/.dk/config.yaml` as flat, normalised strings; {} when
    there is none. Prints PARSE_NOTE (and returns {}) when it is present but unreadable."""
    try:
        text = (root / ".dk" / "config.yaml").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    values, unparseable = _parse_jev_block(text.splitlines())
    if unparseable:
        print(PARSE_NOTE)
        return {}
    return _normalise(values)

# --- end of the shared parser ---


def resolve_settings(root: Path, *, env: Mapping[str, str] | None = None) -> Settings:
    """Precedence per key: DK_JEV_* env > `jev:` in .dk/config.yaml > default.

    Invalid values are ignored with a note, so a typo falls through to the next source
    (and finally to the default) instead of failing the gate.
    """
    env = os.environ if env is None else env
    config = read_config_block(root)
    overrides = _normalise({key: env.get(env_key) or "" for key, env_key in _ENV_KEYS.items()})
    chosen: dict[str, str] = {}
    for key in _ENV_KEYS:
        for candidate in (overrides.get(key), config.get(key)):
            if not candidate:
                continue
            if key in _ALLOWED and candidate not in _ALLOWED[key]:
                print(f"jev: ignoring invalid {key}={candidate!r} (allowed: {', '.join(_ALLOWED[key])})")
                continue
            chosen[key] = candidate
            break
    return Settings(**chosen)


def gate_off_or_none(settings: Settings) -> int | None:
    """Exit code 0 when Jev is switched off — before any diff or network work."""
    if settings.mode == "off":
        print("jev: off (set jev.mode to shadow or enforce to enable)")
        return 0
    return None


# --- Jev client --------------------------------------------------------------------------

@dataclass(frozen=True)
class JevResult:
    model: str
    answers: dict[str, dict[str, Any]]
    input_tokens: int
    latency_ms: int


class JevClient(Protocol):
    def ask(self, state: dict[str, Any], questions: dict[str, dict[str, Any]]) -> JevResult: ...


class OpenRouterJev:
    """typesafe-sdk pointed at OpenRouter. Imported lazily so tests need no network."""

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL,
                 fallback_model: str = FALLBACK_MODEL) -> None:
        self.api_key, self.model, self.fallback_model = api_key, model, fallback_model

    def ask(self, state: dict[str, Any], questions: dict[str, dict[str, Any]]) -> JevResult:
        from typesafe_sdk import RetryPolicy, TypeSafeClient, TypeSafeNotFoundError

        started = time.monotonic()
        with TypeSafeClient(api_key=self.api_key, base_url=OPENROUTER_BASE_URL,
                            timeout=HTTP_TIMEOUT_S,
                            retry=RetryPolicy(timeout=RETRY_BUDGET_S)) as client:
            try:
                resp = client.system_one(state, questions, model=self.model)
            except TypeSafeNotFoundError:
                if self.model == self.fallback_model:
                    raise
                resp = client.system_one(state, questions, model=self.fallback_model)
        answers = {k: a.model_dump() for k, a in resp.answers.items()}
        return JevResult(resp.model, answers, resp.usage.input_tokens,
                         int((time.monotonic() - started) * 1000))


def load_api_key(root: Path | None = None) -> str | None:
    """OPENROUTER_API_KEY from the environment, else `.env.local` in the MAIN checkout.

    `.env.local` is gitignored, so a dkd worktree (where the gate runs under --parallel)
    never has one; reading it from the worktree made every parallel task keyless.
    """
    if key := os.environ.get("OPENROUTER_API_KEY"):
        return key
    env_file = (log_root() if root is None else root) / ".env.local"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "OPENROUTER_API_KEY" and value.strip():
                return value.strip().strip("'\"")
    return None


# --- gate ----------------------------------------------------------------------------------

def run_gate(*, task: TaskRow, diff: str, client: JevClient, mode: str, on_error: str,
             log_path: Path, context: dict[str, Any]) -> int:
    reviewable = filter_diff(diff)
    diff_text, truncated = truncate(reviewable)
    record: dict[str, Any] = {
        "ts": _now(),
        **context, "task_id": task.task_id, "mode": mode,
        "diff_chars": len(diff_text), "truncated": truncated, "retried": False,
    }
    blocked = on_error == "block"
    while True:
        state = {"task": asdict(task), "diff": diff_text}
        try:
            result = client.ask(state, build_questions())
            verdict = decide(result.answers)
            break
        except Exception as exc:  # any Jev/network/shape failure is an outage, not a verdict
            error = f"{type(exc).__name__}: {exc}"
            too_large = is_too_large(exc)
            if too_large and not record["retried"]:
                smaller, _ = truncate(reviewable, RETRY_DIFF_CHARS)
                if len(smaller) < len(diff_text):
                    # Once, with a quarter of the budget, before on_error gets a say.
                    print(f"jev: {task.task_id} diff too large for Jev at {len(diff_text)} "
                          f"chars; retrying at {len(smaller)}")
                    diff_text = smaller
                    record.update(retried=True, first_error=error, first_diff_chars=record["diff_chars"],
                                  diff_chars=len(diff_text), truncated=True)
                    continue
            if too_large:
                record.update(decision=SKIPPED_TOO_LARGE, error=error)
                _append(log_path, record)
                print(f"jev: {SKIPPED_TOO_LARGE} — {task.task_id}'s diff exceeds Jev's context "
                      f"even at {len(diff_text)} chars; not reviewed; "
                      f"{'blocking' if blocked else 'failing open'}")
                return 1 if blocked else 0
            record.update(decision="error", error=error)
            _append(log_path, record)
            print(f"jev: error ({record['error']}); {'blocking' if blocked else 'failing open'}")
            return 1 if blocked else 0

    record.update(
        decision=verdict.decision, reasons=verdict.reasons, model=result.model,
        answers=result.answers, input_tokens=result.input_tokens,
        cost_usd=result.input_tokens * PRICE_PER_INPUT_TOKEN, latency_ms=result.latency_ms,
    )
    _append(log_path, record)
    print(f"jev[{mode}] {task.task_id}: {verdict.decision}"
          + (" (after a smaller retry)" if record["retried"] else "")
          + (f" — {'; '.join(verdict.reasons)}" if verdict.reasons else ""))
    return 1 if (mode == "enforce" and verdict.decision == "fail") else 0


def _append(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(record) + "\n")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _skip(log_path: Path, reason: str, *, context: dict[str, Any], task_id: str,
          mode: str, **extra: Any) -> None:
    """A `skipped` row for a gate that returned before asking Jev, so gate.jsonl holds one
    row per gate run and a silent skip cannot pass for a gate that was never wired.

    Best effort: a row that cannot be written must not turn a skip into an outage (which
    `on_error: block` would answer by rolling the task back), so the failure is reported
    on stderr and the skip stands."""
    try:
        _append(log_path, {"ts": _now(), **context, "task_id": task_id, "mode": mode,
                           "decision": SKIPPED, "reason": reason, **extra})
    except OSError as exc:
        print(f"jev: could not record the skip in {log_path}: {exc}", file=sys.stderr)


# --- CLI ---------------------------------------------------------------------------------------

def work_root(cwd: Path | None = None) -> Path:
    """The checkout the task ran in — a dkd worktree under --parallel. Diffs and
    tasks.md are read here."""
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd,
                         capture_output=True, text=True)
    return Path(out.stdout.strip()) if out.returncode == 0 else (cwd or Path.cwd())


def log_root(cwd: Path | None = None) -> Path:
    """The main checkout, even from inside a worktree. dkd removes or moves a task's
    worktree once the task ends, so shadow logs written there would be lost."""
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         cwd=cwd, capture_output=True, text=True)
    if out.returncode != 0:
        return work_root(cwd)
    return Path(out.stdout.strip()).parent


def _cmd_gate(args: argparse.Namespace) -> int:
    settings = resolve_settings(log_root())
    if (code := gate_off_or_none(settings)) is not None:
        return code
    try:
        return _gate(args, settings)
    except Exception as exc:  # the gate itself broke: an outage, never exit 127 or a traceback
        blocked = settings.on_error == "block"
        error = f"{type(exc).__name__}: {exc}"
        try:
            _append(_log_path(), {
                "ts": _now(), **_context(args), "task_id": _task_id(args),
                "mode": settings.mode, "decision": "error", "reason": "gate_error",
                "error": error})
        except Exception:  # the row is best effort; the exit code is the contract
            pass
        print(f"jev: error ({error}); {'blocking' if blocked else 'failing open'}")
        return 1 if blocked else 0


def _log_path() -> Path:
    return log_root() / ".dk" / "telemetry" / "jev" / "gate.jsonl"


def _task_id(args: argparse.Namespace) -> str:
    return args.task_id or os.environ.get("DK_TASK_ID", "")


def _context(args: argparse.Namespace) -> dict[str, Any]:
    return {"run_id": os.environ.get("DK_RUN_ID", ""),
            "feature": args.feature or os.environ.get("DK_FEATURE", "")}


def _gate(args: argparse.Namespace, settings: Settings) -> int:
    root = work_root()
    mode, on_error = settings.mode, settings.on_error
    log_path = _log_path()
    context = _context(args)
    feature, task_id = context["feature"], _task_id(args)

    def skip(reason: str, message: str, code: int = 0, **extra: Any) -> int:
        _skip(log_path, reason, context=context, task_id=task_id, mode=mode, **extra)
        print(message)
        return code

    if args.task_text:
        task = TaskRow(task_id or "adhoc", args.task_text)
    elif task_id and feature:
        tasks_md = root / ".dk" / "specs" / feature / "tasks.md"
        row = parse_task_row(tasks_md.read_text(), task_id) if tasks_md.is_file() else None
        if row is None:
            return skip("task_not_found", f"jev: skipped — {task_id} not found in {tasks_md}")
        task = row
    else:
        return skip("no_task_context",
                    "jev: skipped — no task context (DK_TASK_ID/DK_FEATURE unset)")
    task_id = task.task_id

    if args.diff_file:
        diff = Path(args.diff_file).read_text()
    else:
        base = args.base or os.environ.get("DK_PRE_SHA", "HEAD")
        diff = collect_diff(root, base)
    if not filter_diff(diff).strip():
        return skip("no_reviewable_diff", f"jev: skipped — {task_id} has no reviewable diff",
                    diff_chars=len(diff))

    key = load_api_key()
    if not key:
        blocked = on_error == "block"
        return skip("no_api_key", "jev: OPENROUTER_API_KEY not set; "
                    + ("blocking" if blocked else "failing open"),
                    1 if blocked else 0, on_error=on_error)
    client = OpenRouterJev(key, settings.model, settings.fallback_model)
    return run_gate(task=task, diff=diff, client=client, mode=mode, on_error=on_error,
                    log_path=log_path, context=context)


def _cmd_calibrate(args: argparse.Namespace) -> int:
    """Run labelled cases (case.json: {task, diff, expect}) and report agreement."""
    root = work_root()
    key = load_api_key()
    if not key:
        print("OPENROUTER_API_KEY not set", file=sys.stderr)
        return 2
    settings = resolve_settings(log_root())
    client = OpenRouterJev(key, settings.model, settings.fallback_model)
    rows, agree, cost = [], 0, 0.0
    for case_file in sorted(Path(args.cases).glob("*.json")):
        case = json.loads(case_file.read_text())
        task = TaskRow(case_file.stem, case["task"], case.get("files", []))
        diff_text, _ = truncate(filter_diff(case["diff"]))
        result = client.ask({"task": asdict(task), "diff": diff_text}, build_questions())
        verdict = decide(result.answers)
        a = result.answers
        ok = verdict.decision == case["expect"]
        agree += ok
        cost += result.input_tokens * PRICE_PER_INPUT_TOKEN
        rows.append((case_file.stem, case["expect"], verdict.decision, "✓" if ok else "✗",
                     f"{a['implements']['noul']:.2f}", f"{a['only_task']['noul']:.2f}",
                     f"{a['placeholder']['noul']:.2f}",
                     f"{a['completeness']['choice']}({a['completeness']['confidence']:.2f})"))
    header = ("case", "expect", "got", "", "impl", "only", "plchld", "completeness")
    widths = [max(len(str(r[i])) for r in [header, *rows]) for i in range(len(header))]
    for r in [header, *rows]:
        print("  ".join(str(c).ljust(w) for c, w in zip(r, widths)))
    print(f"\nagreement {agree}/{len(rows)}  ·  cost ${cost:.6f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dk_jev", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    gate = sub.add_parser("gate", help="judge the current task's diff (dkify gate)")
    gate.add_argument("--task-id")
    gate.add_argument("--feature")
    gate.add_argument("--base", help="base revision (default: $DK_PRE_SHA)")
    gate.add_argument("--task-text", help="ad-hoc task description instead of a tasks.md row")
    gate.add_argument("--diff-file", help="read the diff from a file instead of git")
    gate.set_defaults(func=_cmd_gate)
    cal = sub.add_parser("calibrate", help="run labelled cases and report agreement")
    cal.add_argument("cases")
    cal.set_defaults(func=_cmd_calibrate)
    args = parser.parse_args(argv)
    code = int(args.func(args))
    # Proof the script RAN, for the stdlib launcher `jev_gate.py`: with it, this exit code
    # is the verdict; without it, uv failed before the script started (on_error decides).
    print(f"{SENTINEL} (exit {code})")
    return code


if __name__ == "__main__":
    sys.exit(main())
