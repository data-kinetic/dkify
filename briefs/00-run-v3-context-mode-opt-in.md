# Record cache, compaction and extension cohort on every headless Claude run (`dk.run.v3`), and pilot Context Mode as a serialized, isolated opt-in

> A `dk.auto`-ready brief, aligned with how DK work actually lands. It is self-contained: every
> constraint `/dk-auto` needs is inline below. Produced by `nk.auto` (Phases 2, 2b, 3, 4 and 5) on
> 2026-10-05, and pre-flighted against all five personas (verdict:
> `briefs/00-run-v3-context-mode-opt-in.preflight.json`).

| | |
|---|---|
| **Slug** | `run-v3-context-mode-opt-in` |
| **Repo** | `data-kinetic/dkify` |
| **Line** | `release/3.0`, the line DK-OS pins (`a035f2d9`, 3.0.0rc3). Branch `feat/dkdevops-418-context-mode-pilot`, cut from `origin/release/3.0` at `d61991a` (3.0.0rc4 in `pyproject.toml`). |
| **Spec branch** | Keep the spec on the current branch: `/dk-specify` passes `--no-branch` to `create-new-feature.sh`. Every artifact and commit lands on `feat/dkdevops-418-context-mode-pilot`, the branch the PR opens from. |
| **Parent ticket** | Plane **DKDEVOPS-418** |
| **Owns** | the canonical `dk.run.v3` run-record contract. The dk-os and rocksteady briefs share it verbatim and consume it. |
| **Builds on** | DKOSPLAT-83, -84, -85 and -86 (in flight, not re-implemented here), spec 030 Stage 7 (T070–T074, the `dk.run.sync.v3` envelope and negotiation), and #505 (the 030 spec kit) |
| **Stacked on** | #525 (DKOSPLAT-83), #527 (-84), #528 (-85) and #526 (-86), merged into this branch as merge commits on 2026-10-05 because none had reached `release/3.0`; then #492 (the local implement gate's test fixes; without it every gated task fails 5 unrelated tests) and #537 with #531 (DKOSPLAT-87, the tool-call reader `rereads_after` is computed from). The rows marked **(in flight)** below are therefore real symbols in this tree: read them from the code, not from this brief. The two conflicts between those PRs (`.dk/memory/lessons.md`, and `headless_invoke`'s `ArgvSpec(env=…, metadata=…)`) were resolved by keeping both sides. |
| **Amended** | 2026-10-05, contract amendment **X-2** (agreed with the dk-os brief): `compactions[].rereads_after`. See "Contract amendment X-2" under the canonical contract. |
| **Retargeted** | 2026-10-06, **Philipp's decision**: the dkify Context Mode pilot lane moves to dkify 3.6. This brief now delivers the run record and its contract only. See "Retarget (2026-10-06)" below, which overrides every conflicting line in this brief. |

---

## Retarget (2026-10-06; decided by Philipp; binding, and overrides any conflicting line below)

**What changed.** dk-os `main` adopted dkify 3.6 on 2026-10-05/06, so its gates now live in
`.dk/config.toml`, which a 3.0 CLI cannot read. dkify 3.6 (`main`, 3.6.4) has no headless worker:
its `dk-implement` dispatches `dk-worker` subagents inside the operator's own Claude session. It
also has no `run_sync`, no `dk.run.*` schema, no headless Claude adapter, no `tool_calls` reader
and no `compare_results`; its only run record is `runlog.py`'s `dk.task-attempt.v1` (verified
against `origin/main` `dee5cb8c`). So the Context Mode **pilot lane is the 3.6 feature's**, and
this brief keeps the half that DK-OS (dk-os #76, spec 012), the Rocksteady exporter
(rocksteady#77; its T045 waits on R0), the hosted 3.0 runner and the 3.0 CLI depend on: the
`dk.run.v3` record and contract.

**Still in scope on `release/3.0`:**
- US-1, US-2 and US-3 and their acceptance scenarios 1–11, 8a and 8b. That is honest input accounting,
  compactions on the record (including `rereads_after`), and the versioned wire with v1/v2 byte-identity.
- The `dk.run.v3` contract and its generated `schemas/dk.run.v3.json`, with the producer-mapping
  table (Claude delivered here; codex specified for DKOSPLAT-90).
- The #505 amendment, already landed: `f9dcd680` on `docs/030-spec-kit`.
- **New: `dk.run.v3` golden vectors.** A recorded fixture set under `fixtures/contracts/`, following
  `fixtures/contracts/dkos-run-sync/`. It holds:
  - a pre-v3 record projected to v3;
  - a Claude record carrying every new field, with `compactions[].rereads_after` both an int and
    `null`;
  - a non-Claude record with `null` cache counts;
  - an observed-none record (`compactions: []`);
  - invalid cases the v3 schema must reject.
  Each vector stores its RFC 8785 bytes and digest, and a test fails when the projection's bytes
  stop matching. It is recorded once in dkify; DK-OS and Rocksteady vendor it.
- **New: remove the inert opt-in.** The `claude.context_mode` config key, its orphan-key exemption,
  `InvocationSpec.context_mode`, `Capabilities.context_mode` (which Claude declares `True` with no
  implementation behind it), the `supports()` check and the `docs/tech/agents.md` section were
  landed ahead of a reader that will now never land on 3.0. A setting that is accepted and
  ignored is worse than one that does not exist ("a budget quietly ignored is worse than one
  refused"), so they are removed through a gated task, never by a hand revert.
- SC-1, SC-2 (fixture and live-single-run half), SC-3 and SC-6, plus `[WHOLE]`/`[ROOTC]`/`[FROZN]`/
  `[VERSN]`/`[ZVAL]`/`[LOUD]`/`[TYPED]`, unchanged.

**Out of scope here, with where each went:**
- US-4, Context Mode as a safe opt-in (reuse rows 15–23; P-1 to P-10; SC-4). **Moot on 3.0.** Its
  argv, per-run settings, `mcp.json`, dispatched-off rule and `/tmp` serialization are properties of
  the 3.0 headless `claude -p` worker, which no pilot now uses. The pin and integrity (P-1), the
  no-scripts bootstrap (P-2, P-3) and the isolation findings (P-4 to P-6, P-8) **move to the 3.6
  feature as design input**, along with the SC-4 differential `~/.claude` snapshot method.
- US-5, the pilot proves or disproves value (rows 27–30; SC-5; SC-7). **Moves to the 3.6 feature.**
  That covers the forced-compaction replay harness and the go / no-go evidence. Its decision rule
  (`contracts/replay-report.md`) is carried over as text, because 3.6 has no `compare_results`.
- US-6, the 3.5 blocker record (row 34). **Moves to the 3.6 feature**, whose spec starts from its
  Workaround/Needs text: a 3.x capture point feeding a run seam, and `dk.run.sync.v3` there.
- The Plane sub-items: "Hosted Context Mode: licence ruling + E2B template" moves to the 3.6
  feature. "CTXBG/REREAD read `tool_call` events the ledger never writes" is resolved by
  DKOSPLAT-87 (#531/#537), which this branch stacks. "`pipeline/auto.py` token rollup turns unknown
  into 0" stays as a 3.0 follow-up.

**Delivery is one PR**, from `feat/dkdevops-418-context-mode-pilot` to `release/3.0`, titled
`[DKDEVOPS-418] feat(run): dk.run.v3 — cache, compaction and extension accounting on every
headless Claude run`. It carries the PR-B scope plus the two new items above. PR-C, PR-D and PR-E do
not exist. The top of its body states that it includes #525–#528, #492 and #531/#537 until they
merge.

**R0** (the schema pin DK-OS and Rocksteady wait on) has three parts:
- `schemas/dk.run.v3.json`, from this feature;
- the golden vectors, from this feature;
- `schemas/dk.run.sync.v3.json`, an **external dependency** owned by spec 030 S7 (T070/T071, owner:
  030's; it consumes this feature's `_WIRE[3]`).
**DK-OS pins the `release/3.0` merge commit, never a branch SHA.** This branch is stacked on open
PRs, and its commits change when it rebases onto them. `dk.run.v3.json` joins dkify's `PINNED` only
after DK-OS pins it (FR-055), as before.

**Verification is rescoped.**
- Kept: steps 1–4 (step 4 is already live-green in T018), 7 for byte-identity only, and 10.
- Dropped here: steps 5, 6 and 8, which move to the 3.6 feature.
- Step 9's PR-E box moves to the 3.6 feature.
- Full-suite runs on this machine use at most 3 xdist workers (`PYTEST_XDIST_AUTO_NUM_WORKERS=3`),
  under Philipp's load rule.

## What & why

Every headless Claude run dkify records today **understates its input by one to three orders of
magnitude**. `ClaudeIntegration.parse_envelope` reads only `usage.input_tokens` (uncached input)
and `usage.output_tokens`. Cache reads and cache writes, which are most of the input and most of
the cost, are dropped. A "say hi" run records `prompt: 10` against 14,160 cache-read and 7,236
cache-write tokens. A dk-os turn records `prompt: 2` against 22,685 and 33,554. 380 of the 418
headless records on hand have token counts, and **none** of them carry cache counts. `usage` also
omits secondary-model calls (WebFetch summarisation, compaction), which appear only in
`modelUsage`. So the token counts do not even add up to `total_cost_usd`. Nothing records when the
context was compacted.

That makes it impossible to answer the question DKDEVOPS-418 exists for: **does Context Mode
(`context-mode` 1.0.169, an MCP server plus hooks that keep raw tool output out of the context
window) cut the cost and context of real DK work without making it worse?** One indicative run
says it might ($0.044 vs $0.080; peak context 27.9k vs 44.9k; cache read/write 89k/13.7k vs
146k/30.7k). The same run's answer was partly wrong, so one run proves nothing.

This brief does two things, in this order:

1. It makes the run record tell the truth: cache tokens, compactions and an extension cohort
   stamp become first-class fields of a new versioned record, `dk.run.v3`. v1 and v2 stay
   byte-identical.
2. It adds Context Mode as an **opt-in** for local headless Claude runs, isolated from the
   developer's `~/.claude` and serialized machine-wide. Then it runs a forced-compaction replay of
   10 recent dk-os tasks with and without it, so the pilot ends in evidence, not an anecdote.

## User stories (prioritized, independently testable)

- **US-1 (P1) Honest input accounting.** As a DK-OS or Rocksteady operator reading run records, I
  can see each headless Claude run's uncached input, cache reads, cache writes, output and thinking
  as separate counts that cover every model the run called. That way, cost and context size can be
  attributed and reconciled against `cost_actual_usd`.
  *Independent test:* the fixture envelopes yield the per-model sums, and the sums reconcile with
  `total_cost_usd`.
- **US-2 (P1) Compactions on the record.** As an operator, I can see every context compaction a
  run went through: when, auto or manual, and how many tokens before and after. A run that
  compacted can then be told from one that did not, and a failed capture reads as *unknown*, never
  as *none*.
  *Independent test:* a replayed transcript fixture and hook-event fixture produce the expected
  `compactions[]`.
- **US-3 (P1) A versioned wire that cannot break a receiver.** As DK-OS, I receive `dk.run.v3`
  (inside `dk.run.sync.v3`) only after my `GET /v1/capabilities` advertises it. Every other
  destination keeps receiving v1 or v2, byte-identical to today.
  *Independent test:* the v1/v2 byte-identity test passes, and so does the existing DK-OS
  run-sync fixture.
- ~~(out of scope 2026-10-06, see Retarget)~~ **US-4 (P2) Context Mode as a safe opt-in.** As a developer on a dkify project, I set
  `claude.context_mode: true` and my local headless Claude runs use the vendored, pinned Context
  Mode. They never write under `~/.claude` and never reach the npm registry. They run one at a
  time machine-wide, and every record is stamped with the extension cohort.
  *Independent test:* a live opt-in run leaves `~/.claude` unchanged and is stamped
  `context-mode@1.0.169`.
- ~~(out of scope 2026-10-06, see Retarget)~~ **US-5 (P2) The pilot proves or disproves value.** As Philipp, the decider for DKDEVOPS-418, I
  get a replay report over about 10 recent dk-os tasks. Each task is run with and without Context
  Mode under forced compaction, and the report gives quality, cost, context, compactions and wall
  time **side by side, each reported on its own, with no combined score**. I can decide to adopt
  it, reject it, or extend the pilot.
  *Independent test:* the harness produces the matrix and the `dk.routing-comparison.v1` report.
- ~~(out of scope 2026-10-06, see Retarget)~~ **US-6 (P3) The 3.5 line knows why it has none of this.** As the 3.5 port, dkify main records
  that the headless Claude worker does not exist on 3.5. It does so in the port spec's own blocker
  convention, so the gap is scheduled rather than forgotten.
  *Independent test:* the blocker entry exists in `.dk/specs/001-dkv3-port/memory/blockers.md`.

## Acceptance scenarios (become Given/When/Then)

**Accounting (US-1)**
1. **Given** the captured Claude Code 2.1.289 envelope `tests/fixtures/claude-envelope-2.1.289-sonnet-webfetch.json`
   (lands with DKOSPLAT-85), where `usage` is the Sonnet call alone and `modelUsage` adds a Haiku
   WebFetch call (189 in / 41 out), **when** it is parsed, **then** `prompt = 6 + 189 = 195`,
   `cache_read = 43,524`, `cache_write = 5,982`, `completion = 172 + 41 = 213`, `thinking = 0`,
   and `cost_actual_usd = 0.0337373`, which equals Σ `costUSD`.
2. **Given** the Haiku fixture (`outputTokens 45`, `thinkingTokens 26`), **when** it is parsed,
   **then** `completion = 19` and `thinking = 26`. This is DKOSPLAT-86's disjoint rule, applied per
   model.
3. **Given** an envelope with no `modelUsage`, or a `modelUsage` entry missing an integer count,
   **when** it is parsed, **then** the parser falls back to `usage`: `cache_read` comes from
   `cache_read_input_tokens` and `cache_write` from `cache_creation_input_tokens`. A count that
   cannot be read is `null`, never `0`.
4. **Given** a run started with `resume_token` set, **when** it closes, **then**
   `result.usage_basis = "session-cumulative"`, because Claude reports cumulative `total_cost_usd`
   and `modelUsage` on `--resume`. **Given** no `resume_token`, the key is absent.

**Compactions (US-2)**
5. **Given** a headless Claude run whose transcript has two `compact_boundary` records after
   `started_at`, and three PreCompact hook events (the first attempt bailed with "no assistant
   messages in summarize set"), **when** the run closes, **then** `compactions` has exactly 2
   entries `{at, trigger, tokens_before: preTokens, tokens_after: postTokens|null}`, and
   `result.compaction = {attempts: 3, completed: 2, source: "transcript"}`.
6. **Given** the hooks fired but the transcript cannot be read, **when** the run closes, **then**
   each `SessionStart(source=compact)` event yields an entry with its paired PreCompact `trigger`
   and `tokens_before/after: null`, and `result.compaction.source = "hooks"`.
7. **Given** no hook event and no readable transcript, **when** the run closes, **then**
   `compactions = null` (unknown) and the run transcript carries `compaction_capture_unavailable`.
   It is never `[]`.
8. **Given** a `--resume` run whose transcript holds compactions from an earlier run, **then** only
   boundaries at or after this run's `started_at` are counted.
8a. **Given** a session log in which, at or after `started_at`, the run reads `a.py` (`Read`),
    `b.py` (`cat b.py` through `Bash`) and greps `src/` (`Grep`, not a read) before a
    `compact_boundary`, and after it reads `a.py` (`Read` with a different `offset`), `b.py`
    (`sed -n '1,9p' b.py`) and `c.py`, **when** the run closes, **then** that entry's
    `rereads_after = 2` (`a.py` and `b.py`; `c.py` was not read before; `src/` was never read;
    a file read twice after the boundary counts once, whatever the ranges). With two boundaries,
    each entry counts the distinct files read in [`started_at`, that boundary] that are read again
    in [that boundary, `ended_at`].
8b. **Given** compactions recovered from hook events alone (the session log cannot be read,
    Acceptance 6), or a run whose tool-call reader raises `Unmeasured`, **then** every entry's
    `rereads_after` is `null`, never `0`. **Given** a readable log with no file read before a
    boundary, **then** that entry's `rereads_after = 0` (observed none).

**Wire (US-3)**
9. **Given** any ledger record carrying the new fields, **when** it is projected for v1 or v2
   (`project_sync_run(version=1|2)`, `telemetry.project.scrub_run`, `execution/worker.py`'s
   result), **then** the output is byte-identical to the projection of the same record without
   them, and `fixtures/contracts/dkos-run-sync/v1.json` still validates.
10. **Given** a record from before this change (no cache keys, no `compactions`, `extensions` or
    `agent_profile`), **when** it is projected for v3, **then** it validates against `dk.run.v3`
    with `cache_read/cache_write: null`, `compactions: null`, `extensions: []` and
    `agent_profile: null`.
11. **Given** `.dk/scripts/check-frozen-schemas.py`, **then** it exits 0, its `PINNED` dict is
    unchanged, and `dk.run.v3` is not in it. **Given** `python -m dkify.schemas --check`, **then**
    there is no drift, and `schemas/dk.run.v3.json` is generated from `run_projection_schema(3)`.

**Context Mode opt-in (US-4)**
12. **Given** `claude.context_mode: true` and a bootstrapped runtime, **when** a local headless
    Claude run starts, **then** its argv carries `--setting-sources project,local`,
    `--strict-mcp-config`, one `--mcp-config <run>/mcp.json` (the project `.mcp.json` servers plus
    `plugin_context-mode_context-mode`), `--settings <run>/claude-settings.json` and
    `--disallowedTools mcp__plugin_context-mode_context-mode__ctx_upgrade`, and stdin is
    `/dev/null`. The record's `extensions` is
    `[{"name":"context-mode","version":"1.0.169","patch_sha":null}]`.
13. **Given** that run, **then** `~/.claude/settings.json`, `~/.claude/plugins/`, `~/.claude/CLAUDE.md`
    and `~/.npm/` are byte-identical before and after, and `~/.claude/context-mode/` does not exist.
14. **Given** two Context Mode runs started at once, from two projects, **then** the second waits
    on the machine-wide lock, and its transcript records `context_mode_wait` naming the holder's
    run id and pid. They never overlap.
15. **Given** `claude.context_mode: true` and a dispatched execution (`run_context.execution`
    set: the E2B worker or `dkify.execution serve`), **then** Context Mode is off for that run,
    and the transcript says why. **Given** an explicit `context_mode=True` with a dispatched
    execution, **then** the run is refused with `UnsupportedInvocation`.
16. **Given** the runtime is not bootstrapped, its marker does not match the current Node ABI, or
    Node ignores `NODE_USE_ENV_PROXY`, **when** a Context Mode run is built, **then** it is refused
    before any agent starts. The error names the remedy `dkify agents context-mode bootstrap`.
17. **Given** `.claude/settings.json` or `.claude/settings.local.json` declares any
    `permissions.ask` rule, **when** a Context Mode run is built, **then** it is refused, naming
    the file and the rules. Context Mode's hooks turn an `ask` into a hard block headlessly.
18. **Given** Context Mode was requested but left no session state under `<run>/cm/`, **then**
    `extensions = []`, `result.context_mode = {requested: true, loaded: false}`, and a warning is
    printed on stderr. The run's own outcome stands.
19. **Given** a non-Claude agent and `context_mode=True`, **then** the run is refused by
    `supports()` (`Capabilities.context_mode` is false). It is never silently ignored.

**Pilot (US-5)**
20. **Given** the dk-os ledgers, **when** the replay harness runs, **then** it selects the most
    recent `dk-implement` runs (agent `claude`, outcome `done`, `commit_sha` set) and replays each
    from `commit_sha^` in a fresh worktree, with the record's own `feature`, `task_id` and
    `model_alias`. It runs both arms one after the other under
    `CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000` and `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=38`, judges both
    arms with the same reviewer with Context Mode off, and writes `matrix.json` and the
    `dk.routing-comparison.v1` report.
21. **Given** a case whose baseline arm does not pass, **then** it is reported as `unrunnable`
    in the report's own list and **excluded from the matrix given to `compare_results`**, and the
    next candidate is drawn. `compare_results` counts any `unrunnable`/`error` row as
    `not_exercised`, which voids parity (`routing_cli.py:55-56`), so a replaced case left in the
    matrix would make every pilot ineligible. This continues until 10 cases have been exercised, the
    candidates run out, or Σ cost reaches the SPEND `usd_per_feature` cap ($50). The harness then
    stops and says which.

## Success criteria (measurable, technology-agnostic)

- **SC-1, accounting completeness.** Baseline: 0 of 418 headless Claude records carry cache
  counts. Target: 100% of new headless Claude records with a parsable envelope carry integer
  `cache_read` and `cache_write`. The fixture sums reconcile, and the cost is
  `Σ costUSD == total_cost_usd` (±1e-9).
- **SC-2, compaction fidelity.** In the replay, every completed compaction appears in
  `compactions[]` with `tokens_before` equal to the transcript's `preTokens`. A bailed attempt is
  counted in `result.compaction.attempts` and never as a compaction. At least one compaction is
  captured per arm. If none is, the capture is unproven and SC-2 fails.
- **SC-3, wire safety.** The v1/v2 projections are byte-identical for any record with or without
  the new fields, and the existing DK-OS run-sync fixture validates. `check-frozen-schemas.py`
  exits 0 with `PINNED` unchanged. `python -m dkify.schemas --check` reports no drift.
- **SC-4, isolation, measured differentially.** Claude itself writes some state under `~/.claude`
  (session logs and its own caches), so the predicate is: a Context Mode run changes **no path
  under `~/.claude` or `~/.npm` that the same task with Context Mode off does not also change**,
  and `~/.claude/context-mode/` never exists. Its MCP server and hooks run with the proxy
  neutraliser, which is a static assertion on the generated files plus the live run.
- **SC-5, pilot value. The decision rule is stated before the data exists.** The harness reports
  each metric for each arm on its own: passes out of exercised cases, Σ and median per-case
  `cost_actual_usd`, median per-case peak per-call context, compactions per run, bailed
  attempts, median `rereads_after` per compaction (amendment X-2; reported, not gated), and wall
  time. **No combined score is computed.**
  - **Go** means `dk.routing-comparison.v1` reports `eligible: true` for baseline `off` vs
    candidate `context-mode` with `min_cases=10`. That is quality parity (no newly failing case,
    every case passing in both arms), Σ cost strictly lower, latency within 1.1× and no more
    retries. These rules are reused unchanged from `routing_cli.compare_results`; no new
    thresholds are invented.
  - **No-go** means any newly failing case (`newly_failing` non-empty, a `partial` included).
  - **Extend** means anything that is neither go nor no-go: fewer than 10 exercised cases, cost
    not strictly lower, latency over 1.1× or more retries. The report names which condition
    failed.
  - The decider is Philipp, recorded on DKDEVOPS-418.
- **SC-6, green.** `.dk/.venv/bin/pytest -q` passes, as do the wheel-mode suite and the `[FROZN]`,
  `[NOHRN]` and `[NOLOG]` tag checks. CI's `no secrets, no baked paths` job is green, which needs
  the cherry-picked `498e736736` (see Constraints).
- **SC-7, 12-month success state (D12).** The **USD cost per verified task**, split by the
  `extensions` cohort, is computable for every headless Claude run DK-OS ingests. The pilot sets
  its first baseline. Provisional default target: the context-mode cohort's USD per verified task
  is at most 0.8× the baseline cohort's, at an equal pass rate. Otherwise the opt-in is retired.
  Confirmer: Philipp, at the go/no-go.

## Reuse map (verified against the code; `nk.reuse` output; `[NODUP]`)

The implementer MUST build on these rows. Creating a parallel artifact for any row is a defect.
Line numbers are from `d61991a`. Rows marked **(in flight)** were read from uncommitted work in
the DKOSPLAT worktrees on 2026-10-05; their final names are whatever merges.

| # | Need | Resolution | Existing artifact (path) | Verified contract | Action |
|---|---|---|---|---|---|
| 1 | Parse cache and per-model usage from the Claude envelope | **extend** | `src/dkify/agents/claude.py:550-569` `ClaudeIntegration.parse_envelope` | `def parse_envelope(self, stdout: str, stderr: str, returncode: int) -> Envelope`; reads only `usage.input_tokens/output_tokens`. **(in flight)** DKOSPLAT-86 adds `thinking_tokens` and the disjoint rule (`completion = output - thinking` when `0 <= thinking <= output`). | Sum `modelUsage[*].{inputTokens, outputTokens, cacheReadInputTokens, cacheCreationInputTokens, thinkingTokens}` when every entry has integer counts, applying 86's disjoint rule per model. Otherwise fall back to `usage`. Call-sites: 1 (`runtime/invoke.py:419`). |
| 2 | Carry the counts out of the adapter | **extend** | `src/dkify/agents/runtime.py:163-182` `@dataclass(frozen=True) class Envelope` | fields `prompt_tokens`, `completion_tokens`, `total_cost_usd`, `turns`, `note`; **(in flight)** 86 adds `thinking_tokens: int \| None = None` | Add `cache_read_tokens: int \| None = None` and `cache_write_tokens: int \| None = None`. Call-sites: the 8 `Envelope(...)` constructions in `agents/` and `runtime/` pass keywords, so they need no edit. The non-Claude adapters leave the new fields `None`. |
| 3 | Store the counts in the ledger | **extend** | `src/dkify/ledger/schema.py:58-67` `@dataclass class TokenUsage` | `prompt`, `completion`, `thinking: int \| None`; `total` property = the sum of the three, `None` if any is `None` | Add `cache_read`, `cache_write: int \| None = None`. Constructors: `invoke.py:439` (row 5), `execution/worker.py:51` (`TokenUsage(**dict)`, which absorbs the new keys) and `pipeline/auto.py:1213` (row 25). Keep `total` unchanged. Add a derived property `context_size` = `prompt + (cache_read or 0) + (cache_write or 0)`, or `None` when `prompt` is `None`. A property is never serialized (`asdict` skips it), so it is "derived, never stored". |
| 4 | New record fields | **extend** | `src/dkify/ledger/schema.py:84-147` `@dataclass class Run`; `to_dict()` at :155 | `asdict` plus `schema`, ISO dates | Add `compactions: list[dict] \| None = None`, `extensions: list[dict] = field(default_factory=list)` and `agent_profile: str \| None = None`. SQLite keeps them in the `payload` JSON (`store/runs.py:82-129`, `_detail_payload`), so **no migration**. Regenerate `schemas/dk.run.v1.json` (the generated ledger schema, `schemas/__init__.py:159` `run_schema()`); the change is additive, as it was for #431. It is pinned neither by dkify's `PINNED` nor by dk-os (`packages/contracts/dkify/dkify-pin.json` lists 10 schemas, and `dk.run.v1.json` is not one). Call-sites: `Run(...)` is built with keywords everywhere, and the new fields have defaults, so no edit is needed. `execution/worker.py:43-53` `retained_run` filters by `fields(Run)` and absorbs them. |
| 5 | Fill the record at close | **extend** | `src/dkify/runtime/invoke.py:437-446` `_await_agent` | `run.tokens = TokenUsage(prompt=envelope.prompt_tokens, completion=envelope.completion_tokens)`; `run.cost_actual_usd = envelope.total_cost_usd` | Pass the cache fields. Read compactions (row 12). Set `extensions` (row 17). Set `result.usage_basis` when `spec.resume_token`, and `result.usage_source = "modelUsage" \| "usage"`, so a fallback to the main-model-only `usage` is visible on the record (`[LOUD]`). One function. |
| 6 | v1/v2 projections must not grow | **extend (fix)** | `src/dkify/run_sync.py:173-207` `project_sync_run(run, *, remote_hash=None, version=1)` | `result = {key: data[key] for key in properties if key in data}` copies `tokens` **whole**. With a fifth token key, every v2 sync and every hosted result would fail `_validate` (`additionalProperties: false`), because `Ledger.save` swallows the error and the row simply never leaves. | Rebuild `tokens` per version: v1/v2 → exactly the keys among `(prompt, completion, thinking)` that are present, which keeps today's bytes; v3 → all five, with `None` for unknown. This **must** land in the same PR as row 3. Callers covered by the one fix (7): `operational_sync.py:69` (v2), `execution/worker.py:614` (v1/v2 hosted result), `telemetry/exporter.py:170,175` (v1 to the Carbon events sink), `telemetry/journal.py:182` (v1 audit re-render, which compares byte hashes, so identity matters there too) and `telemetry/cli.py:430` (v1 verify-live). |
| 7 | `dk.run.v3` projection schema | **extend** | `src/dkify/run_sync.py:52-96` `_WIRE`, `run_projection_schema(version: int = 1) -> dict` | `_WIRE = {1: {...}, 2: {"run": "dk.run.v2", "sync": "dk.run.sync.v2", "command": r"^dk-[a-z][a-z0-9-]*$"}}` | Add `_WIRE[3] = {"run": "dk.run.v3", "sync": "dk.run.sync.v3", "command": <v2's pattern>}`. For `version >= 3`: the five-key `tokens`, plus `compactions`, `extensions` and `agent_profile` (schema below), added to `required`. `project_sync_run(version=3)` sets defaults the same way it does for `dry_run`/`revision`. `_validate` (:119-170) already supports every keyword used. Callers of `run_projection_schema` are untouched for v1/v2: `sync_schema` (:106), `project_sync_run` (:186, :206), `telemetry/flush.py:312` (v1) and `execution/contract.py:373` (v1, `dk.execution.result.v1`). |
| 8 | Export and drift-gate `dk.run.v3.json` | **extend** | `src/dkify/schemas/__init__.py:770-801` `EXPORTS`; CI job `schemas` runs `python -m dkify.schemas --check` | `EXPORTS = {name: builder}`; `drift(out_dir)` compares the rendered output | Register `"dk.run.v3"`, built from `run_projection_schema(3)` with `$schema`, `$id` and a description. Being generated, unlike v2's hand-extracted file (#181), it cannot be "defined by none". `schemas/` ships in the wheel (`pyproject.toml:80`). |
| 9 | The `dk.run.sync.v3` envelope and its negotiation | **reuse-as-is (owned elsewhere)** | spec 030 Stage 7, T070–T074 (#505 `tasks.md:136-140`): `sync_schema(3)`, `EXPORTS["dk.run.sync.v3"]`, `enrollment.run_sync_schema` (`enrollment.py:165-182`, reads `GET /v1/capabilities`), `operational_sync.enqueue` (`:57-104`, hard-codes `version=2`) | `run_sync_schema(binding) -> 'dk.run.sync.v1'\|'dk.run.sync.v2'` | **Do not implement here.** Amend the S7 contract so `run` is `dk.run.v3` (see "#505 handling"). S7's T071 then consumes row 7. |
| 10 | Frozen pins | **reuse-as-is** | `.dk/scripts/check-frozen-schemas.py` `PINNED` (4 files); `tests/test_frozen_contracts.py` | `FROZEN = {"dk.execution.v2.json", "dk.run.sync.v2.json", "dk.run.v2.json", "dk.routing.v1.json"}` | Unchanged. `dk.run.v3.json` joins only after DK-OS pins it (030 FR-055). |
| 11 | Telemetry v1 (frozen) projection | **reuse-as-is** | `src/dkify/telemetry/project.py:41-52` `_project_tokens` (exactly three keys); `telemetry/validate.py:96` `_TOKEN_KEYS`, `:117-119` rejects unknown keys | `def scrub_run(run: Run \| Mapping) -> dict` whitelists by construction | No code change. Add a regression test: a record with cache keys still scrubs to the frozen v1 shape and `validate_payload` returns `[]`. |
| 12 | Compaction capture | **genuine gap** (new module) | nearest: `claude.py:483-548` `transcript_probe` (session-log location rules) and `ArgvSpec.prewrite` (`agents/runtime.py:158`, written by `invoke.py:339-342`) | `ArgvSpec(argv, cwd, env: dict, stdin, prewrite: dict[str,str], metadata)` | Create `src/dkify/runtime/compaction.py` next to `runtime/result.py` and `agent_process.py`. It holds the `HOOK_SCRIPT` constant (an inline Python body run as `shlex.quote(sys.executable) -c …`, so it imports no dkify and always exits 0) and `read_compactions(events_path, transcript_path, started_at) -> (list \| None, dict)`. The transcript path comes from the hook payload's `transcript_path`, falling back to the session log found by session id (`ClaudeIntegration.session_logs`, factored out of #531's `tool_calls` lookup, which also finds a task worktree's log). Each entry's `rereads_after` (amendment X-2) comes from DKOSPLAT-87's `tool_calls` reader (#531/#537), split at the boundary's timestamp through the reader's own run window; no `tool_use` parser is written here. |
| 13 | A per-run settings file on every headless Claude run | **extend** | `src/dkify/agents/claude.py:461-476` `headless_invoke(self, spec) -> ArgvSpec`; **(in flight)** DKOSPLAT-83 adds `--setting-sources project,local`, `--mcp-config <project .mcp.json>`, `--strict-mcp-config` and `env={"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}` | returns `ArgvSpec(argv=argv, cwd=spec.cwd)` | Always add `--settings <run>/claude-settings.json` (with Context Mode on or off). It holds dkify's `PreCompact` (matcher `""`) and `SessionStart` (matcher `"compact"`) recorders, delivered through `ArgvSpec.prewrite`. **Never** write them into `CLAUDE_SETTINGS` (`:358-417`): `scaffold_extras` (`:581-603`) would push them into every scaffolded project's interactive sessions. The hosted runner reads whichever `.claude/settings.json` the target repo committed, while a per-run file reaches every run, whatever the repo's scaffold state. Call-sites of `headless_invoke`: 1 (`invoke.py:219`). |
| 14 | Per-run working directory | **reuse-as-is** | `src/dkify/ledger/store.py:62-72` `Ledger.run_dir(run_id)`, `result_path`, `transcript_path`; `.dk/runs/` is gitignored (`scaffold/init.py` `GITIGNORE_ENTRIES`) | `def run_dir(self, run_id: str) -> Path: return self.root / run_id` | Place `claude-settings.json`, `compaction-events.jsonl`, and for Context Mode `mcp.json`, `cm/` (`CONTEXT_MODE_DIR`) and `cfg/` (the hooks' `CLAUDE_CONFIG_DIR`) under it. |
| 15 | The opt-in config key | **extend** | `src/dkify/config/registry.py:552-557` `"claude": Field(Mapping({"context_file": …}), default=None)`; pattern: `mesh.session_start_hook` / `distributor.session_start_hook` (`:235`, `:250`), each `Field(Bool(), default=False)` | `Field(<type>, default=…, doc=…)` | Add `"context_mode": Field(Bool(), default=False, doc="opt in to the pinned Context Mode for local headless Claude runs; serialized machine-wide; never for dispatched executions")`. Document it in `docs/tech/agents.md` beside `claude.context_file` (:115). |
| 16 | Carry the opt-in to the adapter and refuse it where it cannot hold | **extend** | `agents/runtime.py:110-142` `InvocationSpec` (frozen); `:63-94` `Capabilities`; `agents/base.py:339-361` `AgentIntegration.supports(spec)`; `runtime/invoke.py:103-247` `build(agent, command, *, project_root, …, run_context=None, routing_decision=None)` | `supports` raises `UnsupportedInvocation` for an unhonourable constraint ("a budget quietly ignored is worse than one refused") | Add `InvocationSpec.context_mode: bool = False`, `Capabilities.context_mode: bool = False` (claude declares `True`), a `supports()` refusal, and `build(..., context_mode: bool \| None = None)`. `None` means: read `claude.context_mode`, then force it `False` when `run_context` carries `execution` (any dispatched run), and record why. An explicit `True` with `execution` is refused. Call-sites of `build` (5): <br>• `invoke.py:296` `_run_headless`: unchanged; it honours the config. <br>• `agents_cli.py:100` `agents plan`: unchanged. It is the exact dry-run, so with Context Mode on it shows the Context Mode argv, or the refusal that names the remedy. <br>• `agents_cli.py:170` and `:181` `agents conformance`: pass `context_mode=False`. Conformance judges the adapter's declaration, not a project opt-in. It also gains one check: an adapter not declaring `Capabilities.context_mode` must refuse a `context_mode=True` spec. <br>• `routing_cli.py:18` `routing preview`: passes `context_mode=False`, because a preview spends nothing and must not require the runtime. |
| 17 | Vendored, pinned Context Mode runtime | **genuine gap** (new module) | pattern to follow: `src/dkify/dkd_runtime.py` (`runtime_dir()` → `~/.dk/runtimes/dkd-<version>`, `MARKER = '.dkify-runtime.json'`, `identity()`, `_ready()`, `ensure(*, bootstrap, force)` with a `.<name>.lock` and atomic generation directory) | `def ensure(*, bootstrap: bool \| None, force: bool = False) -> Path` | Create `src/dkify/agents/context_mode.py` with the same layout: `~/.dk/runtimes/context-mode-1.0.169-<node ABI>/`, reusing `dkd_runtime.MARKER`. Ship `src/dkify/agents/context_mode/package.json` (exact pin) and `package-lock.json` (generated once, with the integrity of every package) as package data. Bootstrap rules are under Constraints. |
| 18 | The bootstrap command | **extend** | `src/dkify/agents_cli.py` (`agents_app` Typer app: `list` :31, `plan` :84, `conformance` :130) | `@agents_app.command("<name>")` | Add `dkify agents context-mode bootstrap [--check]`. It is the remedy every refusal names, like `dkify distributor bootstrap` for dkd. |
| 19 | Machine-wide serialization | **extend** | `src/dkify/pipeline/liveness.py:79-100` `acquire(run_dir, run_id, name=LOCK_NAME) -> IO[str]`, `release(handle)` (an `flock` that records pid, host and run_id; `_ACQUIRE_WAIT_S = 0.2`) | raises `RunIsLive(run_id, owner, path)` | Add the keyword `wait_s: float = _ACQUIRE_WAIT_S`, with polling that backs off to 1 s beyond the existing 0.2 s window. The three call-sites (`pipeline/auto.py:157, 880, 901`) are unchanged. The Context Mode path acquires `acquire(Path("/tmp"), run.run_id, "dkify-context-mode.lock", wait_s=spec.timeout_s)` around `_await_agent` in `_execute_headless`. It catches `RunIsLive` and re-raises with the holder from `exc.owner`. `/tmp` is chosen because Context Mode's "server running" marker is hard-coded there. |
| 20 | MCP server entry | **reuse (shape only)** | `agents/claude.py:605-631` `mcp_config_path`, `scaffold_mcp` (stdio shape `{"type": "stdio", "command", "args", "env"}`) | `def mcp_config_path(self, project_root) -> Path \| None` | Build `<run>/mcp.json` in memory: the project `.mcp.json` `mcpServers` plus `plugin_context-mode_context-mode`. **Never** call `scaffold_mcp` for this; it merges into the repo's `.mcp.json`, which interactive sessions load. When Context Mode is on, this one file replaces 83's project path in the `--mcp-config` slot (one file, as verified). |
| 21 | Per-run env | **reuse-as-is** | `ArgvSpec.env` merged by `runtime/invoke.py:250-264` `child_environment(overrides)` → `project_environment(os.environ)` (scrubs only `DKIFY_ENGINE_PATHS` entries) | `def child_environment(overrides: dict[str,str] \| None = None) -> dict[str,str]` | Context Mode adds `CONTEXT_MODE_DIR=<run>/cm` and `CTX_FETCH_STRICT=1` to `ArgvSpec.env`. 83's `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` stays. The harness's `CLAUDE_CODE_AUTO_COMPACT_WINDOW` and `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` pass through unscrubbed. |
| 22 | stdin `/dev/null` | **reuse (in flight)** | DKOSPLAT-84 changes `runtime/agent_process.py` so that no stdin means `DEVNULL` | `def run(argv, *, cwd=None, input=None, timeout=None, env=None, idle_timeout=None, activity=None, armed=None, poll=None) -> AgentExit` (`agent_process.py:643`) | Build on it. Do not set stdin here. |
| 23 | Model id | **reuse (in flight)** | DKOSPLAT-85 takes `model_id` from `modelUsage` (fixtures `tests/fixtures/claude-envelope-2.1.289-{haiku,sonnet-webfetch}.json`) | — | Reuse its fixtures for rows 1 and 3. Do not touch `model_id`. |
| 24 | OTLP span attributes | **extend** | `src/dkify/telemetry/spans.py:131-161` `_root_attributes(data, remote_hash)` (`_put` drops `None`); contract `.dk/specs/001-phase7-telemetry/contracts/otlp-spans.md:40` | `gen_ai.usage.input_tokens ← tokens.prompt`; **(in flight)** 86 sets `gen_ai.usage.output_tokens ← output_tokens(tokens)` | Set `gen_ai.usage.input_tokens` to the context size (row 3), because OTel GenAI semconv says it "SHOULD include all types of input tokens, including cached tokens". Add `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_creation.input_tokens`, `dk.compactions.count` (when `compactions` is not null) and `dk.extensions` (sorted `name@version`, comma-joined, absent when empty). Update the contract table in the same commit. |
| 25 | dk-auto parent rollup | **extend** | `src/dkify/pipeline/auto.py:1207-1213` `token_fields = ("prompt", "completion", "thinking")` | sums the children, `None → 0` (pre-existing) | Extend to the five keys under the same rule. The parent gets `compactions = None` (compactions belong to a session, and a parent has none) and `extensions` = the union of its children's. 1 call-site. |
| 26 | Hosted result tokens | **reuse-as-is** | `src/dkify/execution/worker.py:527-530` (`tokensIn = prompt`; **(in flight)** 86 makes `tokensOut = output_tokens(...)`), `:612-617` `project_sync_run(..., version=2)` | `dk.execution.result.v2` pins `run` as `dk.run.v2` | Unchanged. Row 6 keeps it valid. The asymmetry is in the Environment matrix. |
| 27 | Replay A/B driver | **reuse-as-is** | `src/dkify/pipeline/implement.py:1034` `implement_task(project_root, *, agent, feature, task_id, model, budget_usd, invoke=None, commit_on_green=True, no_review=False, tick=True, …) -> TaskOutcome`; `pipeline/reviewer.py:206` `review_task(root, config, *, feature, task_id, description, pre_sha, files, parent_run_id, invoke, budget_usd, gates, acceptance) -> ReviewOutcome` | **Trap, verified (L001):** `implement.py:1330-1339` passes `finalize_export=False` **only when `invoke is run_headless`**. A `functools.partial` drops it and the replay would export. | Call `implement_task(..., commit_on_green=False, tick=False, no_review=True)` with the **default** invoke, and set the arm through the throwaway worktree's `.dk/config.yaml`. Judge both arms with `review_task(..., invoke=functools.partial(run_headless, context_mode=False))` (`review_task` has no identity check). |
| 28 | Replay comparison and go/no-go rule | **reuse-as-is** | `src/dkify/routing_cli.py:24` `compare_results(cells, baseline, candidate, *, min_cases=1, max_latency_ratio=1.1) -> dict` (`dk.routing-comparison.v1`); row shape `{model_alias, case_id, outcome ∈ pass\|partial\|fail\|error\|unrunnable, cost_usd, latency_s, retries}` as in the dkd bench matrix (`templates/scaffold-distributor/src/dkd/bench/matrix.py:69` `render_matrix_json`) | `eligible = parity and len(cases) >= min_cases and improvement` | Label the arms `off` and `context-mode` in the `model_alias` key, and run with `min_cases=10`. Add context, compaction and wall-time columns as **reported, not gated**. |
| 29 | Replay script | **genuine gap** (new script) | sibling: `scripts/capture-golden.py` (repo-only tooling, not shipped) | — | Create `scripts/context-mode-replay.py`. It takes the ledger paths and the dk-os checkout as arguments, so no path is baked in. |
| 30 | Spend ceilings for the replay | **reuse-as-is** | `.dk/tags.yaml` `SPEND` (`usd_per_run: 5.00`, `usd_per_feature: 50.00`); `tags/budgets.py` `check_spend`; Claude's `--max-budget-usd` via `budget_usd` | `TagFile.budget("SPEND").limits` | Per run, `budget_usd = usd_per_run`. The harness halts at Σ ≥ `usd_per_feature`. No new number. |
| 31 | Transcript events | **reuse-as-is** | `ledger/store.py:185` `Ledger.transcript(run_id)`, `:314` `Transcript.event(type_, **data)` | — | Add the events `compaction_capture_unavailable`, `context_mode_wait`, `context_mode_off` and `context_mode_not_loaded`. Spans never read transcript events (otlp-spans FR-007), so the span vocabulary is unaffected. |
| 32 | Live-test gating | **extend** | `pyproject.toml:100-101` the `live` marker (`DK_LIVE_SERVICES=1`, `DK_JEV_LIVE=1`) | `@pytest.mark.live` plus an env gate | Add `DK_CLAUDE_LIVE=1` (plus `claude` and `node` on PATH) to that marker's description. It is the one registry of live gates. |
| 33 | Release ledger | **reuse-as-is** | `docs/releases-3.0.md` (append-only; candidate sections such as `## 3.0.0rc4`) | — | Append one entry under the current candidate. The version bump stays with the release PR (dkify's process: `release.yml` refuses tags that do not match `pyproject.toml`; 030 T068 uses "one release-ledger entry … no version bump"). |
| 34 | 3.5 blocker record | **reuse (convention)** | `.dk/specs/001-dkv3-port/memory/blockers.md` on the #508–#512 stack (not on dkify `main` yet): `## T008-B001 — dkify-ops does not exist (2026-09-29)`, with **Workaround / Status / Affects / Needs** | spec.md Input: "Where 3.5 removed the subsystem, carry only the in-core half and record the rest as a blocker." | Append `## DKDEVOPS-418-B001 — the headless Claude worker does not exist on 3.5 (2026-10-05)`. Use the Plane key rather than a hand-allocated `T0NN-` id, because 001 T016 forbids hand allocation and no 001 task owns this. |

**Genuine-gap proofs.** Every system that could provide each capability was searched, with counts
from `git grep -n -E -i <pattern> -- <system> | wc -l`. Coverage: the checked-out ref `d61991a`
only (L007). The all-refs half was run separately with `git log --all -S<symbol>` over the 128
remote-tracking refs in the shared object store.

- Compaction capture (row 12), pattern `PreCompact|compact_boundary|compactMetadata|preTokens`:
  `src=0 templates=0 scripts=0 tests=0 .dk/scripts=0 .github/workflows=0 schemas=0 contracts=0
  fixtures=0`. All refs: `PreCompact` 0 commits, `compact_boundary` 0 commits.
- Cache-token accounting (rows 1–3), pattern `cache_read|cache_creation|cacheRead|cache_write`: 12
  hits in `src`, all of them `mesh/backends/http.py` HTTP-cache helpers (`_cache_read`/`_cache_write`),
  which are unrelated. 0 in every other system, the vendored dkd under `templates/` included.
  `cached_tokens|cache_creation_input|cache_read_input` returns 0. All refs:
  `cache_read_input_tokens` 0, `modelUsage` 0.
- Context Mode and npm vendoring (row 17): `context-mode|context_mode|CONTEXT_MODE|ctx_execute`
  returns 0 in every system, and all refs give 0 for `context_mode` and `CONTEXT_MODE_DIR`.
  `npm (ci|pack|install)|registry\.npmjs\.org|package-lock` gives `src=5 templates=3 tests=10`,
  all of them stack detection (`scaffold/stack.py`) or pnpm worktree-setup docs. None vendors an
  npm package.
- Permission-rule reader (Constraint P-6), pattern `permissions.*ask|"ask"`: 0 in every system.
  `"permissions"` appears only in `credential_broker.py` (GitHub grant scopes), which is unrelated.
- `agent_profile`: 0 in every system, and 0 across all refs.
- Replay harness (row 29), pattern `replay`: `src=29`, all of them idempotent-receipt `replayed`
  flags (`credential_broker`, `local_worker`, `execution/server.py`) and the `feature_cli`
  publication replay. None replays a task under an agent. Every capability-level answer is
  covered by rows 27 and 28.
- **A blind spot named.** In-flight, uncommitted work in the DKOSPLAT-83, -84, -85 and -86
  worktrees is invisible to git. It was read separately with `git -C <worktree> diff`, and those
  rows are marked **(in flight)**.

**New magic values introduced:**
- `1.0.169` and the npm integrity
  `sha512-94JIaFuLjF9SO2BsGTrbGtyT44K95+9OC8BdbaL/UT76xOkanJLfUR5CzmNw+GELXZQqH4nBrKg9wjBnSFkVnQ==`
  go into `src/dkify/agents/context_mode/package.json` and `package-lock.json` (package data).
  They are the pin.
- The server name `plugin_context-mode_context-mode`, the disallowed tool
  `mcp__plugin_context-mode_context-mode__ctx_upgrade` and the lock name `dkify-context-mode.lock`
  are module constants in `agents/context_mode.py`.
- The proxy neutraliser `NODE_USE_ENV_PROXY=1` / `HTTPS_PROXY=http://127.0.0.1:9` is a module
  constant in `agents/context_mode.py`.
- The forced-compaction values `100000` / `38` are harness defaults in
  `scripts/context-mode-replay.py`. They are flags, not product.
- The env gate `DK_CLAUDE_LIVE` goes into the `pyproject.toml` `live` marker.
- **No** new duration, URL or threshold in product code. The lock wait is `spec.timeout_s`, the
  budgets are SPEND's, and the go rule is `compare_results`'s.

**The canonical contract (shared verbatim with the dk-os and rocksteady briefs; this brief owns it).**

> `dk.run.v3` = `dk.run.v2` plus:
> - `tokens: {prompt, completion, thinking, cache_read, cache_write}`.
>   - `prompt` = uncached input tokens (the v2 meaning is unchanged).
>   - `cache_read` = cache-read input tokens.
>   - `cache_write` = cache-creation input tokens.
>   - `completion` excludes thinking, per DKOSPLAT-86.
>   - Context size = prompt + cache_read + cache_write. It is derived, never stored.
> - `compactions: [{at: ISO-8601, trigger: "auto"|"manual", tokens_before: int|null, tokens_after: int|null, rereads_after: int|null}]`
>   - `rereads_after` (optional; amendment X-2) = the number of distinct files read before that
>     compaction that are read again after it, within the same run. `null` when unknown.
> - `extensions: [{name, version, patch_sha: str|null}]`: the cohort stamp, e.g. `{name: "context-mode", version: "1.0.169", patch_sha: null}`.
> - `agent_profile: str|null`: the agent instance within a runtime, e.g. `"main"` for Rocksteady's OpenClaw main agent.
>
> `dk.run.sync.v3`: `run` is `dk.run.v3` instead of "identical to v2". `[FROZN]`/`[VERSN]`/`[ZVAL]`;
> v2 stays pinned and untouched; v3 joins PINNED only after DK-OS pins it; negotiation through
> `GET /v1/capabilities`.

**dkify's binding encoding of it** (this is what `run_projection_schema(3)` emits; JSON Schema
2020-12, in the vocabulary `run_sync._validate` already supports):

```json
{
  "schema":        {"const": "dk.run.v3"},
  "command":       {"type": "string", "pattern": "^dk-[a-z][a-z0-9-]*$"},
  "tokens":        {"type": "object", "additionalProperties": false, "properties": {
                     "prompt":      {"type": ["integer", "null"], "minimum": 0},
                     "completion":  {"type": ["integer", "null"], "minimum": 0},
                     "thinking":    {"type": ["integer", "null"], "minimum": 0},
                     "cache_read":  {"type": ["integer", "null"], "minimum": 0},
                     "cache_write": {"type": ["integer", "null"], "minimum": 0}}},
  "compactions":   {"type": ["array", "null"], "items": {"type": "object", "additionalProperties": false,
                     "required": ["at", "trigger", "tokens_before", "tokens_after"],
                     "properties": {
                       "at":            {"type": "string", "format": "date-time"},
                       "trigger":       {"enum": ["auto", "manual"]},
                       "tokens_before": {"type": ["integer", "null"], "minimum": 0},
                       "tokens_after":  {"type": ["integer", "null"], "minimum": 0},
                       "rereads_after": {"type": ["integer", "null"], "minimum": 0}}}},
  "extensions":    {"type": "array", "items": {"type": "object", "additionalProperties": false,
                     "required": ["name", "version", "patch_sha"],
                     "properties": {
                       "name":      {"type": "string", "minLength": 1, "maxLength": 200},
                       "version":   {"type": "string", "minLength": 1, "maxLength": 200},
                       "patch_sha": {"type": ["string", "null"], "pattern": "^[0-9a-f]{7,64}$"}}}},
  "agent_profile": {"type": ["string", "null"], "minLength": 1, "maxLength": 200}
}
```

Every other property is `run_projection_schema(2)`'s, unchanged.
`required = v2's required + ["compactions", "extensions", "agent_profile"]`. Within a
`compactions[]` entry, `required` stays `["at", "trigger", "tokens_before", "tokens_after"]`:
`rereads_after` is optional on the wire, so an entry from a producer that cannot compute it stays
valid. dkify's own capture always writes the key, as an integer or `null`.

**Contract amendment X-2 (2026-10-05, agreed with the dk-os brief's X-2; binding).**
- **Why.** The pilot's compaction-recovery failure criterion (c) is "re-reads 3 or more files it
  had already read before the compaction". The `compactions[]` shape above X-2 gave DK-OS nothing
  to evaluate it with.
- **What.** Each `compactions[]` entry gains `rereads_after: int | null`: the number of distinct
  files read before that compaction that are read again after it, within the same run.
- **Source: DKOSPLAT-87's tool-call reader, never a second one (decided 2026-10-05, Philipp's
  rule: no two open PRs implement the same thing).** The calls come from the run's integration,
  `integration_for(run.agent).tool_calls(record, project_root) -> ToolLog` (#531, with #537's
  shell reads, both stacked on this branch). For Claude it reads the session log, main
  conversation only, within the record's [`started_at`, `ended_at`] window, and raises
  `Unmeasured` when there is no source. **A file read** is exactly what that PR's `score_run`
  counts in `files_read`: a `ToolCall.read` path, a `shell_reads` path or a `shell_partial` path.
  So `Grep`, `Glob` and `Edit` are not reads, and `cat`/`sed -n`/`head` through `Bash` are. That
  set comes from one shared helper beside `ToolLog`, which `score_run` also uses, so the two
  cannot disagree. **The split** uses the reader's own window: for a boundary at time B,
  "before" is `tool_calls({**record, "ended_at": B})` and "after" is
  `tool_calls({**record, "started_at": B})`. B is the `timestamp` of that `compact_boundary`
  line, which the compaction reader already parses for `compactions[]` (row 12). Spans are
  ignored: a file read again after a compaction is a re-read whatever its range, because the
  compaction dropped it from context.
- **Privacy (`[NOLOG]`, `[PRIVY]`).** The reader keeps paths in memory only to count them. Only
  the integer leaves the reader: no path, file content or tool output is stored on the record, in
  the transcript events or on the wire.
- **No source means null (`[LOUD]`).** Compactions recovered from hook events alone, a session log
  that cannot be read, or `tool_calls` raising `Unmeasured` give `rereads_after: null`, never `0`.
  `0` means a readable log showed no re-read.
- **Other producers.** The Rocksteady extractor fills it from OpenClaw compaction
  `details.readFiles` plus the later reads (the rocksteady brief; not here).
- **DKOSPLAT-87 owns the reader.** This feature writes no `tool_use` parser of its own. Its one
  addition there is the shared "files read" helper, which `score_run` is refactored onto with its
  behaviour unchanged. The PR body says the feature is stacked on #531/#537 and adds no second
  reader. The same rule covers DKOSPLAT-83/84/85/86/89/90: import or stack, never re-create. A
  copy that is truly unavoidable carries a test asserting equality with the canonical source.
- **Where it applies.** dkify's `dk.run.v3` shape (this brief's `contracts/dk.run.v3.md` and
  `run_projection_schema(3)`), and the #505 `dk.run.sync.v3` amendment (see "#505 handling").

Semantics dkify commits to:
- `compactions: null` means *not observable* (a non-Claude agent, or the capture failed). `[]`
  means *observed none*.
- `extensions: []` means *no extension loaded*, which is true for every dkify record made before
  this feature.
- `agent_profile` is always `null` from dkify's adapters, because a dkify invocation is one agent
  with no named instance. The field exists for Rocksteady's records.
- Unknown token counts are `null`, never `0`.

## Environment matrix (`[ENVSEP]`; derived before the design)

This repository has no kustomize overlays. Its "environments" are the places a dkify build
executes and the destinations its records reach. They were derived from the code paths below, not
assumed.

| Environment | Reached by this change? (derived from) | Topology there | Is the design correct there? |
|---|---|---|---|
| **Local dkify CLI**: a developer machine running headless Claude through `run_headless` (`dkify implement`, swarm, auto, dkd's in-process `run_headless`). This is the population of the 418 records. | **Yes.** Every headless Claude run passes `runtime/invoke.py:_await_agent`. The accounting, compaction capture and v3 projection reach every run. Context Mode only reaches runs where `claude.context_mode: true` and no `run_context.execution` (row 16). | Claude Code 2.1.289 (verified); Node 26.7.0 (verified); `~/.claude` shared with the developer's interactive sessions; `/tmp` shared by every process on the machine | **Yes.** This is the only environment where Context Mode is enabled. Isolation constraints P-1 to P-8 exist because `~/.claude` and `/tmp` are shared there. |
| **Hosted E2B runner**: DK-OS templates `dkos-standard` and `dkos-system`, running the worker `python -m dkify.execution` | **No, not until DK-OS re-pins.** `dk-os infra/e2b/runner-manifest.json`: `"sha": "a035f2d919687be14dd7950931d3d33205819935", "version": "3.0.0rc3"`, which is 71 commits behind `d61991a`, and `packages/contracts/dkify/dkify-pin.json` `ref` is the same SHA. After a re-pin, the accounting and compaction capture run inside the sandbox ledger, but the result leaves as `dk.execution.result.v2` with an embedded `dk.run.v2` (`worker.py:612-617`), and `ledger.save(..., export=False)` keeps operational sync out of the sandbox. | Sandbox user `user`, Node v24.21.0 (Dockerfile:21), dkify venv `/opt/dkify/venv`. **The Dockerfiles install no Claude Code CLI.** Whether `e2bdev/base` ships one is **unverified**. | **Accounting: yes** (it stays local to the sandbox ledger; the v2 result is valid thanks to row 6). **Context Mode: scoped out, enforced by mechanism.** `build()` forces it off whenever `run_context.execution` is set (row 16), so a repo that commits `claude.context_mode: true` cannot switch it on in a sandbox. The reasons are in the asymmetry ledger. |
| **Local dispatched execution**: `dkify.execution serve` and `local_worker.py`, running DK-OS-dispatched work on a developer machine | **Yes, the same worker path.** `execute()` builds `run_context["execution"] = identity(request)` (`worker.py:434-446`). | As in the local row | **Accounting: yes. Context Mode: off by the same mechanism.** A dispatched run is managed execution and is not part of the pilot. |
| **CI**: dkify `.github/workflows/ci.yml` (`test`, `wheel`, `schemas`, `runtime`, `hygiene` jobs) | **Yes, through its tests and checks.** The `schemas` job runs `python -m dkify.schemas --check`; `runtime` asserts the Claude argv (`-p`, `json`, `--max-budget-usd`); `hygiene` runs the credential-shape grep. | No `claude`, no `node`, no network to Anthropic | **Yes.** Every new test is hermetic: fixtures for envelopes, transcripts and hook events. The live tests are marked `live` and gated on `DK_CLAUDE_LIVE=1`, so they skip there. |
| **Run-sync destinations**: DK-OS `POST /v1/run-sync`, staging and prod alike | **Only through S7's negotiation** (row 9). A binding records `run_sync` once, at `dkify mesh enroll`, from that destination's `GET /v1/capabilities`. | Each DK-OS environment advertises its own capabilities | **Yes.** A destination that has not advertised `dk.run.sync.v3` gets v2 bytes identical to today's. |
| **Telemetry sinks**: Carbon `dk.run.v1` events, and OTLP | **Events: no change** (v1 is frozen; row 11). **OTLP: span attributes change** (row 24), but `telemetry.otlp.enabled` defaults to `false` (`config/__init__.py:117`) and its sink is gated on dk-alchemy#1597. | `https://otlp.datakinetic.com/v1/traces`, dormant | **Yes.** Nothing live consumes the changed attributes today (see the Runtime & health contract). |

**Asymmetries** (each carries a decision):

| Thing | Local CLI | Hosted E2B | CI | Decision |
|---|---|---|---|---|
| Context Mode opt-in | available, off by default | **forced off** | absent | **Deliberately not in hosted**, for four reasons. (1) The runtime bootstrap needs npm and network at template-build time, and DK-OS owns the template. (2) The package is Elastic License 2.0, whose hosted/managed-service limitation needs a human licensing ruling (Philipp) before dkify runs it for third parties. (3) The templates install no Claude CLI (unverified for the base image). (4) The pilot's question is local cost. **Tracked:** a DKDEVOPS-418 follow-up, "hosted Context Mode: licence ruling + template", which opens only on a go verdict. |
| Records reaching DK-OS | v3 once the binding recorded v3 (after S7, and after DK-OS pins) | v2 inside `dk.execution.result.v2`: cache, compactions and extensions are dropped | n/a | **Tracked as a dk-os follow-up** (`dk.execution.result.v3` carrying `dk.run.v3`). It is owned by the dk-os brief, not this one. dkify adds nothing to the frozen v2 result. |
| `tokensIn` in the hosted result | n/a | `= prompt` (uncached only) | n/a | **Deliberately unchanged.** `dk.execution.result.v2` is frozen (`[FROZN]`). The dk-os brief reads cost from `costCents` and the run record. |
| Claude CLI version | 2.1.289 (verified) | unknown | none | The pilot report states the version per run (`claude --version` recorded by the harness). The hook semantics are asserted by the live test, not assumed. |
| Node version | 26.7.0 | 24.21.0 | none | Bootstrap does not guess a version floor. It **probes** that Node honours `NODE_USE_ENV_PROXY` (a `fetch` to the registry must fail through the black-hole proxy) and records the Node ABI in the marker. A mismatch refuses the run. |
| `.claude/settings.json` in the target repo | the developer's checkout | whatever the repo committed at `sourceRevision` | n/a | The compaction recorders ride a per-run `--settings` file (row 13), so they reach every environment regardless of scaffold state. |

**Cross-environment reachability.**
- *Can a run on one machine affect another environment's Context Mode state?* No. Every piece of
  Context Mode state is per run (`<run>/cm`, `<run>/cfg`) or machine-local (`/tmp` lock and
  marker).
- *Can a staging capability upgrade a prod binding to v3?* No. `run_sync` is captured per binding
  at enroll. The binding key is `api_base|org_id|profile` (`operational_sync.py:75`), and a queued
  row keeps its destination (stranded rows do not migrate).
- *Does the defence survive its failure modes?*
  - A `DK_API_BASE` override does not re-negotiate: the enqueue path uses the binding's
    `api_base`, not the env.
  - A crashed holder releases the `flock` in the kernel.
  - A stale Context Mode marker in `/tmp` after a `SIGKILL` is an **open question**. The live
    verification kills a run and starts the next one (Verification, step 6). If the next run
    fails, the result is a blocker, never a workaround.

**Documentation and checks assert their environment.**
- The new `docs/tech/agents.md` section says "local headless runs only; forced off for dispatched
  executions".
- The byte-identity test names the wire versions it guards (v1, v2).
- The Context Mode refusal tests are false-tested in both directions: dispatched execution means
  off, local means on.
- The `otlp-spans.md` update states that the sink is dormant.

## Runtime & health contract (backend processes; `[OPSRD]`)

**N/A: no backend process.** This brief creates no CronJob, Deployment, service or cluster
workload. The Context Mode MCP server is a short-lived stdio child that Claude spawns per run on a
developer machine. It dies with the run, its lifecycle is bounded by the run's wall timeout, and
its lock is released by the kernel on exit. **Cluster reality checked: N/A, with this reason.**
Nothing here is deployed, the only cluster-side consumer (the OTLP collector behind
dk-alchemy#1597) is not enabled for dkify, and so no `kq.sh`/`grafana-check.sh` read could change
the design.

The brief **does change telemetry** (OTLP span attributes, row 24), so `[OBSTK]` applies:

- **Observability, through the EXISTING stack only (`[OBSTK]`)**:
  - **Emit path.** The existing one, unchanged: `telemetry/spans.py:spans_from_run` →
    `telemetry/otlp.py:encode` (OTLP/HTTP JSON `ExportTraceServiceRequest`, resource
    `service.name = "dkify"`) → the outbox and detached flush (`telemetry/exporter.py`,
    `telemetry/flush.py`) → `https://otlp.datakinetic.com/v1/traces`, with per-sink consent.
    No new client, exporter or dependency.
  - **Selector.** Traces, not logs: dkify is a CLI and ships no logs to Loki, so there is **no
    Loki selector**. The trace selector is `resource.service.name="dkify"`, span name `dk.run`,
    with attributes `gen_ai.usage.cache_read.input_tokens`,
    `gen_ai.usage.cache_creation.input_tokens`, `dk.compactions.count` and `dk.extensions`.
  - **Alert: a dormant / no-alert decision, recorded.** No alert ships with this. There is no
    backend process to stall, the OTLP sink is disabled by default, and dkify-side volume is near
    zero. A cost or compaction alert belongs with whichever DK-OS surface ingests `dk.run.v3`. Its
    as-code home would be dk-alchemy's `grafana/` via `grafana/scripts/sync-alerts.sh`, **out of
    scope here** (owned by the dk-os brief).
  - **Dashboard.** None in this brief. The pilot's evidence is the replay report, and a
    run-record dashboard is the dk-os brief's.
- **New observability paths introduced: NONE.** The stack is closed (OTel/Alloy → Loki/Mimir →
  Grafana). The run-record fields travel on the existing run-sync wire, and the span attributes
  travel on the existing OTLP encoder.

## Constraints (non-negotiable; carry into requirements verbatim)

**Process and identity**
- `[ENVSEP]` Context Mode is local-only, **enforced by `build()`**, not by documentation. Every
  run carrying `run_context.execution` has it forced off, and an explicit request there is
  refused. The PR body reproduces the environment matrix above and quotes the
  `runner-manifest.json` pin it was derived from.
- `[NODUP]` Build only via the Reuse map. Specifically:
  - **Do not implement** `sync_schema(3)`, `EXPORTS["dk.run.sync.v3"]`, `run_sync_schema` v3 or
    the v3 `enqueue`. Those are spec 030 S7 T071/T072.
  - **Do not re-implement** DKOSPLAT-83 (isolation flags and auto-memory env), -84 (stdin
    `DEVNULL`), -85 (`model_id` from `modelUsage`) or -86 (thinking tokens and the disjoint rule).
  - No sibling of `transcript_probe`, `liveness.acquire`, `dkd_runtime`'s layout or
    `compare_results`.
  - No new magic values outside the files named under "New magic values".
- `[ATTRB]` Every commit uses author `Dkify by Data Kinetic <dkify@datakinetic.com>` and ends with
  exactly:
  ```
  Buy the ticket. Take the ride.

  Co-Authored-By: Dkify <dkify@datakinetic.com>
  ```
  Never add `Co-Authored-By: Claude …`, `🤖 Generated with …` or `Written by …`. The rule file is
  `.dk/memory/attribution.md`. If they ever disagree, the file wins.
- `[WHY1]` Commit and PR subjects carry the scope and the why, e.g. `[DKDEVOPS-418]
  feat(run): record cache reads/writes and compactions — the record understated input by
  1-3 orders of magnitude`. PR bodies follow Problem → Changes → Evidence → Verify.
- `[WHY1]` **The issue trail lives in Plane, under DKDEVOPS-418.** Before PR-B opens, create
  three sub-items and quote their ids in every PR body:
  1. "Hosted Context Mode: licence ruling + E2B template". Owner Philipp. The licence ask goes on
     the item as a comment with a real @-mention of Philipp, never only in the PR.
  2. "CTXBG/REREAD read `tool_call` events the ledger never writes".
  3. "`pipeline/auto.py` token rollup turns unknown into 0".
  Items 2 and 3 default to the DKDEVOPS-418 assignee, to be triaged at the pilot go/no-go
  (default 2026-10-11).
  Each PR merge gets a `[DONE]`/`[FAIL]`/`[WIP]` status comment on DKDEVOPS-418 with specifics.
  The close carries an outcome comment.
- **CI unblock, verified 2026-10-05.**
  - Branches cut from `origin/release/3.0` fail the `no secrets, no baked paths` job, because
    `_research/unify/DK-OS-v3.json:1125` and `DK-OS-v3.md:1244` quote a key-shaped `AKIA`
    placeholder (`AKIA` followed by sixteen zeros). The guard pattern is
    `AKIA[0-9A-Z]{16}`, at `.github/workflows/ci.yml:572`.
  - Every open release/3.0 PR carries the identical two-line rewrite to `AKIA<placeholder>`:
    commit `498e736736` ("fix(research): stop the key-shaped placeholder failing the secret
    scan", author `Dkify by Data Kinetic <dkify@datakinetic.com>`, already ending in the
    canonical trailer), from #506's branch `feat/030-s4-run-sync-recovery`. Nick closed #518, the
    standalone version, without comment.
  - Until `release/3.0` itself carries the fix, **every** implementation branch for PR-B, PR-C
    and PR-D cut from `release/3.0` **must** `git cherry-pick 498e736736` as its own first commit.
    PR-A rides `docs/030-spec-kit`, which already carries it as `448c7e8`. Do it **without `-x`**: `-x` appends a
    line after the trailer, and the trailer block must stay last under `[ATTRB]`.
  - Once release/3.0 carries the fix, a rebase drops it as already applied.
  - Never write that placeholder literally anywhere else: not in tests, docs or this feature's
    spec.
- `[VERLOG]` PR-B and PR-C each append one entry to `docs/releases-3.0.md` under the current
  candidate section, in the same PR as the code. PR-D is repo-only tooling plus evidence and adds
  none. Never edit prior entries. The version bump stays with dkify's
  release PR, per its release process; this is the repo's application of the tag, cited in row 33.
- `[PROOF]` Every completion claim in a PR body quotes the command and its output (see
  Verification). Anything not yet proven is an unchecked box that says what would unblock it.
- `[GATENEG]` Every new check ships with a planted violation that it is shown to block: the v2
  byte-identity test, the hook-prefix test, the dispatched-off test and the
  compaction-attempt test (Verification steps 1, 3, 5 and 7).
- `[NOSECRET]` No secrets in git. The npm integrity is a public digest, not a credential. Never
  commit a transcript, `<run>/cm/` or a Context Mode session DB; `.dk/runs/` is already
  gitignored. The `hygiene` job's credential-shape grep must pass on the branch.
- `[TYPED]` New fields are typed (`int | None`, `list[dict] | None`, `str | None`). The hook-event
  and envelope parsers type-check every value at the boundary and never pass a non-`int` count
  through (`type(x) is int`, rejecting `bool`, as `run_sync._validate` does). Schema validation
  (`[ZVAL]`) is the outbound guard.
- **Human-merged, never auto-merged** (a guideline: there is no CI check for it). These PRs change a wire contract and execute third-party
  (ELv2) code: architecture- and security-shaped, `draft_only` in Rocksteady's authority matrix.
  PR-C carries a `## ⛔ HOLD MERGE — needs human sign-off (Philipp or Nick)` banner that narrates
  the blast radius: "only projects that set `claude.context_mode: true`, local runs only;
  dispatched runs forced off; `~/.claude` untouched, proven by test".

**Wire contract**
- `[FROZN]`
  - `schemas/dk.execution.v2.json`, `dk.run.sync.v2.json`, `dk.run.v2.json` and
    `dk.routing.v1.json` stay byte-identical. `.dk/scripts/check-frozen-schemas.py` must exit 0,
    with `PINNED` unchanged.
  - `dk.run.v3.json` is **not** added to `PINNED` until DK-OS pins it (030 FR-055). That stays an
    unchecked box in the PR body.
- `[VERSN]` A new shape is a new version file. `schemas/dk.run.v3.json` is **generated** from
  `run_projection_schema(3)` through `EXPORTS`, never extracted by hand. `schemas/dk.run.v1.json`
  (the generated ledger-record schema) changes additively and is regenerated in the same commit
  as `Run`/`TokenUsage`.
- `[ZVAL]`
  - Every v3 projection passes `run_sync._validate` against `run_projection_schema(3)` before it
    can be queued; `project_sync_run` already raises.
  - The hook-event parser validates types (`trigger ∈ {auto, manual}`, ints ≥ 0, a timezone-aware
    `at`) and drops a malformed line with a transcript note. It never crashes the run close and
    never writes an unvalidated value.
- **v1/v2 byte-identity is the first test written (red first).** Given a record carrying all the
  new fields, its v1 and v2 projections, its telemetry scrub and its hosted result `run` are each
  byte-identical (RFC 8785 `canonical_bytes`) to those of the same record with the fields removed.
  This must land in the PR that adds the `TokenUsage` fields.
- **#505 handling (decided).** #505 is Philipp's, CHANGES_REQUESTED by Nick on 2026-09-28. The
  requested change (doctor codes DK065/DK066) is already in `54742f5`, and the merge is held until
  `v3.1.0rc1` is tagged.
  - **Do not rewrite** #505's reviewed commits.
  - Add **one follow-up commit** on `docs/030-spec-kit`, scoped `docs(030): dk.run.sync.v3
    carries dk.run.v3 (DKDEVOPS-418)`, which changes only:
    - `contracts/dk.run.sync.v3.md`: the `run` row becomes "`dk.run.v3` (contract owned by the
      DKDEVOPS-418 spec)", and names the v3 record fields including `compactions[].rereads_after`
      (amendment X-2: optional, `int | null`, null when unknown); Storage gains
      `schemas/dk.run.v3.json`, generated from `run_projection_schema(3)`, under the same PINNED
      rule; Invariant 1 also covers the record fields.
    - `spec.md` FR-054: "v2 + `feature.stage_status` in `dk.stage-status.v2` form, and `run` is
      `dk.run.v3`".
    - `tasks.md` T071: "consumes DKDEVOPS-418's `_WIRE[3]` and `run_projection_schema(3)`; adds
      `sync_schema(3)` and its export".
    - US-7's first scenario: "…and its `run` validates against `dk.run.v3`".
  - Post one comment on #505 naming the commit and DKDEVOPS-418.
  - This keeps one v3 with one owner per half: the record here, and the envelope plus negotiation
    in S7.
- **Merge order (coordinate; never duplicate).**
  1. DKOSPLAT-83 (`fix/dkosplat-83-headless-isolation`), -84 (`fix/dkosplat-84-stdin-devnull`),
     -85 (`fix/dkosplat-85-record-model`) and -86 (`fix/dkosplat-86-thinking-tokens`) merge to
     `release/3.0` first, in any order. **PR-B and PR-C rebase onto them; PR-D follows B and C.** Rows 1, 2, 5, 13 and
     24 edit the same lines.
  2. Before 86 merges, raise on it, citing 85's `sonnet-webfetch` fixture, that `usage` omits
     secondary-model calls and that row 1 switches the source to the `modelUsage` sum. If 86
     adopts the sum, row 1 shrinks to the cache fields. Either way, the disjoint rule stays 86's.
  3. #506 (S4, `run_sync.py`, `operational_sync.py`, `ledger/store.py`) and #507 (S2,
     `config/registry.py`, `schemas/__init__.py`) touch neighbouring hunks. Rebase onto whichever
     has merged; the hunks do not overlap (`envelope()` in #506, `stage_evidence` and
     `dk.stage-status.v2` in #507).
  4. S7 (T070–T074) builds on PR-B.
- **Delivery slicing** (superseded 2026-10-06 by Retarget: one PR, the record; PR-C/D/E do not exist). Original slicing, for the record:
  - **PR-A, the contract:** the #505 follow-up commit above, plus this feature's
    `contracts/dk.run.v3.md` in its spec directory (with the schema block above, verbatim).
  - **PR-B, the record:** reuse rows 1–8, 11–14, 24, 25 and 31–33. It holds the cherry-pick, the
    byte-identity test, the accounting, compaction capture and `dk.run.v3` schema, and the spans
    and contract-doc update.
  - **PR-C, the opt-in:** rows 15–23. It holds the config key, runtime bootstrap, isolation, lock
    and dispatched-off mechanism, and the `docs/tech/agents.md` section.
  - **PR-D, the pilot:** rows 27–30. It holds `scripts/context-mode-replay.py` and the committed
    pilot report under the spec's `verification/`.
  - **PR-E, 3.5:** row 34, landed after the #508–#512 stack brings `.dk/specs/001-dkv3-port/` to
    `main`. Until then it is an explicit unchecked box in PR-B's body.

**Accounting**
- `[ROOTC]` The root causes, named in PR-B's body:
  - `parse_envelope` reads two fields of `usage`.
  - `usage` itself covers only the main-loop model. Verified: in 85's `sonnet-webfetch` fixture,
    `usage` equals the Sonnet `modelUsage` entry, Haiku's 189/41 appear only in `modelUsage`, and
    `total_cost_usd = 0.0333433 + 0.000394`.
  - The fix is at the source (row 1), not in a consumer.
- `[WHOLE]` Every site that enumerates token keys was considered, and the PR lists the outcome for
  each:
  - `run_sync.py:84` (v1/v2 kept, v3 extended);
  - `telemetry/project.py:48-52` and `telemetry/validate.py:96` (frozen v1, deliberately
    unchanged);
  - `pipeline/auto.py:1207` (extended);
  - `telemetry/spans.py:153-154` (extended);
  - `execution/worker.py:527-528` (frozen result, unchanged).
  The PR quotes `git grep -n '"thinking"' -- src` after the change, with every hit classified
  as frozen three-key, five-key or not a token site. An unclassified hit is a defect.
- **Unknown is null, never zero.** This applies to new fields. The pre-existing `None → 0` rollup
  in `pipeline/auto.py` is kept consistent for the five keys and recorded as a follow-up (Out of
  scope), because changing it alters existing parent records.

**Compaction capture**
- `[LOUD]` A failed capture is `compactions: null` plus a transcript event, never `[]`.
- The recorder hook **always exits 0**. A PreCompact hook must never block or alter a compaction.
- The recorder imports no dkify (an inline body run by `sys.executable`) and writes each event as
  one `O_APPEND` line, keeping only `hook_event_name`, `trigger`/`source`, `session_id`,
  `transcript_path` and an `at` stamped by the hook. `custom_instructions` is dropped at the
  source.
- Every hook command and every path is assembled with `shlex.quote`, because checkouts live under
  paths with spaces.
- Only transcript boundaries at or after `run.started_at` count.

**Context Mode opt-in: isolation and safety (P-1 … P-10; each is a test)**
- **P-1, pin.** Exactly `context-mode` **1.0.169**, from the shipped `package-lock.json`. The
  package itself must match the integrity
  `sha512-94JIaFuLjF9SO2BsGTrbGtyT44K95+9OC8BdbaL/UT76xOkanJLfUR5CzmNw+GELXZQqH4nBrKg9wjBnSFkVnQ==`.
  Never `latest`, never a range. Bumping the version is its own PR.
- **P-2, bootstrap never runs package scripts it does not need.**
  - The install is `npm ci --ignore-scripts --no-audit --no-fund` into a generation directory.
    Context Mode's `postinstall` writes `~/.claude/plugins/installed_plugins.json`, the plugin
    cache and `~/.claude/settings.json` (`scripts/postinstall.mjs:120-157`). It **never** runs.
  - Then `npm rebuild better-sqlite3 --ignore-scripts=false`, for that one native dependency
    only.
  - Then probe it with `node -e "new (require('better-sqlite3'))(':memory:').close()"`, the probe
    `hooks/ensure-deps.mjs` itself uses.
  - Then write the marker. Its identity is `{version, lock sha256, node path, node version,
    process.versions.modules, platform-arch}`.
  - The ELv2 package is **downloaded by the user's bootstrap, never shipped in the MIT wheel**.
- **P-3, never `start.mjs`.** The MCP server is
  `{"type": "stdio", "command": <marker's absolute node>, "args": ["<runtime>/node_modules/context-mode/server.bundle.mjs"], "env": {"CONTEXT_MODE_DIR": "<run>/cm", "CTX_FETCH_STRICT": "1", "NODE_USE_ENV_PROXY": "1", "HTTPS_PROXY": "http://127.0.0.1:9"}}`.
  It is named exactly `plugin_context-mode_context-mode`, because the hooks hard-code
  `mcp__plugin_context-mode_context-mode__*`. `start.mjs` writes `~/.claude/settings.json` and
  starts a background `npm install`.
- **P-4, hooks are rewritten, never used raw.**
  - Take `hooks/hooks.json` from the vendored package and resolve `${CLAUDE_PLUGIN_ROOT}` to it.
  - Prefix every command with `CLAUDE_CONFIG_DIR=<run>/cfg NODE_USE_ENV_PROXY=1
    HTTPS_PROXY=http://127.0.0.1:9` and the marker's absolute `node`.
  - Merge the result with dkify's recorders into `<run>/claude-settings.json`.
  - Without the prefix, the hooks write `~/.claude/context-mode/` and copy `~/.claude/CLAUDE.md`
    into the session DB, even with `--setting-sources ''`.
  - Their `ensure-deps.mjs` slow path runs `npm install`, `npm rebuild` or `codesign` at hook time
    when the native module is missing or mismatched. P-2's marker check plus the proxy make that
    path fail closed instead of fetching.
  - A test pins the set of hook events (`PostToolUse`, `PreCompact`, `PreToolUse`,
    `UserPromptSubmit`, `SessionStart`, `Stop`) and asserts that every command carries the prefix.
    Planted violation: one un-prefixed command fails the test.
- **P-5, never `CLAUDE_CONFIG_DIR` or the proxy pair in `ArgvSpec.env`.** The first would relocate
  Claude's own config, credentials and session log, so `transcript_probe` would look in the wrong
  directory. The second would black-hole Claude's API calls. Both belong only on the hooks'
  commands and the server's `env`.
- **P-6, permission `ask` rules refuse the run.** A Context Mode run is refused, naming the file
  and the rules, when `.claude/settings.json` or `.claude/settings.local.json` declares any
  `permissions.ask` entry. The Context Mode hooks honour those rules even under
  `--dangerously-skip-permissions`, and headlessly an `ask` is a hard block.
- **P-7, the verified invocation, exactly.**
  ```
  claude -p "$BODY" --output-format json --setting-sources project,local
    --mcp-config $RUN/mcp.json --strict-mcp-config --settings $RUN/claude-settings.json
    --disallowedTools mcp__plugin_context-mode_context-mode__ctx_upgrade
    [--model …] [--max-budget-usd …] --dangerously-skip-permissions < /dev/null
  ```
  - The env is `CONTEXT_MODE_DIR=$RUN/cm CTX_FETCH_STRICT=1 CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`.
  - Each variadic flag (`--mcp-config`, `--disallowedTools`) is followed by another option, never
    by the prompt.
  - The `-p` and `--output-format json` order is 83's.
- **P-8, serialized machine-wide.** One Context Mode run at a time per machine, through the
  `/tmp/dkify-context-mode.lock` `flock` (row 19). Waiting does not consume the waiter's wall
  timeout; the lock is taken before `agent_process.run`. A wait past `spec.timeout_s` closes the
  record as `outcome = "timeout"`, with `result.timeout = {"reason": "context-mode-lock",
  "limit_s": …}` (the shape `_await_agent` already writes at `invoke.py:397`) and `error`
  naming the holder's run id and pid. Context Mode writes its
  markers to `$TMPDIR` and hard-codes the "server running" marker to `/tmp`. `TMPDIR` is **not**
  overridden per run: deep per-run paths would break tools that bind Unix sockets under `TMPDIR`
  (a 104-byte path limit on macOS).
- **P-9, proof of load.** `extensions` is stamped only when Context Mode left session state under
  `<run>/cm/`. The live test pins the exact file. If it requested but did not load: `extensions:
  []`, `result.context_mode.loaded: false`, the transcript event `context_mode_not_loaded` and a
  stderr warning (`[LOUD]`).
- **P-10, privacy.** `<run>/cm/` and `<run>/cfg/` hold tool output and live under the gitignored
  `.dk/runs/`. Nothing from them is ever projected (`[NOLOG]`, `[PRIVY]`). Only `extensions`
  leaves.

**Pilot harness**
- The arms are set through each throwaway worktree's `.dk/config.yaml`, never through a
  `functools.partial` passed as `implement_task(invoke=…)` (the row 27 trap).
- Both arms run in the same worktree recipe (`git worktree add <tmp> <commit_sha>^`), with the
  same model alias as the original run, the same forced-compaction env, the same SPEND per-run
  budget and the same Context Mode-off reviewer.
- **No egress.** The harness sets `DK_TELEMETRY=0` and asserts that `load_binding(worktree) is
  None` before any run, so no replay row can reach DK-OS.
- **It runs the dkify under test.** dk-os pins `version: 3.0.0rc3` in `.dk/config.yaml`, and
  `pin.require` (`pin.py:99`, reached from `build()`) **refuses** a non-editable dkify of any other
  version. It only warns for `provenance == "editable-source"` (`pin.py:90-91`). So the harness
  runs from the feature worktree's editable dev venv
  (`.dk/.venv/bin/python scripts/context-mode-replay.py …`) and asserts that
  `pin.evaluate(worktree).kind in ("ok", "warn")` before the first case. It never edits the dk-os
  pin.
- A case's `outcome` comes from the TaskOutcome status, then the review verdict:
  - `done` plus an approved review → `pass`;
  - `done` plus findings → `partial`;
  - `gate_failed`, `rejected` or a rejected review → `fail`;
  - `model_error`, `timeout` or `no_result` → `error`;
  - `gate_unavailable`, `config_error`, or a base commit that cannot be checked out →
    `unrunnable`.
- **No combined score** (Brook Miller's `[NOCOMP]` and `[UNSAID]`, kit `memory/bm-tags.md`).
  - Every metric is printed per arm in its own column.
  - The report prints, verbatim, "These metrics are reported independently. No overall score is
    calculated."
  - The go rule is the `compare_results` conjunction, which is not a weighted score.
  - The report has a "What this pilot does not say" section (see Out of scope), and a "What would
    make this verdict wrong" section naming at least nondeterminism at N=10 and the one-repo
    sample.
- **Forced compaction** is env-driven auto-compaction within one session. `/compact` on
  `--resume` is **not** used, so no per-run deltas of cumulative usage are needed. If it is ever
  added, it must compute them from `result.usage_basis`.

**Enforcement map** (the tag law: a constraint with no test is a guideline, and says so)

| Constraint | Enforced by |
|---|---|
| v1/v2 byte-identity, `[FROZN]` | `tests/test_run_sync.py` byte-identity cases; `.dk/scripts/check-frozen-schemas.py` (the `[FROZN]` tag); `tests/test_frozen_contracts.py` |
| `[VERSN]` (v3 generated) | CI `schemas` job: `python -m dkify.schemas --check`; `tests/test_run_sync.py` asserts `schemas/dk.run.v3.json` equals `run_projection_schema(3)` |
| `[ZVAL]` | the v3 projection raises on an invalid record (test); hook-event parser cases (test) |
| Unknown is null | Acceptance 3, 7 and 10 as tests |
| P-1 pin | a test reads the shipped `package-lock.json` and asserts `context-mode` is `1.0.169` with the integrity above |
| P-2 no package scripts | a test asserts the bootstrap's command list contains `npm ci --ignore-scripts` and never `npm install`, `start.mjs`, or `npm rebuild` without the `better-sqlite3` argument |
| P-3 / P-5 / P-7 argv and env | a golden argv/env test for `headless_invoke` with Context Mode on and off; `ArgvSpec.env` never contains `CLAUDE_CONFIG_DIR` or `HTTPS_PROXY` |
| P-4 hook rewrite | the hook-set and prefix test, with a planted un-prefixed command |
| P-6 `ask` refusal | refusal test for `settings.json` and `settings.local.json` |
| P-8 serialization | a two-process `flock` test plus live step 6 |
| P-9 proof of load | the not-loaded test (an empty `<run>/cm/` gives `extensions == []`) |
| X-2 `rereads_after` (distinct re-reads; null without a source) | Acceptance 8a and 8b as tests, with the planted violation in Verification 3; a test that `score_run`'s `files_read` and the rereads helper use the same "files read" set |
| P-10, `[NOLOG]`, `[PRIVY]` | the existing `tests/test_telemetry_projection.py::test_whitelist_real_run_record`, extended with a record carrying the new fields |
| Context Mode forced off when dispatched (`[ENVSEP]`) | worker test plus its planted violation (Verification 7) |
| Hygiene and secret shapes | CI `hygiene` job |
| **Guidelines (no CI check; verified by the PR checklist):** human merge; merge order; delivery slicing; #505 handling; the 3.5 record; the Plane trail | the PR body's checklist, each item ticked only with a link or quote |

## Out of scope

- Since 2026-10-06 (Retarget): US-4, US-5 and US-6, SC-4, SC-5 and SC-7, and reuse rows 15–23, 27–30 and 34 are out of scope here. They are moot on 3.0 or moved to the 3.6 feature, as the Retarget section says.

- The `dk.run.sync.v3` envelope, its feature section and capability negotiation (spec 030 S7,
  T070–T074). So is DK-OS's consumer half: vendoring v3, advertising it in `/v1/capabilities`,
  storing the fields, and dashboards and alerts on them (the dk-os brief). And so is Rocksteady
  populating `agent_profile` (the rocksteady brief).
- `dk.execution.result.v3` and any hosted Context Mode. Hosted Context Mode is tracked as a
  DKDEVOPS-418 follow-up that opens only on a go verdict and needs a licence ruling.
- Re-implementing DKOSPLAT-83, -84, -85 or -86.
- Context Mode for non-Claude agents: refused, never ignored.
- `CTXBG`/`REREAD` scoring.
  - They count tool names containing "read" (`tags/budgets.py:196,239-240`), which Context Mode
    renames, so they are **excluded from pilot comparisons**.
  - Separately, they are **present but inert** for headless runs. `score_run` reads `tool_call`
    transcript events that nothing in `src/` emits (`git grep '"tool_call"' -- src` hits only the
    reader at `budgets.py:233`).
  - Tracked as a DKDEVOPS-418 follow-up, "CTXBG/REREAD read events the ledger never writes".
- The pre-existing `None → 0` token rollup in `pipeline/auto.py`. Tracked as a follow-up.
- A per-model token breakdown on the wire.
- **What this pilot does not say.**
  - Ten replayed tasks are an indicative sample of one repo's `dk-implement` work. They do not say
    how Context Mode behaves on other repos or commands, on swarms (which it serializes), on
    interactive sessions, or without forced compaction.
  - Peak per-call context is computed by the harness from transcripts. It is local evidence, not a
    wire field.
  - `rereads_after` counts only what DKOSPLAT-87's reader calls a file read: a read tool naming a
    file, and plain shell reads (amendment X-2). A file the Context Mode arm reads through a
    `ctx_*` tool that names no file, or through a shell command the parser cannot classify, is not
    counted, so re-reads are a lower bound, and possibly a lower one for that arm. The pilot
    reports `rereads_after` per arm and does not gate on it.
  - A go verdict says "adopt for local opt-in", never "enable by default".

## Assumptions (each may be challenged with evidence)

1. **`modelUsage` sums are authoritative**, and each entry's `outputTokens` includes its
   `thinkingTokens` in the same way `usage.output_tokens` does. Evidence: in 85's Haiku fixture,
   both sources give 45 output and 26 thinking. Challenge: a fixture where they differ. In that
   case keep the sum and record the delta.
2. **Hook semantics on Claude Code 2.1.289** (verified 2026-10-05):
   - PreCompact and `SessionStart(source=compact)` fire in `-p` mode;
   - the matcher `"compact"` selects the post-compaction SessionStart;
   - the transcript writes `{"type":"system","subtype":"compact_boundary","compactMetadata":{trigger, preTokens, postTokens}}`
     on success only, with an ISO `timestamp` on the line.
   The live test re-asserts all of this. A newer CLI that changes it fails that test, never
   silently.
3. **`server.bundle.mjs` needs only Node built-ins plus `better-sqlite3`** (its imports are
   `node:*`; the hooks import their siblings and `ensure-deps.mjs`). So `npm ci` from the lock
   plus a rebuild of that one native module is a complete runtime. Challenge: a live run whose
   `ctx_*` tools do not answer.
4. **`/tmp` is the only machine-wide collision point**, so serializing is sufficient, on a
   **single-user** machine. On a shared one, a lock file created by user A in `/tmp` is not
   writable by user B. That collision is Context Mode's own marker problem too, so it is a
   multi-user limitation, not handled here. A `PermissionError` on the lock is a loud refusal,
   never a skip. Challenge: two serialized runs that still interfere.
5. **The dk-os ledgers hold enough candidates.** `_dkv3/dk-os/.dk/dkify.sqlite` on Philipp's
   machine holds 36 claude `dk-implement` `done` runs with `commit_sha`, dated 2026-09-28 to
   2026-10-01, and `dk-os/.dk/dkify.sqlite` adds 15. `commit_sha^` is the pre-task tree.
6. **Cost fits the SPEND caps.** A sample dk-os task cost $1.11 over 21 turns. Twenty arms plus 20
   reviews under forced compaction are expected to stay under the $50 `usd_per_feature` cap, and
   the harness halts and reports if they do not.
7. **The OTLP sink has no live consumer for dkify spans** (`telemetry.otlp.enabled: false` by
   default; dk-alchemy#1597 gates the sink). So realigning `gen_ai.usage.input_tokens` to the
   semconv cache-inclusive meaning breaks no dashboard.
8. **"Context size" on a multi-call run is total input volume**, summed over calls. That is what
   cost tracks, not peak window occupancy. Consumers must not label it "peak context". The pilot
   reports peak per-call context separately (Out of scope).

## Verification

How the result is proven against reality. PR bodies quote the commands and the output, and
anything unverified stays an **unchecked** box with what would unblock it.

1. **Red first, then green (PR-B).**
   - `.dk/.venv/bin/pytest -q tests/test_run_sync.py -k "byte_identical or v3"` fails before the
     projection fix and passes after it.
   - **Planted violation:** revert `project_sync_run`'s per-version `tokens` rebuild, and the v2
     byte-identity test must fail. Quote both runs.
2. **The wire gates.**
   - `python3 .dk/scripts/check-frozen-schemas.py; echo $?` gives `0`.
   - `python -m dkify.schemas --check` reports no drift.
   - `pytest tests/test_schemas.py tests/test_frozen_contracts.py tests/test_dkos_run_sync_contract.py -q`
     is green.
   - `git diff origin/release/3.0 -- .dk/scripts/check-frozen-schemas.py` is empty.
3. **Fixture accounting.**
   - The two 85 fixtures and the two 86 fixtures (`tests/fixtures/claude-envelopes/haiku-thinking{,-off}.json`)
     reproduce Acceptance 1–3 exactly.
   - A hand-built transcript and hook-event fixture reproduces Acceptance 5–8b.
   - **Planted violation:** count PreCompact events as compactions, and Acceptance 5 must fail.
   - **Planted violation (X-2):** count a path once per read instead of once per distinct path, and
     Acceptance 8a must fail.
4. **Live single run, Context Mode off** (`DK_CLAUDE_LIVE=1`). Run one `dk-plan`-sized headless
   run in a scratch dkify project:
   - the record has integer `cache_read`/`cache_write`;
   - `Σ modelUsage.costUSD == cost_actual_usd`;
   - `extensions == []`;
   - `compactions == []`, run without forced compaction;
   - with `CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000 CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=38` on a task
     with at least two tool rounds past the threshold, `compactions` has at least one entry whose
     `tokens_before` equals the transcript's `preTokens`.
   Quote the record excerpt.
5. **Live single run, Context Mode on.**
   - `dkify agents context-mode bootstrap` succeeds. Quote the marker identity.
   - Snapshot `find ~/.claude ~/.npm -path '*/projects/*' -prune -o -type f -print0 | xargs -0 shasum`
     before and after the step-4 run (Context Mode off), and again before and after the same task
     with Context Mode on.
   - The Context Mode-on change set must be a subset of the Context Mode-off change set (SC-4),
     `~/.claude/context-mode/` must be absent, and the record must be stamped
     `context-mode@1.0.169`. Quote both change sets.
   - A `curl -s localhost:3000/health | jq` step is blocked and `git status` is untouched,
     confirming the routing behaves as verified.
   - **Planted violation:** drop the `CLAUDE_CONFIG_DIR` prefix from one hook, and the Context
     Mode-on change set must gain paths outside the Context Mode-off set (`~/.claude/context-mode/`
     appears).
6. **Serialization and crash recovery, live.**
   - Start two Context Mode runs from two scratch projects at once. The second's transcript shows
     `context_mode_wait` with the first's pid and run id, and the wall-clock intervals of the two
     agent children do not overlap.
   - Then `kill -9` a Context Mode run mid-flight and start another. It must start and its `ctx_*`
     tools must answer.
   - [ ] If that fails, record a blocker on DKDEVOPS-418 with the stale-marker path. Never add a
     workaround that deletes `/tmp` files blindly.
7. **Dispatched-off mechanism.**
   - A worker test (`tests/test_execution_worker.py` style) with `claude.context_mode: true` in
     the repo config shows no `--settings …context-mode…` arguments, no `CONTEXT_MODE_DIR`, and a
     `context_mode_off` transcript event.
   - **Planted violation:** remove the `run_context.execution` check, and the test must fail.
8. **Pilot replay (PR-D), live.** Run
   `.dk/.venv/bin/python scripts/context-mode-replay.py --ledger <dk-os ledger> --ledger <second ledger> --repo <dk-os checkout> --cases 10`
   (the editable venv; see "It runs the dkify under test"). Commit `matrix.json` with no paths
   (no `transcript_path` or `worktree_path` values; P-10), the `dk.routing-comparison.v1` report and the per-arm metric
   table under the spec's `verification/`. Quote:
   - the exercised and unrunnable counts;
   - the per-arm passes, Σ and median cost, median peak per-call context, compactions per run,
     bailed attempts, median `rereads_after` per compaction and wall time;
   - `eligible` and why.
   Post the report on Plane DKDEVOPS-418 with an @-mention of Philipp for the go / no-go /
   extend decision. The default due date is the fortnight close, **2026-10-11**, unless
   re-planned on the item.
   - [ ] Philipp's decision recorded on DKDEVOPS-418.
9. **The cross-repo and the held halves**, explicit unchecked boxes until they land:
   - [ ] DK-OS pins `dk.run.v3`/`dk.run.sync.v3` (dk-os brief). Only then add both to `PINNED`
     in a separate PR.
   - [ ] Spec 030 S7 (T070–T074) delivers `dk.run.sync.v3` with `run: dk.run.v3`. The live
     DK-OS staging receipt for a v3 envelope is quoted there.
   - [ ] PR-E: the `DKDEVOPS-418-B001` entry in `.dk/specs/001-dkv3-port/memory/blockers.md` on
     dkify `main`, after the #508–#512 stack lands. Its text:
     - **Workaround:** none in core. 3.5 has no headless worker, envelope or run ledger
       (`runlog.py`'s `dk.task-attempt.v1` has no usage source), so `dk.run.v3` capture and the
       Context Mode opt-in have no in-core half.
     - **Status:** Active.
     - **Affects:** DKDEVOPS-418 on 3.5.
     - **Needs:** a 3.5 capture point (the agent-harness hook feeding the run seam) and dkify-ops
       C3 for `dk.run.sync.v3`.
10. **Full suites.** `.dk/.venv/bin/pytest -q`, the wheel-mode PR job, `dkify tag check`
    (`[FROZN]`, `[NOHRN]`, `[NOLOG]`) and CI's `hygiene` job are green on the PR head. Quote the
    summary lines.
