# Stack review — 2026-09-20/21

Written at `main` = `6d30275`. Covers one working session across `dkify`, and what it
implies for the wider stack.

---

## 1. Where things stand

**Twenty-four PRs merged** (#198–#222). Suite went **2838 → 2943 passing**, 27 skipped,
zero failures, zero standing exceptions. Three features moved.

| feature | before | after | state |
|---|---|---|---|
| 009-config-state-authority | in progress | **47 / 47** | complete |
| 010-runtime-split | 1 / 27 | **25 / 28** | 3 blocked on absent agent CLIs |
| 011-identity-and-attribution | 0 / 24 | **15 / 24** | Phases 4–5 remain |
| 012-one-routing-decision | blocked | **unblocked** | no `tasks.md` yet |
| 013-pack-harness-catalog | 0 / 64 | 0 / 64 | not started |
| 008-unified-release-baseline | 14 / 16 | 14 / 16 | blocked on E2B/ARC infra |
| 003-credential-consolidation | specced | specced | **no `tasks.md`; see §4.1** |

### What landed, in one line each

- **009** — one typed config layer for `.dk/`, one authority for task state. Completed,
  including the migration 2.5.1 omitted and a gate that finds the *next* orphaned key.
- **010 Phase 1** — the executor stopped normalizing backwards. It had been downgrading
  correctly-dashed `dk.execution.v2` requests to dotted v1 purely to check them against a
  dotted allow-list, while the rest of the package treats dashed as canonical.
- **010 Phase 3** — measured the project surface, which **reordered the phase** (see §3.2).
- **010 Phase 4** — `plan-before-edit.sh` became a real gate; it had passed unconditionally
  since the first feature got a `plan.md`.
- **011 Phases 1–3** — `.dk/memory/attribution.md` went from decorative prose to a parsed,
  enforced, universally-surfaced rule.

---

## 2. The defect class that keeps recurring

Three of this session's features were the same bug wearing different clothes:
**a documented capability with no reader.**

| where | the claim | the reality |
|---|---|---|
| 009 | `.dk/*.yaml` is typed configuration | 11 keys had no reader; a 2.5.1 rename broke silently |
| 010 | `plan-before-edit.sh` blocks unplanned edits | passed unconditionally after day one |
| 011 | "every agent honors `attribution.md`" | reached 1 of 7 agents; 17 hardcoded copies |

In each case the prose was confident, the mechanism was absent, and **nothing failed** —
which is why they survived. A rule that cannot fail is indistinguishable from a comment.

**This session produced its own proof.** An agent (me) worked in this repository for hours
with `CLAUDE.md` loaded and violated all three of `attribution.md`'s rules on every one of
six commits and six PR bodies. The rule reached opencode; I am not opencode. That is
US-2 of feature 011 failing in production, discovered by accident, and it is now cited in
the code with its date.

**Recommendation — a systematic sweep.** Every file under `.dk/memory/` that claims to
govern behaviour should have a test proving something reads it. `009` built exactly this
shape for config keys (a registry key with no reader fails the build). The same gate,
pointed at `memory/`, would have caught 011 years earlier and will catch the next one.
`013` is 64 tasks of new surface — worth applying the gate *before* it lands, not after.

---

## 3. Working practices that earned their keep

These are not process for its own sake. Each one caught a real defect this session.

### 3.1 A gate is not trusted until it has been watched failing

Every check added this session was verified red by deliberately re-introducing the defect.
Three times that discipline caught a test that did **not** work:

- A "no downgrade" test passed with the downgrade re-introduced — `validate()` returns the
  caller's own dict, so the internal rewrite was unobservable.
- Its replacement, a call-counter, *also* passed — `commands.py` binds `to_v1_command` at
  import time, so patching the defining module left the live binding untouched.
- A sabotage of the "creates no job" test failed to break anything — `validate()` was moved
  after the `SELECT` but still before the `INSERT`, so no row was written either way.

The last one matters most: **"the test didn't go red" and "I didn't actually break the
thing" produce identical output.** Sabotage has to be verified as much as the gate is.

### 3.2 Measure before building, even when the spec sounds certain

010 Phase 3 was written with pointer-renders first. Measurement said per-agent command
duplication is **0.65 MB** against a **76.5 MB** `.dk/.venv` — the venv is ~118× everything
the pointer work could remove. The phase's real value was the `DK_VENV` seam, which already
worked and needed only proving. **No source changed in that PR**, and that was the correct
outcome.

### 3.3 Verify the claim you were told to verify

010's plan said "verify, do not inherit" a claim about pointer resolution. The claim that
*had* been verified was about `/dk-plan` **slash syntax** in print mode — a different
question from whether an agent can follow a pointer to a file, which turns on file-read
tooling. Those had been conflated somewhere between `runtime.py` and the plan. The task
stays open, honestly, rather than closed on the wrong evidence.

### 3.4 Checkbox state is not evidence

`tasks.md` was wrong in both directions: 010's T124/T140 were **done and unticked**; 009's
Phase 2 boxes were ticked late. Verify against `src/` and git, never the boxes.

### 3.5 Know which copy is the source

`.claude/hooks/plan-before-edit.sh` is a *rendered copy*; the source is a constant in
`agents/claude.py`. Fixing the rendered copy would have been silently reverted by
`dkify upgrade`, and every scaffolded project would have kept the broken hook. Nothing in
the suite compared the two. The drift gate added for it caught the same mistake **twice
more, in opposite directions**, within an hour of existing.

---

## 4. Recommendations, in priority order

### 4.1 Verify feature 003's four defects — this week

`003-credential-consolidation` is fully specced, has **no `tasks.md`**, and its US-1 names
four defects it says "need no architecture decision at all". They are in repos this session
had no access to, so **none of this is verified — confirm before acting**:

1. A `kubeconfig` carrying `client-key-data` tracked in **dk-alchemy**'s git index at mode
   0644. The spec notes it is a local k3d cluster, not production — it is still a client
   private key in git.
2. **dk-cli** config written with `writeFileSync`'s `mode`, which applies only on create —
   an existing permissive file stays permissive. Needs `chmodSync` after the write.
3. **platform-api** revoke deletes `dk:token:<hash>` but not the reverse
   `dk:refresh:<hash>` — *a logged-out user's refresh token is still accepted*.
4. `isTokenExpired()` exists in dk-cli, is imported, and is never called — clients spend a
   401 to discover expiry instead of refreshing.

If (1) and (3) are still live they are the highest-severity items named anywhere in
`.dk/specs/`, and they have been sitting in a spec since the 2026-09-09 audit. The audit
was prompted by "Gladys's remote surface authenticated **nobody** for a day while passing
every external check" — which is §2's defect class again, in the security layer.

**Do this before 011 Phase 5.** They overlap: 011's D307 deliberately scopes itself to
*doctor checks* and never touches a token, so it is compatible — but whoever writes Phase 5
should read 003 first rather than building a second answer to "am I logged in".

### 4.2 Finish 011 (Phases 4–5), with two constraints already established

- **Phase 4's stripper must touch only the trailer block**, as `git interpret-trailers`
  defines it. A whole-message scan flags this feature's own commits, which quote the banned
  forms while explaining them. Measured: one merged commit shows **13 substring matches and
  2 actual trailers**.
- **FR-205's success criterion is only reachable because the author identity changed.**
  GitHub synthesises a `Co-authored-by:` line *from the branch commit author* and appends it
  **after dkify has exited** — no stripper can reach it. Proven both ways this session: with
  a Claude author the banned line appeared on `main` despite my writing none; with the Dkify
  author it did not appear at all. Phase 4 should say so rather than implying the stripper
  achieved it.
- **T244 is wrong as worded** and should be rewritten, not applied. It says the trailer is
  the only mechanism reaching a squash-merged `main`; in fact the author is what *produces*
  one of those trailers.

### 4.3 Unblock 010's last three tasks — cheap, and it is infrastructure

T120/T122/T126 need six agent CLIs (codex, gemini, qwen, cursor, opencode, goose) that are
not in this container. `docs/tech/agents.md` now records the exact commands and what to look
for. **Add the CLIs to the dev/CI image** and this closes in an afternoon — and the same
image unblocks any future work that needs to measure real agent behaviour rather than infer
it. Note the payoff for T122 itself is small (§3.2); the *capability* is what is worth
having.

### 4.4 Give 012 a `tasks.md`

012-one-routing-decision has a README and `memory/` but no task breakdown. It was blocked on
009 Phase 5, which merged this session, and D403's write-through mechanism now exists
(`record_transition`, `detect_drift`, `reconcile_task` in `store/work.py`). Run `/dk-tasks`.
The risk it exists to prevent is building that mechanism a second time, so it should be
picked up while the first one is still fresh.

### 4.5 Treat 013 as the place to apply the lessons, not repeat them

64 tasks of new pack/harness surface. Before it starts:
- apply §2's reader gate to anything it documents as governing behaviour;
- `contracts/vocabulary.md` already documents the telemetry-vs-execution trap — keep that
  distinction enforced by a test, not by prose, given §2's track record.

### 4.6 Two smaller things

- **008** stays blocked on E2B/ARC infrastructure (T026 verification, T029 certification).
  Nothing else in it is actionable; leave it rather than re-litigating.
- **`002`'s single "open" task is a template placeholder** inside a fenced block, not real
  work. `parse_tasks` correctly ignores it; only a naive grep counts it. Recorded so the
  next sweep does not re-raise it.

---

## 5. Things I could not verify

Stated plainly so they are not mistaken for findings:

- **003's four defects** — other repos, no access. Severity assessed from the spec text only.
- **T120's pointer-resolution question** — needs six CLIs not installed here. One data point
  out of seven would have invited exactly the blanket change D207 forbids.
- **008's blocked tasks** — need infrastructure that does not exist in this environment.
- **The mesh's cross-project behaviour** — the mesh directory does not travel with a clone,
  so the decision to give mesh backends the *packaged default* rather than a per-project
  override (011 Phase 2) is reasoned from the code's round-trip constraints, not observed
  across two live projects. Worth confirming if multi-project mesh use is imminent.

---

## 6. The one-line version

The stack's recurring failure is **confident prose with no enforcing mechanism**, and it has
now been found in config, in the edit gate, in attribution, and — per 003's audit — in
authentication. The fix each time was small. Finding it was the expensive part, and the
cheapest way to stop paying that cost is to make "does anything read this?" a test rather
than a question someone thinks to ask.

