# Feature specification: a measured Context Mode lane for dkify 3.6 sessions and their workers

**Feature**: `004-context-mode-36`   **Branch**: `feat/dkdevops-418-context-mode-36` (feature recorded as active; the PR branch is fixed by the brief)   **Created**: 2026-10-06
**Input**: `briefs/01-context-mode-36-lane.md` (DKDEVOPS-418, binding, with Philipp's decisions of 2026-10-06: R1 = A, R2 = C, R3 = B). dk-os moved to dkify 3.6, where the work is done in the operator's own Claude Code session and its `dk-worker` subagents, and 3.6 records nothing about what those sessions cost. Give 3.6 a record of which session did each task attempt, an honest per-attempt measurement of tokens and compactions read from that session's transcript, a projection of each attempt to the shared `dk.run.v3` contract for DK-OS, a pinned and reversible per-session opt-in to Context Mode (`context-mode` 1.0.169, Elastic-2.0), and a serial forced-compaction replay of recent dk-os tasks with and without it, so DK-OS spec 012 can rule keep / drop / dkify default on DK-OS records rather than on a vendor's percentage.

## User scenarios

### US1 — Every attempt names its session (P1)

The person judging a run needs to know which Claude Code session produced each task attempt, so the session's transcript can be found without guessing. Today an attempt carries no session identity at all.

**Why this priority**: every measurement in this feature starts from the session id on the attempt. Without it nothing can be measured, for any cohort.

**Independent test**: an attempt recorded from a Claude Code shell carries the session id; one recorded outside Claude Code carries no such key, and every existing reader of the attempt record behaves as before.

**Acceptance scenarios**:

1. **Given** a Claude Code session, **When** the agent runs `dkify task verify T012` through its shell tool, **Then** the attempt record carries `agent_session_id` equal to the session's id, and each gate entry on it carries the gate command that ran (with secrets redacted).
2. **Given** a `dk-worker` subagent in a swarm worktree, **When** it runs `task verify`, **Then** the attempt carries the parent session's id (the only id a subagent's shell can see), and the line survives the swarm merge's mirror into the lead's log unchanged.
3. **Given** `task verify` run from a plain terminal or CI, **When** the attempt is recorded, **Then** it has no `agent_session_id` key, and the frozen attempt-record fixture test still passes (fields are added, none renamed or removed).

### US2 — Honest input accounting and compactions per attempt (P1)

Philipp wants, for each attempt, its uncached input, cache-read and cache-write tokens, its output and thinking tokens, and every completed compaction with its before and after size. Unknown is shown as unknown, never as zero.

**Why this priority**: the pilot's measure (input tokens per verified task) and the compaction evidence both come from here.

**Independent test**: recorded transcript fixtures (structure only) yield the hand-computed sums, and each planted accounting mistake fails its test.

**Acceptance scenarios**:

1. **Given** an attempt whose session wrote a transcript, **When** capture runs, **Then** exactly one `task.usage` event is appended to the project's event log with five disjoint token counts, where `prompt` is uncached input only and `completion` excludes thinking.
2. **Given** a transcript that writes one API message as several lines repeating its usage, **When** capture sums it, **Then** that message counts once. *(Planted violation: summing per line must fail the test.)*
3. **Given** an attempt done by a subagent, **When** capture runs, **Then** it reads that subagent's own transcript and counts its lines, all of which are marked sidechain. *(Planted violation: skipping sidechain lines must fail the test.)*
4. **Given** a completed compaction inside the attempt's window, **When** capture runs, **Then** `compactions` holds one entry with its trigger and the transcript's before and after sizes, and `rereads_after` is the number of distinct files read before it that are read again after it. *(Planted violation: counting a path once per read instead of once per distinct path must fail.)*
5. **Given** a readable transcript with no compaction, **Then** `compactions` is `[]`. **Given** no readable transcript, **Then** every token count is `null`, `compactions` is `null`, and `unmeasured` names the reason (`no-session-id`, `transcript-missing`, `verify-call-not-found` or `window-empty`).
6. **Given** capture runs twice for the same attempt, **Then** the second run writes nothing, unless a recompute is asked for, which appends a new record with `revision` one higher.
7. **Given** a transcript tree holding the attempt's session and a decoy session, **When** capture runs, **Then** no file of the decoy session is opened, and no path, command, message text or tool input appears in anything capture writes.

### US3 — One `dk.run.v3` record per attempt, handed to the one transport (P1)

DK-OS needs 3.6 attempts in the same `dk.run.v3` contract the 3.0 CLI and Rocksteady produce, delivered through the one connector that owns transport (dkify-ops), never through a second client.

**Why this priority**: DK-OS's verdict is computed from stored run records; without the projection the dk-os lane is invisible to it.

**Independent test**: every exported record validates against the vendored schema, which is byte-equal to the 3.0 line's, and the export's output is exactly the NDJSON the agreed hand-off contract describes.

**Acceptance scenarios**:

1. **Given** an attempt and its `task.usage`, **When** export runs, **Then** it produces one `dk.run.v3` document that validates against the vendored schema, with `agent_profile: null` and `agent_session_id` set.
2. **Given** an attempt with outcome `env_failed`, `abandoned` or `awaiting_merge`, **Then** the document's outcome is `blocked`, `cancelled` or `done` respectively; a `merged` line produces no document.
3. **Given** a document that would not validate, **Then** export exits non-zero naming the field and emits nothing for that attempt; it never emits a partial or "pending" record.
4. **Given** the vendored schema differs by one byte from the 3.0 line's, **Then** the equality test fails.
5. **Given** an attempt naming a session whose main transcript can no longer be read, **Then** export emits no document for it, lists it as `cohort-unknown`, and exits 1. It is never exported as "no extension".
6. **Given** export has already printed a record for an attempt at a revision, **When** it runs again, **Then** it prints byte-identical lines; after a recompute it also prints the new revision as a new line, so the transport's idempotency on (`run_id`, `revision`) holds.
7. **Given** export runs, **Then** its standard output carries only record lines, every diagnostic goes to standard error, and `workspace_id` and `repository_id` are `null` on every record (the transport fills them from its binding).

### US4 — Context Mode as a safe, pinned, reversible per-session opt-in (P2)

The operator switches Context Mode on for one Claude session and its `dk-worker` subagents. It is exactly the pinned version, writes nothing under the user's Claude configuration directory, never reaches the npm registry, cannot upgrade itself, and the record says truthfully whether it actually loaded. Per R2 = C this is a per-session launcher; nothing in the project's own settings changes.

**Why this priority**: the opt-in is what the pilot measures, but it is only worth building safely once the measurement exists.

**Independent test**: a live opted-in session leaves the user's Claude configuration unchanged relative to the same task without Context Mode, and its attempts are stamped `context-mode@1.0.169` only when the session's transcript proves the tools were available.

**Acceptance scenarios**:

1. **Given** the runtime has not been bootstrapped, **When** the operator opts a session in, **Then** the launch is refused before Claude starts, naming the bootstrap command.
2. **Given** an opted-in session, **Then** the MCP server is named `plugin_context-mode_context-mode`, every Context Mode hook command carries the isolation prefix, `ctx_upgrade` is denied, and Context Mode's state lives under the project's gitignored run directory.
3. **Given** an opted-in session whose server failed to start, **Then** its attempts are stamped `extensions: []` and `context_mode: {requested: true, loaded: false}`, capture warns naming the session, and it is never counted in the `with` cohort.
4. **Given** an opted-in session, **When** the agent writes a file through Context Mode's shell tool, **Then** dkify's plan gate and tag gate judge that write exactly as they judge a shell-tool write.
5. **Given** an opted-in session that dispatches a `dk-worker`, **When** the worker finishes, **Then** the lead's checkout has no change the worker made and the worker's files are in its worktree. *(A failure is recorded as a default-readiness failure with the evidence, never papered over.)*
6. **Given** two opted-in sessions on one machine, **When** one's server dies, **Then** the other session's server is never treated as its own (R1 = A: each session's hooks see only that session's marker directory).
7. **Given** the runtime's server does not answer an MCP `initialize`, **When** the operator opts a session in, **Then** the launch is refused before Claude starts.

### US5 — The pilot proves or disproves value (P2)

Philipp, the decider for DKDEVOPS-418, gets about ten recent dk-os tasks replayed with and without Context Mode under forced compaction, one run at a time, within the machine's load budget, leaving nothing behind. Selection, statistics and the decision rule belong to DK-OS spec 012.

**Why this priority**: the verdict needs controlled evidence beside the live lane.

**Independent test**: the harness produces one row per task and arm, and a leftover check that is empty.

**Acceptance scenarios**:

1. **Given** a `dk.pilot.replay-tasks.v1` file from dk-os, **When** the harness runs, **Then** each task runs once per arm from its `base_sha`, one agent process at a time, with the same model, the same forced-compaction settings and the same gates in both arms, in an arm order that alternates by case and is recorded.
2. **Given** a case whose `off` arm does not end `done`, **Then** the case is reported `unrunnable` with that outcome and no substitute is drawn.
3. **Given** a run exceeds its wall limit, **Then** its whole process group is killed, the row says `timeout`, and the next case starts only after the leftover check is empty.
4. **Given** the harness finishes or is interrupted, **Then** no worktree, process, per-run state directory or container it created remains, and the report lists what it removed.
5. **Given** the machine's one-minute load is above its budget, **Then** the harness waits before the next case and says so; it never starts a second agent.
6. **Given** the gate CPU budget does not exist on this dkify line, **Then** the harness refuses to run and names it.
7. **Given** a task whose base is not a dkify 3.6 project, **Then** the case is `unrunnable` with reason `not-a-3.6-project`.
8. **Given** the replay checkout is connected to DK-OS, **When** its reported workspace and API base do not equal the expected ones (or are not reported), **Then** the harness refuses to start.

### US6 — The verdict can answer "dkify default" (P3)

At the verdict Philipp can see which default-readiness conditions hold on the dkify side (licence, guard parity, worker confinement, marker isolation, no fork, productisation), each ticked or failed with evidence.

**Why this priority**: the second half of the verdict; it only matters once the evidence says keep.

**Independent test**: the default-readiness checklist is complete, with no blank row.

**Acceptance scenarios**:

1. **Given** the verification evidence of US4 and US5, **When** the readiness checklist is filled, **Then** every condition carries ticked, failed or "not yet, because …", with the evidence or the reason.

### Edge cases

- A transcript line is torn, malformed, or carries a usage bucket as a non-integer or a boolean: that bucket is `null` for the attempt, never coerced to 0.
- `thinking` larger than `output`, or missing: `completion` is the whole output and `thinking` is `null`.
- The attempt's own verify call is not yet in the transcript when capture first runs: `unmeasured: verify-call-not-found`; a later recompute can measure it.
- The session id on an attempt contains characters outside `[A-Za-z0-9_-]`: no file is looked up; `unmeasured: transcript-missing`.
- A gate recorded with `exit: null` (it never ran because git could not list changed files): projected as `exit_code: 2`, `passed: false`.
- A session that loaded Context Mode with no request record from the launcher: stamped with version `unknown`, never silently as 1.0.169.
- The attempt's timestamp is `+0000`-offset rather than RFC 3339: the projection rewrites it to a valid date-time.
- A replay run killed with `kill -9` mid-flight: the harness's cleanup still leaves nothing behind.
- The project declares `permissions.ask` rules: the replay refuses its `on` arm naming the file and rules; the interactive launcher warns.
- More than one live Context Mode marker on the machine (a native install elsewhere): our sessions ignore it by construction (R1 = A).

## Requirements

### Functional requirements

- **FR-001**: An attempt recorded inside a Claude Code session MUST carry that session's id as `agent_session_id`; an attempt recorded anywhere else MUST NOT carry the key. *(US1)*
- **FR-002**: Every gate entry on an attempt, and every gate-result event, MUST carry the redacted command that ran. *(US1, US3)*
- **FR-003**: Existing attempt fields MUST NOT be renamed or removed; existing readers of the attempt record and of the event log MUST behave as before, including over a log that holds `task.usage` events. *(US1, US2)*
- **FR-004**: Capture MUST locate an attempt's transcript only through the session id on the attempt, MUST read only that session's files, and MUST choose the file (the main session file or one subagent file) that holds the attempt's own verify or abandon call inside the attempt's window. *(US2)*
- **FR-005**: Capture MUST count each API message once (the last line written for its message id), never per line. *(US2)*
- **FR-006**: Capture MUST count every line of a subagent transcript; only in a main session file are sidechain lines skipped. *(US2)*
- **FR-007**: Capture MUST produce five disjoint token buckets (`prompt` uncached input, `cache_read`, `cache_write`, `completion` excluding thinking, `thinking`), each an integer only when every counted message carries it as a non-negative integer, else `null`. *(US2)*
- **FR-008**: Capture MUST record every completed compaction in the window with its trigger, before and after sizes and `rereads_after`, counted exactly as dkify#537 counts a file read; `[]` when the transcript is readable and has none; `null` when it is not readable. *(US2)*
- **FR-009**: Capture MUST record unknowns as `null` with an `unmeasured` reason from a closed list, and MUST never write 0 or `[]` for "unknown". *(US2)*
- **FR-010**: Capture MUST append at most one `task.usage` per attempt run id, and on an explicit recompute append a new record with `revision` one higher. *(US2)*
- **FR-011**: Nothing capture, export or the harness writes MUST contain a path, a command, message text, tool input or tool output from a transcript. *(US2, US3, US5)*
- **FR-012**: Capture MUST decide the attempt's extension cohort from the session's main transcript: stamped only on proof of load, `[]` when the session did not load it, unknown when the main transcript cannot be read. *(US2, US4)*
- **FR-013**: Export MUST project each attempt and its `task.usage` to one `dk.run.v3` document by the brief's mapping, field by field, and validate it before emitting it. *(US3)*
- **FR-014**: Export MUST NOT emit an invalid document, a partial document, or a document whose cohort is unknown; it MUST name each such attempt and exit non-zero. *(US3)*
- **FR-015**: The `dk.run.v3` schema MUST be vendored byte for byte from the 3.0 line and held there by an equality test; it MUST NOT be redefined. *(US3)*
- **FR-016**: Export MUST hand records to the transport exactly as the agreed hand-off contract states (NDJSON on standard output or to a named file written atomically; diagnostics on standard error; `revision` from the usage record; `workspace_id` and `repository_id` left `null`; replay records marked by where they are written and which binding sends them), and MUST build no transport of its own. *(US3)*
- **FR-017**: The opt-in MUST install exactly `context-mode` 1.0.169 with the pinned integrity, without running any package script it does not need, into dkify's own home, never under the user's Claude configuration, the user's npm cache or the repository. *(US4)*
- **FR-018**: The opt-in MUST refuse to launch when the runtime is missing, mismatched, its proxy probe failed, or its server does not answer an MCP `initialize`. *(US4)*
- **FR-019**: The opt-in MUST start the server under the exact name `plugin_context-mode_context-mode`, with its network neutralised, and MUST rewrite every Context Mode hook with the isolation prefix; a hook set that differs from the pinned one MUST fail the build. *(US4)*
- **FR-020**: The opt-in MUST NOT put Context Mode's configuration-directory or proxy variables in Claude's own environment, and MUST deny `ctx_upgrade`. *(US4)*
- **FR-021**: The opt-in MUST give each session its own server marker directory, which that session's hooks honour, so no session trusts another session's server (R1 = A). *(US4)*
- **FR-022**: dkify's plan gate and tag gate MUST judge a write made through Context Mode's shell tools as they judge a shell-tool write, and the opt-in's per-session settings MUST route those tools to them. *(US4)*
- **FR-023**: The opt-in MUST be per session through a launcher and MUST change nothing in the project's own settings or in dkify core's rendered surfaces (R2 = C). *(US4)*
- **FR-024**: The Elastic-2.0 package MUST never be in the repository or the wheel, enforced by a test. *(US4, US6)*
- **FR-025**: The replay harness MUST read its task list only from dk-os's `dk.pilot.replay-tasks.v1` file, run one agent process at a time, alternate arm order by case, use the same model, forced-compaction settings and gates in both arms, and stop at a run cap. *(US5)*
- **FR-026**: The replay harness MUST refuse to run without the gate CPU budget, wait while the machine's load exceeds that budget, and keep no load number of its own. *(US5)*
- **FR-027**: The replay harness MUST remove every worktree, process group and per-run state directory it created, prove the process group is gone, and report what it removed and anything it could not. *(US5)*
- **FR-028**: The replay harness MUST refuse to start when connected to DK-OS unless the reported workspace and API base equal the expected ones. *(US5)*
- **FR-029**: The replay matrix MUST hold one row per case and arm with no path of any kind, MUST compute no combined score, and MUST state verbatim that none is calculated. *(US5)*
- **FR-030**: The default-readiness checklist MUST be filled row by row at the verdict, each row ticked, failed or "not yet" with its evidence. *(US6)*
- **FR-031**: dkify core (`src/dkify`) MUST stay within its 12,000 non-blank-line budget and its startup and hook latency budgets; capture, export, the opt-in and the harness MUST live outside core as repository-only tooling. *(US1–US5)*
- **FR-032**: The capability ledger MUST name each new capability with the tests that prove it. *(US1–US5)*

### Key entities

- **Task attempt** (`dk.task-attempt.v1`): one line per `task verify` or `abandon` outcome. Gains `agent_session_id` (inside Claude Code only) and `gates[].command`.
- **Usage record** (`task.usage` event, `dk.task-usage.v1`): one per attempt run id and revision; the five token buckets, compactions, model ids, message count, Claude Code version, the extension cohort, the opt-in request state and an `unmeasured` reason.
- **Transcript**: Claude Code's per-session JSONL, a main file and one file per subagent, read structurally (usage, compaction boundaries, tool reads, tool-availability attachments).
- **Run record** (`dk.run.v3`): the projection DK-OS stores, vendored from the 3.0 line.
- **Export output**: NDJSON of `dk.run.v3` records, one per attempt and usage revision, that dkify-ops reads from a file, a directory or stdin (`contracts/run-usage-export.md`).
- **Context Mode runtime**: the pinned install with its marker (version, lock digest, node, ABI, platform, proxy probe).
- **Session opt-in state**: the per-session directory holding the request record, MCP config, settings, the server marker directory and Context Mode's state.
- **Replay task list** (`dk.pilot.replay-tasks.v1`, owned by dk-os) and **replay matrix** (`dk.context-mode-replay.v1`, defined here).

## Success criteria

- **SC-001 (capture completeness)**: 100% of attempts recorded from a Claude Code session carry `agent_session_id`, and 100% of those have a usage record that is either measured or unmeasured with a reason; zero silent gaps (capture's closing line reports 0 attempts without a usage record).
- **SC-002 (accounting truth)**: on the recorded fixtures the five token sums equal the hand-computed values; in the replay the transcript's input total for a whole headless session is at most the envelope's input total, and the difference is reported per row.
- **SC-003 (compaction fidelity)**: every completed compaction in a window appears once with `tokens_before` equal to the transcript's pre-compaction count; in the replay at least one compaction is captured per arm, else capture is reported unproven.
- **SC-004 (isolation, measured differentially)**: an opted-in run changes no file under the user's Claude configuration or npm cache that the same task without Context Mode does not also change, and Context Mode's own directory under the user's Claude configuration never exists.
- **SC-005 (pilot evidence)**: 10 tasks × 2 arms replayed; a matrix row for each; never two agents at once; the load at each case start at or under the budget; an empty leftover check; no combined score.
- **SC-006 (green and within budget)**: the full test suite passes on Python 3.12–3.14; core stays at or under 12,000 non-blank lines; `dkify --version` stays under 60 ms and hooks under 80 ms.
- **SC-007 (the 12-month success state)**: for every Claude task attempt on 3.6 that DK-OS ingests, input tokens per verified task, split by extension cohort, is computable. Provisional keep target: the `with` cohort at most 0.8× the `without` cohort at an equal gate-pass rate. Confirmer: Philipp, at the verdict.
- **SC-008 (default readiness)**: every row of the default-readiness checklist is ticked or failed with evidence at the verdict.

## Prerequisites and owner asks

Work in other repositories and by people, each with its owner; nothing here builds it. Recorded with the coordinator's updates of 2026-10-06.

| Id | What | Owner | State on 2026-10-06 | What this feature does meanwhile |
|---|---|---|---|---|
| X-A | 017's contract-only PR merges to `release/3.0` (the schema and the golden vectors, T043) | philipp, dkify `release/3.0` | not merged; no PR open; the schema exists at `058858bb` on the 017 branch | vendors `058858bb`'s file with a digest test; the merge-commit comparison and the vectors stay unchecked boxes |
| X-B | dkify-ops run sync (C3): read export's NDJSON (a file, a directory of `*.ndjson` in name order, or stdin), validate every line, wrap each record in `dk.run.sync.v3`, post to `/v1/run-sync` with a durable outbox and idempotency on run id + revision (a 409 on a same-revision change is reported, not retried); `dkify ops status --json` exposes `workspace_id` and `api_base` with a fail-closed workspace check for the replay | the dk-os session that owns dkify-ops, as S5 of dk-os spec 014 (PR number to follow; Nick reviews) | in progress; input contract agreed 2026-10-06 | writes the agreed hand-off down as `contracts/run-usage-export.md`; builds no transport; vendors the same schema bytes (`058858bb`) |
| X-C | dk-os spec 012 amended for 3.6 (the interactive lane, `dkify connect`, 3.6-era replay tasks) | philipp, dk-os 012 | not amended | the harness is built and dry-run; the replay itself waits |
| X-D | DKOSPLAT-101's gate CPU budget on main (dkify#607) | its owner, dkify main | open, not merged | the harness refuses to run until it exists; it does not re-implement it |
| X-E | DKOSPLAT-102/-103 on main (dkify#609, #610; #610 is being restructured to respect the 12,000-line cap, with the reaper moving out of core) | their owners | open | the harness uses the existing process-group helper and its own leftover check, and moves to the shared helpers in the PR that lands them |
| X-F | the final semantics of dkify#531 / #537 | DKOSPLAT-87, `release/3.0` | open; #537 head `2a80cc75` | the port pins that head and re-runs parity when it merges |
| X-G | the 3.6 CLI on the pilot machine | philipp | **partly resolved**: Philipp's version router sends plain `dkify` in any project with `.dk/config.toml` to `dkify36` (v3.6.4, `~/.local/share/dkify-versions/3.6.4`); `dkify30` stays 3.0.0rc3; `DKIFY_VERSION=3.0\|3.6` overrides; `dkify mcp …` always goes to 3.0 | the launcher sets `DKIFY_VERSION=3.6` for the session explicitly rather than relying on routing; nobody here touches the router or those installs |

**Owner asks** (each goes into the PR body):

1. **X-G remaining step (Philipp)**: after this feature merges, update the `dkify36` environment to that build — one `uv pip install` of the merged `main` into the `~/.local/share/dkify-versions/3.6.4` environment — so dk-os attempts carry session ids. Until then every live attempt is `unmeasured: no-session-id`.
2. **R3 = B, the Elastic-2.0 ruling (Philipp, with whoever rules on licences for DK)**: (1) may MIT-licensed dkify ship wiring that downloads the ELv2 package at the user's request, never bundling it; (2) does a hosted DK-OS runtime that runs Context Mode for customers' runs count as providing it "as a hosted or managed service"; (3) may it be patched (only if R1 falls back to B); (4) may a customer-scoped marketplace entry reference it. Needed before 012's verdict (2026-10-19/20).
3. **R1 = A's upstream issue (Philipp)**: the drafted issue text asking `mksglu/context-mode` to make `CONTEXT_MODE_MCP_SENTINEL_DIR` official and honoured by the server; for Philipp to file.
4. **X-A, X-C, X-D** as in the table, each with what it gates.

## Assumptions

- **A-1**: when `dkify task verify` runs, the transcript already holds the shell call that started it; if not, the attempt is `unmeasured: verify-call-not-found` until a recompute. The first live step settles it.
- **A-2**: a `dk-worker` subagent's transcript has the same structure as the `Explore` and `general-purpose` subagent transcripts inspected on 2026-10-06 (none existed then). The first live `--spawn` step settles it.
- **A-3**: `claude -p "/dk-implement …"` invokes the rendered skill in headless mode; if not, the prompt names the skill in prose. The first replay run settles it.
- **A-4**: interactive `claude` accepts `--mcp-config` and `--settings` together, as headless does.
- **A-5**: a gate recorded with `exit: null` never ran; it projects as `exit_code: 2` with `passed: false`, pinned by a vector.
- **A-6**: an npm `--cache` under the runtime's generation directory keeps the install out of the user's npm cache.
- **A-7**: the forced-compaction settings behave on Claude Code 2.1.291 as on 2.1.290.
- **A-8**: `--plugin-dir` is not used; it is unverified and the raw package's plugin files run `start.mjs` and un-prefixed hooks.
- **A-9**: the single indicative run of 2026-10-05 sets no expectation for the replay.
- **A-10**: existing readers of the event log ignore an event kind they do not know; proven by running the report and the dashboard over a log that holds `task.usage` lines.
- **A-11**: the lane model for a replayed task is the task row's lane resolved through `lanes.<lane>.claude` at `base_sha`, in both arms.
- **A-12**: capture, export, the opt-in and the harness run from a dkify checkout (`uv run --project <dkify checkout> python <dkify checkout>/scripts/…`), not from an installed dkify; this is the brief's AD-1 stopgap, scheduled to move into core once dkify#546 frees the budget.

## Clarifications

<!-- Filled by /dk-clarify. One `### Session YYYY-MM-DD` block per session:
- Q: <question> → A: <answer> (source: user | assumption) -->

### Session 2026-10-06
- Q: How do exported records reach dkify-ops: a spool file dkify owns, or the command's output? → A: the command's output, exactly as agreed with dk-os 014 S5 and written in `contracts/run-usage-export.md`: NDJSON on stdout or `--out <file>`, diagnostics on stderr, `revision` from the usage record, ids left `null`, replay records marked by location and binding (source: coordinator, relaying the agreement of 2026-10-06) — dkify-ops already reads a file, a directory or stdin, so a dkify-side spool would be a second hand-off format.
- Q: One PR per stage (the brief's Delivery), or one PR for the feature? → A: one PR to `main` for the whole feature, titled by the operator's instruction; the four stages stay as `stage-status.md` stages and as contiguous commit ranges so each can be reviewed alone, and are implemented in order by explicit task range. No stage is closed in this run: each close needs the merged PR and a person (source: operator instructions for this run, 2026-10-06) — the brief's "one PR per stage" and the operator's single PR are reconciled by keeping the stage boundaries inside the one PR.
- Q: Without `--arm`, which arm does the launcher choose? → A: `off` before and `on` from `flip.on_from` in the `pilot/lanes.json` given by `--lanes`; the lane's name is not checked (012 renames its dk-os lane for 3.6 under X-C); neither `--arm` nor `--lanes` → refused, naming both (source: assumption) — keeps the operator's judgement out of the cohorts, as the brief intends, without binding to a lane name that is about to change.
- Q: Which variables does the launcher put in Claude's own environment? → A: `CONTEXT_MODE_DIR` and `CTX_FETCH_STRICT=1` (P-5) plus `DKIFY_VERSION=3.6`, so the session's `dkify` calls resolve to 3.6 without relying on the version router (X-G); never `CLAUDE_CONFIG_DIR`, `NODE_USE_ENV_PROXY` or `HTTPS_PROXY` (source: coordinator for `DKIFY_VERSION`; assumption that P-5's "only" governs Context Mode's variables) — the golden argv/environment test pins the exact set.
- Q: Do `<synthetic>` assistant lines (model `<synthetic>`, zero usage, written by Claude Code itself) count as messages? → A: no; they are not API messages, and `usage_basis` says "api-messages" (source: assumption, raised by T009's worker) — counting them would add a fake model id and null the `thinking` bucket.
- Q: Is a `task verify` run through Context Mode's own shell tools (`ctx_execute` with shell code, `ctx_batch_execute` commands) a verify call for locating the attempt's file? → A: yes, as well as Bash (source: assumption, raised by T009's worker) — otherwise opted-in attempts would read `verify-call-not-found` while the `without` cohort is measured: a silent cohort skew (`[LOUD]`).
- Q: How are the live verification steps run in this pipeline, given they bill to Philipp's quota? → A: minimally. Steps 4 and 6 use this operator session's own attempts: tasks implemented here by `dk-worker` subagents produce the subagent transcripts that settle A-1 and A-2. Any extra live Claude session (the opt-in's SC-4 differential and the two-session test) runs on Haiku with the smallest task that exercises the behaviour. The 20-run replay (step 8) is not run here: it waits on X-C and X-D (source: assumption) — the brief asks for the evidence; it does not ask for it to be bought twice.
