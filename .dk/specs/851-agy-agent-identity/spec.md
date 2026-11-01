# Feature specification: `agy` is a first-class agent name

**Feature**: `851-agy-agent-identity`   **Branch**: `feat/agy-antigravity` (PR #903)   **Created**: 2026-11-01
**Input**: two feedback incidents filed by `dkify feedback send` from dkify 3.10.1 (build `f87126edc81f`), both open:

- data-kinetic/dkify#946: "dkify 3.10.1 rejects this existing Mercury checkout's agents=['agy'] during check although AGENTS.md declares agy support; expected supported project configuration to load or an explicit migration diagnostic without changing the chosen agent." (command `check`, seen once, 2026-10-26)
- data-kinetic/dkify#947: "dkify check rejects existing agents=[agy] after repo generated instructions configured agy; expected installed CLI and generated project configuration to agree." (seen once, 2026-10-26)

Both come from real checkouts whose project configuration names Antigravity's CLI, `agy`, as an agent. 3.10.1 accepts only `claude`, `codex` and `omp`, so `check` refuses a configuration that another tool, or an earlier generated instruction, had chosen.

## User scenarios

### US1 — A checkout that names `agy` loads and renders (P1)

A developer whose `.dk/config.toml` says `agents = ["agy"]` runs `dkify check`, `sync` and `init`. The configuration is accepted, and dkify renders slash-command skills into `.agents/skills` and workers into `.agents/agents/<name>/agent.md` (PR #903's rendering code, already on this branch). Hooks stay unwired for `agy`: Antigravity's hook payload is not the Claude or Codex one, so no plan or tag gate is installed for it.

**Independent test**: `tests/unit/test_agy_render.py` and `tests/unit/test_config_enumerated.py` (both from #903) hold the rendering and the accepted set.

### US2 — `agy` is accepted wherever an agent name is accepted (P1)

The incident was one list among several. An agent name is read in: the config enumeration (`config.py`), the render set (`render.AGENTS`), the `--agent` flag (`cli.py`), `doctor`'s binary table (`doctor.AGENT_BINARIES`) and the incident recorder's attribution (`feedback.AGENTS`). PR #903 widened the first three; the last two still lacked `agy`.

**Why this priority**: a half-wired identity is the incident again one command later. `dkify doctor` said nothing about a missing `agy` binary (the other agents get `doctor.agent-missing`), and `dkify feedback` recorded an `agy` session's incidents as `unknown`, losing the attribution that #946 and #947 themselves show is useful.

**Acceptance scenarios**:

1. **Given** `agents = ["agy"]` and no `agy` on `PATH`, **When** `dkify doctor` runs, **Then** it reports `doctor.agent-missing`: "agent `agy` is configured but `agy` is not on PATH", with the fix "install agy or remove it from agents". With `agy` on `PATH` it reports nothing.
2. **Given** `DKIFY_AGENT=agy`, **When** an incident is recorded, **Then** the record's `agent` is `agy`, its `agent_counts` carries an `agy` count, and `feedback draft` lists `agy: N`.
3. **Given** the same record, **When** it is exported as `dk.incident.v2`, **Then** the document still validates against the frozen schema: its `agent_counts` has exactly `claude`, `codex`, `omp` and `unknown`, `agy`'s occurrences are exported under `unknown`, and the counts still sum to `count`.

### Edge cases

- Existing local incident records have no `agy` key in `agent_counts`: it reads as 0, the remainder stays `unknown` (the existing rule for historical records).
- `DKIFY_AGENT=agy` is the only way to attribute an incident to `agy`: Antigravity sets no environment marker `taskrun.detect_agent` knows, and none is guessed (the detector is unchanged).
- Hooks, the plan gate and the tag gate for `agy` are out of scope; they wait on Antigravity's hook payload.

## Requirements

- **FR-001**: `agy` MUST be accepted as an agent name in every place dkify accepts one: `agents` in config, `render.AGENTS`, the `--agent` flag, `doctor.AGENT_BINARIES` (binary `agy`) and `feedback.AGENTS`. *(US1, US2)*
- **FR-002**: `dkify doctor` MUST warn with `doctor.agent-missing` when `agy` is configured and its binary is not on `PATH`. *(US2)*
- **FR-003**: The local incident store MUST count `agy` separately from `unknown`, and the feedback draft MUST show it. *(US2)*
- **FR-004**: `dk.incident.v2` MUST NOT change (its schema, contract and vectors are pinned byte for byte in `tests/unit/test_contracts.py`): the export folds every agent outside its four names into `unknown` so each record still validates and sums to `count`. *(US2)*
- **FR-005**: PR #903's rendering code and tests MUST stay as they are. *(US1)*

## Success criteria

- **SC-001**: the configuration #946 and #947 describe, `agents = ["agy"]`, passes `dkify check`'s config leg and `dkify doctor` names the missing binary.
- **SC-002**: both new tests (`test_agy_is_a_known_agent_binary_and_a_missing_one_is_named`, `test_agy_incidents_are_counted_as_agy_and_exported_in_the_frozen_v2_shape`) failed on `f87126ed`+#903 and pass now; `python -m pytest tests -q -k "feedback or doctor or render"` passes.

## Assumptions

- A: Folding `agy` into `unknown` in `dk.incident.v2` rather than adding a v3 is right until DK-OS asks for `agy` by name: the contract says changed bytes are a new version, and no consumer has asked.
