# Tasks — 010-runtime-split

Dependency-ordered. `[P]` = safe in parallel with siblings.
**All tasks are dkify.** No Carbon task exists — see NG-103.

**Prerequisite:** [009](../009-config-state-authority/) Phase 5 merged — **met** 2026-09-20, [#209](https://github.com/data-kinetic/dkify/pull/209).

## Phase 1 — Invert the canonical form

- [x] T101 `execution/contract.py` — `COMMANDS` becomes the dashed canonical set, generated from `commands.available()`
- [x] T102 `validate()` — remove the v2 -> v1 command downgrade at `contract.py:53`
- [x] T103 `validate()` — upgrade a v1 request's command to dashed before the allow-list check
- [x] T104 Restrict `to_v1_command()` to v1 emission (`run_sync.py`, v1 response paths)
- [x] T105 [P] Test: `to_v1_command()` has no caller outside v1 emission
- [x] T106 [P] Port Carbon's `command-normalization.fixtures.json` triples; assert parity — `tests/test_command_names.py`
- [x] T107 [P] Test: `schemas/dk.execution.v1.json` is byte-identical after the change
- [x] T108 [P] Test: a v2 request validates with no command rewrite
- [x] T109 [P] Test: a v1 request is upgraded and hits the same allow-list

## Phase 2 — Headless coverage

- [x] T110 `headless: true|false` in `templates/commands/*.md` frontmatter; default false
- [x] T111 `commands.py` — surface `headless` on `CommandSpec`
- [x] T112 Validation rejects a non-headless command with a reason, before job creation
- [x] T113 Rejection error for an unknown command names the installed set
- [x] T114 [P] Test: every installed headless-capable command validates
- [ ] T115 [P] Test: an uninstalled command is rejected and creates no job
- [ ] T116 [P] Test: request-time MCP/env widening is still refused

## Phase 3 — Project surface

- [ ] T120 Measure per agent: does the CLI resolve a pointer to `.dk/commands/<name>.md` in print mode? Record the command used — `docs/tech/agents.md`
- [x] T121 [P] Record canonical and per-agent rendered size per command
- [ ] T122 Apply T120: pointer render where supported, full copy where not
- [x] T123 [P] Manifest-track `scaffold_extras` outputs — `.goose/{slash-commands.yaml,env.sh}` and the status recipe. **Root cause of three symptoms**: orphan recipes register as live slash commands (`agents/goose.py:459`), `upgrade` cannot prune them, and it reports a spurious `added: 3` on every no-op run forever *(= 009 T081)*
- [x] T124 [P] `agents/goose.py:18,440,469` — `/dk.*` -> `/dk-*` *(= 009 T082)*
- [x] T125 Per-command size budget; overflow into `.dk/commands/reference/<name>/`
- [ ] T126 [P] Test: every agent resolves every command in print mode after the change
- [x] T127 [P] Test: `gates.py:96 preflight` green with `DK_VENV` pointed at a non-project interpreter

> **T120/T122/T126 are blocked, not skipped.** They need the six agent CLIs
> (codex, gemini, qwen, cursor, opencode, goose) on the machine doing the work; only
> `claude` is installed in the container this was run in. D207 forbids a blanket change
> without a per-agent measurement, and one data point out of seven is not one.
> `docs/tech/agents.md` records the exact commands to run and what to look for, plus the
> measured reason the payoff is small: per-agent duplication is 0.65 MB against a 76.5 MB
> venv, so FR-109 (done, T127) is worth ~118x FR-110 (T122).

## Phase 4 — The plan hook

- [ ] T130 `plan-before-edit.sh` derives the feature from the edited path and checks that feature's `plan.md`
- [ ] T131 Fall back to project-wide behaviour only for paths outside `.dk/specs/`
- [ ] T132 Test: edit under a plan-less feature blocks; edit under a planned feature passes

## Fix-forward (independent, small)

- [x] T140 [P] `pipeline/auto.py:65` — `("dk-auto", "dk-auto")` should include legacy `"dk.auto"` *(= 009 T080)*
