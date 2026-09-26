"""The retry/escalation policy both execution paths share. Standard library ONLY.

THE ONE COPY. dkd (`dkify distributor run`, `dkd.escalation`) imports this module as
`dkd.retry_policy`. The dkify engine (`dkify implement run` / `dkify swarm run`,
`dkify.pipeline.escalation`) loads THIS SAME FILE from the templates tree dkify ships —
`dkify.pipeline.retry_policy.policy()` — the way `dkify.config.qualified` already loads
the packaged `dkd/tasks.py`. There is no second copy to drift: the file the vendored
distributor imports and the file the engine loads are one path in the dkify package.

Why it lives here and not under `src/dkify/`: the vendored distributor must run without
dkify installed (`.dk/distributor/` is a standalone package), so dkd cannot import a module
that only exists inside dkify. The reverse is free — dkify ships this tree as package data
and can load any stdlib-only file in it. `tests/test_retry_policy_single_source.py` pins
both halves: this file imports nothing outside the standard library, and neither side
keeps a private copy of a rule defined here.

WHAT IS HERE
  * which outcomes are retryable (`RETRYABLE_OUTCOMES`, `ESCALATING_CAUSES`);
  * the next targets on a kind's chain (`escalation_targets`) and the [FAMLY] skip
    (`plan_queue`), and the cap (`cap_queue`);
  * the prior-attempt feedback the next attempt's prompt carries
    (`render_prior_attempts`, `top_error_pattern`);
  * the canonical error-signature normalisation (`canonicalize`, `signature_for`), and a
    small, conservative classifier of ENVIRONMENT failures no model can fix
    (`classify_environment_failure`), plus the one environment failure that needs no
    classifying: a task worktree's setup hook failed (`worktree_setup_failure`, #424).

Nothing here does I/O, spawns anything or reads config: a caller passes values in.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise

# ---------------------------------------------------------------------------------------
# Which outcomes escalate
# ---------------------------------------------------------------------------------------

#: Outcomes that should trigger a retry up the chain. Other failure modes
#: (sandbox_violation, conflict, budget_halt, reviewer_unavailable) indicate the task
#: itself or infrastructure is the issue, not the model. `turn_halt` (ran out of
#: max_turns) is the model's failure, like `stuck_loop`: a stronger model deserves a shot.
#: `budget_halt` is money and never escalates. Keep `ESCALATING_CAUSES` a subset of this.
RETRYABLE_OUTCOMES = frozenset(
    {"gate_failed", "reviewer_rejected", "model_error", "timeout", "stuck_loop", "turn_halt"}
)

#: The engine reports an agent-run failure as status `failed` with the run's own outcome
#: as its `cause`. These causes are the MODEL's failure, so they escalate; the rest of a
#: `failed` (a conflict, a commit failure, `config_error`/`auth_error`, `interrupted`)
#: stays `failed`, which is not retryable. Gate and review failures carry their own status.
ESCALATING_CAUSES = frozenset({"model_error", "timeout", "stuck_loop", "turn_halt"})

#: How many times a failed task moves UP its chain by default. One: a task that failed on
#: its first model gets one stronger model, not the whole ladder.
DEFAULT_MAX_ESCALATIONS = 1


def attempt_outcome(status: str, cause: str | None = None) -> str:
    """The outcome escalation keys on, from the engine's `(status, cause)` pair."""
    if status == "failed" and cause in ESCALATING_CAUSES:
        return str(cause)
    return status


def is_retryable(outcome: str | None) -> bool:
    return outcome in RETRYABLE_OUTCOMES


# ---------------------------------------------------------------------------------------
# Where to go next
# ---------------------------------------------------------------------------------------


def escalation_targets(
    chain: tuple[str, ...] | list[str], used_alias: str | None, kind: str,
) -> tuple[list[str], str | None]:
    """The aliases to retry on after `used_alias` failed, and why there are none.

    Only the entries AFTER `used_alias` in the chain — the chain is ordered cheap to
    premium, so everything after is more capable and everything before is not. This used
    to restart at the chain head, so a task that started on opus (a marker, or an allocate
    recommendation) retried on the cheaper sonnet. An alias that is not on the chain has
    no known position, so nothing on the chain is known to be above it: no escalation.

    `chain.index` finds the FIRST occurrence of `used_alias`, so a chain with a
    duplicate later — e.g. `[flash, sonnet, flash, opus]` — also excludes anything
    at or before that first position from the retry set, even a repeat past the tail
    slice. Otherwise a duplicate earlier in the chain re-enters the queue and looks
    like a step down.
    """
    if not chain:
        return [], f"no escalation_chain.{kind} is configured"
    if used_alias not in chain:
        return [], (
            f"{used_alias!r} is not in escalation_chain.{kind}; escalation only moves "
            "up a chain the task started on"
        )
    i = chain.index(used_alias)
    rest = [a for a in dict.fromkeys(chain[i + 1:]) if a not in chain[: i + 1]]
    if not rest:
        return [], f"{used_alias!r} is already the top of escalation_chain.{kind}"
    return rest, None


def first_above(
    chain: Sequence[str], used_alias: str, kind: str,
    rank_of: Callable[[str], int | None],
) -> tuple[list[str], str | None]:
    """For an alias NOT on the chain: the LOWEST-ranked chain entry strictly more capable
    than it (ties: chain order), and nothing further — one rung. Both paths (#414): a code
    row that started on `fast` climbs to `mid` on the engine and on dkd alike.

    `rank_of(alias)` is its capability rank (higher is more capable), or None when unknown.
    An entry of unknown rank is skipped. When `used_alias`'s own rank is unknown nothing
    is known to be above it: no escalation, and the reason says so.
    """
    if not chain:
        return [], f"no escalation_chain.{kind} is configured"
    used_rank = rank_of(used_alias)
    if used_rank is None:
        return [], (f"{used_alias!r} is not in escalation_chain.{kind} and has no known "
                    "tier, so no entry is known to be above it")
    above = [(rank_of(alias), i, alias) for i, alias in enumerate(chain)
             if alias != used_alias and rank_of(alias) is not None
             and rank_of(alias) > used_rank]
    if above:
        return [min(above)[2]], None
    return [], (f"no entry in escalation_chain.{kind} is more capable than "
                f"{used_alias!r}")


def never_down(
    targets: Sequence[str], used_alias: str, rank_of: Callable[[str], int | None],
) -> list[str]:
    """`targets` minus any entry KNOWN to be no more capable than `used_alias`.

    Where both ranks are known, a target must rank strictly higher: a chain written out of
    order must not turn escalation into a step down. Unknown ranks decide nothing, so the
    chain's own order stands for them.
    """
    used_rank = rank_of(used_alias)
    if used_rank is None:
        return list(targets)
    return [t for t in targets if (rank_of(t) is None or rank_of(t) > used_rank)]


def retry_ladder(
    chain: Sequence[str], used_alias: str | None, kind: str,
    rank_of: Callable[[str], int | None], *, fallback: str | None = None,
    escalate_to: str | None = None,
) -> tuple[list[str], str | None]:
    """`(ladder, reason)`: every lane a task that failed on `used_alias` may retry on, in
    order, one rung at a time — THE rule both paths apply (#414). dkd walks the ladder; the
    engine takes its first rung per retry (and asks again from there, which gives the same
    ladder), capped by `execution.max_escalations`.

      * `escalate_to` (`--escalate-to`): that lane alone, if it is above `used_alias`.
      * else the row's `fallback` first, when it is above `used_alias` (a fallback that is
        not is ignored — never down), then the chain from the fallback;
      * else the chain from `used_alias`: the next entry above it when it is on the chain
        (`escalation_targets`, `never_down`), the lowest entry above it when it is not
        (`first_above`), and so on up.

    "Above" is strictly higher rank where both ranks are known; an unknown rank decides
    nothing, so the chain's own order stands for it."""
    def above(target: str, base: str) -> bool:
        a, b = rank_of(target), rank_of(base)
        return target != base and (a is None or b is None or a > b)

    if escalate_to is not None:
        if used_alias is not None and not above(escalate_to, used_alias):
            return [], (f"--escalate-to {escalate_to!r} is not above {used_alias!r}; "
                        "escalation never steps down")
        return [escalate_to], None
    if used_alias is None:
        return [], ("the attempt ran on the agent's default model, whose rung on "
                    f"escalation_chain.{kind} is unknown; give the row a [model:] marker "
                    "(or allocate it) to escalate")
    ladder: list[str] = []
    base = used_alias
    if fallback is not None and above(fallback, used_alias):
        ladder.append(fallback)
        base = fallback
    reason = None
    while True:
        if base in chain:
            targets, reason = escalation_targets(chain, base, kind)
            targets = never_down(targets, base, rank_of)
            if not targets and reason is None:
                reason = (f"no entry above {base!r} on escalation_chain.{kind} is more "
                          "capable")
        else:
            targets, reason = first_above(chain, base, kind, rank_of)
        targets = [t for t in targets if t not in ladder and t != used_alias]
        if not targets:
            break
        ladder.append(targets[0])
        base = targets[0]
    return ladder, (None if ladder else reason)


def chain_warnings(
    chains: dict, rank_of: Callable[[str], int | None],
) -> list[str]:
    """What is wrong with the chains, per kind: a repeated alias, or an order that
    DESCENDS in known capability (escalation never steps down, so those entries are dead)."""
    out: list[str] = []
    for kind, chain in chains.items():
        chain = list(chain)
        dupes = sorted({a for a in chain if chain.count(a) > 1})
        if dupes:
            out.append(f"escalation_chain.{kind} lists {', '.join(dupes)} more than once")
        ranked = [(a, rank_of(a)) for a in chain]
        known = [(a, r) for a, r in ranked if r is not None]
        for (a, ra), (b, rb) in pairwise(known):
            if rb < ra:
                out.append(f"escalation_chain.{kind} descends from {a!r} to {b!r}; "
                           "escalation never steps down, so the lower entry is unused")
                break
    return out


def plan_queue(
    targets: Iterable[str],
    *,
    used_alias: str | None,
    kind: str,
    reviewer_family: str | None,
    family_of: Callable[[str], str | None],
    stopped_reason: str | None = None,
) -> tuple[list[str], list[str], str | None]:
    """`(queue, skipped, stopped_reason)`: the targets to try, in order, honoring [FAMLY].

    A target sharing the reviewer's family is skipped (and listed in `skipped`): the
    reviewer must stay independent of the model it judges. `family_of(alias)` raises
    `KeyError` for an alias it cannot resolve, which drops the target silently — the
    attempt that would have used it could not run anyway. With `reviewer_family=None` no
    target is skipped for family.

    When every target was skipped for family, the reason says so rather than reading as
    "nothing above it".
    """
    seen: set[str] = {used_alias} if used_alias is not None else set()
    queue: list[str] = []
    skipped: list[str] = []
    targets = list(targets)
    for cand in targets:
        if cand in seen:
            continue
        seen.add(cand)
        if reviewer_family is not None:
            try:
                cand_family = family_of(cand)
            except KeyError:
                continue
            if cand_family == reviewer_family:
                skipped.append(cand)
                continue
        queue.append(cand)
    if targets and not queue and stopped_reason is None:
        stopped_reason = (
            f"every higher entry in escalation_chain.{kind} shares the reviewer's family"
        )
    return queue, skipped, stopped_reason


def cap_queue(queue: Sequence[str], max_escalations: int | None) -> list[str]:
    """At most `max_escalations` targets; `None` means no cap (the whole chain)."""
    if max_escalations is None:
        return list(queue)
    return list(queue)[: max(0, int(max_escalations))]


# ---------------------------------------------------------------------------------------
# What the next attempt is told
# ---------------------------------------------------------------------------------------

#: Each prior attempt's diff is capped: context for the next model, not a transcript.
PRIOR_DIFF_MAX_CHARS = 8_000


@dataclass(frozen=True)
class PriorAttempt:
    """One finished attempt, as the next attempt's prompt describes it.

    dkd builds its own `PriorAttemptSummary` (same fields) for telemetry; anything with
    these attributes renders. `blockers_label` names what `blockers` are — a reviewer's
    blockers, or a failed gate's output — and defaults to the reviewer wording.
    """

    attempt_index: int  # 1-indexed; chronological
    alias: str
    outcome: str
    blockers: tuple[str, ...] = ()
    top_error_pattern: str | None = None
    diff: str | None = None
    tree_reset: bool | None = None
    reset_note: str | None = None
    snapshot_ref: str | None = None
    unreverted: tuple[str, ...] = ()
    blockers_label: str = "Reviewer blockers:"


def top_error_pattern(outcome: str) -> str | None:
    """The coarse hint a stuck attempt leaves the next one. The loop's own top pattern
    would go here once the run record carries it."""
    return "see prior attempt's transcript" if outcome == "stuck_loop" else None


def render_prior_attempts(prior: Sequence) -> str:
    """Render the 'What went wrong on prior attempts' section. Empty string
    when prior is empty (no header rendered, per FR-014)."""
    if not prior:
        return ""
    lines: list[str] = ["## What went wrong on prior attempts", ""]
    for p in sorted(prior, key=lambda x: x.attempt_index):
        # FR-024: chronological order. FR-013: blockers as numbered sub-list,
        # no score/nits/raw_response_id. When no blockers, render top error.
        lines.append(
            f"### Attempt {p.attempt_index} — alias `{p.alias}` → outcome={p.outcome}"
        )
        if p.blockers:
            lines.append(getattr(p, "blockers_label", None) or "Reviewer blockers:")
            for i, b in enumerate(p.blockers, start=1):
                lines.append(f"{i}. {b}")
        elif p.top_error_pattern:
            lines.append(f"Top tool-error pattern: `{p.top_error_pattern}`")
        else:
            lines.append("(no specific blockers; reviewer simply rejected)")
        diff = getattr(p, "diff", None)
        if diff:
            if len(diff) > PRIOR_DIFF_MAX_CHARS:
                diff = diff[:PRIOR_DIFF_MAX_CHARS] + "\n[diff truncated]"
            reset = getattr(p, "tree_reset", None)
            ref = getattr(p, "snapshot_ref", None)
            kept = tuple(getattr(p, "unreverted", ()) or ())
            if reset is True and kept:
                lines.append(
                    "Diff that attempt produced. It has been discarded EXCEPT in these files, "
                    "which existed before the task and were NOT reverted (they still hold "
                    "whatever the attempt did to them): " + ", ".join(f"`{k}`" for k in kept)
                    + ". Everything else is back at the task's starting state"
                    + (f" (a copy is kept at `{ref}`)" if ref else "") + ":"
                )
            elif reset is True:
                lines.append(
                    "Diff that attempt produced. It has been DISCARDED: the tree is back at "
                    "the task's starting state, so re-create what was right and fix what the "
                    "blockers name" + (f" (a copy is kept at `{ref}`)" if ref else "") + ":"
                )
            elif reset is False:
                note = getattr(p, "reset_note", None)
                lines.append(
                    "Diff that attempt produced. The tree was NOT reset"
                    + (f" ({note})" if note else "")
                    + ": these changes are STILL in the working tree, so build on or correct "
                    "them rather than re-creating them:"
                )
            else:
                lines.append("Diff that attempt produced:")
            lines.append("```diff")
            lines.append(diff.rstrip("\n"))
            lines.append("```")
        lines.append("")
    lines.append(
        "Address these issues directly. If a prior attempt was stuck on a tool, "
        "consider trying a different tool (e.g. str_replace_editor instead of "
        "apply_patch) for that change."
    )
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------------------
# Error signatures
# ---------------------------------------------------------------------------------------

_RUN_ID_RE = re.compile(r"\d{4}-\d{2}-\d{2}T[\d-]+Z-T\d+-[a-f0-9]{8}")
_ISO_TS_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
)
# /private/tmp comes first on macOS; both must collapse to the same placeholder.
_TMP_PATH_RE = re.compile(r"/private/tmp/\S+|/tmp/\S+")

# First-N chars of error/result text used for the signature. 120 was chosen
# to span typical exception headers (`<Type>: <message>` of ≤100 chars) without
# pulling in transient stack-trace detail.
SIGNATURE_PREFIX_LEN = 120


def canonicalize(text: str) -> str:
    """Strip run-id-shaped strings, ISO timestamps and /tmp/ paths, so two occurrences of
    one error compare equal however transient their details."""
    text = _RUN_ID_RE.sub("<RID>", text)
    text = _ISO_TS_RE.sub("<TS>", text)
    return _TMP_PATH_RE.sub("<TMP>", text)


def signature_for(raw_text: str) -> str:
    """Return the canonical signature for a tool error/result.

    Pipeline: take first SIGNATURE_PREFIX_LEN chars; strip run-id-shaped
    strings; strip ISO timestamps; strip /tmp/ absolute paths. Two pieces of
    raw text yield equal signatures iff they are byte-identical after the
    pipeline.
    """
    return canonicalize(raw_text[:SIGNATURE_PREFIX_LEN])


# ---------------------------------------------------------------------------------------
# Environment failures: no model can fix these
# ---------------------------------------------------------------------------------------
#
# CONSERVATIVE BY DESIGN. A match stops escalation, so a false positive turns a failure a
# stronger model WOULD have fixed into a blocker. Every rule therefore needs evidence that
# the harness, not the code, is at fault, and anything unmatched returns None — which
# means today's behaviour. Two sources, read differently:
#
#   gate   the failed gate's output. An ALLOWLIST of named signatures, nothing else:
#          a missing module that is the engine (`dkify`, `dkd`) or a tool the project's
#          gates invoke (`pytest`, `mypy`, `ruff`, …), as an exception line in a traceback
#          or collection error or as `python: No module named <tool>`; a leaked or
#          foreign interpreter (`SRE module mismatch`, lost platform libraries, a
#          traceback frame in a site-packages outside the project's checkout and venv);
#          and `command not found` for a gate's own tool. EVERY other missing module —
#          the project's own code in whatever layout, or a third-party import the task
#          added — is None and escalates as usual. Never quota or credential words: a
#          project's tests may print "429 Too Many Requests" because that is what they
#          test. A `setup` task never gets `import_path` (installing is its job).
#   agent  the agent PROCESS's error and stderr on its model_error path (never its stdout,
#          which is the model talking about the task). Quota, credentials, and the agent
#          CLI itself being absent.

IMPORT_PATH = "import_path"
TOOL_MISSING = "tool_missing"
CREDENTIALS = "credentials"
QUOTA = "quota"
#: `execution.worktree_setup` failed, timed out or changed tracked files (#424): the lane
#: never reached an agent, so there is nothing a model could do differently.
WORKTREE_SETUP = "worktree_setup"


@dataclass(frozen=True)
class EnvironmentFailure:
    category: str        # import_path | tool_missing | credentials | quota | worktree_setup
    signature: str       # the normalised line that matched
    reason: str          # what is wrong, for the blocker
    retry_later: bool = False  # quota: back off and retry the same model, once

    def blocker(self, task_id: str) -> str:
        what = ("backed off and retried once on the same model"
                if self.retry_later else "not escalated")
        return (f"{task_id}: environment failure ({self.category}) — {self.reason}; "
                f"{what}: no model can fix this. Signature: `{self.signature}`")


#: The exception LINE of an import failure: optionally pytest's `E   ` prefix, then the
#: exception name first. `assert "No module named 'x'" in out` does not start this way.
_NO_MODULE_RE = re.compile(
    r"^(?:E\s+)?(?:[\w.]+\.)?(?:ModuleNotFoundError|ImportError): "
    r"No module named ['\"]?(?P<mod>[\w.]+)['\"]?\s*$")
#: `python -m pytest` with pytest absent: the interpreter's own one-line refusal.
_NO_MODULE_M_RE = re.compile(
    r"^\S*python[\d.]*: No module named ['\"]?(?P<mod>[\w.]+)['\"]?\s*$")
#: A traceback frame's file, to find one loaded from somebody else's site-packages.
_FRAME_RE = re.compile(r'^File "(?P<path>/[^"]+)", line \d+')
#: Evidence the text IS a traceback or a collection error, not prose quoting one.
_TRACEBACK_RE = re.compile(
    r"Traceback \(most recent call last\)|ERROR collecting|ImportError while importing")
_PY_LEAK_RES = (
    re.compile(r"^(?:E\s+)?AssertionError: SRE module mismatch\s*$"),
    re.compile(r"^Could not find platform (?:in)?dependent libraries"),
    re.compile(r"^Fatal Python error: init_(?:fs_encoding|import_site)"),
)
_CMD_NOT_FOUND_RES = (
    re.compile(r"(?P<cmd>[\w.+-]+): (?:command )?not found\b"),
    re.compile(r"command not found: (?P<cmd>[\w.+-]+)"),
)
_NOT_ON_PATH_RE = re.compile(r"(?P<cmd>[\w.+-]+) is not on PATH")

_QUOTA_RES = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\b429\b[^\n]{0,60}(?:too many requests|rate[ _-]?limit)",
    r"(?:HTTP|status(?:[ _]code)?|error code)[ :=]+(?:429|402)\b",
    r"\brate[ _-]?limit(?:_error| exceeded| reached)",
    r"\b402\b[^\n]{0,60}payment required",
    r"\binsufficient[_ ](?:quota|credits?|funds)\b",
    r"\bexceeded your current quota\b",
    r"\bquota (?:exceeded|exhausted)\b",
    r"\bcredit balance is too low\b",
    r"\busage limit (?:reached|exceeded)\b",
))
_CREDENTIAL_RES = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\b[A-Z][A-Z0-9_]*_(?:API_KEY|TOKEN|SECRET)\b[^\n]{0,60}"
    r"\b(?:not set|unset|missing|required|not found|is empty)",
    r"\b(?:missing|no|invalid) (?:api[ _-]?key|credentials?|auth(?:entication)? token)\b",
    r"\bauthentication_error\b",
    r"\b401\b[^\n]{0,40}unauthori[sz]ed",
    r"\bunauthori[sz]ed[^\n]{0,40}\b401\b",
    r"\binvalid x-api-key\b",
    r"please run /login",
    r"\bnot logged in\b",
))


def _lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def _hit(category: str, line: str, reason: str, *, retry_later: bool = False):
    return EnvironmentFailure(category, signature_for(canonicalize(line)), reason,
                              retry_later=retry_later)


def _under(path: str, roots: Iterable[str]) -> bool:
    path = path.rstrip("/") + "/"
    return any(path.startswith(r.rstrip("/") + "/") for r in roots if r)


_PY_VERSION_RE = re.compile(r"/python(\d+\.\d+)/")


def _python_version(path: str) -> str | None:
    """`3.12` for a path under a `…/lib/python3.12/…` tree, else None."""
    m = _PY_VERSION_RE.search(path)
    return m.group(1) if m else None


def _leaked_frame(path: str, roots: Sequence[str]) -> bool:
    """A traceback frame in a `site-packages` that is outside every trusted root AND
    belongs to a different Python `X.Y` than the trusted roots' own — another
    interpreter's packages on this one's path (a leaked PYTHONPATH, as in dkify's T001).

    Fails safe: a foreign `site-packages` of the SAME version (a poetry or conda env, a
    `uv run --with` cache, a global site-packages), or one whose version is unknown on
    either side, is not evidence of a leak — the failure escalates as usual (#405).
    The trusted roots are the checkout and the project's gate venv ONLY: never dkify's
    own interpreter or environment, whose packages leaking into the gate is precisely
    the case this rule catches (T001)."""
    if "/site-packages/" not in path or _under(path, roots):
        return False
    frame = _python_version(path)
    if frame is None:
        return False
    ours = {v for v in (_python_version(r.rstrip("/") + "/") for r in roots) if v}
    return bool(ours) and frame not in ours


def worktree_setup_failure(reason: str, output: str = "") -> EnvironmentFailure:
    """The environment failure of a task worktree whose setup hook failed (#424).

    Known without classifying — the setup is the project's environment by definition — so
    it takes the same path a classified failure does: stop with a blocker, never escalate.
    The signature is the last line the setup printed (else the reason), normalised."""
    lines = _lines(output)
    return _hit(WORKTREE_SETUP, lines[-1] if lines else reason, reason)


def classify_environment_failure(
    text: str,
    *,
    source: str,
    tools: Iterable[str] = (),
    kind: str | None = None,
    trusted_roots: Iterable[str] = (),
) -> EnvironmentFailure | None:
    """An `EnvironmentFailure` when `text` matches a NAMED environment signature, else
    None — and None means the failure escalates as usual.

    `source` is `gate` or `agent` (see above). `tools` are the executables the project's
    gates invoke: a missing module or `command not found` counts only for one of those
    (or the engine itself). `trusted_roots` are the project's checkout and venv: a
    traceback frame in a `site-packages` outside all of them is a leaked interpreter
    (with none given, that rule is off). `kind` is the task's kind; a `setup` task never
    gets `import_path`.
    """
    lines = _lines(text)
    if source == "agent":
        for line in lines:
            if any(r.search(line) for r in _QUOTA_RES):
                return _hit(QUOTA, line, "the provider refused for quota or rate limit "
                            "(HTTP 402/429)", retry_later=True)
        for line in lines:
            if any(r.search(line) for r in _CREDENTIAL_RES):
                return _hit(CREDENTIALS, line, "credentials or a required environment "
                            "variable are missing or rejected")
        for line in lines:
            m = _NOT_ON_PATH_RE.search(line)
            if m:
                return _hit(TOOL_MISSING, line, f"the agent CLI `{m.group('cmd')}` is not "
                            "installed or not on PATH")
        return None
    if source != "gate":
        return None
    gate_tools = {t for t in tools if t}
    roots = [r for r in trusted_roots if r]
    imports = kind != "setup"
    traceback = bool(_TRACEBACK_RE.search(text or ""))
    for line in lines:
        if imports and any(r.search(line) for r in _PY_LEAK_RES):
            return _hit(IMPORT_PATH, line, "the gate's Python loaded another interpreter's "
                        "standard library (a leaked PYTHONPATH/PYTHONHOME)")
        frame = _FRAME_RE.search(line) if imports and traceback and roots else None
        if frame and _leaked_frame(frame.group("path"), roots):
            return _hit(IMPORT_PATH, line, "the gate ran code from a site-packages outside "
                        "the project's checkout and venv (a leaked PYTHONPATH)")
        m = None
        if imports:
            m = (_NO_MODULE_RE.search(line) if traceback else None) \
                or _NO_MODULE_M_RE.search(line)
        if m:
            top = m.group("mod").split(".", 1)[0]
            if top in ("dkify", "dkd"):
                return _hit(IMPORT_PATH, line, f"the gate imports the engine package `{top}`, "
                            "which belongs to dkify's interpreter, not the project's")
            if top in gate_tools:
                return _hit(IMPORT_PATH, line, f"the gate tool `{top}` is missing from the "
                            "project venv (.dk/.venv or $DK_VENV)")
            continue  # any other module: the task's business, so it escalates
        for rx in _CMD_NOT_FOUND_RES:
            m = rx.search(line)
            if m and m.group("cmd") in gate_tools:
                return _hit(TOOL_MISSING, line, f"the gate's tool `{m.group('cmd')}` is not "
                            "installed or not on PATH")
    return None


#: Seconds to wait before the one same-model retry after a quota/rate-limit refusal.
QUOTA_BACKOFF_S = 60
