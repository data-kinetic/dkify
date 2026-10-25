# Feature memory: 832-cli-a2a-mailbox

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Stage 0 (this plan) only is done. Stage 1 waits for T001: the merge of the planning PR (O1, ≈170 core lines) or Philipp's ruling, signed by Philipp in `verification/T001.md`.
- Principles that bind it: 2 (refusals prove nothing was written; interop against the real script), 3 (stdlib, polling), 5 (dk-os's on-disk format unchanged). No principle tags active.
- Core: 18,397 of 20,000 on f87126ed; ≈1,100 left after 827 and 828–831. Estimate S1 ≈150, S2 ≈20; stop at +20% over a stage's estimate. No doctor code, no configuration key.
- No dk-os code in this repository (its history becomes public): hand-written fixture; the real script via `DK_A2A_SCRIPT`.

## Important context

- Reference: dk-os `scripts/a2a/a2a.mjs` at e1dc604b (research R0); API it stands in for: dk-os `.dk/specs/003-enable-dkify-enrollment/contracts/messaging-api.md` (R1).
- `--version` has a fast path; every other command imports every command module, so `dkify.a2a` keeps module-level imports light.
- The brief counts unread for registrations whose `repo` is the project root (0.61 ms at 1,000 messages).

## Open questions

- [x] Philipp: O1 (ruled 2026-10-25); the Stage 0 PR states it.
- [ ] Philipp: release after launch per #879 K6 (assumed).

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Contracts: `contracts/` · Research: `research.md`, `research/` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Blockers: `memory/blockers.md`
