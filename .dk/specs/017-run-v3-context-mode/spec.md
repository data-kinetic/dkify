# Feature: Truthful headless Claude run records (`dk.run.v3`) and a Context Mode pilot

Every headless Claude run dkify records gets a truthful input count, its compactions and the
extension cohort it ran under. These go on a new versioned record, `dk.run.v3`. On top of that
record, Context Mode becomes an opt-in for local runs: isolated from the developer's own Claude
setup, one run at a time per machine, and judged by a forced-compaction replay of real work, not
by an anecdote.

**Implementation home:** dkify (`src/dkify/`, `schemas/`, `scripts/`, `tests/`, `docs/`)
**Line:** `release/3.0` (the line DK-OS pins). Branch `feat/dkdevops-418-context-mode-pilot`.
**Ticket:** Plane DKDEVOPS-418
**Date:** 2026-10-05
**Source:** [`briefs/00-run-v3-context-mode-opt-in.md`](../../../briefs/00-run-v3-context-mode-opt-in.md)
(pre-flighted: `briefs/00-run-v3-context-mode-opt-in.preflight.json`), amended 2026-10-05 by
contract amendment X-2 (`compactions[].rereads_after`). The brief's **Reuse map** (rows 1–34), its
**Environment matrix** and its **Enforcement map** bind the plan. This spec restates the outcomes
those tables have to produce. It does not copy them.

**Retargeted 2026-10-06 (Philipp's decision; the brief's "Retarget" section is binding and
overrides every conflicting line here; decision D044).** dk-os `main` adopted dkify 3.6, which has
no headless worker, no `run_sync`, no `dk.run.*` schema, no tool-call reader and no
`compare_results`. So the Context Mode pilot lane moved to the 3.6 feature, and this feature
delivers the `dk.run.v3` record and its contract only: US-1, US-2 and US-3, the `dk.run.v3` golden
vectors (FR-042) and the removal of the inert `claude.context_mode` opt-in (FR-043), in **one PR**
to `release/3.0`. US-4 (moot on 3.0), US-5 and US-6 (moved to the 3.6 feature) are out of scope;
their requirements are kept below, marked in place, never deleted. **R0**, the pin DK-OS and
Rocksteady wait on, is `schemas/dk.run.v3.json` and the golden vectors (this feature) plus
`schemas/dk.run.sync.v3.json` (an external dependency: spec 030 S7, T070/T071, owner 030's).
**DK-OS pins the `release/3.0` merge commit, never a branch SHA.**

**Owns:** the canonical `dk.run.v3` run-record contract. The dk-os and rocksteady briefs
consume it verbatim.

**Builds on (not re-implemented here):** DKOSPLAT-83 (headless isolation flags), -84 (agent
stdin is `/dev/null`), -85 (model id from `modelUsage`) and -86 (thinking tokens, disjoint
rule). All four are merged into this branch. Also DKOSPLAT-87 (#531 with #537: the run's
tool-call reader `ClaudeIntegration.tool_calls(record, project_root) -> ToolLog`, `ToolCall`,
`Unmeasured`, `agents/shell_reads.py` and `tags/budgets.py` `score_run`), which `rereads_after`
is computed from, and #492 (the local implement gate's test fixes), both merged into this branch
too. Also spec 030 Stage 7 (T070–T074: the `dk.run.sync.v3` envelope and capability negotiation,
on `docs/030-spec-kit`, #505). **No two open PRs implement the same thing** (Philipp, 2026-10-05):
for DKOSPLAT-83…90 this feature imports or stacks, never re-creates. A copy that is truly
unavoidable carries a test asserting equality with the canonical source.

---

## Summary

Today a headless Claude run records only uncached input and output. Cache reads and cache writes
are dropped, though they are most of the input and most of the cost. Secondary-model calls
(WebFetch summarisation, compaction) are dropped too. As a result, a run's recorded input is one
to three orders of magnitude too small and its token counts do not reconcile with its cost. 0 of
the 418 headless records on hand carry cache counts. Nothing records when a context was compacted.

That leaves DKDEVOPS-418's question unanswerable: **does Context Mode cut the cost and context
of real DK work without making the work worse?** This feature answers it in two steps:

1. **The record tells the truth.** Cache reads, cache writes, compactions and an extension cohort
   stamp become first-class fields of `dk.run.v3`. Every existing wire (v1, v2, telemetry v1, the
   hosted result) stays byte-identical.
2. **Context Mode as an opt-in, then evidence.** *(Out of scope since 2026-10-06, Retarget: this
   step is the 3.6 feature's. The text is kept as its design input.)* Context Mode is a pinned, vendored opt-in for
   local headless Claude runs. It never touches `~/.claude` or the npm registry, never runs in a
   dispatched execution, and never runs two at once on one machine. A replay of about 10 recent
   dk-os tasks, run with and without it under forced compaction, then ends the pilot in a
   go / no-go / extend verdict.

## User Scenarios & Testing

### US-1: Honest input accounting (P1)

**As a** DK-OS or Rocksteady operator reading run records, **I want to** see each headless Claude
run's uncached input, cache reads, cache writes, output and thinking as separate counts that cover
every model the run called, **so that** cost and context size can be attributed and reconciled
against the run's recorded cost.

**Independent test:** the captured fixture envelopes yield the per-model sums, and those sums
reconcile with the envelope's total cost.

**Acceptance Scenarios:**

```gherkin
Scenario: secondary-model calls are counted
  Given the captured Claude Code 2.1.289 envelope "claude-envelope-2.1.289-sonnet-webfetch.json",
        whose `usage` is the Sonnet call alone and whose `modelUsage` adds a Haiku WebFetch call (189 in / 41 out)
  When it is parsed
  Then prompt = 195, cache_read = 43524, cache_write = 5982, completion = 213, thinking = 0
  And cost_actual_usd = 0.0337373, equal to the sum of every model's costUSD

Scenario: thinking stays disjoint, per model
  Given the Haiku fixture (outputTokens 45, thinkingTokens 26)
  When it is parsed
  Then completion = 19 and thinking = 26

Scenario: fallback to usage, and unknown stays unknown
  Given an envelope with no `modelUsage`, or a `modelUsage` entry missing an integer count
  When it is parsed
  Then the counts come from `usage` (cache_read from cache_read_input_tokens, cache_write from cache_creation_input_tokens)
  And the record says the fallback source was used
  And any count that cannot be read is null, never 0

Scenario: resumed sessions are labelled cumulative
  Given a run started with a resume token
  When it closes
  Then result.usage_basis = "session-cumulative"
  Given a run without a resume token
  Then result.usage_basis is absent
```

**Edge Cases:**
- A boolean where an integer count is expected is rejected as not-an-integer and is never coerced.
- A non-Claude agent leaves cache counts null, and that agent's other counts are unchanged.

### US-2: Compactions on the record (P1)

**As an** operator, **I want to** see every context compaction a run went through (when it
happened, whether it was auto or manual, and the tokens before and after it), **so that** I can
tell a run that compacted from one that did not, and a failed capture reads as *unknown*, never
as *none*.

**Independent test:** a replayed transcript fixture and a hook-event fixture produce the expected
`compactions[]`.

**Acceptance Scenarios:**

```gherkin
Scenario: completed compactions, not attempts
  Given a run whose transcript has two compaction boundaries after the run started,
        and three pre-compaction hook events, the first of which bailed
  When the run closes
  Then compactions has exactly 2 entries {at, trigger, tokens_before, tokens_after}
  And result.compaction = {attempts: 3, completed: 2, source: "transcript"}

Scenario: hooks only
  Given the hooks fired but the transcript cannot be read
  When the run closes
  Then each post-compaction session-start event yields an entry with its paired trigger and null token counts
  And result.compaction.source = "hooks"

Scenario: nothing observable
  Given no hook event and no readable transcript
  When the run closes
  Then compactions = null and the run transcript carries "compaction_capture_unavailable"
  And compactions is never []

Scenario: resume does not inherit history
  Given a resumed run whose transcript holds compactions from an earlier run
  Then only boundaries at or after this run's start are counted

Scenario: re-reads after a compaction (amendment X-2)
  Given a session log in which, at or after the run started, the run reads a.py (Read),
        b.py (`cat b.py` through Bash) and greps src/ (Grep, not a read) before a compact_boundary,
        and after it reads a.py (Read with a different offset), b.py (`sed -n '1,9p' b.py`) and c.py
  When the run closes
  Then that entry's rereads_after = 2
       (a.py and b.py; c.py was not read before; src/ was never read)
  And a file read twice after the boundary counts once, whatever the ranges
  And with two boundaries, each entry counts the distinct files read in [run start, that boundary]
      that are read again in [that boundary, run end]

Scenario: re-reads unknown vs none
  Given compactions recovered from hook events alone (the session log cannot be read),
        or a run whose tool-call reader raises Unmeasured
  Then every entry's rereads_after is null, never 0
  Given a readable session log with no file read before a boundary
  Then that entry's rereads_after = 0
```

**Edge Cases:**
- A malformed hook-event line is dropped with a transcript note and never crashes the run close.
- Checkout paths containing spaces still record compactions.
- A file counts once however many times, and over whatever ranges, it is read after the boundary.
- `Grep`, `Glob` and `Edit` are not reads; a `ctx_*` tool that names no file and a shell command
  the parser cannot classify are not counted either, so `rereads_after` is a lower bound.

### US-3: A versioned wire that cannot break a receiver (P1)

**As** DK-OS, **I want to** receive `dk.run.v3` only after my capabilities advertise it, while
every other destination keeps receiving v1 or v2 exactly as today, **so that** no receiver breaks
because the record grew.

**Independent test:** the v1/v2 byte-identity test passes, and so does the existing DK-OS
run-sync fixture.

**Acceptance Scenarios:**

```gherkin
Scenario: old wires do not grow
  Given any ledger record carrying the new fields
  When it is projected for v1 or v2, scrubbed for telemetry v1, or embedded in the hosted result
  Then each output is byte-identical (canonical bytes) to the same projection of the record without the new fields
  And the pinned DK-OS run-sync fixture still validates

Scenario: old records project to v3
  Given a record made before this change
  When it is projected for v3
  Then it validates against dk.run.v3 with cache_read/cache_write null, compactions null,
       extensions [] and agent_profile null

Scenario: frozen pins and generated schemas
  Given the frozen-schema check
  Then it exits 0, its pin list is unchanged, and dk.run.v3 is not in it
  Given the schema drift check
  Then it reports no drift, and the dk.run.v3 schema file is generated from the v3 projection
```

**Edge Cases:**
- An invalid v3 projection is refused before it can be queued for sync.
- A destination whose binding recorded v2 keeps receiving v2, even after the local dkify can produce v3.

### US-4: Context Mode as a safe opt-in (P2) — out of scope

> **Out of scope since 2026-10-06 (Retarget): moot on 3.0.** Its argv, per-run settings, `mcp.json`, dispatched-off rule and `/tmp` serialization are
> properties of the 3.0 headless `claude -p` worker, which no pilot now uses. The pin and
> integrity, the no-scripts bootstrap and the isolation findings move to the 3.6 feature as design
> input, with SC-004's differential snapshot method. Kept below as that input.

**As a** developer on a dkify project, **I want to** set `claude.context_mode: true` and have my
local headless Claude runs use a pinned, vendored Context Mode, **so that** I can use it without
it writing into my personal Claude setup, reaching the npm registry, colliding with another run,
or going unrecorded.

**Independent test:** a live opt-in run leaves `~/.claude` unchanged (differentially, see SC-004)
and is stamped `context-mode@1.0.169`.

**Acceptance Scenarios:**

```gherkin
Scenario: the verified invocation
  Given claude.context_mode: true and a bootstrapped runtime
  When a local headless Claude run starts
  Then it runs with project/local setting sources only, a strict per-run MCP config holding the project's
       servers plus "plugin_context-mode_context-mode", a per-run settings file, the Context Mode
       self-upgrade tool disallowed, and stdin /dev/null
  And the record's extensions is [{"name":"context-mode","version":"1.0.169","patch_sha":null}]

Scenario: personal setup untouched
  Given that run
  Then ~/.claude/settings.json, ~/.claude/plugins/, ~/.claude/CLAUDE.md and ~/.npm/ are byte-identical before and after
  And ~/.claude/context-mode/ does not exist

Scenario: one at a time, machine-wide
  Given two Context Mode runs started at once from two projects
  Then the second waits, its transcript records "context_mode_wait" naming the holder's run id and pid,
       and the two agent processes never overlap
  Given the wait outlasts the waiter's timeout
  Then the waiter closes as outcome "timeout" with reason "context-mode-lock", naming the holder

Scenario: never in a dispatched execution
  Given claude.context_mode: true and a dispatched execution (hosted runner or local execution server)
  Then Context Mode is off for that run and the transcript records "context_mode_off" with the reason
  Given an explicit Context Mode request with a dispatched execution
  Then the run is refused

Scenario: refused before any agent starts
  Given the runtime is not bootstrapped, its marker does not match the current Node ABI,
        or Node ignores the proxy neutraliser
  When a Context Mode run is built
  Then it is refused before any agent starts, naming the remedy "dkify agents context-mode bootstrap"
  Given the project's Claude settings declare any permission "ask" rule
  Then it is refused, naming the file and the rules

Scenario: requested but not loaded
  Given Context Mode was requested but left no session state for the run
  Then extensions = [], result.context_mode = {requested: true, loaded: false},
       the transcript records "context_mode_not_loaded", and a warning is printed on stderr
  And the run's own outcome stands

Scenario: other agents refuse, never ignore
  Given a non-Claude agent and a Context Mode request
  Then the run is refused
```

**Edge Cases:**
- `agents plan` with Context Mode on shows the exact Context Mode invocation, or the refusal and its remedy.
- `routing preview` and `agents conformance` never require the Context Mode runtime.
- A killed Context Mode run must not stop the next one from starting (see Assumption A-8).
- A lock file another OS user owns is a loud refusal, never a skip.

### US-5: The pilot proves or disproves value (P2) — out of scope

> **Out of scope since 2026-10-06 (Retarget): moved to the 3.6 feature.** The forced-compaction replay and the go / no-go evidence are the 3.6 feature's. Its
> decision rule (`contracts/replay-report.md`) is carried over as text, because 3.6 has no
> `compare_results`.

**As** Philipp, the decider for DKDEVOPS-418, **I want** a replay report over about 10 recent
dk-os tasks, each run with and without Context Mode under forced compaction, giving quality,
cost, context, compactions and wall time side by side with **no combined score**, **so that** I
can decide to adopt, reject or extend.

**Independent test:** the harness produces the case matrix and the `dk.routing-comparison.v1`
report.

**Acceptance Scenarios:**

```gherkin
Scenario: replaying real work
  Given the dk-os ledgers
  When the replay harness runs
  Then it selects the most recent Claude dk-implement runs that finished done with a commit
  And replays each from that commit's parent in a fresh worktree, with the record's own feature, task and model alias
  And runs both arms one after the other under the same forced-compaction settings
  And judges both arms with the same reviewer with Context Mode off
  And writes the case matrix and the dk.routing-comparison.v1 report

Scenario: unrunnable cases are replaced, not counted
  Given a case whose baseline arm does not pass
  Then it is listed as unrunnable in the report and excluded from the compared matrix
  And the next candidate is drawn
  And this continues until 10 cases are exercised, the candidates run out, or total spend reaches the
      per-feature SPEND cap ($50), and the harness says which of the three stopped it

Scenario: no egress, and the dkify under test
  Given a replay starts
  Then telemetry is disabled and no worktree has a sync binding, so no replay row can reach DK-OS
  And the replay runs the dkify under test (editable), without editing the dk-os pin
```

**Edge Cases:**
- A base commit that cannot be checked out makes the case `unrunnable`, not `error`.
- Fewer than 10 exercised cases gives *extend*, naming that condition.

### US-6: The 3.5 line knows why it has none of this (P3) — out of scope

> **Out of scope since 2026-10-06 (Retarget): moved to the 3.6 feature.** Its spec starts from this story's Workaround/Needs text: a 3.x capture point feeding a run
> seam, and `dk.run.sync.v3` there.

**As** the 3.5 port, **I want** dkify `main` to record that the headless Claude worker does not
exist on 3.5, in the port spec's own blocker convention, **so that** the gap is scheduled rather
than forgotten.

**Independent test:** the blocker entry `DKDEVOPS-418-B001` exists in
`.dk/specs/001-dkv3-port/memory/blockers.md` on dkify `main`.

```gherkin
Scenario: the 3.5 blocker
  Given the 001-dkv3-port spec has landed on main
  Then its blockers file holds "DKDEVOPS-418-B001 — the headless Claude worker does not exist on 3.5"
       with Workaround, Status (Active), Affects and Needs
```

## Requirements

### Functional Requirements

**Accounting (US-1)**

- **FR-001**: A headless Claude run's record MUST carry uncached input, cache-read input,
  cache-write input, output (excluding thinking) and thinking as separate counts.
- **FR-002**: When every per-model entry in the envelope has integer counts, those counts MUST be
  the sum over every model the run called, with the thinking-disjoint rule applied per model.
  Otherwise they MUST fall back to the main-model summary, and the record MUST state which source
  was used, as `result.usage_source` = `"modelUsage"` or `"usage"` (Clarification Q5).
- **FR-003**: A count that cannot be read MUST be recorded as null, never 0. A non-integer, a
  boolean included, MUST NOT pass as a count.
- **FR-004**: A run started from a resume token MUST be labelled `session-cumulative`. A run
  without one MUST carry no label.
- **FR-005**: A run's context size MUST be derivable as uncached + cache read + cache write,
  null when uncached is null. It MUST NOT be stored as a field.
- **FR-006**: The dk-auto parent run MUST roll up all five counts from its children under the
  existing rollup rule. Its `compactions` MUST be null and its `extensions` MUST be the union of
  its children's.
- **FR-007**: OTLP run spans MUST report input tokens cache-inclusive (per the GenAI semantic
  conventions) and MUST add cache-read, cache-creation, compaction-count and extension
  attributes. An absent value is omitted. The span contract document MUST be updated in the same
  change and MUST state that the sink is dormant.

**Compactions (US-2)**

- **FR-008**: Every headless Claude run, with Context Mode on or off and whatever the target
  repo's scaffold state, MUST record compaction hook events through a per-run settings file.
  These recorders MUST NOT be added to any settings file that a scaffolded project's interactive
  sessions load.
- **FR-009**: The recorder MUST always exit 0, MUST NOT depend on dkify being importable, and MUST
  keep only the event name, trigger/source, session id, transcript path and its own timestamp.
  Compaction instructions MUST be dropped at the source.
- **FR-010**: `compactions[]` MUST list only completed compactions at or after the run's start,
  from the transcript when it is readable and from the hook events otherwise. Attempts and
  completions MUST be counted separately under `result.compaction` with their source.
- **FR-011**: With no hook event and no readable transcript, `compactions` MUST be null and the
  transcript MUST carry `compaction_capture_unavailable`.
- **FR-012**: Each entry MUST carry `rereads_after`: the number of distinct files read in
  [run start, boundary] that are read again in [boundary, run end] (amendment X-2, as re-sourced
  on 2026-10-05). The calls MUST come from DKOSPLAT-87's reader,
  `integration_for(run.agent).tool_calls(record, project_root)`. For a boundary at time B
  (that `compact_boundary` line's `timestamp`), "before" is
  `tool_calls({**record, "ended_at": B})` and "after" is `tool_calls({**record, "started_at": B})`,
  so the reader's own window, main-conversation and `--resume` rules apply unchanged. **A file read**
  MUST be exactly what `score_run` counts in `files_read`: a `ToolCall.read` path, a `shell_reads`
  path or a `shell_partial` path. Both MUST get that set from one shared helper beside `ToolLog`,
  so they cannot disagree. So `Grep`, `Glob` and `Edit` are not reads, while `cat`, `sed -n` and
  `head` through `Bash` are. Spans are ignored: a file read again after a compaction is a re-read
  whatever its range. This feature MUST NOT add a `tool_use` parser of its own (Clarification Q3,
  superseded). `rereads_after` MUST be null when the entry came from hook events alone, when the
  session log cannot be read, or when `tool_calls` raises `Unmeasured`. It MUST be 0 when a readable
  log shows no re-read.
- **FR-013**: Only integer counts MAY leave the compaction reader. No path, file content or tool
  output may be stored on the record, in transcript events or on the wire.
- **FR-014**: The hook-event parser MUST validate every value (trigger ∈ {auto, manual}, integers
  ≥ 0, a timezone-aware timestamp). It MUST drop a malformed line with a transcript note, and it
  MUST NOT crash the run close or write an unvalidated value. Every hook command and path MUST
  survive spaces.

**Wire (US-3)**

- **FR-015**: dkify MUST define `dk.run.v3` as `dk.run.v2` plus the five-key `tokens`,
  `compactions`, `extensions` and `agent_profile`, exactly per the canonical contract and its
  binding encoding in the brief (amendment X-2 included: `rereads_after` is optional within an
  entry). `compactions`, `extensions` and `agent_profile` are required at the top level.
- **FR-016**: The v1 and v2 run projections, the telemetry v1 scrub and the hosted execution
  result MUST stay byte-identical for any record, whether or not it carries the new fields. The
  test proving this MUST be written first (red), in the same change that adds the new token fields.
- **FR-017**: A record made before this feature MUST project to a valid `dk.run.v3` with null
  cache counts, null compactions, empty extensions and null agent profile.
- **FR-018**: `schemas/dk.run.v3.json` MUST be generated from the v3 projection and drift-gated.
  The ledger record schema MUST be regenerated additively in the same change as the record
  fields. The frozen pin list MUST stay unchanged. `dk.run.v3` joins it only after DK-OS pins it.
- **FR-019**: Every v3 projection MUST pass schema validation before it can be queued.
- **FR-020**: This feature MUST NOT implement the `dk.run.sync.v3` envelope, its export, its
  capability negotiation or the v3 enqueue (spec 030 S7). It MUST instead amend #505's contract,
  in a single follow-up commit, so that the envelope's `run` is `dk.run.v3`.
- **FR-021**: `extensions` MUST be `[]` when no extension loaded. `agent_profile` MUST be null for
  every record a dkify adapter makes.

**Context Mode opt-in (US-4) — out of scope since 2026-10-06 (Retarget): moot on 3.0**

- **FR-022** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: A project config key `claude.context_mode` (boolean, default false) MUST opt local
  headless Claude runs into Context Mode. It MUST be documented beside `claude.context_file` as
  "local headless runs only; forced off for dispatched executions".
- **FR-023** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: Agent capabilities MUST declare Context Mode support, and only Claude declares it.
  Any other agent MUST refuse a Context Mode request, and conformance MUST check that refusal.
- **FR-024** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: A run inside a dispatched execution MUST have Context Mode forced off with the
  reason recorded (`context_mode_off`). An explicit request in that setting MUST be refused. An
  explicit request is a caller passing `context_mode=True` to `build()`; the
  `claude.context_mode` config value is never explicit (Clarification Q5). A
  code mechanism enforces this, not documentation.
- **FR-025** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: Context Mode MUST be exactly `context-mode` 1.0.169 with the brief's integrity
  digest, installed from a lock file that ships with dkify. dkify MUST NOT ship the ELv2 package
  itself: the user's bootstrap downloads it. Changing the pin is its own change.
- **FR-026** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: `dkify agents context-mode bootstrap [--check]` MUST install the runtime without
  running package scripts, except for rebuilding the one native module. It MUST then probe that
  module and that Node honours the proxy neutraliser, and write a marker identifying version, lock
  digest, node path, node version, ABI and platform. This command is the remedy every refusal names.
- **FR-027** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: A Context Mode run MUST be refused before any agent starts if the runtime is
  missing, its marker does not match the current Node, or the proxy probe fails.
- **FR-028** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: A Context Mode run MUST be refused, naming the file and the rules, when the
  project's `.claude/settings.json` or `.claude/settings.local.json` declares any permission
  `ask` rule.
- **FR-029** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: A Context Mode run MUST use the verified invocation (brief P-7). Its MCP server and
  hooks MUST carry their own config directory and the proxy neutraliser. These MUST NOT appear in
  the agent's own environment. Every vendored hook MUST be rewritten, never used raw, and the
  vendored package's start script MUST NOT be used.
- **FR-030** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: A Context Mode run MUST NOT change any path under `~/.claude` or `~/.npm` that the
  same task with Context Mode off does not also change. `~/.claude/context-mode/` MUST never exist.
- **FR-031** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: Context Mode runs MUST be serialized machine-wide. A waiter MUST record who holds
  the lock (`context_mode_wait`, with run id and pid). Waiting MUST NOT consume the agent's wall
  timeout. A wait past the run's timeout MUST close it as `timeout` with reason
  `context-mode-lock`. That record carries `extensions = []`,
  `result.context_mode = {requested: true, loaded: false}` and `compactions = null` (with
  `compaction_capture_unavailable`), but no `context_mode_not_loaded` event and no not-loaded
  warning, because the agent never started (Clarification Q4).
- **FR-032** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: `extensions` MUST be stamped only on proof of load. Without that proof, the run
  MUST record `context_mode.loaded: false`, the `context_mode_not_loaded` event and a stderr
  warning, and the run's outcome stands.
- **FR-033** *(out of scope 2026-10-06, Retarget: moot on 3.0)*: Context Mode session state and config for a run MUST live under that run's
  gitignored directory, and nothing from them may be projected.

**Pilot (US-5) — out of scope since 2026-10-06 (Retarget): moved to the 3.6 feature**

- **FR-034** *(out of scope 2026-10-06, Retarget: moved to the 3.6 feature)*: A repo-only replay script MUST select the most recent qualifying dk-os
  `dk-implement` runs from ledger paths and a checkout given as arguments, with no paths baked
  in. It MUST replay each case in both arms as US-5 describes, with the arm set through the
  throwaway worktree's config.
- **FR-035** *(out of scope 2026-10-06, Retarget: moved to the 3.6 feature)*: Each case's outcome MUST map from the task status and the review verdict per the
  brief's table (pass / partial / fail / error / unrunnable). Unrunnable cases MUST be reported
  separately and excluded from the comparison. The baseline (`off`) arm runs first. A baseline
  that is anything but `pass` (`partial`, `fail`, `error` or `unrunnable`) makes the case
  `unrunnable`, with the baseline outcome as its reason, and the candidate arm is not run
  (Clarification Q1).
- **FR-036** *(out of scope 2026-10-06, Retarget: moved to the 3.6 feature)*: The verdict MUST be the existing routing comparison with baseline `off`, candidate
  `context-mode` and a minimum of 10 cases. That is go if eligible, no-go if any case newly
  fails, and extend otherwise, naming the failed condition. No new thresholds.
- **FR-037** *(out of scope 2026-10-06, Retarget: moved to the 3.6 feature)*: The report MUST give each metric per arm in its own column: passes out of exercised
  cases, total and median cost, median peak per-call context, compactions per run, bailed attempts,
  median `rereads_after` per compaction (reported, never gated on; it is a lower bound, and possibly
  a lower one for the Context Mode arm, whose `ctx_*` reads name no file), and wall time. It MUST print verbatim "These metrics are
  reported independently. No overall score is calculated." It MUST include "What this pilot does
  not say" and "What would make this verdict wrong" sections, the latter naming at least
  nondeterminism at N=10 and the one-repo sample.
- **FR-038** *(out of scope 2026-10-06, Retarget: moved to the 3.6 feature)*: The replay MUST stay within SPEND: per-run budget `usd_per_run`, halting at
  `usd_per_feature`. Σ is the `cost_actual_usd` of every agent invocation the harness makes: both
  arms, both reviews, and the arms of cases later found unrunnable. A null cost counts as
  `usd_per_run`. Σ is checked before each invocation, and the harness halts once
  Σ ≥ `usd_per_feature`; the overshoot is bounded by one invocation's budget (Clarification Q2).
  It MUST NOT egress, and it MUST run the dkify under test without editing the
  dk-os pin. Committed evidence MUST contain no paths.

**3.5 (US-6, out of scope: moved to the 3.6 feature) and process**

- **FR-039** *(out of scope 2026-10-06, Retarget: moved to the 3.6 feature)*: Once the 001-dkv3-port spec is on `main`, its blockers file MUST gain
  `DKDEVOPS-418-B001` with the brief's Workaround / Status / Affects / Needs text.
- **FR-040** *(amended 2026-10-06, Retarget)*: Delivery MUST be **one PR** from
  `feat/dkdevops-418-context-mode-pilot` to `release/3.0`, titled `[DKDEVOPS-418] feat(run):
  dk.run.v3 — cache, compaction and extension accounting on every headless Claude run`, carrying
  the record (US-1–US-3), FR-042 and FR-043. The top of its body MUST state that it includes
  #525–#528, #492 and #531/#537 until they merge. PR-A (the #505 amendment, `f9dcd680`) has
  landed. PR-C, PR-D and PR-E do not exist. The merge order, attribution, the `498e736736`
  cherry-pick (without `-x`), the release-ledger entry, the note on #526 and the human-merge rule
  MUST apply. The Plane items are operator-only. These are guidelines verified by the PR
  checklist, and the plan says so.
- **FR-041**: Every new check MUST ship with a planted violation it is shown to block: v2 byte
  identity, compaction attempts, distinct re-reads, the golden-vector bytes (FR-042) and the
  orphan-key check once the opt-in is removed (FR-043). The hook-prefix and dispatched-off
  violations were US-4's and are out of scope since 2026-10-06 (Retarget).

**Retarget additions (2026-10-06, from the binding brief)**

- **FR-042**: dkify MUST record `dk.run.v3` golden vectors under `fixtures/contracts/`, following
  `fixtures/contracts/dkos-run-sync/`: a pre-v3 record projected to v3; a Claude record carrying
  every new field, with `compactions[].rereads_after` both an integer and `null`; a non-Claude
  record with `null` cache counts; an observed-none record (`compactions: []`); and invalid cases
  the v3 schema MUST reject. Each valid vector MUST store its RFC 8785 bytes and digest, and a
  test MUST fail when the projection's bytes stop matching. It is recorded once in dkify; DK-OS
  and Rocksteady vendor it.
- **FR-043**: The inert opt-in MUST be removed through a gated task, never a hand revert: the
  `claude.context_mode` config key, its orphan-key exemption, `InvocationSpec.context_mode`,
  `Capabilities.context_mode` (and Claude's `True`), the `supports()` check, the
  `docs/tech/agents.md` section and their tests. Afterwards no `context_mode` symbol remains in
  `src/`. A setting that is accepted and ignored is worse than one that does not exist.

### Key Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| Run record (`dk.run.v3`) | One headless invocation, as projected for a v3 receiver | v2 fields; `tokens{prompt, completion, thinking, cache_read, cache_write}`; `compactions`; `extensions`; `agent_profile` |
| Compaction | One completed context compaction within the run | `at`, `trigger` (auto/manual), `tokens_before`, `tokens_after`, `rereads_after` |
| Compaction capture summary | How the compactions were observed | `attempts`, `completed`, `source` (transcript/hooks) |
| Extension stamp | The cohort a run ran under; on 3.0 dkify loads no extension, so it writes `[]` | `name`, `version`, `patch_sha` |
| Context Mode runtime *(out of scope: US-4)* | The user-bootstrapped, pinned install | version, lock digest, node path/version/ABI, platform (marker) |
| Replay case *(out of scope: US-5)* | One historical task replayed in two arms | case id, arm (`off`/`context-mode`), outcome, cost, latency, retries, plus reported-only context, compaction and wall-time columns |
| Pilot report *(out of scope: US-5)* | The go / no-go / extend evidence | exercised vs unrunnable counts, per-arm metrics, `eligible` and why, stop reason |

## Success Criteria

- **SC-001 (accounting completeness)**: Baseline: 0 of 418 headless Claude records carry cache
  counts. Target: 100% of new headless Claude records with a parsable envelope carry integer
  cache-read and cache-write counts. The fixture sums reconcile, and the summed per-model costs
  equal the total cost within ±1e-9.
- **SC-002 (compaction fidelity)** *(rescoped 2026-10-06, Retarget: the fixture and live single-run half is kept, proven by T015 and T018; the replay half moved to the 3.6 feature)*: In the replay, every completed compaction appears with
  `tokens_before` equal to the transcript's pre-compaction count. Bailed attempts are counted as
  attempts and never as compactions. At least one compaction is captured per arm. If none is,
  capture is unproven and SC-002 fails.
- **SC-003 (wire safety)**: v1/v2 projections are byte-identical with or without the new fields.
  The DK-OS run-sync fixture validates, the frozen-schema check exits 0 with its pins unchanged,
  and the schema drift check reports none.
- **SC-004 (isolation, measured differentially)** *(out of scope 2026-10-06, Retarget: moot on 3.0; the method moves to the 3.6 feature)*: A Context Mode run changes no path under
  `~/.claude` or `~/.npm` that the same task with Context Mode off does not also change, and
  `~/.claude/context-mode/` never exists. The hooks and server carry the proxy neutraliser: this
  is asserted statically on the generated files and confirmed in a live run.
- **SC-005 (pilot value; the rule is fixed before the data exists)** *(out of scope 2026-10-06, Retarget: moved to the 3.6 feature)*: The report gives every
  metric per arm, with no combined score. **Go:** the routing comparison is eligible for `off` →
  `context-mode` at min 10 cases. That is quality parity, total cost strictly lower, latency
  within 1.1× and no more retries. **No-go:** any newly failing case, a `partial` included.
  **Extend:** anything else, with the failed condition named. Decider: Philipp, recorded on
  DKDEVOPS-418 (default due 2026-10-11).
- **SC-006 (green)**: The full test suite, the wheel-mode suite, the `[FROZN]`, `[NOHRN]` and
  `[NOLOG]` tag checks and CI's secret-shape hygiene job all pass on the one PR's head. On this
  machine the full suite runs with at most 3 xdist workers (`PYTEST_XDIST_AUTO_NUM_WORKERS=3`).
- **SC-007 (12-month state)** *(out of scope 2026-10-06, Retarget: moved to the 3.6 feature)*: USD cost per verified task, split by extension cohort, can be
  computed for every headless Claude run DK-OS ingests. The pilot sets the first baseline.
  Provisional target: the context-mode cohort is at most 0.8× the baseline cohort at an equal
  pass rate, or the opt-in is retired. Confirmer: Philipp.

## Out of Scope

**Since 2026-10-06 (brief "Retarget", decided by Philipp, D044):**

- **US-4, Context Mode as a safe opt-in, and FR-022–FR-033 and SC-4: moot on 3.0.** They describe
  the 3.0 headless `claude -p` worker, which no pilot now uses. The pin and integrity, the
  no-scripts bootstrap and the isolation findings move to the 3.6 feature as design input.
  `contracts/context-mode-runtime.md` is kept as that input. The two parts that landed ahead of a
  reader (`claude.context_mode`, the capability flag) are removed by FR-043.
- **US-5, the pilot, and FR-034–FR-038, SC-5 and SC-7: moved to the 3.6 feature.**
  `contracts/replay-report.md` is kept as design input; its decision rule carries over as text.
- **US-6, the 3.5 blocker record, and FR-039: moved to the 3.6 feature.**
- **SC-002's replay half: moved to the 3.6 feature.** The fixture and live single-run half stays.
- **PR-C, PR-D and PR-E: they do not exist.** Delivery is one PR (FR-040).
- **`schemas/dk.run.sync.v3.json`, the third part of R0: an external dependency** owned by spec
  030 S7 (T070/T071). It consumes this feature's `_WIRE[3]`.
- The Plane sub-items: "Hosted Context Mode: licence ruling + E2B template" moves to the 3.6
  feature; "CTXBG/REREAD read `tool_call` events the ledger never writes" is resolved by
  DKOSPLAT-87 (#531/#537), which this branch stacks.

**Since the start:**

- The `dk.run.sync.v3` envelope, its feature section and its negotiation (spec 030 S7, T070–T074),
  and DK-OS's consumer half (vendoring, advertising, storage, dashboards and alerts: the dk-os
  brief). Rocksteady populating `agent_profile` (the rocksteady brief).
- `dk.execution.result.v3` and any hosted Context Mode. A DKDEVOPS-418 follow-up, opened only on
  a go verdict, needs a licence ruling and a template.
- Re-implementing DKOSPLAT-83, -84, -85 or -86.
- Context Mode for non-Claude agents. It is refused, never ignored.
- `CTXBG`/`REREAD` scoring. It is excluded from the pilot comparison and inert for headless runs,
  and tracked as a follow-up.
- Changing the pre-existing `None → 0` dk-auto token rollup (tracked as a follow-up).
- A per-model token breakdown on the wire.
- Enabling Context Mode by default. A go verdict means "adopt for local opt-in" only.
- Multi-user machines (see A-5).

## Assumptions

- **A-1**: Per-model sums are authoritative, and each model's output includes its thinking the
  same way the summary does (85's Haiku fixture agrees, 45/26). If a fixture disagrees, the sum is
  kept and the delta recorded.
- **A-2**: On Claude Code 2.1.289, the pre-compaction and post-compaction session-start hooks fire
  in headless mode, and the transcript writes a compaction boundary with trigger and pre/post
  tokens on success only. The live test re-asserts this, so a newer CLI that changes it fails the
  test instead of silently.
- **A-3** *(out of scope 2026-10-06, Retarget: US-4, moot on 3.0)*: The Context Mode server needs only Node built-ins plus one native SQLite module. A
  locked install plus a rebuild of that module is therefore a complete runtime.
- **A-4**: The DKOSPLAT-83…87 symbols in this tree are final, and so is #492. They were merged in
  from their PRs (#525–#528, #531/#537, #492) before reaching `release/3.0`, and the
  implementation reads them from the code, not from the brief. Where this feature needs what
  one of them already does (DKOSPLAT-87's session-log lookup and tool-call reader, DKOSPLAT-86's
  output/thinking split), it imports or factors out the existing code. It never writes a second
  copy.
- **A-5** *(out of scope 2026-10-06, Retarget: US-4, moot on 3.0)*: `/tmp` is the only machine-wide collision point on a single-user machine.
  Serialization is therefore sufficient there. A lock owned by another user is a loud refusal.
- **A-6** *(out of scope 2026-10-06, Retarget: US-5, moved to the 3.6 feature)*: The dk-os ledgers hold enough candidates (36 + 15 qualifying runs), and twenty arms
  plus twenty reviews fit the $50 per-feature cap. The harness halts and reports if they do not.
- **A-7**: No live consumer reads dkify OTLP spans (the sink is off by default and gated
  upstream), so realigning input tokens to the cache-inclusive meaning breaks no dashboard.
- **A-8** *(out of scope 2026-10-06, Retarget: US-4, moot on 3.0)*: Whether a stale Context Mode "server running" marker survives a killed run is **open**.
  The live crash test decides it. A failure is a blocker on DKDEVOPS-418 with the marker path,
  never a workaround that deletes `/tmp` files.
- **A-9**: Context size on a multi-call run is total input volume, which is what cost tracks. It
  is not peak occupancy. Peak per-call context is a harness-computed pilot metric, not a wire field.
- **A-10**: Spec 030 and #505 live on `docs/030-spec-kit`, not in this tree. Their contract
  amendment (FR-020) is a commit on that branch.

## Clarifications

*`/dk-clarify` records this feature's current sessions here. Link source features as references; never copy their Q&A as this feature's answers.*

### Session 2026-10-05 — 017-run-v3-context-mode — 2026-10-05T13-18-42Z-dk-clarify-c857d0fff37d

Mode: `dkify auto`. Every answer below is an **autonomous assumption**, not a user answer: each
picks the recommended option, stays inside the brief, and can be reversed by editing the named
requirement. Where the brief already settles a point, it is cited, and the clarification only
carries the brief's text into the spec.

- *(Out of scope 2026-10-06, Retarget: answers a US-5 question; kept as the 3.6 feature's design input.)*
  **Q1 (Edge cases, pilot): In which order do a case's arms run, and what does "a baseline arm that
  does not pass" cover?**
  Options: (A) baseline first; any non-`pass` baseline (`partial`, `fail`, `error`, `unrunnable`)
  makes the case `unrunnable` and the candidate arm is skipped; (B) run both arms always, then
  classify, which doubles spend on cases that can never count; (C) treat only `fail`/`error` as
  not passing, which leaves baseline-`partial` cases in the matrix, where `compare_results`'
  parity (every case passing in both arms) makes the whole pilot ineligible.
  **Answer: A.** Source: autonomous assumption. Rationale: brief Acceptance 21 and SC-5 require
  every compared case to pass in both arms, so a non-passing baseline can never be compared, and
  skipping its candidate arm saves SPEND for the next candidate. Updated: FR-035.
- *(Out of scope 2026-10-06, Retarget: answers a US-5 question; kept as the 3.6 feature's design input.)*
  **Q2 (Constraints, SPEND): What does Σ cost include, and when is the cap checked?**
  Options: (A) every agent invocation's `cost_actual_usd` (arms, reviews, abandoned baselines),
  a null cost counted at `usd_per_run`, checked before each invocation, halting at
  Σ ≥ `usd_per_feature`; (B) only the compared arms' cost, which lets reviews and replaced cases
  spend past the cap unseen; (C) refuse to start an invocation unless Σ + `usd_per_run` ≤ cap,
  which is a new threshold the brief rules out ("No new number", row 30).
  **Answer: A.** Source: autonomous assumption. Rationale: the cap is about real money, so all
  spend counts. Counting an unknown cost at its ceiling keeps it `[LOUD]` rather than free, and the
  halt rule stays exactly the brief's. Updated: FR-038.
- **Q3 (Domain, `rereads_after`): Which tool-call field is "the path", and what happens to calls
  without one?**
  Options: (A) `input.file_path` or `input.path` when it is a string, otherwise skipped (so a
  `Grep`/`Glob` with no `path`, and every `Glob` `pattern`, contribute nothing), compared as
  written; (B) also count patterns and the implicit cwd, which turns globs into fake paths;
  (C) normalise paths to absolute, which the brief does not ask for and which needs the run's cwd
  inside the reader.
  **Answer: A.** Source: autonomous assumption, carrying brief amendment X-2 ("Source, for
  Claude") into the spec. Rationale: X-2 is binding, and Acceptance 8a's `src/` is a `Grep` `path`.
  Updated: FR-012.
  **Superseded 2026-10-05** by the binding brief (commit `bd264360`, Philipp's rule: no two open
  PRs implement the same thing). There is no private path reader to configure any more. A file
  read is what DKOSPLAT-87's `score_run` counts in `files_read` (a read-tool path, or a plain
  shell read resolved against the call's `cwd` by `shell_reads`), through the one helper both
  use. `Grep`/`Glob`/`Edit` are not reads, and Acceptance 8a's `src/` is a `Grep` that is never
  counted. Updated: FR-012, Acceptance 8a/8b.
- *(Out of scope 2026-10-06, Retarget: answers a US-4 question; kept as the 3.6 feature's design input.)*
  **Q4 (Failure handling, US-4): What does a run closed by the Context Mode lock timeout record?**
  Options: (A) `extensions = []`, `result.context_mode = {requested: true, loaded: false}`,
  `compactions = null` with `compaction_capture_unavailable`, and no `context_mode_not_loaded`
  event or warning; (B) emit `context_mode_not_loaded` and its warning as well, which would show a
  lock wait as a Context Mode load failure; (C) write no run record, which hides a timeout.
  **Answer: A.** Source: autonomous assumption. Rationale: every field stays truthful (unknown is
  null, nothing loaded is `[]`), and the `context-mode-lock` timeout reason already names the
  cause. `context_mode_not_loaded` keeps meaning "the agent ran and Context Mode did not load".
  Updated: FR-031.
- **Q5 (Terminology): What is an "explicit" Context Mode request, and where does the record name
  its accounting source?**
  Options: (A) explicit means a caller passing `context_mode=True` to `build()` (config is never
  explicit, `None` means "read config"), and the source is `result.usage_source` =
  `"modelUsage" | "usage"`; (B) treat a committed `claude.context_mode: true` as explicit too,
  which would refuse every dispatched run in a repo that opted in, the opposite of brief row 16.
  **Answer: A.** Source: autonomous assumption, carrying brief rows 5 and 16 into the spec.
  Rationale: the brief already names both. Updated: FR-002, FR-024.
  *(Since 2026-10-06 the FR-024 half is out of scope with US-4; the `usage_source` half stands.)*
