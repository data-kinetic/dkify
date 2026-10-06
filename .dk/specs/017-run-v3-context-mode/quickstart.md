# Quickstart — 017-run-v3-context-mode

For a developer picking up this feature cold.

> **Retarget (2026-10-06, D044):** one PR to `release/3.0` with the record (Phases 1–5), the golden
> vectors (T043) and the removal of the inert opt-in (T044). Sections 5 and 6 are out of scope (US-4
> moot on 3.0, US-5 moved to the 3.6 feature) and kept only as that feature's design input. Do not
> run them here.

## 1. Environment

```bash
cd <dkify worktree on feat/dkdevops-418-context-mode-pilot>
uv sync                                  # or: the existing .dk/.venv
# the baseline must be green before you start: the .dk/gates.yaml pytest command, at most
# 3 xdist workers on a shared machine (Philipp's load rule)
PYTEST_XDIST_AUTO_NUM_WORKERS=3 <the .dk/gates.yaml pytest command>
python3 .dk/scripts/check-frozen-schemas.py; echo $?   # 0
.dk/.venv/bin/python -m dkify.schemas --check          # no drift
```

Read first: `briefs/00-run-v3-context-mode-opt-in.md`, its **Retarget** section above all (it
overrides every conflicting line), then this spec's `plan.md` and `contracts/dk.run.v3.md`.

## 2. Every implementation branch starts with the CI unblock

```bash
git cherry-pick 498e736736     # NOT -x: the trailer block must stay last [ATTRB]
```

Skip once `release/3.0` carries it (a rebase drops it as already applied). PR-A rides
`docs/030-spec-kit`, which already has it as `448c7e8`.

## 3. Commit identity

```bash
git -c user.name="Dkify by Data Kinetic" -c user.email="dkify@datakinetic.com" commit
```

Message ends with exactly:

```
Buy the ticket. Take the ride.

Co-Authored-By: Dkify <dkify@datakinetic.com>
```

## 4. PR-B (the record): red first

Every task commits only through the `.dk/gates.yaml` `pytest` gate (the whole suite), so "red
first" means the red run is **quoted**, not committed. T004 records the run below in
`verification/gateneg.md` and commits the red cases as `xfail(strict=True)`. T007 (v1/v2) and T006
(worker) remove the markers as they turn the cases green. Planted violations are uncommitted
mutations, quoted the same way and then reverted. Where `.dk/.venv` is absent, run the gate's
`uv run --extra dev … python -m pytest` form instead.

```bash
.dk/.venv/bin/pytest -q tests/test_run_sync.py -k "byte_identical or v3"   # must FAIL first (before T004's markers)
# implement rows 1–8, 11–14, 24, 25, 31–33
.dk/.venv/bin/python -m dkify.schemas            # regenerate dk.run.v1.json, write dk.run.v3.json
.dk/.venv/bin/pytest -q tests/test_run_sync.py tests/test_schemas.py \
  tests/test_frozen_contracts.py tests/test_dkos_run_sync_contract.py
```

Fixtures already in tree: `tests/fixtures/claude-envelope-2.1.289-{haiku,sonnet-webfetch}.json`,
`tests/fixtures/claude-envelopes/haiku-thinking{,-off}.json`. New hand-built fixtures go under
`tests/fixtures/compaction/`.

## 4a. The golden vectors and the opt-in removal (T043, T044)

```bash
DKIFY_REGENERATE_CONTRACT_FIXTURES=1 uv run … python -m pytest tests/test_dk_run_v3_vectors.py   # record once
uv run … python -m pytest tests/test_dk_run_v3_vectors.py                                         # drift gate
git grep -n context_mode -- src; echo $?                                                          # nothing, 1 (T044)
```

DK-OS and Rocksteady vendor `fixtures/contracts/dk-run-v3/v1.json`. They pin the `release/3.0`
merge commit, never this branch's SHA.

## 5. PR-C (the opt-in): live gates — out of scope (US-4, moot on 3.0)

Hermetic tests need nothing. The live ones need:

```bash
export DK_CLAUDE_LIVE=1              # plus `claude` and `node` on PATH
dkify agents context-mode bootstrap  # downloads context-mode 1.0.169 (ELv2) into ~/.dk/runtimes/
dkify agents context-mode bootstrap --check
.dk/.venv/bin/pytest -q -m live tests/test_context_mode_live.py
```

In a scratch project, opt in with:

```yaml
# .dk/config.yaml
claude:
  context_mode: true
```

and `dkify agents plan dk-plan` shows the exact argv (or the refusal and its remedy).

## 6. PR-D (the pilot) — out of scope (US-5, moved to the 3.6 feature)

```bash
.dk/.venv/bin/python scripts/context-mode-replay.py \
  --ledger <dk-os>/.dk/dkify.sqlite --ledger <_dkv3/dk-os>/.dk/dkify.sqlite \
  --repo <dk-os checkout> --cases 10 \
  --out .dk/specs/017-run-v3-context-mode/verification/
```

Budget: ≤ $50 total (SPEND `usd_per_feature`); it halts itself. Commit only `matrix.json`,
`comparison.json` and `report.md` — no paths in them.

## 7. Never

- Edit `schemas/dk.run.v2.json`, `dk.run.sync.v2.json`, `dk.execution.v2.json`, `dk.routing.v1.json`
  or `PINNED`.
- Put `CLAUDE_CONFIG_DIR` or the proxy pair into `ArgvSpec.env`.
- Run `npm install`, `start.mjs` or Context Mode's `postinstall`.
- Commit a transcript, `<run>/cm/` or a session DB.
- Write the key-shaped AWS placeholder literally anywhere.
