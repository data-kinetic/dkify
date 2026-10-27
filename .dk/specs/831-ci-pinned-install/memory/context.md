# Feature memory: 831-ci-pinned-install

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles that bind it: 2 (the reproduction and B3 are the proof), 3 (core change is text rendering only), 5 (existing `dk.yml` never rewritten; `.github/dkify.pin` keeps its meaning; doctor reads the new line unchanged). No principle tags active.
- Core: 18,397 of 20,000 on f87126ed; estimate +9. No doctor code, no configuration key.
- The template text is fixed by `contracts/ci-template.md` and already proven by B3 (`research/b3-draft.log`). T003 copies it; it does not redesign it.

## Important context

- B3 reads `src/dkify/share/templates/github-ci.yml` from a dkify checkout. A `${{ }}` ref is empty to it, and a step-output ref is resolved by running the step over the dkify tree (no `.github/dkify.pin` there). No `run:` line before the gate may contain `data-kinetic/dkify` or `dkify check`.
- The hash-locked recipe is the release image's (`containers/dkify/Dockerfile:41-59`); the constraints exist since 75c944f1 (in f87126ed, in no tag).
- Run B3 with a dk-os harness CLI (`packages/harness/dist/cli.js` of a dk-os build from origin/main) from a scratch cwd: `node <cli> prove B3 --target dkify --local <this checkout>`. It stores nothing.

## Open questions

- [ ] Nick: GitHub App token path (recommend keep `DKIFY_TOKEN`); #859 platform templates as a follow-up PR (recommended) or one more row.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Contract: `contracts/ci-template.md` · Research: `research.md`, `research/` · Tasks: `tasks.md`
- Blockers: `memory/blockers.md`
