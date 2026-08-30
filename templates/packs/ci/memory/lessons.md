# Lessons Learned

> Mistakes, surprises, and non-obvious fixes worth remembering. Consulted before starting similar
> work. Append-only — keep each entry short: what happened, why it mattered, what to do differently.

<!-- Append entries below using the format:

## YYYY-MM-DD — Short Title

**Context**: What were you trying to do?
**What happened**: What went wrong or was surprising?
**Root cause**: Why did it happen?
**Lesson**: What should be done differently next time?
**Tags**: comma-separated keywords

-->

## 2026-06-23 — The `claude` CLI is hijacked by an ambient ANTHROPIC_API_KEY

**Context**: Running an agentic acquire/deck flow under an env (e.g. a secrets manager) that injects
`ANTHROPIC_API_KEY` to get `SEC_USER_AGENT` and friends for live discovery.
**What happened**: Every cowork (`claude -p`) call failed fast with "API Error 400: You have reached
your specified API usage limits." The injected `ANTHROPIC_API_KEY` makes the `claude` CLI PREFER the
metered API key over the operator's claude.ai (Max) login, so it ran in capped API mode instead of
Max-plan — silently breaking every agentic step.
**Root cause**: The cowork runner shelled `claude -p` inheriting `os.environ`; a static grep guard
can't catch an env var injected by the surrounding shell.
**Lesson**: Any harness that shells the `claude` CLI for Max-plan work MUST strip
`ANTHROPIC_API_KEY`/`ANTHROPIC_AUTH_TOKEN`/`ANTHROPIC_BASE_URL` from the subprocess env, so Max-plan
is used regardless of ambient secrets. The `[CWORK]` selftest asserts the scrub. Single-product
table revenue (e.g. Eliquis) needs the robust revenue-table extractor path, not a filing-window
regex, or it falsely admits as GAP.
**Tags**: cowork, max-plan, anthropic-api-key, [CWORK], add-target, revenue-extraction

## 2026-06-23 — A re-rank must seed from pins; the DAG does inline LIVE re-acquisition

**Context**: Running the full single-command add-a-target over the live ~436-molecule universe — the
add work finished, then the `run.py all` step hung ~20 min.
**What happened**: A stage held a hung HTTPS socket at 0.5% CPU. It stalled in the `competitors`
stage, whose helper computes replacement authority INLINE (openFDA/CT.gov) per molecule over the
whole universe. The `replace` stage re-acquires the entire universe too. Ranking is pure (reads the
universe rows), so the new target ranks fine without any of it.
**Root cause**: (a) No socket timeout anywhere, so one dead connection hangs the gated DAG forever.
(b) The analysis stages re-acquire live by design (single-pass correctness) — fine for a from-scratch
build, catastrophic as a one-molecule re-rank. (c) Inline `claude -p` callers inherit the ambient env.
**Lesson**: A re-rank ≠ a rebuild. Re-ranking changes ordering, not unchanged entities' facts — seed
the expensive per-entity authority from the existing pin and only compute the changed entity live
(`CI_RERANK=1`; `run.py rerank` skips the whole-universe re-acquire). Always set a defensive
`socket.setdefaulttimeout()` so a network harness degrades to GAP, never hangs. Speed of a pin-seeded
re-rank is only realized with a WARM pin (a prior full build).
**Tags**: re-rank, pin-seed, socket-timeout, CI_RERANK, add-target
