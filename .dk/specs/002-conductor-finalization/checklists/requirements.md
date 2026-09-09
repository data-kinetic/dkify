# Requirements Checklist — conductor-finalization

> Pre-implementation traceability: every user story maps to requirements, every
> requirement maps to at least one user story. Update as implementation proceeds.

## Traceability Matrix

| User Story | Priority | Requirements | Status |
|------------|----------|--------------|--------|
| US-1: Preserve completed work on deferred/blocked | P1 | FR-001, FR-002, FR-003 | open |
| US-2: Persist blocker notes across rollback | P1 | FR-004 | open |
| US-3: Reject empty code-diff "done" | P1 | FR-005, FR-006, FR-007 | open |
| US-4: Ground deferral in ledger state | P2 | FR-008 | open |
| US-5: Interruption resumable & documented | P2 | FR-009, FR-010, FR-014 | open |
| US-6: Declared dependency edges for waves | P3 | FR-011 | open |
| US-7: Register conductor in catalog | P1 | FR-012, FR-013 | open |
| (cross-cutting) Unit tests on pipeline changes | — | FR-015 | open |

## Acceptance Checklist

- [ ] US-1-A: deferred/blocked with real diff → diff committed, no task tick, outcome has commit sha
- [ ] US-1-B: deferred/blocked with no diff → no commit created
- [ ] US-1-EDGE: bundled task (code half + gated half) → code half preserved, gate carried as sub-blocker
- [ ] US-2-A: blocker notes survive scoped rollback; referenced by identifier (B###)
- [ ] US-3-A: code task touching only pipeline/task files is not recorded done
- [ ] US-3-B: expected-file task missing its expected file is not recorded done
- [ ] US-3-EDGE: doc-only whitelist is narrow and explicit
- [ ] US-4-A: agent context reflects sibling done when ledger shows done
- [ ] US-4-B: agent context reflects dependency not landed; deferral justified
- [ ] US-5-A: interrupted batch parent outcome is "interrupted"; resume line printed
- [ ] US-5-B: re-run skips landed tasks, no task run twice
- [ ] US-6-A: declared dependency → A before B in waves; no invalid wave proposed
- [ ] US-6-B: no declarations → wave behavior unchanged
- [ ] US-7-A: `dkify profile show` lists dk.conductor (dev profile)
- [ ] US-7-B: `dkify check` passes for recipe regeneration
- [ ] FR-014: `--keep-going` (or equivalent) named in conductor delegation docs
- [ ] FR-015: unit tests green for deferred-with-diff, blockers.md preservation, empty-done rejection
- [ ] Attribution: all agent commits carry Dkify author + trailer, no third-party trailers