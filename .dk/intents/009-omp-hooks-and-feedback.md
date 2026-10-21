---
id: "009"
title: "OMP hook delivery and feedback concurrency"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-omp-hooks-and-feedback.md"
---

# OMP hook delivery and feedback concurrency

Two fixes found while running dkify 3.9.2 under OMP 18.12.4 on dk-harnesses.

## 1. Feedback occurrences are lost under concurrency

`~/.dk/feedback` is written by every agent's hooks and by watchers. `feedback.record` reads
`<fp>.json`, adds one, writes a temp file and replaces it, with no lock. With 40 concurrent
`dkify feedback add "concurrent identical report"`, `occurrences.jsonl` had 40 lines but the
record's `count` was 10.

**Change:** one `flock` per fingerprint (`~/.dk/feedback/.<fp>.lock`) around the read-modify-write.
`occurrences.jsonl` stays append-only; a test records 12 occurrences from 12 processes and asserts
the stored count is 12.

## 2. OMP's rendered hooks undercut dkify's own timeout

`share/hooks/omp-dkify.ts` gives hooks 15 s, while dkify's `context.HOOK_TIMEOUT_S` is 30 s and the
Stop-hook nudge is capped at 25 s. `[TYPED]`/`[TESTE]` tag commands in dk-harnesses take 11–21 s,
so OMP killed tag-gate and the violation was dropped. The render also never told dkify-ops that a
session ended, and never claimed `nudge.auto` for `/dk-build` (OMP has no UserPromptSubmit hook).

**Change:** `HOOK_TIMEOUT_MS = 30_000`; map `session_shutdown` to `dkify hook session-end` and
`input` to `dkify hook prompt` (only for `/dk-build`; the CLI decides). Payloads carry the session
id from `ctx.sessionManager.getSessionId()`.

**Not changed:** `resume_session` stays Claude-only. Upstream deliberately tests that an OMP
session is not resumed (`test_an_omp_session_is_recorded_as_omp`); headless `omp -p --resume` into
a live session is unverified. The Stop-hook block is the OMP delivery path; `watch --nudge` logs
printed/notified for OMP.

## Verification

- `uv run pytest -q tests/unit/test_feedback.py -k concurrent`
- Load the rendered hook in OMP: `session_shutdown` and `input` registered; `/dk-build` writes
  `.dk/runs/nudge.auto` with the session id; `stop` records `"agent": "omp"`.
- `dkify sync --check` in dk-harnesses.
