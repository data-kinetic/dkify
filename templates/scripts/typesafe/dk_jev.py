# /// script
# requires-python = ">=3.10"
# dependencies = ["typesafe-sdk>=0.7.1"]
# ///
"""dk_jev — TypeSafe Jev as a semantic acceptance gate for dkify tasks.

Jev is a System One decision model: it answers typed questions (noul = P(yes),
choice = option + confidence) about a `state`; it does not generate code. Here it
judges whether a task's diff does what the task row says. Deterministic gates
(ruff/mypy/pytest) run first; this gate goes LAST in `.dk/gates.yaml`.

Per-file fan-out: the diff is split into files (`changes.F1`, `F2`, …), and code — not
Jev — decides which files the task row lists (`listed_in_task`). Jev answers, in ONE
call, `implements` and `completeness` over all changes, `scope_Fn` for each file the task
does NOT list, and `stub_Fn` for every file. `decide` turns the answers into a verdict
with every threshold in THRESHOLDS; a file whose relation to the task is merely unclear
is a note on a pass, not an `uncertain`.

Usage as a gate (dkify >= 1ecfa64 exports DK_TASK_ID / DK_FEATURE / DK_PRE_SHA / DK_RUN_ID),
through the stdlib launcher that keeps a missing or failing uv from ever exiting 127:
    python3 .dk/scripts/typesafe/jev_gate.py
which runs:
    uv run --quiet --script .dk/scripts/typesafe/dk_jev.py gate

Planning commands (advisory, through the stdlib launcher `jev_run.py`; see README.md):
    python3 .dk/scripts/typesafe/jev_run.py coverage --feature <f> [--json]   # /dk-analyze
    python3 .dk/scripts/typesafe/jev_run.py kinds --feature <f> [--json]      # dkd allocate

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

Diffs are cut per file to MAX_DIFF_CHARS, and the per-file questions are capped to
MAX_QUESTION_TOKENS (the skipped ones are logged). A diff Jev still rejects as too large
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
from dataclasses import dataclass, field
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
#: Jev's limit on the total size of one call's questions, in tokens.
MAX_QUESTION_TOKENS = 64_000
#: Chars per token for question text (English prose with code spans), pessimistic: prose
#: runs at ~4, so a question set estimated at the cap is well under it.
QUESTION_CHARS_PER_TOKEN = 3.0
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
#: line and this: still named, so Jev sees every file the task touched. The same words as
#: ELISION_MARKER, because ELIDED_NOTE (and the stub criteria) tell Jev that exactly this
#: line is budget, not a placeholder (#399, Bugbot).
STUB_MARKER = "\n… [{n} chars of this file elided for the Jev context budget] …\n"
#: The least hunk text worth sending; below it a file is a stub instead.
_MIN_BODY = 80
#: A row's `decision` when the diff overflows Jev's context even at RETRY_DIFF_CHARS: the
#: task went unreviewed because it is too big, not because Jev was down (`error`).
SKIPPED_TOO_LARGE = "skipped_too_large"
#: A row's `decision` when the gate returned before asking Jev; `reason` says why
#: (SKIP_REASONS). dkify#357: every gate run leaves a row, reviewed or not.
SKIPPED = "skipped"
SKIP_REASONS = ("no_task_context", "task_not_found", "no_reviewable_diff", "no_api_key")

#: Tells Jev what an elision marker is. In the state only when something was cut, and in
#: the `completeness` and `stub_Fn` criteria always (the question set is fixed per task).
ELIDED_NOTE = ("A line `… [N chars of this file elided for the Jev context budget] …` marks text "
               "removed only to fit the review; it is not part of the change.")
#: The path of a diff section with no `diff --git` header (an ad-hoc `--diff-file`).
UNNAMED = "(unnamed diff)"

# Paths whose changes are pipeline bookkeeping, agent config, lockfiles or minified
# assets, not the task's work. A file the task row lists is never dropped, so the
# `.dk/**` deliverables of a docs task are still reviewed.
_EXCLUDED = re.compile(
    r"^(\.dk/|\.claude/|\.goose/)"
    r"|(^|/)(pnpm-lock\.yaml|yarn\.lock|go\.sum|[^/]*lock\.json|[^/]*\.lock)$"
    r"|\.min\.(js|css)$"
)
_DIFF_PATHS = re.compile(r"diff --git a/(\S+) b/(\S+)")
#: Files that hold no program logic; the question cap asks `stub_Fn` of code files first.
_NOT_CODE = re.compile(
    r"\.(md|mdx|rst|txt|adoc|json|jsonc|ya?ml|toml|ini|cfg|conf|lock|csv|tsv|svg|png|jpe?g|gif"
    r"|ico|webp|pdf|html?|css|scss|snap)$|(^|/)(LICENSE|CHANGELOG|README)[^/]*$|^\.[^/]*$",
    re.IGNORECASE,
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

def is_listed(path: str, listed: list[str] | tuple[str, ...]) -> bool:
    """Whether the task row names `path`: the same path, or a directory entry (`pkg/`)
    that contains it. Decided here, in code — Jev is never asked which files are listed."""
    path = path.removeprefix("./")
    for entry in listed:
        entry = entry.strip().removeprefix("./")
        if entry and (path == entry or (entry.endswith("/") and path.startswith(entry))):
            return True
    return False


def split_files(diff: str) -> list[tuple[str, str]]:
    """`diff` as (path, section) per file, path from the `b/` side of `diff --git`."""
    out = []
    for section in re.split(r"(?=^diff --git )", diff, flags=re.MULTILINE):
        if not section.strip():
            continue
        m = _DIFF_PATHS.match(section)
        out.append((m.group(2) if m else UNNAMED, section))
    return out


def reviewable_files(diff: str, listed: list[str] | tuple[str, ...] = ()) -> list[tuple[str, str]]:
    """The files of `diff` Jev reviews: all but noise (_EXCLUDED), and never a listed one."""
    return [(path, section) for path, section in split_files(diff)
            if not _EXCLUDED.search(path) or is_listed(path, listed)]


def filter_diff(diff: str, listed: list[str] | tuple[str, ...] = ()) -> str:
    """`diff` without the sections `reviewable_files` drops."""
    return "".join(section for _, section in reviewable_files(diff, listed))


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


def _shape(sections: list[str], max_chars: int) -> tuple[list[str], bool, bool]:
    """(sections cut to fit `max_chars` together, whether any was cut, whether even their
    floors overflow). Each file's floor — its stub (`diff --git` line + elided count), or
    the whole file when that is smaller — is reserved first and only the rest is shared
    out, so every file keeps its header and the head and tail of its hunks."""
    if sum(map(len, sections)) <= max_chars:
        return list(sections), False, False
    floors = [min(len(s), len(_stub(s))) for s in sections]
    spare = max_chars - sum(floors)
    if spare < 0:
        return [s if len(s) <= len(_stub(s)) else _stub(s) for s in sections], True, True
    extra = _allot([len(s) - f for s, f in zip(sections, floors)], spare)
    return ([s if len(s) <= f + e else _cut_section(s, f + e)
             for s, f, e in zip(sections, floors, extra)], True, False)


def truncate(text: str, max_chars: int = MAX_DIFF_CHARS) -> tuple[str, bool]:
    """`text` in at most about `max_chars`, cut per file rather than at one offset.

    Every file keeps its header and the head and tail of its hunks, so a large task's
    later files are still in front of Jev instead of dropped (see `_shape`). Only when the
    stubs alone overflow (hundreds of files at a tight budget) does it fall back to one
    cut, marked by TRUNCATION_NOTE.
    """
    if len(text) <= max_chars:
        return text, False
    sections = [s for s in re.split(r"(?=^diff --git )", text, flags=re.MULTILINE) if s]
    shaped, _, overflow = _shape(sections, max_chars)
    out = "".join(shaped)
    if overflow:
        return out[: max(0, max_chars - len(TRUNCATION_NOTE))] + TRUNCATION_NOTE, True
    return out, True


def build_state(task: TaskRow, files: list[tuple[str, str]],
                max_chars: int = MAX_DIFF_CHARS) -> tuple[dict[str, Any], bool]:
    """(Jev's state, whether any diff was cut) for `files`, the task's reviewable files.

    `{"task": {"description", "files"}, "changes": {"F1": {"path", "listed_in_task",
    "diff"}, …}}`, plus `note` (ELIDED_NOTE) only when something was cut. Every file's
    diff is cut to its share of `max_chars` less the JSON each change adds; when even the
    stubs overflow (hundreds of files), each diff is only its elided count — the path is
    still in `path`.
    """
    overhead = sum(len(json.dumps({"path": p, "listed_in_task": False, "diff": ""})) + 8
                   for p, _ in files)
    bodies, truncated, overflow = _shape([s for _, s in files], max(0, max_chars - overhead))
    if overflow:
        bodies = [s if len(s) <= len(_stub(s)) else STUB_MARKER.format(n=len(s)).strip()
                  for _, s in files]
    changes = {
        f"F{i}": {"path": path, "listed_in_task": is_listed(path, task.files), "diff": body}
        for i, ((path, _), body) in enumerate(zip(files, bodies), 1)
    }
    state: dict[str, Any] = {"task": {"description": task.description, "files": list(task.files)},
                             "changes": changes}
    if truncated:
        state["note"] = ELIDED_NOTE
    return state, truncated


def diff_chars(state: dict[str, Any]) -> int:
    """How much diff text `state` carries."""
    return sum(len(c["diff"]) for c in state["changes"].values())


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

def _base_questions() -> dict[str, dict[str, Any]]:
    return {
        "implements": {
            "type": "noul",
            "instructions": "Do the diffs in `changes` make the change that `task.description` asks for?",
            "criteria": {
                "true": "Working code or content that does what the task description says is present.",
                "false": "The described change is missing, or a different change was made instead.",
            },
        },
        "completeness": {
            "type": "choice",
            "instructions": "How much of `task.description` do the diffs in `changes` accomplish?",
            "criteria": {
                "complete": "Everything the task description asks for is done. " + ELIDED_NOTE,
                "partial": "Some of the task is done, but part of it is missing or unfinished.",
                "unrelated": "The changes do not work on this task at all.",
            },
        },
    }


def _scope_question(fid: str) -> dict[str, Any]:
    return {
        "type": "noul",
        "instructions": (f"Does the change in `changes.{fid}.diff` serve the work that "
                         "`task.description` describes?"),
        "criteria": {
            "true": ("It is part of that work, or a test, export, dependency, configuration or "
                     "documentation entry the work needs."),
            "false": "It changes behavior or adds a feature the task description does not ask for.",
        },
    }


def _stub_question(fid: str) -> dict[str, Any]:
    # Language-neutral stub shapes; the boundary case lives in the criteria, not the
    # instruction (Jev reads literally): a scaffold task that asks for a stub must not be
    # flagged for delivering one.
    return {
        "type": "noul",
        "instructions": (f"Does `changes.{fid}.diff` add stub code where `task.description` "
                         "asks for working logic?"),
        "criteria": {
            "true": ("A function or branch the task asks for has no real body: a TODO or FIXME "
                     "instead of code, `pass`, `...`, `raise NotImplementedError`, "
                     "`throw new Error('not implemented')`, an empty body, a skipped or todo "
                     "test, or a hard-coded return in place of the logic."),
            "false": ("The logic is implemented, or the file holds no logic the task asks for. "
                      "A stub or test double the task itself asks for is not a placeholder. "
                      + ELIDED_NOTE),
        },
    }


def question_tokens(questions: dict[str, dict[str, Any]]) -> int:
    """A pessimistic estimate of `questions`' size in tokens (QUESTION_CHARS_PER_TOKEN)."""
    return int(len(json.dumps(questions)) / QUESTION_CHARS_PER_TOKEN) + 1


def build_questions(changes: dict[str, dict[str, Any]] | None = None, *,
                    sizes: dict[str, int] | None = None,
                    max_tokens: int = MAX_QUESTION_TOKENS,
                    ) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """(questions, skipped keys) for one Jev call over `changes`.

    `implements` and `completeness` always; `scope_Fn` for each file the task does not
    list; `stub_Fn` for each file. Literal, single-hop questions (Jev 1.13 jaggedness:
    literal reading, no indirection). When the set would exceed `max_tokens`, the
    per-file questions are kept by priority — every scope question first (largest file
    first), then stubs for code files before others, largest first (`sizes`: each file's
    diff size before truncation) — and the rest are returned as skipped.
    """
    changes = changes or {}
    sizes = sizes or {fid: len(c["diff"]) for fid, c in changes.items()}
    base = _base_questions()
    candidates: dict[str, dict[str, Any]] = {}
    for fid, change in changes.items():
        if not change["listed_in_task"]:
            candidates[f"scope_{fid}"] = _scope_question(fid)
        candidates[f"stub_{fid}"] = _stub_question(fid)

    def priority(key: str) -> tuple[int, int, int]:
        kind, fid = key.split("_", 1)
        code = not _NOT_CODE.search(changes[fid]["path"])
        return (0 if kind == "scope" else 1 if code else 2, -sizes.get(fid, 0), int(fid[1:]))

    used = question_tokens(base)
    kept, skipped = set(), []
    for key in sorted(candidates, key=priority):
        cost = question_tokens({key: candidates[key]})
        if used + cost <= max_tokens:
            kept.add(key)
            used += cost
        else:
            skipped.append(key)
    questions = {**base, **{k: q for k, q in candidates.items() if k in kept}}
    return questions, sorted(skipped, key=lambda k: (int(k.split("_F", 1)[1]), k))


@dataclass(frozen=True)
class Verdict:
    decision: str  # pass | fail | uncertain
    reasons: list[str]
    #: Worth a look, but no reason to hold the task: a pass can carry notes.
    notes: list[str] = field(default_factory=list)


#: Every number the verdict reads. Provisional: shadow-mode data calibrates them before
#: enforce mode. Per unlisted file, `scope` below scope_out is out of scope and from
#: scope_out up to scope_in is unclear (a note, not a reason).
THRESHOLDS = {
    "implements_fail": 0.15,   # below: the task is not implemented -> fail
    "implements_pass": 0.80,   # below: uncertain
    "scope_out": 0.30,         # an unlisted file below this is not for this task -> uncertain
    "scope_in": 0.70,          # an unlisted file below this (and >= scope_out) -> note
    "stub_flag": 0.30,         # a file at or above: possible stub -> uncertain
    "stub_fail": 0.85,         # a file at or above: stub -> fail
    "completeness_conf": 0.60,  # completeness must be `complete` at least this sure
}


def decide(answers: dict[str, dict[str, Any]],
           changes: dict[str, dict[str, Any]] | None = None, *,
           skipped: list[str] | tuple[str, ...] = ()) -> Verdict:
    """The verdict for Jev's `answers` about `changes`. Reasons and notes name files."""
    t = THRESHOLDS
    changes = changes or {}

    def path(fid: str) -> str:
        return changes.get(fid, {}).get("path", fid)

    def per_file(prefix: str) -> dict[str, float]:
        return {path(k[len(prefix):]): v["noul"] for k, v in answers.items()
                if k.startswith(prefix) and isinstance(v, dict) and "noul" in v}

    implements = answers["implements"]["noul"]
    completeness = answers["completeness"]["choice"]
    confidence = answers["completeness"]["confidence"]
    stubs, scope = per_file("stub_"), per_file("scope_")

    # Jev reads "does the change get made" literally, so incomplete work scores low on
    # `implements`. When it is confident the work is *partial*, that is a finish-it signal,
    # not a wrong-change signal: a gate failure would roll the work back, the reviewer keeps it.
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
    out = [file for file, p in scope.items() if p < t["scope_out"]]
    unclear = [file for file, p in scope.items() if t["scope_out"] <= p < t["scope_in"]]
    if out:
        reasons.append("unlisted and not for this task: " + ", ".join(out))
    if unclear:
        notes.append("unlisted, relation unclear: " + ", ".join(unclear))
    if completeness != "complete" or confidence < t["completeness_conf"]:
        reasons.append(f"completeness={completeness} ({confidence:.2f})")
    not_asked = {kind: [path(k.split("_", 1)[1]) for k in skipped if k.startswith(kind + "_")]
                 for kind in ("scope", "stub")}
    if not_asked["scope"]:
        notes.append("not asked (question budget), scope of: " + ", ".join(not_asked["scope"]))
    if not_asked["stub"]:
        notes.append("not asked (question budget), stubs in: " + ", ".join(not_asked["stub"]))

    if fail:
        return Verdict("fail", fail + reasons, notes)
    return Verdict("uncertain" if reasons else "pass", reasons, notes)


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
    files = reviewable_files(diff, task.files)
    if not files:
        _skip(log_path, "no_reviewable_diff", context=context, task_id=task.task_id,
              mode=mode, diff_chars=len(diff))
        print(f"jev: skipped — {task.task_id} has no reviewable diff")
        return 0
    state, truncated = build_state(task, files)
    changes = state["changes"]
    questions, skipped = build_questions(
        changes, sizes={fid: len(section) for fid, (_, section) in zip(changes, files)})
    record: dict[str, Any] = {
        "ts": _now(),
        **context, "task_id": task.task_id, "mode": mode,
        "diff_chars": diff_chars(state), "truncated": truncated, "retried": False,
        "files": {fid: c["path"] for fid, c in changes.items()},
        "listed": [c["path"] for c in changes.values() if c["listed_in_task"]],
        "unlisted": [c["path"] for c in changes.values() if not c["listed_in_task"]],
        "questions": len(questions), "skipped_questions": skipped,
    }
    if skipped:
        print(f"jev: {task.task_id} has {len(files)} files; {len(skipped)} per-file questions "
              f"skipped to stay under {MAX_QUESTION_TOKENS} question tokens")
    blocked = on_error == "block"
    while True:
        try:
            result = client.ask(state, questions)  # every question, one call
            verdict = decide(result.answers, changes, skipped=skipped)
            break
        except Exception as exc:  # any Jev/network/shape failure is an outage, not a verdict
            error = f"{type(exc).__name__}: {exc}"
            too_large = is_too_large(exc)
            if too_large and not record["retried"]:
                smaller, _ = build_state(task, files, RETRY_DIFF_CHARS)
                if diff_chars(smaller) < diff_chars(state):
                    # Once, with a quarter of the budget, before on_error gets a say.
                    print(f"jev: {task.task_id} diff too large for Jev at {diff_chars(state)} "
                          f"chars; retrying at {diff_chars(smaller)}")
                    record.update(retried=True, first_error=error,
                                  first_diff_chars=record["diff_chars"],
                                  diff_chars=diff_chars(smaller), truncated=True)
                    state = smaller
                    continue
            if too_large:
                record.update(decision=SKIPPED_TOO_LARGE, error=error)
                _append(log_path, record)
                print(f"jev: {SKIPPED_TOO_LARGE} — {task.task_id}'s diff exceeds Jev's context "
                      f"even at {diff_chars(state)} chars; not reviewed; "
                      f"{'blocking' if blocked else 'failing open'}")
                return 1 if blocked else 0
            record.update(decision="error", error=error)
            _append(log_path, record)
            print(f"jev: error ({record['error']}); {'blocking' if blocked else 'failing open'}")
            return 1 if blocked else 0

    record.update(
        decision=verdict.decision, reasons=verdict.reasons, notes=verdict.notes,
        model=result.model, answers=result.answers, input_tokens=result.input_tokens,
        cost_usd=result.input_tokens * PRICE_PER_INPUT_TOKEN, latency_ms=result.latency_ms,
    )
    _append(log_path, record)
    print(f"jev[{mode}] {task.task_id}: {verdict.decision}"
          + (" (after a smaller retry)" if record["retried"] else "")
          + (f" — {'; '.join(verdict.reasons)}" if verdict.reasons else "")
          + (f" [notes: {'; '.join(verdict.notes)}]" if verdict.notes else ""))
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


# --- planning commands: requirement coverage and task kinds ------------------------------------
#
# Both read a feature's tasks.md (and spec.md) and ask Jev typed questions over ONE state per
# call; code, not Jev, turns the answers into statuses. Designed and measured offline on
# DK-OS-v3's 002 feature (154 rows, 65 FRs) before shipping — see README.md, "Evidence".

#: Estimated-token budgets for one planning call. Jev allows 32k tokens for state + the
#: longest question, and 64k for a whole request; the request budget keeps a margin.
PLAN_STATE_Q_TOKENS = 32_000
PLAN_REQUEST_TOKENS = 60_000
#: Chars per token for rows and requirements: 3.2 measured on DK-OS-v3 002 (18,572 tokens for
#: 59,361 chars of rows + FRs); 3.0 keeps a margin without splitting that feature's calls.
PLAN_CHARS_PER_TOKEN = 3.0
#: Each choice option costs tokens beyond its characters: a where-question over 154 row ids
#: (~2.3k chars of JSON) measured ~1.35k tokens, so options are charged 4 tokens each on top.
PLAN_TOKENS_PER_OPTION = 4
#: Fixed per-request overhead seen on tiny calls.
PLAN_OVERHEAD_TOKENS = 400
#: Default ceiling on one planning command's ESTIMATED spend; `--max-usd` changes it.
PLAN_MAX_USD = 0.05

COVERAGE_SCHEMA = "dk.jev.coverage.v1"
KINDS_SCHEMA = "dk.jev.kinds.v1"

#: Every number the coverage status reads. `covered` is the max, over an FR's top
#: `candidates` rows from the where-Choice, of the pair Noul "does row X do FR-y's work?".
#: Measured on a hold-out (10 FRs whose only citing row was removed): AUROC 0.95; below 0.5
#: caught 6/10 gaps with 1/55 false alarms, below 0.7 caught 9/10 with 7/55.
COVERAGE_THRESHOLDS = {
    "gap": 0.50,        # covered score below this -> gap
    "weak": 0.70,       # below this (and >= gap) -> weak
    "candidates": 3,    # rows per FR that get a pair Noul (top-3 held a citing row 98%)
}
#: Jev kinds are advisory; allocation (dkd) uses one only at or above this confidence
#: (0.95-0.97 accurate on 85-93% of the author-labelled rows).
KIND_MIN_CONFIDENCE = 0.80

#: The implementer kinds (dkd.tasks.IMPLEMENTER_KINDS; a test pins the two together), in
#: the wording that scored 0.93 against 46 author-written `[kind:]` labels.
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

_PLAN_TASK = re.compile(
    r"^\s*-\s+\[(?P<done>[ xX])\]\s+(?:[⏸⛔⏳✅]️?\s*)?(?P<id>T\d+)\b(?P<rest>.*)$")
_PLAN_PHASE = re.compile(r"^#{2,4}\s+(?P<title>Phase\b.*?)\s*$", re.IGNORECASE)
_PLAN_MARKERS = re.compile(
    r"\[(?:kind|model|needs|reviewer|model-auto):[^\]]*\]|\[(?:P|US\d+)\]")
#: An explicit kind: dkd's `[kind:x]`, the `[docs]` flag, or `[intent:verify]` (-> test).
_EXPLICIT_KIND = re.compile(r"\[kind:[a-zA-Z_-]+\]|\[docs\]|\[intent:verify\]")
_REF_SPAN = re.compile(r"\b(?:FR|SC|NFR)-\d+(?:\s*[–-]\s*(?:(?:FR|SC|NFR)-)?\d+)?")
_REF_PARTS = re.compile(r"\b(FR|SC|NFR)-(\d+)(?:\s*[–-]\s*(?:(?:FR|SC|NFR)-)?(\d+))?")
_REQ_LINE = re.compile(r"^\s*[-*]\s+\*\*(?P<id>(?:FR|SC)-\d+):?\*\*\s*:?\s*(?P<text>\S.*)$")


@dataclass(frozen=True)
class PlanRow:
    task_id: str
    phase: str
    done: bool
    #: The row as Jev sees it: markers and requirement refs stripped, paths kept.
    text: str
    #: `[kind:]`, `[docs]` or `[intent:verify]`: the author decided the kind.
    explicit_kind: bool
    #: FR/SC ids the row cites itself (ranges expanded).
    refs: tuple[str, ...] = ()


def declared_refs(text: str) -> tuple[str, ...]:
    """Requirement ids `text` cites: `FR-001`, `(FR-001, SC-002)`, `FR-001–FR-003`."""
    out: set[str] = set()
    for m in _REF_PARTS.finditer(text):
        prefix, first, last = m.group(1), m.group(2), m.group(3)
        a = int(first)
        b = int(last) if last else a
        if b < a or b - a > 200:  # not a range anyone meant
            b = a
        out.update(f"{prefix}-{i:0{len(first)}d}" for i in range(a, b + 1))
    return tuple(sorted(out))


def strip_refs(text: str) -> str:
    """A row's text without dkd markers or requirement refs — what Jev is shown, so it
    cannot read the answer off the row."""
    s = _PLAN_MARKERS.sub("", text)
    s = _REF_SPAN.sub("", s)
    s = re.sub(r"\(\s*(?:[,;]\s*)*\)", "", s)      # "(FR-001, FR-002)" leftovers
    s = re.sub(r"\(\s*(?:[,;]\s*)+", "(", s)        # "(, contracts/x.md)" -> "(contracts/x.md)"
    s = re.sub(r"(?:\s*[,;])+\s*\)", ")", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def parse_plan_rows(tasks_md: str) -> list[PlanRow]:
    rows, phase = [], ""
    # A leading byte-order mark would hide the first row or heading (as in dkd's
    # parse_tasks_md, which strips it the same way).
    for line in tasks_md.lstrip("\ufeff").splitlines():
        if head := _PLAN_PHASE.match(line):
            phase = re.sub(r"\s*\(.*$", "", head.group("title").split(":")[0]).strip()
            continue
        m = _PLAN_TASK.match(line)
        if not m:
            continue
        rest = m.group("rest")
        rows.append(PlanRow(m.group("id"), phase, m.group("done") != " ", strip_refs(rest),
                            bool(_EXPLICIT_KIND.search(rest)), declared_refs(rest)))
    return rows


def parse_requirements(spec_md: str, prefixes: tuple[str, ...] = ("FR",)) -> dict[str, str]:
    """`- **FR-001**: text` lines of spec.md, for the ids with one of `prefixes`."""
    out = {}
    for line in spec_md.lstrip("\ufeff").splitlines():
        m = _REQ_LINE.match(line)
        if m and m.group("id").split("-")[0] in prefixes:
            out.setdefault(m.group("id"), m.group("text").strip())
    return out


def est_tokens(obj: Any) -> int:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return int(len(text) / PLAN_CHARS_PER_TOKEN) + 1


def plan_question_tokens(question: dict[str, Any]) -> int:
    return est_tokens(question) + PLAN_TOKENS_PER_OPTION * len(question.get("criteria") or {})


class PlanTooLarge(Exception):
    """A planning question cannot fit Jev's context even alone with its state."""


class PlanBudget(Exception):
    """The next call would take the estimated spend past `--max-usd`."""


def pack_questions(questions: dict[str, dict[str, Any]], state_tokens: int) -> list[list[str]]:
    """Question keys in as few batches as fit: state + longest question <= PLAN_STATE_Q_TOKENS,
    and overhead + state + every question <= PLAN_REQUEST_TOKENS, per call."""
    batches: list[list[str]] = []
    current: list[str] = []
    used = 0
    for key, question in questions.items():
        cost = plan_question_tokens(question)
        if (state_tokens + cost > PLAN_STATE_Q_TOKENS
                or PLAN_OVERHEAD_TOKENS + state_tokens + cost > PLAN_REQUEST_TOKENS):
            raise PlanTooLarge(f"state ~{state_tokens} tokens + question {key} ~{cost} tokens "
                               f"exceeds Jev's {PLAN_STATE_Q_TOKENS} context")
        if current and PLAN_OVERHEAD_TOKENS + state_tokens + used + cost > PLAN_REQUEST_TOKENS:
            batches.append(current)
            current, used = [], 0
        current.append(key)
        used += cost
    if current:
        batches.append(current)
    return batches


@dataclass
class Spend:
    """Jev calls made by one planning command, and the guard on their estimated cost."""
    max_usd: float = PLAN_MAX_USD
    calls: int = 0
    input_tokens: int = 0
    estimated_usd: float = 0.0
    model: str = ""

    @property
    def cost_usd(self) -> float:
        return self.input_tokens * PRICE_PER_INPUT_TOKEN

    def ask(self, client: JevClient, state: dict[str, Any],
            questions: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        estimate = (PLAN_OVERHEAD_TOKENS + est_tokens(state)
                    + sum(map(plan_question_tokens, questions.values()))) * PRICE_PER_INPUT_TOKEN
        if self.estimated_usd + estimate > self.max_usd:
            raise PlanBudget(f"the next call (~${estimate:.5f}) would take the estimated spend "
                             f"past --max-usd {self.max_usd}")
        self.estimated_usd += estimate
        result = client.ask(state, questions)
        self.calls += 1
        self.input_tokens += result.input_tokens
        self.model = result.model
        return result.answers

    def as_dict(self) -> dict[str, Any]:
        return {"calls": self.calls, "input_tokens": self.input_tokens,
                "cost_usd": round(self.cost_usd, 6), "model": self.model}

    def line(self) -> str:
        return spend_line(self.as_dict())


def spend_line(spend: dict[str, Any]) -> str:
    """`Spend: 4 Jev call(s), 186,000 input tokens, $0.00781 (typesafe/jev-1.13)`."""
    return (f"Spend: {spend['calls']} Jev call(s), {spend['input_tokens']:,} input tokens, "
            f"${spend['input_tokens'] * PRICE_PER_INPUT_TOKEN:.5f}"
            + (f" ({spend['model']})" if spend.get("model") else ""))


def _rows_state(rows: list[PlanRow]) -> dict[str, dict[str, str]]:
    return {r.task_id: {"phase": r.phase, "text": r.text} for r in rows}


def where_question(req: str, row_ids: list[str]) -> dict[str, Any]:
    return {"type": "choice",
            "instructions": f"Which task row in `rows` does the work that requirement "
                            f"`requirements.{req}` asks for?",
            "criteria": {i: None for i in row_ids}}


def pair_question(req: str, task_id: str) -> dict[str, Any]:
    return {"type": "noul",
            "instructions": f"Does task row `rows.{task_id}` do the work that requirement "
                            f"`requirements.{req}` asks for?",
            "criteria": {"true": "The row builds, configures, tests or documents what the "
                                 "requirement asks for, in whole or in a substantial part.",
                         "false": "The row does other work. Touching a related topic or the same "
                                  "component is not enough."}}


def kind_question(task_id: str) -> dict[str, Any]:
    return {"type": "choice",
            "instructions": f"Which kind of work does task row `rows.{task_id}` ask for?",
            "criteria": dict(KIND_CRITERIA)}


def coverage_status(score: float) -> str:
    t = COVERAGE_THRESHOLDS
    return "gap" if score < t["gap"] else "weak" if score < t["weak"] else "covered"


def run_coverage(rows: list[PlanRow], requirements: dict[str, str], client: JevClient,
                 spend: Spend) -> dict[str, Any]:
    """Two stages over one state (every row, every requirement):
    1. per requirement, a where-Choice over the row ids, batched to the budget;
    2. per requirement, a literal pair Noul for each of its top candidates.
    The covered score is the max pair Noul, taken here; the status reads COVERAGE_THRESHOLDS.
    """
    ids = [r.task_id for r in rows]
    state = {"requirements": dict(requirements), "rows": _rows_state(rows)}
    state_tokens = est_tokens(state)
    where_qs = {f"where_{req}": where_question(req, ids) for req in requirements}
    where: dict[str, dict[str, Any]] = {}
    for batch in pack_questions(where_qs, state_tokens):
        where.update(spend.ask(client, state, {k: where_qs[k] for k in batch}))

    n = int(COVERAGE_THRESHOLDS["candidates"])
    top: dict[str, list[tuple[str, float]]] = {}
    for req in requirements:
        probs = (where.get(f"where_{req}") or {}).get("probabilities") or {}
        ranked = sorted(((k, float(v)) for k, v in probs.items() if k in state["rows"]),
                        key=lambda kv: (-kv[1], kv[0]))
        top[req] = ranked[:n]
    pair_qs = {f"pair_{req}_{tid}": pair_question(req, tid)
               for req in requirements for tid, _ in top[req]}
    pairs: dict[str, dict[str, Any]] = {}
    for batch in pack_questions(pair_qs, state_tokens) if pair_qs else []:
        pairs.update(spend.ask(client, state, {k: pair_qs[k] for k in batch}))

    cited_by: dict[str, list[str]] = {req: [] for req in requirements}
    for r in rows:
        for ref in r.refs:
            if ref in cited_by:
                cited_by[ref].append(r.task_id)
    report: dict[str, Any] = {}
    matched: dict[str, set[str]] = {}
    for req in requirements:
        candidates = []
        for tid, p in top[req]:
            answer = pairs.get(f"pair_{req}_{tid}") or {}
            candidates.append({"row": tid, "where": round(p, 4),
                               "pair": round(float(answer.get("noul", 0.0)), 4)})
        score = max((c["pair"] for c in candidates), default=0.0)
        matched[req] = {c["row"] for c in candidates if c["pair"] >= COVERAGE_THRESHOLDS["gap"]}
        report[req] = {"status": coverage_status(score), "covered": score,
                       "candidates": candidates, "cited_by": cited_by[req]}
    unmatched = []
    for r in rows:
        for ref in r.refs:
            if ref in report and r.task_id not in matched[ref]:
                probs = (where.get(f"where_{ref}") or {}).get("probabilities") or {}
                unmatched.append({"row": r.task_id, "requirement": ref,
                                  "where": round(float(probs.get(r.task_id, 0.0)), 4)})
    counts = {s: sum(v["status"] == s for v in report.values()) for s in ("covered", "weak", "gap")}
    return {"requirements": report,
            "summary": {**counts, "total": len(report),
                        "uncited": [req for req, by in cited_by.items() if not by],
                        "cited_unmatched": unmatched}}


def run_kinds(rows: list[PlanRow], client: JevClient, spend: Spend) -> dict[str, dict[str, Any]]:
    """One kind Choice per row, keyed by task id; state = only the rows asked about, packed
    into as few calls as fit the budget (each call's state holds its own batch's rows)."""
    out: dict[str, dict[str, Any]] = {}
    batches: list[list[PlanRow]] = []
    current: list[PlanRow] = []
    state_tokens = used = 0
    for row in rows:
        row_tokens = est_tokens({row.task_id: {"phase": row.phase, "text": row.text}})
        cost = plan_question_tokens(kind_question(row.task_id))
        if row_tokens + cost + 10 > PLAN_STATE_Q_TOKENS:
            raise PlanTooLarge(f"{row.task_id} alone exceeds Jev's {PLAN_STATE_Q_TOKENS} context")
        fits = (state_tokens + row_tokens + cost <= PLAN_STATE_Q_TOKENS
                and PLAN_OVERHEAD_TOKENS + state_tokens + row_tokens + used + cost
                <= PLAN_REQUEST_TOKENS)
        if current and not fits:
            batches.append(current)
            current, state_tokens, used = [], 0, 0
        current.append(row)
        state_tokens += row_tokens
        used += cost
    if current:
        batches.append(current)
    for batch in batches:
        answers = spend.ask(client, {"rows": _rows_state(batch)},
                            {r.task_id: kind_question(r.task_id) for r in batch})
        for r in batch:
            a = answers.get(r.task_id) or {}
            if a.get("choice") in KIND_CRITERIA:
                out[r.task_id] = {"kind": a["choice"],
                                  "confidence": round(float(a.get("confidence", 0.0)), 4)}
    return out


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def coverage_markdown(doc: dict[str, Any]) -> str:
    t, s = doc["thresholds"], doc["summary"]
    order = {"gap": 0, "weak": 1, "covered": 2}
    lines = [f"## Requirement coverage (Jev) — {doc['feature']}", "",
             (f"{s['total']} requirements: {s['covered']} covered, {s['weak']} weak, "
              f"{s['gap']} gap. Score = max pair Noul over the top-{t['candidates']} rows; "
              f"gap < {t['gap']:.2f}, weak < {t['weak']:.2f}."), "",
             "| requirement | status | score | best rows (where p / pair) | cited by |",
             "|---|---|---|---|---|"]
    ranked = sorted(doc["requirements"].items(), key=lambda kv: (order[kv[1]["status"]], kv[0]))
    for req, v in ranked:
        best = ", ".join(f"{c['row']} ({c['where']:.2f}/{c['pair']:.2f})"
                         for c in v["candidates"])
        lines.append(f"| {req} | {v['status']} | {v['covered']:.2f} | {best or '—'} | "
                     f"{', '.join(v['cited_by']) or '—'} |")
    lines.append("")
    lines.append("Cited by no row: " + (", ".join(s["uncited"]) or "none"))
    if s["cited_unmatched"]:
        lines.append(f"Citations Jev does not match ({len(s['cited_unmatched'])}): " + ", ".join(
            f"{u['row']}→{u['requirement']} (where {u['where']:.2f})"
            for u in s["cited_unmatched"]))
    else:
        lines.append("Citations Jev does not match: none")
    lines += ["", spend_line(doc["spend"])]
    lines.append("Jev is a filter, not an approver: verify every `weak` and `gap` row by reading.")
    return "\n".join(lines)


def kinds_markdown(doc: dict[str, Any]) -> str:
    lines = [f"## Task kinds (Jev) — {doc['feature']}", "",
             (f"{len(doc['kinds'])} rows without an explicit kind; allocation uses a Jev kind "
              f"at confidence >= {doc['min_confidence']:.2f}."), "",
             "| task | kind | confidence | used |", "|---|---|---|---|"]
    for tid, v in doc["kinds"].items():
        used = "yes" if v["confidence"] >= doc["min_confidence"] else "no (regex)"
        lines.append(f"| {tid} | {v['kind']} | {v['confidence']:.2f} | {used} |")
    lines += ["", ("Cached for this tasks.md: no call now. Original " if doc.get("cached") else "")
              + spend_line(doc["spend"])]
    return "\n".join(lines)


def _print_plan(args: argparse.Namespace, doc: dict[str, Any], markdown: Any) -> None:
    """`--json`: the document as ONE compact line, the last line of stdout, so a caller
    can take the last line that parses even if a note was printed above it."""
    print(json.dumps(doc, separators=(",", ":")) if args.json else markdown())


def _plan_skip(args: argparse.Namespace, reason: str, message: str) -> int:
    """A planning command that did not ask Jev: one note, exit 0 — never a failure."""
    if getattr(args, "json", False):
        print(json.dumps({"skipped": reason, "note": message}))
    else:
        print(message)
    return 0


NO_KEY_HINT = ("jev: OPENROUTER_API_KEY not set — {what} skipped. Set it in the environment "
               "or in .env.local at the main checkout (OPENROUTER_API_KEY=sk-or-...), or turn "
               "Jev off with `dkify config set jev.mode off`.")


def _plan_setup(args: argparse.Namespace, what: str) -> tuple[Path, Path, Any] | int:
    """(root, feature dir, client) for a planning command, or the exit code of a skip.

    Two roots, as for the gate. The feature (tasks.md, spec.md and the answers saved next
    to them) is read in the checkout this runs in: a worktree's branch can hold a spec the
    main checkout does not have, or another version of it. Settings and `.env.local` come
    from the main checkout. `--root` is one root for all of it.
    """
    if args.root:
        root = settings_root = Path(args.root).resolve()
    else:
        root, settings_root = work_root(), log_root()
    import contextlib

    # Settings notes (an unparseable `jev:` block, an invalid value) go to stderr here:
    # stdout is the answer, and under --json a caller parses it.
    with contextlib.redirect_stdout(sys.stderr):
        settings = resolve_settings(settings_root)
    if settings.mode == "off":
        return _plan_skip(args, "off", f"jev: off — {what} skipped "
                          "(set jev.mode to shadow or enforce to enable)")
    feature_dir = root / ".dk" / "specs" / args.feature
    tasks = Path(args.tasks) if getattr(args, "tasks", None) else feature_dir / "tasks.md"
    if not tasks.is_file():
        print(f"jev: no tasks.md at {tasks}", file=sys.stderr)
        return 2
    key = load_api_key(settings_root)
    if not key:
        return _plan_skip(args, "no_api_key", NO_KEY_HINT.format(what=what))
    return root, feature_dir, OpenRouterJev(key, settings.model, settings.fallback_model)


def _write_json(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n")
    tmp.replace(path)


def _cmd_coverage(args: argparse.Namespace) -> int:
    setup = _plan_setup(args, "coverage")
    if isinstance(setup, int):
        return setup
    _, feature_dir, client = setup
    tasks_path = feature_dir / "tasks.md"
    spec_path = feature_dir / "spec.md"
    if not spec_path.is_file():
        print(f"jev: no spec.md at {spec_path}", file=sys.stderr)
        return 2
    rows = parse_plan_rows(tasks_path.read_text(encoding="utf-8"))
    requirements = parse_requirements(spec_path.read_text(encoding="utf-8"),
                                      ("FR", "SC") if args.with_sc else ("FR",))
    if not rows or not requirements:
        return _plan_skip(args, "nothing_to_check",
                          f"jev: coverage skipped — {len(requirements)} requirements, "
                          f"{len(rows)} task rows")
    spend = Spend(max_usd=args.max_usd)
    try:
        result = run_coverage(rows, requirements, client, spend)
    except Exception as exc:  # advisory: an outage, a budget stop or a size limit is a note
        return _plan_skip(args, "error", f"jev: coverage not computed ({type(exc).__name__}: "
                          f"{exc}); {spend.line()} — do the manual coverage pass")
    doc = {"schema": COVERAGE_SCHEMA, "feature": args.feature, "generated_at": _now(),
           "tasks_sha256": _sha256(tasks_path), "spec_sha256": _sha256(spec_path),
           "thresholds": dict(COVERAGE_THRESHOLDS), **result, "spend": spend.as_dict()}
    out = Path(args.out) if args.out else feature_dir / "coverage.jev.json"
    _write_json(out, doc)
    _print_plan(args, doc, lambda: coverage_markdown(doc) + f"\nSaved: {out}")
    return 0


def _cmd_kinds(args: argparse.Namespace) -> int:
    setup = _plan_setup(args, "kinds")
    if isinstance(setup, int):
        return setup
    _, feature_dir, client = setup
    tasks_path = Path(args.tasks) if args.tasks else feature_dir / "tasks.md"
    rows = [r for r in parse_plan_rows(tasks_path.read_text(encoding="utf-8"))
            if not r.explicit_kind and (args.all or not r.done)]
    out = Path(args.out) if args.out else feature_dir / "kinds.jev.json"
    digest = _sha256(tasks_path)
    asked = [r.task_id for r in rows]
    try:  # the same tasks.md and the same rows: reuse, so allocation is repeatable and free
        cached = json.loads(out.read_text()) if not args.refresh else None
    except (OSError, ValueError):
        cached = None
    if (isinstance(cached, dict) and cached.get("schema") == KINDS_SCHEMA
            and cached.get("tasks_sha256") == digest and cached.get("asked") == asked):
        doc = {**cached, "cached": True}
    else:
        spend = Spend(max_usd=args.max_usd)
        try:
            kinds = run_kinds(rows, client, spend) if rows else {}
        except Exception as exc:  # advisory: allocation falls back to its regex
            return _plan_skip(args, "error", f"jev: kinds not computed ({type(exc).__name__}: "
                              f"{exc}); {spend.line()}")
        doc = {"schema": KINDS_SCHEMA, "feature": args.feature, "generated_at": _now(),
               "tasks_sha256": digest, "min_confidence": KIND_MIN_CONFIDENCE,
               "asked": asked, "kinds": kinds, "spend": spend.as_dict()}
        _write_json(out, doc)
    _print_plan(args, doc, lambda: kinds_markdown(doc) + f"\nSaved: {out}")
    return 0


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
    if not filter_diff(diff, task.files).strip():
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
        files = reviewable_files(case["diff"], task.files)
        state, _ = build_state(task, files)
        questions, skipped = build_questions(state["changes"])
        result = client.ask(state, questions)
        verdict = decide(result.answers, state["changes"], skipped=skipped)
        a = result.answers
        ok = verdict.decision == case["expect"]
        agree += ok
        cost += result.input_tokens * PRICE_PER_INPUT_TOKEN
        stubs = [v["noul"] for k, v in a.items() if k.startswith("stub_")]
        scope = [v["noul"] for k, v in a.items() if k.startswith("scope_")]
        rows.append((case_file.stem, case["expect"], verdict.decision, "✓" if ok else "✗",
                     f"{a['implements']['noul']:.2f}",
                     f"{min(scope):.2f}" if scope else "-",
                     f"{max(stubs):.2f}" if stubs else "-",
                     f"{a['completeness']['choice']}({a['completeness']['confidence']:.2f})"))
    header = ("case", "expect", "got", "", "impl", "min scope", "max stub", "completeness")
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
    for name, func, help_text in (
            ("coverage", _cmd_coverage, "which rows cover each requirement (for /dk-analyze)"),
            ("kinds", _cmd_kinds, "each row's kind, where none is explicit (for allocation)")):
        plan = sub.add_parser(name, help=help_text)
        plan.add_argument("--feature", required=True, help="feature directory under .dk/specs/")
        plan.add_argument("--json", action="store_true", help="print JSON instead of markdown")
        plan.add_argument("--out", help="where to save the JSON (default: next to tasks.md)")
        plan.add_argument("--root", help="one project root for the feature, settings and key "
                          "(default: the feature from this checkout, settings and key from "
                          "the main checkout)")
        plan.add_argument("--max-usd", type=float, default=PLAN_MAX_USD,
                          help=f"stop before the estimated spend passes this (default {PLAN_MAX_USD})")
        if name == "coverage":
            plan.add_argument("--with-sc", action="store_true",
                              help="check success criteria (SC-*) as well as FRs")
        else:
            plan.add_argument("--tasks", help="tasks.md path (default: the feature's)")
            plan.add_argument("--all", action="store_true", help="include done rows")
            plan.add_argument("--refresh", action="store_true", help="ignore the saved answers")
        plan.set_defaults(func=func)
    args = parser.parse_args(argv)
    code = int(args.func(args))
    # Proof the script RAN, for the stdlib launchers (`jev_gate.py`, `jev_run.py`): with it,
    # this exit code is the script's own; without it, uv failed before the script started.
    # The planning commands print it on stderr, so `--json` leaves stdout pure JSON.
    print(f"{SENTINEL} (exit {code})",
          file=sys.stdout if args.cmd in ("gate", "calibrate") else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
