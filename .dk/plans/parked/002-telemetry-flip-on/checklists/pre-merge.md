# Pre-Merge Checklist — telemetry-flip-on (dkify#42)

**Feature**: 002-telemetry-flip-on
**Purpose**: Pre-merge verification for `feature/002-telemetry-flip-on` before any PR is
created or merged.
**Created**: 2026-09-07
**Branch**: `feature/002-telemetry-flip-on` (32 commits ahead of `main`, pushed 2026-09-07)
**Spec**: `../spec.md` · **Plan**: `../plan.md` · **Tasks**: `../tasks.md`
**Ledger reality check**: `.dk/runs/` + `../memory/blockers.md` (B002–B011)

> **VERDICT: NOT READY TO MERGE.** The ledger shows 30/30 ✓, but the tree shows
> otherwise: milestones **M0–M2 landed** (probe journal, flip-wiring proofs, live-acceptance
> harness — all green), while **M3 (OTLP default flip) and M4 (close-out) did NOT land**.
> Tasks T021–T030 were ticked in `tasks.md` even though their work is absent — the
> implementing agents recorded blockers B002–B011 **refusing to fabricate the gated work**.
> Merge only after the three **P0** items below; re-verify the FR-011 gate matrix at that
> time.

---

## P0 — Merge blockers (resolve before this branch merges)

- [ ] **P0-1 — G2 gate evidence (FR-011, FR-005, US-5)** — `dk-alchemy#1705` acceptance is
      live-verified and decision **D013's G2 portion is recorded** in
      `.dk/memory/decisions.md` against it. *Currently OPEN; all three acceptance boxes
      unchecked (B002). No dkify-side flip may merge until this is true.*
- [ ] **P0-2 — The OTLP default flip actually exists in the tree (FR-005)**.
      `src/dkify/config.py:default_telemetry_block()` ships `otlp.enabled: true`.
      *Currently `False` — `git show 513ad3e` (T021) changes only `tasks.md`; zero code
      (B003).* The flip must land as its own commit with its pinning test updated
      (`test_default_telemetry_block_is_dormant_and_fresh`).
- [ ] **P0-3 — Ledger/reality reconciliation (T021–T030)**. Every task ticked done whose
      code is absent is reverted to pending or marked `⏸` deferred with a B00x
      reference; `dkify implement` (or the maintainer) unpicks the false ✓. The ticking
      mechanism must not outrun the agent's verified changes — see B003/B011, which call
      this the "B001/B003 ledger-corruption class". No re-run until P0-1/P0-2.

## Completeness (does the tree satisfy every user story & requirement at merge time?)

- [ ] **CHK-01 — US-1 / FR-001·002·003·004**: probe journal (`probes.py`) + recorder seam
      in `events.py`/`flush.py`; 401→deliver with sent-journal hash; 409→already-delivered
      no-duplicate; 404-regression→defer without error/loss. Code + tests landed (T002–T014).
- [ ] **CHK-02 — US-5 / FR-007·008·009 / SC-004**: no-egress triple asserted in
      `tests/test_telemetry_exporter.py` (route 404 / no tenancy / no credentials);
      three-key consent + `DK_TELEMETRY=0` still hold (suite green, verbose).
- [ ] **CHK-03 — US-3 / SC-003**: `verify_live.py` + `dkify telemetry verify-live` + the
      runbook script exist with the outcome contract `PASS | BLOCKED | defect`, and the
      blocked path (no creds) is cli-tested. (`tests/test_telemetry_verify_live.py`,
      `scripts/telemetry-live-acceptance.sh`.) The live PASS path still needs real
      credentials (G3) — verify it is documented as blocked (B002/B-COORD), never as
      passed.
- [ ] **CHK-04 — US-2 (flip) is NOT yet complete** — see P0-2/P0-3; nothing to verify while
      the default is still `False`.
- [ ] **CHK-05 — US-4 (close-out) NOT delivered**: `docs/telemetry.md` still says "merge-gated",
      `otlp-spans.md` still carries "gated on dk-alchemy#1597", no D013-G2, issues#13/#42
      not closed (T0 verified as blocked, B/B00). Do not pass this check until, at merge:
      `grep -ri "gated on" docs/ src/ .dk/specs/001-phase7-telemetry/contracts/otlp-spans.md`
      returns only the intentional/nothing.

## Technical Quality

- [ ] **CHK-06 — Full suite green**: `.dk/.venv/bin/pytest -q` → **1615 passed, 12 skipped**
      (measured 2026-09-07 15:5x, DEV). Re-run at merge; the gate `.dk/gates.yaml` runs
      `pytest -x -q` per task.
- [ ] **CHK-07 — Lint/type**: CI (`.github/workflows/ci.yml`) verifies pytest only — ruff
      (1191 pre-existing errors) and `mypy --strict` (371) are NOT gates for this repo; do
      not add them at merge. Ensure no *new* ruff errors were introduced by the feature's
      files (optional `ruff check src/dkify/telemetry tests/test_telemetry_*` for a delta).
- [ ] **CHK-08 — No new runtime deps**: `src/dkify/telemetry/probes.py` is stdlib-only
      (R3/R5); the new files (`verify_live.py`, `spans.py`, `probes.py`) import no
      third-party runtime package. `pyproject.toml` unchanged.
- [ ] **CHK-09 — Security**: `probes.jsonl` never records `authorization`/tokens/passwords
      (`validate_record()` rejects), matching `[NOLOG]`; sent journal unchanged; consent +
      kill switch untouched. Audit the new HTTP calls in `verify_live.py` (don't add a
      leak when updating).

## Consistency (artifacts ↔ code ↔ docs)

- [ ] **CHK-10 — Contracts match code**: `contracts/probes-journal.md` ↔ `probes.py` record
      shape/validation (T002); `contracts/flip-gates.md` gate names ↔ the FR-011 matrix —
      entries that say "future/live" still match the absence of the flip at this state.
- [ ] **CHK-11 — Plan file paths ↔ landed files**: `plan.md` §Structure predicted
      `src/dkify/telemetry/{probes,events,flush,cli,verify_live}.py`,
      `tests/test_telemetry_{probes,events,exporter,cli,verify_live}.py`,
      `scripts/telemetry-live-acceptance.sh` — all present on the branch (`git ls-tree`).
- [ ] **CHK-12 — tasks.md tick-state**: after P0-3, the tick matrix in `tasks.md` equals
      the commit set (`git log --format='%s' | grep -c '^T0'` vs countable `[x]` rows). Today
      they disagree (30 rows vs 19 code-bearing commits) — this check must pass at merge.

## Non-Functional

- [ ] **CHK-13 — Performance**: probe journal is append-with-flush + atomic-rename, same
      posture as `journal.py`; no hot-path regression (status/doctor are CLI-only, local
      reads; not in the run-harness hot path). Suite times unchanged (~2m24s).
- [ ] **CHK-14 — Determinism**: `probes.py` journal is append-only & deterministic; the new
      tests are hermetic offline (no `live` marker needed except
      `test_telemetry_verify_live.py::test_trace_visible_under_exactly_one_tenant`).

## Dependencies & Deployment

- [ ] **CHK-15 — External deps documented**: coordination map `docs/telemetry-rollout-coordination.md`
      rows (G1 monorepo#69, G2 dk-alchemy#1705, G3 monorepo#65) are current and the 7-day
      stale window (SC-006) is re-verified before merge — co-ordination map was last
      verified 2026-09-07.
- [ ] **CHK-16 — Env / credentials**: `verify-live` requires `~/.dk/credentials.json` /
      `DK_API_TOKEN` (G3) — documented in `quickstart.md`; no secrets committed.
- [ ] **CHK-17 — No migration needed**: the flip design is merge-not-clobber (R4) — a config
      default change only, ideal no DB migration. Verify the shipped default change does
      NOT break an existing project's `telemetry:` block (FR-006 migration tests
      `test_telemetry_consent.py` — currently deferred, see T024/B005; P0-2 unblocks).
- [ ] **CHK-18 — Kill switch**: `DK_TELEMETRY=0` still suppresses everything including
      detached flush — after the flip lands, re-run the consent/off tests (`[VERIF]`,
      pinned in `tests/test_telemetry_consent.py::test_*_kill_*`).

---

**How to read this**: CHK-01..05 map to the spec's user stories; CHK-06..09 are quality;
CHK-10..12 consistency; CHK-13..14 non-functional; CHK-15..18 deployment. Anything in the
P0 column must be resolved and the seeds re-verified before the branch is merged, because
the tree state today (whatever the ledger says) has M3/M4 absent by design — merge it
now and you ship a "flip" that isn't a flip, with a ledger that claims it is.