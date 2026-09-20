# Implementation Plan — Identity and Attribution

**Date:** 2026-09-20
**Spec:** [spec.md](spec.md) · **Decisions:** [memory/decisions.md](memory/decisions.md) (D301–D308)
**Implementation home:** dkify. No Carbon change.

## Summary

Make `.dk/memory/attribution.md` load-bearing: one runtime resolver, every literal
collapsed onto it, every agent told about it, and the banned-phrase list enforced instead
of requested.

## Technical context

| Dimension | Value |
|---|---|
| Language | Python >= 3.11 |
| New runtime deps | **none** |
| Touches | new `src/dkify/attribution.py`; `pipeline/{implement,auto,swarm}.py`, `mesh/backends/{git,local}.py`, `execution/worker.py`, `local_worker.py`, `project_cli.py`, every `agents/*.py`, `scaffold/context.py`, `doctor.py` |
| Does not touch | any credential, the user's global git config (D306/D307, FR-206) |

## What was verified before planning, and what it changes

Four observations from **this repository's own history**, not from the spec's prose. They
are here because two of them contradict the spec, and a plan that inherited those claims
would have built the wrong thing.

### V1 — the author field does not survive a squash merge (confirms T244)

`claude/…-010p4` was authored `Claude <noreply@anthropic.com>`; the squashed commit on
`main` (`1a46420`) reads `Nick King <nick@datakinetic.com>`. GitHub attributes the squash
to the **merger**, and the branch author is discarded from the author field.

### V2 — but GitHub SYNTHESIZES a `Co-authored-by:` from that discarded author

`4873580` (#209, a six-commit branch) carries **seven** co-author lines: six
`Co-Authored-By: Claude Opus 5 <…>` preserved verbatim from the branch commit messages,
plus one `Co-authored-by: Claude <…>` that no commit message ever contained. GitHub
generated the last one from the branch commit author, and appended it.

### V3 — therefore T244's proposed correction would itself be wrong

T244 says to record that "the `Co-Authored-By` trailer is the only mechanism that reaches
a squash-merged `main`". Half right: the trailer reaches `main`, but **the author identity
is what produces one of those trailers**. `--author=` is not futile under squash merge
(D302 stands) — it is the *only* lever over the line GitHub writes, because that line is
appended after dkify has exited. T244 is rewritten accordingly rather than applied as
worded.

**The consequence for FR-205 is structural:** a banned phrase can reach `main` that dkify
never wrote and cannot strip. Enforcement at commit-construction is necessary and
insufficient; the branch commit's author is the other half.

### V4 — the ban is case-sensitive against a string GitHub does not use

`attribution.md` bans `Co-Authored-By: Claude …`. GitHub writes `Co-authored-by: Claude …`.
A literal match misses it — verified: `grep -c "Co-Authored-By: Claude"` on `1a46420`
returns 0 while the line is plainly there. Matching is case-insensitive, and
`banned_phrases()` returns patterns rather than literals.

### V5 — T233's duplication is not hypothetical

`4873580` carries the same trailer six times, because squash concatenates six branch
commit messages that each ended with it. Reproduced on `main`, today.

### V6 — a message that DOCUMENTS the ban must not trip it

Found by running `banned_phrases()` against this feature's own Phase 1 commit, which
quotes `Co-Authored-By: Claude …` seven times while explaining the findings above. A
substring scan flags it. `git interpret-trailers --parse` on the same message reports
exactly one trailer: `Co-Authored-By: Dkify <dkify@datakinetic.com>`.

So the two are different jobs. **Detection** over the whole message is right for a doctor
finding or a warning. **Stripping** must operate only on the trailer block as git defines
it — the final contiguous run of `Key: value` lines — or the enforcer mangles every commit
that discusses the rule, including this feature's own commits and the examples inside
`attribution.md`. Phase 4 uses `git interpret-trailers` semantics for the strip and keeps
the whole-message scan for the warning.

`banned_phrases()` returns matchers and says nothing about where to apply them; that
choice belongs to the caller, and Phase 4 is where it gets made.

## Phases

### Phase 1 — One source (T201–T204)

`dkify.attribution` with `identity()`, `trailer()`, `banned_phrases()`, parsed from the
markdown. The packaged default reproduces today's strings byte-for-byte (FR-201), so an
absent file changes nothing. Malformed is a doctor finding carrying the parse error, never
a silent fallback (FR-208).

**Gate:** editing the file changes `identity()` with no regeneration; absent and malformed
both yield the default, and malformed also yields a finding.

### Phase 2 — Collapse the literals (T210–T217)

Seventeen literals across eight modules onto the resolver. `swarm.py:126` stops repeating
`implement.py:36`. `GIT_AUTHOR_*` and `git config user.*` survive only where a detached
checkout needs a committer identity, reading the same source (D302/FR-203).

**Gate:** `grep -rn "Dkify by Data Kinetic" src/dkify --include='*.py'` returns only the
packaged default — as a test, so it cannot regress silently.

### Phase 3 — Reach every agent (T220–T222)

Today only `agents/opencode.py:96` mentions the rule. Every adapter surfaces it and the
generated context block names it, so an agent reading only `CLAUDE.md` learns it (D304).

**This phase has a live proof of its own necessity.** On 2026-09-20 an agent worked in this
repository for a full session with `CLAUDE.md` loaded, produced six commits and six PR
bodies, and violated all three rules in `attribution.md` every time — banned trailer
present, required trailer absent, author identity unset. It never saw the file. That is
US-2 failing in production, and it is the strongest available argument that prose in a
file nothing reads is not a rule.

**Gate:** each agent's generated context references the rule file.

### Phase 4 — Enforce (T230–T233)

Strip banned phrases at commit-message and PR-body construction, warning with the phrase
and the rule file (FR-205). Case-insensitive, per V4. Trailer appears exactly once (T233),
which per V5 means de-duplicating across concatenated messages, not just appending once.

**Scope stated honestly, per V2/V3:** this cannot prevent GitHub appending its own
`Co-authored-by:` at squash time. What it can do is ensure dkify never writes one, and
that the branch commit author is the configured identity so the synthesized line carries
that identity instead. Both halves are required for the success criterion "a
`Co-Authored-By: Claude` line cannot reach a dkify-produced commit" to hold on `main`; the
plan says so rather than claiming the stripper alone achieves it.

Per V6 the strip is scoped to the trailer block, never the body, so a commit explaining
the rule keeps its prose. The whole-message scan survives as the warning.

**Gate:** a banned line cannot survive dkify's own construction, in any case variant; the
configured trailer appears exactly once across a multi-commit squash; and a message that
merely quotes a banned phrase in its body is left untouched.

### Phase 5 — Credential clarity (T240–T244)

`doctor` asks "is `gh` authenticated" and "can git reach `origin`" separately, and flags
the disagreement naming `gh auth setup-git` (D308/FR-207). T244 rewritten per V3.

**Gate:** the three doctor answers are distinguishable, including the
authenticated-but-unreachable case.

## Risks

| Risk | Mitigation |
|---|---|
| Parsing prose makes the rule fragile | Packaged default is byte-identical; absent/malformed both fall back, and malformed is reported (FR-208) |
| The ban misses what GitHub actually writes | V4: case-insensitive patterns, tested against the real string from `1a46420` |
| "Enforced" overclaims what dkify controls | V2/V3 stated in the code, not just here; the author mechanism is the other half |
| A collapsed literal changes behaviour | Phase 1's default is byte-for-byte; Phase 2 is a mechanical substitution behind it |
| Touching git identity affects the user | D306/FR-206: global config is never written, asserted by test |

## Out of scope

NG-201–204. In particular no credential is read, written or moved, and the default
attribution text is not chosen here — only made editable.
