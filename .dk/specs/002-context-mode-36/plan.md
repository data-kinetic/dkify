# Implementation plan: a measured Context Mode lane for dkify 3.6 sessions and their workers

**Feature**: `002-context-mode-36`   **Spec**: `spec.md`   **Date**: 2026-10-06

## Summary

Core gets three small, additive changes (about 9 lines): each attempt records the Claude session
it ran in and each gate entry its command, and the plan and tag gates learn to read Context Mode's
three shell tools. Everything else is repository-only tooling under `scripts/` (the brief's AD-1
stopgap, because core has 144 of 12,000 lines free): `scripts/run_usage/` reads the attempt's own
transcript once per API message, appends one `task.usage` event through `dkify.emit`, and projects
attempts to the vendored `dk.run.v3` for dkify-ops (the agreed hand-off); `scripts/context_mode/`
installs the pinned Context Mode with no package scripts, launches one isolated session at a time
(R2 = C) with a per-session server marker directory (R1 = A), and runs the serial
forced-compaction replay that dk-os 012 judges. Every rule is a test with its planted violation;
live evidence is minimal and recorded under `verification/`.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (dkify's rule); runs on 3.14 locally, CI 3.12–3.14 |
| Primary dependencies | none new. `node`, `npm`, `git`, `claude` are subprocesses, only in `scripts/context_mode/` |
| Storage | JSONL/JSON under `.dk/runs/` (gitignored), `<dk_home()>/runtimes/`, the replay's `--out` (data-model.md) |
| Testing | pytest; unit tests in `tests/unit/` load `scripts/` modules by path (the `test_bump_version.py` pattern) or with `scripts/` on `sys.path`; fixtures in `tests/fixtures/`; no test starts `claude`, `node` or `npm`, opens a socket, or reads the real `~/.claude` |
| Target platform | developer machines (macOS, Linux) running Claude Code; CI on ubuntu |
| Performance goals | `dkify --version` < 60 ms, hooks < 80 ms (unchanged budgets); capture of one attempt well under a second on a 10 MB transcript |
| Constraints | `CORE_LINES = 12000` (11,856 used at `885b7b8f`); `[NODUP]`, `[LOUD]`, `[NOSECRET]`, `[ATTRB]`, `[GATENEG]`, `[PROOF]`, `[ENVSEP]`; the machine load rule; R1 = A, R2 = C, R3 = B |

No `NEEDS RESEARCH` remains: `research.md` R-01 to R-13.

## Principles check

| Principle / tag | How this plan honours it |
|---|---|
| 1 Plan before code | this plan; one task per commit |
| 2 Verify before done | every task ends in `dkify task verify` (the pytest gate); live claims become unchecked boxes until run |
| 3 Small, reviewable changes | 4 delivery stages, each a contiguous commit range; one PR by the operator's instruction (clarification 2026-10-06) |
| 4 Say what you could not do | X-A, X-C, X-D and the replay run are ⛔ rows with their owner, never stubs |
| 5 Leave the tree clean | `task verify` commits or rolls back; the replay's leftover check; no stray process after each task |
| AGENTS.md: stdlib only, emit everything, exit codes, `DKIFY_HOME` in tests | `scripts/` imports only stdlib and `dkify`; output through `dkify.emit` (export's records on stdout, its diagnostics on stderr, per the contract) |
| AGENTS.md: attempts only through `runlog.record_attempt` | the seam changes `taskrun._record`'s fields; `scripts/` never writes `tasks.jsonl` or `events.jsonl` except through `emit.event` (a test greps) |
| Core budget (D004) | +~9 lines; `test_core_line_budget` quoted per stage; nothing else enters `src/dkify` |
| No version bump, no CHANGELOG | none |
| Active tags | the project has no active principle tags (`dkify config` shows none) |

## Project structure

```
src/dkify/
  taskrun.py            _record: agent_session_id inside Claude Code (FR-001)              Stage 1
  gates.py              GateResult.record(): redacted "command" (FR-002)                    Stage 1
  hooks.py              is_shell / edited_paths read ctx_* shell tools (FR-022)             Stage 3
schemas/
  dk.run.v3.json        vendored byte for byte from 058858bb (FR-015)                       Stage 2
scripts/run_usage/
  __init__.py           package marker
  __main__.py           CLI: capture | export | show; docstring names the core-move issue   Stage 2
  schema_check.py       the subset JSON Schema validator, raises on unknown keywords (G7)   Stage 2
  shell_reads.py        port of dkify#537 at 2a80cc75 (row 17)                              Stage 2
  transcript.py         locate, usage, compactions, re-reads, cohort (G1)                   Stage 2
  capture.py            attempts → task.usage via dkify.emit; idempotency, recompute        Stage 2
  project.py            attempt + task.usage → dk.run.v3; export (G2)                       Stage 2
scripts/context_mode/
  __init__.py           package marker
  __main__.py           CLI: bootstrap | check | run | replay                               Stage 3/4
  package.json          the pin (from the saved T025 patch)                                 Stage 3
  package-lock.json     the lock, 140 packages with integrity (from the T025 patch)         Stage 3
  runtime.py            bootstrap, check, the marker, pinned-internals check (G3)           Stage 3
  wiring.py             per-session mcp.json and settings.json; hook rewrite (G4)           Stage 3
  launch.py             the launcher, health probe, env, capture after exit (G5)            Stage 3
  replay.py             the harness, its recorder, leftover check, matrix (G6)              Stage 4
tests/fixtures/
  task-attempt.v1.json  + agent_session_id, + gates[].command                               Stage 1
  task-usage.v1.json    the pinned usage record                                             Stage 2
  transcripts/<claude version>/*.jsonl   structure-only fixtures, named per version         Stage 2
  run-v3/*.json         one vector per mapping row, valid and invalid                       Stage 2
  shell-reads/pr537-vectors.json   #537's test table as parity data                         Stage 2
  context-mode/hooks-structure.json  synthetic 14-command structure (not the package's file) Stage 3
tests/unit/
  test_runlog.py, test_taskrun_units.py, test_gates.py           Stage 1 assertions
  test_run_usage_schema.py, test_run_usage_shell_reads.py, test_run_usage_transcript.py,
  test_run_usage_capture.py, test_run_usage_export.py, test_run_usage_seam.py      Stage 2
  test_context_mode_runtime.py, test_context_mode_wiring.py, test_context_mode_launch.py,
  test_context_mode_guards.py, test_context_mode_no_package.py                    Stage 3
  test_context_mode_replay.py                                                      Stage 4
capabilities.toml       session-seam, run-usage, run-v3-export, context-mode-opt-in,
                        context-mode-replay rows
.dk/specs/002-context-mode-36/verification/   live evidence (steps 4, 6, 7; the replay)
```

## Design

### Components

- **Session seam** (core) — `taskrun._record` adds `agent_session_id` when `detect_agent()` is
  `claude` and `CLAUDE_CODE_SESSION_ID` is set; `GateResult.record()` adds the redacted command.
  The seven call sites of `record()` change nothing.
- **`schema_check`** — validates a document against `dk.run.v3.json`, returning the first failing
  JSON pointer; raises `UnsupportedKeyword` on anything outside R-05's set. Used by export, the
  harness and the tests.
- **`shell_reads`** — the #537 port: `shell_reads(command, cwd) -> ShellReads` and
  `files_read(calls) -> frozenset[str]`, parity-tested on #537's table.
- **`transcript`** — pure functions over JSONL lines: `session_files(root, sid)`,
  `find_attempt_file(files, task, window)`, `usage(lines, window, main)`,
  `compactions(lines, window, main)`, `rereads(lines, window, boundaries, cwd)`,
  `cohort(main_lines)`. A recording opener is injectable so the decoy test can prove only the named
  session's files are opened.
- **`capture`** — joins attempts (`runlog.attempts` + `report.attempt_lines`) with existing
  `task.usage` (`runlog.read_jsonl` of `events.jsonl`), measures, and appends with
  `emit.event("task.usage", …)`; the opt-in's `request.json` supplies `version`, `patch_sha` and
  `requested`.
- **`project` / export** — field-by-field projection (no sub-object copied whole), `ts` rewrite,
  outcome map, `exit: null` → 2, validation, stdout/`--out`, the stderr summary, exit codes per the
  contract.
- **`runtime`** — bootstrap's four commands in a generation dir (P-2), the pinned-internals check
  (R-08), the marker, `check`.
- **`wiring`** — the one place hook commands are rewritten; builds `mcp.json` and `settings.json`
  for the launcher and for the replay's arms.
- **`launch`** — `run`: arm resolution, state dir, health probe, environment, `claude` exec, capture
  after exit.
- **`replay`** — the harness per `contracts/replay.md`, using `swarm._shell`, `swarm.run_setup`,
  `budget.size`, `wiring`, `capture` and `project`.

### Data model

`data-model.md`.

### Interfaces

`contracts/run-usage-export.md` (the agreed dkify-ops hand-off), `contracts/task-usage.md`,
`contracts/context-mode-session.md` (including the drafted upstream issue text),
`contracts/replay.md`.

### Error handling

- Capture: every unknown is `null` with an `unmeasured` reason and a stderr warning; a torn
  transcript line is skipped (like `runlog.read_jsonl`); never an exception into the operator's
  shell for a single bad attempt.
- Export: an invalid or cohort-unknown attempt is withheld, named on stderr, exit 1; never a
  partial or pending record.
- Opt-in: refuses before Claude starts (missing or mismatched runtime, failed proxy probe, no
  `initialize` answer, no arm); a requested-but-not-loaded session is recorded as such.
- Replay: refuses without the gate budget, with a wrong binding, or with `ask` rules on an `on`
  arm; stops on a leftover it cannot remove, naming it.

## Testing strategy

| Requirement | Proved by | Gate |
|---|---|---|
| FR-001, FR-003, SC-001 | `test_taskrun_units.py`: session id inside Claude, absent outside (planted: record unconditionally → fails); `test_runlog.py` frozen fixture with the new fields | pytest |
| FR-002 | `test_gates.py`: `record()` carries the redacted command; a secret in a gate command is redacted | pytest |
| FR-004–FR-012 | `test_run_usage_transcript.py` and `test_run_usage_capture.py` on structure-only fixtures: hand-computed sums; planted per-line sum, sidechain skip and per-read counting each fail; decoy-session opener; unmeasured reasons; idempotency and recompute; canary string; cohort fixtures (announced, not announced, failed server, no request record) | pytest |
| FR-013, FR-014, FR-016 | `test_run_usage_export.py`: one vector per mapping row; invalid and cohort-unknown withheld with exit 1; stdout purity; determinism | pytest |
| FR-015 | `test_run_usage_schema.py`: the digest equals `27421396…383467d`; planted one-byte flip fails; the validator raises on an unknown keyword | pytest |
| `[NODUP]` one writer | `test_run_usage_seam.py`: `scripts/` writes `events.jsonl`/`tasks.jsonl` only through `dkify.emit.event`; reports and the dashboard run over a log with `task.usage` lines (A-10) | pytest |
| FR-017–FR-021, FR-023, FR-024 | `test_context_mode_*`: P-1 to P-12 as listed in `contracts/context-mode-session.md` | pytest |
| FR-022 | `test_context_mode_guards.py` on recorded payloads of the three tools; planted shell write is blocked | pytest |
| FR-025–FR-029 | `test_context_mode_replay.py` with an injected clock, load function, fake `claude` and fake `dkify.budget`; planted leftover of each kind; workspace refusal; matrix key set and canary | pytest |
| FR-031, SC-006 | `test_core_line_budget`, `test_version_is_fast`, `test_plan_gate_p95_latency` | pytest (+ CI timing job) |
| FR-032 | `tests/test_capabilities.py` over the new rows | pytest |
| SC-002–SC-005, scenarios 16–19 | live steps 4, 6, 7, 8 of the brief's Verification, recorded under `verification/`; the 20-run replay waits on X-C and X-D | evidence, not a gate |

Every task is verified by the project's gate (`uv run pytest -x --verbosity=-1`, the python
preset), run by `dkify task verify` under the machine's load rule with `DKIFY_BUDGET_SLACK=2`
locally (CI keeps 1.0). Before the PR: `uv run pytest -n 3 -m "not timing"`, then
`uv run pytest -m timing`.

## Rollout

- Stage 1 ships to every machine at its next install from `main`; the field is optional and
  additive. dk-os pins a released dkify (3.7.2 since dk-os #117) and sees it only in a release that carries it.
- `scripts/` is not in the wheel (`packages = ["src/dkify"]`); it is run from a checkout.
- Philipp's machine: after merge, update the 3.7.2 install the version router sends `config.toml` projects to
  (owner ask; X-G). Until then a launched session's `dkify` is the v3.7.2 tag, without the guard parity (T021)
  or the session seam (T001, T002). (Was the `dkify36` environment; the port to 3.7.2 on 2026-10-09 moved it.)
- Reversal: revert the commits; the attempt and gate fields are additive, so no reader breaks.
  The runtime directory is removed with `rm -rf <dk_home()>/runtimes/context-mode-1.0.169-*`.
- After the verdict (the brief's schedule): capture moves into core when dkify#546 frees the
  budget (issue filed in Stage 2); on drop, `scripts/context_mode/` is deleted in one PR.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D006) | Capture, export, opt-in and harness live in `scripts/`; core gets only the seam and the guard change | 144 lines free; the reader is an estimated 450–600 lines; D004 | raising `CORE_LINES` (the owner's call); a connector plugin before a verdict whose default is drop |
| 2 (D007) | dkify projects `dk.run.v3`; dkify-ops transports, per `contracts/run-usage-export.md` | one projection, dkify-side (AD-8); one transport (AD-9); agreed with dk-os 014 S5 | a dkify spool (dropped); projecting inside dkify-ops |
| 3 (D008) | `dk.run.v3.json` vendored from `058858bb`, re-pinned at X-A's merge commit | the same bytes dkify-ops vendored; nothing is on `release/3.0` yet | waiting for X-A (blocks Stage 2 entirely) |
| 4 (D009) | R1 = A, R2 = C, R3 = B (Philipp, 2026-10-06) | recorded in the brief by Step 0 | — |
| 5 (D010) | One PR for the feature; stages are commit ranges; no stage closes in this run | the operator's instruction | one PR per stage (the brief's Delivery) |
| 6 (D011) | The harness's load budget is `dkify.budget.size(cfg)`, imported; absent → refuse | no second budget (`[NODUP]`); works unchanged when #607 merges | stacking on #607; a local half-the-cores constant |
| 7 | Ledger stages: `session-seam` L9, `context-mode-guards` L4, `run-usage`, `run-v3-export`, `context-mode-opt-in` and `context-mode-replay` C3 | C3 is run sync, which these records feed; R stages are the hosted runtime | inventing a stage label (the ledger test rejects it) |

## Risks

- **The gate is the full suite, serially, per task** — slow under load. Mitigation: wait for load
  below 7, one task at a time; nothing is skipped.
- **A-1/A-2 unproven** until a real `task verify` from this session and from a `dk-worker` is
  captured. Mitigation: the live step uses this pipeline's own worker attempts (clarification).
- **R1 = A's 90-second freshness window** (R-08): a just-dead server is trusted briefly. Mitigation:
  documented; the two-session test checks the steady state; fallback B is reported, not silent.
- **Context Mode's hooks run `npm` on an ABI mismatch** (`ensure-deps.mjs`). Mitigation: `check`
  refuses a node/ABI mismatch before launch; SC-4's differential catches any write to `~/.npm`.
- **X-A changes the schema before it merges.** Mitigation: the digest test fails loudly; both
  sides re-pin together.
- **dk-os 012's calendar** (live week 10-12 → 10-18) is at risk from X-A to X-D; stated in the PR.
