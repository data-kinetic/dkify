# Feature memory: 677-decision-files

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles: plan before code, verify before done, small changes, say what you could not do, leave the tree clean. No principle tags are active in this repo; its rules are its tests (core line budget, capability ledger, skill lint, dogfood).
- `CORE_LINES = 13500` (`tests/acceptance/test_budgets.py:16`); `src/dkify` was 13,399 at `f6212585`, and PR #712 (674, MEMHY) claims about 61 of the 101 free. The +95-line core command does not fit, so the command is the packaged script `share/scripts/decisions.sh` (R3, D022): 0 core lines. Only the `.gitattributes` block (T011, about +8) is in `src/dkify`. This feature never edits the budget.
- The design must create no merge conflict of its own: no committed index, no migration of `decisions.md`, a `.gitattributes` block identical on every branch.
- Use this checkout's dkify (`uv run dkify`, 3.8.1). Never run `dkify sync` here without the guarded two-line form: sync installs dkify's commit-msg hook into the SHARED `.git/hooks` (attribution = "dkify").

## Important context

- Ids: `D-<yyyy-mm-dd>-<slug>`; numbered `D###` entries stay in the frozen `.dk/memory/decisions.md` and resolve as aliases (D022).
- `decisions.md` never gets `merge=union`: spike E6 merged two different D015 entries into a silent duplicate (D023). `lessons.md` gets it through a dkify `.gitattributes` block (D024).
- MEMHY's scope `.dk/memory/*.md` does not reach `.dk/memory/decisions/*.md` (`tags.glob_re`: `*` never crosses `/`), so decision files neither trip nor need its rules; PR #712's `dk-constitution.md` edit (line 42) merges cleanly with this feature's lines 13/44/58 (spike E5).
- Red first: test rows T002–T007 commit their red tests as `xfail(strict=True)` (controls that already pass stay unmarked) and record a `--runxfail` run; the code row removes the markers.
- dkify's own `decisions.md`: D001–D014 on main; D015–D016 (#712), D017–D019 (675), D020–D021 (676), D022–D024 (this feature), D025–D026 (678) are reserved on branches and land as numbered entries.

## Open questions

- [x] Core line budget: ruled 2026-10-18 by Philipp's coordinator (DKOSPLAT-122, T008, D022): take research R3's packaged-script fallback; `CORE_LINES` is not raised. Nick may still raise it later for a `dkify decisions` core command.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` · Contracts: `contracts/`
- Blockers: `memory/blockers.md`

## Ruling of 2026-10-18 (T008)

- Take research R3's fallback. `sh "$(dkify path --packaged scripts/decisions.sh)" new|list|show`; no `--json`, no events.
- `CORE_LINES` is not raised. `src/dkify` gains only the `.gitattributes` block.
- **Not met: FR-014** (a Codex allow rule for the read-only commands). A script path cannot be a stable `prefix_rule`, so Codex prompts for the script as it does for `stage-evidence.sh`. Rows T007 and T010 are dropped; for Nick's decision if he wants it.
- Re-plan: commit 2b319cba (D022, tasks.md, plan.md, contracts/decisions-cli.md).
