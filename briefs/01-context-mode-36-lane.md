# Run the Context Mode pilot lane on dkify 3.6: name each attempt's session, measure its tokens and compactions from the transcript, opt in safely, and replay under forced compaction — so DK-OS can rule keep / drop / dkify default

> A `dk.auto`-ready brief, aligned with how DK work lands (`guide/working-with-nick.md`).
> Self-contained: every constraint `/dk-auto` needs is inlined.
>
> | | |
> |---|---|
> | **Plane** | DKDEVOPS-418 "[IG Stack] Pilot Context Mode MCP on one DK-OS agent lane" (owner philipp, reviewer nick) |
> | **Target** | `data-kinetic/dkify`, branch `feat/dkdevops-418-context-mode-36`, written 2026-10-06 against `origin/main` **`dee5cb8c`** (`v3.6.4-6`). Every dkify path and line below was read at that commit. |
> | **Feature** | `004-context-mode-36` (`.dk/specs/004-context-mode-36/`; `001-dkv3-port` is the only spec on main) |
> | **Decision implemented** | Philipp, 2026-10-06: the DKDEVOPS-418 dkify pilot lane is re-targeted to dkify 3.6 — Context Mode (`mksglu/context-mode` 1.0.169, Elastic-2.0) for the operator's own Claude session and its `dk-worker` subagents in dk-os. |
> | **Single home for** | US-4, US-5 and US-6 of feature 017 on `release/3.0` (the Context Mode runtime, the replay harness, the dkify-default evidence), which 017's retarget commit `9bbda300` marks "moved to 3.6". Source designs: 017 `contracts/dk.run.v3.md`, `contracts/replay-report.md`, `contracts/context-mode-runtime.md`, `contracts/compaction-events.md`. |
> | **Sibling lanes** | Rocksteady (OpenClaw `main`, rocksteady#77, draft PR, emits `dk.run.v3`); DK-OS spec 012 (`briefs/02-run-records-and-pilot-lane.md` on dk-os `feat/dkdevops-418-run-records`): stores run records and **owns replay selection, the pilot report and its pre-registered decision rule**. |
> | **Decisions** | **R1, R2 and R3 were reserved for Philipp and he decided all three on 2026-10-06: R1 = A, R2 = C, R3 = B.** See "Decisions reserved for Philipp". Nothing is open, so Stage 3 and the `on` arm of Stage 4 no longer wait on a decision. |
> | **Read-only sources** | 017 worktree `_wt/dkify-ctxmode-pilot` @ `9bbda300`; dk-os `origin/main` `05b2302` and `origin/feat/dkdevops-418-run-records` `c8f7c36`; an unpacked `context-mode@1.0.169` whose lockfile integrity matches the pin; transcripts written on this Mac by Claude Code 2.1.278–2.1.291. |

---

## Corrections to what this brief was told (each checked at the ref, 2026-10-06)

| Told, or on the table | Found | What it changes |
|---|---|---|
| The 3.5 port PRs #508–#512 are unmerged. | All five are **merged** into main. They carried DKOSPLAT-75's core half only: the run seam never drops or tears a line. | There is no unmerged port to stack on. The sync half was never ported; it is blocker B3 there and X-B here. |
| dkify-ops does not exist (the port spec's blocker `T008-B001`). | It **exists**: dk-os `python/dkify-ops`, spec 014, merged through Stage 4 on 2026-10-06 — sign-in, org config, gateway keys, inbox, session start/end. It has **no run sync**. | Transport has an owner and a codebase, and still has to be built. |
| Subagent transcripts are "most likely" the usage source. | Confirmed, with two traps: usage repeats on every content-block line (2–2.9× if summed naively), and 3.0's sidechain filter would discard every worker line. | Two rules and two planted-violation tests in Stage 2. |
| The marker could be namespaced by patching the vendored copy. | The hooks already honour a directory override; the **server does not**. | R1 gains a no-patch option (A) that 3.0 never had, and the naive version of it is ruled out. |
| The replay runs about 10 recent dk-os tasks. | 012's frozen ten are dkify **3.0** trees that a 3.6 CLI cannot open, and both branches holding them are **gone from origin**. | The replay needs 3.6-era tasks: X-C. |
| DKOSPLAT-101/103 are in progress on both lines. | #602–#604 are all on the 3.0 line. No main PR or remote branch exists yet. | X-D gates the replay; X-E does not. |

## What this brief does not establish

- **Nothing here was run.** No test suite, no live session, no bootstrap: this is a reading and
  writing pass under the machine's load rule. Every "verified" above is a read of a file, a ref or
  an existing transcript; every live claim is a step under Verification.
- **Whether Context Mode helps.** One indicative run on 2026-10-05 saved cost and context and got
  part of the answer wrong. That is all the evidence there is.
- **That a `dk-worker` transcript looks like the subagent transcripts inspected.** None exists on
  this machine yet (A-2).
- **That 012's dates hold.** They depend on four other pieces of work (X-A to X-D).
- **Anything about Codex, OMP or the hosted runner.**

## What & why

Philipp runs dk-os work in his own Claude Code session, which hands tasks to `dk-worker` subagents.
dkify 3.6 records **nothing** about what those sessions cost: no tokens, no compactions, no session
identity. A pilot of Context Mode therefore cannot be judged on this lane, and neither can any later
change to how the agents use context.

DK-OS moved its own tooling to the dkify 3.5/3.6 line on 2026-10-05 (`769736f`:
`.dk/config.toml`, gates under `[gates]`) and pinned v3.6.4 the next day. A 3.0 CLI cannot read
that file, and 3.6 has no headless worker, so the 3.0 design for this pilot no longer has a lane
to run on. This brief gives 3.6 the three things the
pilot needs: a record of which session did each task, an honest measurement of that session's
tokens and compactions, and a pinned, reversible way to switch Context Mode on for a session. It
then replays recent dk-os tasks with and without Context Mode under forced compaction, so the
verdict rests on DK-OS records and not on a vendor's percentage.

The verdict has two parts: **keep or drop** for this lane, and whether to **make it a dkify
default**. DK-OS spec 012 computes both from its pre-registered rule. This brief supplies the
records, and the dkify-side conditions a default must meet.

## User stories (prioritized, independently testable)

- **US-1 (P1) Every attempt names its session.** As the person judging a run, I can tell which
  Claude session produced each task attempt, so its transcript can be found without guessing.
  *Independent test:* an attempt recorded from a Claude Code Bash call carries the session id; one
  recorded outside Claude Code carries none.
- **US-2 (P1) Honest input accounting and compactions per attempt.** As Philipp, I see for each
  attempt its uncached input, cache-read and cache-write tokens, its output and thinking tokens, and
  every completed compaction with its before/after size. Unknown is shown as unknown, never as 0.
  *Independent test:* a recorded transcript fixture yields the hand-computed sums; a planted
  per-line sum fails the test.
- **US-3 (P1) One `dk.run.v3` document per attempt, and no second sync.** As DK-OS, I receive
  3.6 attempts in the same contract the 3.0 CLI and Rocksteady use, through the one connector that
  already owns transport.
  *Independent test:* every exported document validates against the vendored schema, which is
  byte-equal to `release/3.0`'s.
- **US-4 (P2) Context Mode as a safe, pinned, reversible opt-in.** As the operator, I switch
  Context Mode on for a session and its `dk-worker` subagents. It is the exact pinned version, it
  writes nothing under `~/.claude`, never reaches the npm registry, cannot upgrade itself, and the
  record says truthfully whether it actually loaded.
  *Independent test:* a live opted-in session leaves `~/.claude` unchanged relative to the same
  task without it, and its attempts are stamped `context-mode@1.0.169` only when the transcript
  proves the tools were available.
- **US-5 (P2) The pilot proves or disproves value.** As Philipp, the decider for DKDEVOPS-418, I
  get about 10 recent dk-os tasks replayed with and without Context Mode under forced compaction,
  one at a time, on at most half the machine's cores, leaving nothing behind.
  *Independent test:* the harness produces one row per task and arm, and a leftover check that is
  empty.
- **US-6 (P3) The verdict can answer "dkify default".** As Philipp, I can see at the verdict
  which default-readiness conditions hold on the dkify side (licence, guard parity, worker
  confinement, marker isolation, productisation cost), each ticked or failed with evidence.
  *Independent test:* the checklist in "Default readiness" is complete, with no blank row.

## Acceptance scenarios (become Given/When/Then)

**The session seam (US-1)**

1. Given a Claude Code session, when the agent runs `dkify task verify T012` through its Bash
   tool, then the attempt line in `.dk/runs/tasks.jsonl` carries `agent_session_id` equal to the
   session's id, and each `gates[]` entry carries the `command` that ran.
2. Given a `dk-worker-<lane>` subagent in a swarm worktree, when it runs `task verify`, then the
   attempt carries the **parent** session's id (the only id a subagent's shell can see), and the
   line survives `swarm merge`'s mirror into the lead's log unchanged.
3. Given `task verify` run from a plain terminal or CI, when the attempt is recorded, then it has
   no `agent_session_id` key, and every existing reader of `dk.task-attempt.v1` behaves as before
   (the frozen fixture test passes; fields are added, none renamed).

**Accounting (US-2)**

4. Given an attempt whose session wrote a transcript, when capture runs, then one `task.usage`
   event is appended to `.dk/runs/events.jsonl` with five disjoint token counts, where
   `prompt` is uncached input only and `completion` excludes thinking.
5. Given a transcript in which one API message is written as four lines that repeat its usage,
   when capture sums it, then that message counts once. *(Planted violation: sum per line; the
   test must fail — on real data that over-counts cache-read 2.9×.)*
6. Given an attempt done by a subagent, when capture runs, then it reads that subagent's own
   transcript file and counts its lines, all of which are marked as sidechain. *(Planted
   violation: skip sidechain lines as 3.0 does; every worker attempt then reads as zero messages
   and the test must fail.)*
7. Given a completed compaction inside the attempt's window, when capture runs, then
   `compactions[]` has one entry with the trigger and the before/after sizes from the
   transcript, and `rereads_after` is the number of distinct files read before it that are read
   again after it.
8. Given a readable transcript with no compaction, then `compactions` is `[]`. Given no
   readable transcript, then `tokens` are all `null`, `compactions` is `null`, and `unmeasured`
   names the reason (`no-session-id`, `transcript-missing`, `verify-call-not-found`,
   `window-empty`). No count is ever `0` for "unknown".
9. Given capture runs twice for the same attempt, then the second run writes nothing (one
   `task.usage` per `run_id`), unless `--recompute` is passed, which appends a new line with
   `revision` one higher.

**The contract (US-3)**

10. Given an attempt and its `task.usage`, when `export` runs, then it prints one `dk.run.v3`
    document that validates against `schemas/dk.run.v3.json`, with `agent_profile: null` and
    `agent_session_id` set.
11. Given an attempt with outcome `env_failed`, `abandoned` or `awaiting_merge`, then the
    document's outcome is `blocked`, `cancelled` or `done` respectively; a `merged` line produces
    no document.
12. Given a document that would not validate, then `export` exits non-zero naming the field, and
    prints nothing for that attempt. It never prints a partial or "pending" record.
13. Given `schemas/dk.run.v3.json` differs by one byte from `release/3.0`'s file, then the
    equality test fails.
13a. Given an attempt that names a session whose main transcript can no longer be read, then
    `export` emits no document for it, lists it as `cohort-unknown`, and exits 1. It is never
    exported as "no extension".

**The opt-in (US-4) — built on R1 = A and R2 = C**

14. Given the runtime has not been bootstrapped, when the operator opts a session in, then it is
    refused before Claude starts, naming the bootstrap command.
15. Given an opted-in session, then the MCP server is named `plugin_context-mode_context-mode`,
    every Context Mode hook command carries the isolation prefix, `ctx_upgrade` is denied, and
    Context Mode's state is under `<project>/.dk/runs/context-mode/`.
16. Given an opted-in session whose server failed to start, then its attempts are stamped
    `extensions: []`, `context_mode: {requested: true, loaded: false}`, and capture prints a
    warning naming the session. It is never counted in the `with` cohort.
17. Given an opted-in session, when the agent writes a file through Context Mode's shell tool,
    then dkify's plan-gate and tag-gate judge that write exactly as they judge a Bash write.
18. Given an opted-in session that dispatches a `dk-worker`, when the worker finishes, then the
    lead's checkout has no change the worker made, and the worker's files are in its worktree.
    *(If this fails it is recorded as a default-readiness failure with the transcript evidence;
    it is not papered over.)*
19. Given two opted-in sessions on one machine, when one's server dies, then the other's server
    is never treated as its own. *(R1 = A: a session's hooks scan only that session's own marker
    directory.)*

**The replay (US-5)**

20. Given a `dk.pilot.replay-tasks.v1` file from dk-os, when the harness runs, then each task is
    run once per arm from `base_sha`, one process at a time, with the same model, the same
    forced-compaction settings and the same gates in both arms.
21. Given a case whose `off` arm does not end `done`, then the case is reported `unrunnable`
    with that outcome, and the harness does not pick a substitute (selection is dk-os's).
22. Given a run exceeds its wall limit, then its whole process group is killed, the row says
    `timeout`, and the next case starts only after the leftover check is empty.
23. Given the harness finishes or is interrupted, then no worktree, process, per-run state
    directory or container it created remains, and the report lists what it removed.
24. Given the machine's one-minute load is above its budget (half its cores by default), then the
    harness waits before the next case and says so; it never starts a second agent.

## Success criteria (measurable, technology-agnostic)

- **SC-1, capture completeness.** Baseline: 0 of the attempts dkify 3.6 has ever recorded carry a
  session id or a token count (no such field exists at `dee5cb8c`). Target: 100% of attempts
  recorded from a Claude Code session carry `agent_session_id`, and 100% of those have a
  `task.usage` event that is either measured or `unmeasured` with a reason. Zero silent gaps.
- **SC-2, accounting truth.** On the recorded fixtures the five token sums equal the hand-computed
  values. In the replay, the transcript's input total for a whole headless session is at most the
  envelope's `modelUsage` input total, and the difference is reported per row (it is the
  compaction and side-model calls the transcript does not carry).
- **SC-3, compaction fidelity.** Every completed compaction in a window appears once, with
  `tokens_before` equal to the transcript's `preTokens`. In the replay, at least one compaction is
  captured per arm; if none is, capture is unproven and SC-3 fails.
- **SC-4, isolation, measured differentially.** An opted-in run changes no path under `~/.claude`
  or `~/.npm` that the same task without Context Mode does not also change, and
  `~/.claude/context-mode/` never exists.
- **SC-5, pilot evidence.** 10 tasks × 2 arms replayed; the matrix has a row for each; no two
  agents ever ran at once; `load_at_start` on every row is at or under the machine's budget (half
  the cores); the leftover check is empty. **No combined score is computed.**
- **SC-6, green and within budget.** `uv run pytest` passes on 3.12–3.14. `src/dkify` stays at or
  under 12,000 non-blank lines (11,846 today; this brief adds about 9). `dkify --version` stays
  under 60 ms and hooks under 80 ms.
- **SC-7, the 12-month success state.** For every Claude task attempt on 3.6 that DK-OS ingests,
  **input tokens per verified task** (`prompt + cache_read + cache_write` over attempts whose gates
  passed), split by the `extensions` cohort, is computable. The pilot sets the first baseline.
  Provisional target for keeping Context Mode: the `with` cohort is at most 0.8× the `without`
  cohort at an equal gate-pass rate; otherwise the opt-in is retired. Confirmer: Philipp, at the
  verdict. *(Adapted from 017 SC-7, which used USD: cost is `null` on subscription sessions, so the
  measure is tokens, which is also DK-OS 012's measure, D16.)*
- **SC-8, default readiness.** Every row of "Default readiness" is ticked or failed with evidence
  at the verdict.

## Reuse map (verified against the code — nk.reuse output; `[NODUP]`)

The implementer MUST build on these; creating a parallel artifact for any row is a defect.
Signatures were read from source at `dee5cb8c` on 2026-10-06. "3.0" means the read-only 017
worktree at `9bbda300`; 3.6 cannot import it (unrelated histories: `git merge-base origin/main
origin/release/3.0` → none), so 3.0 rows are ports with a parity test, never a second design.

| # | Need | Resolution | Existing artifact (path) | Verified contract | Action |
|---|---|---|---|---|---|
| 1 | Name the agent session on an attempt | **extend** | `src/dkify/taskrun.py:552` | `_record(project: Path, snap: dict, row, outcome: str, **extra) -> dict`; already copies `DKIFY_WAVE` / `DKIFY_SWARM_RUN` from the environment (`:561-565`); `detect_agent() -> str` (`:127`) keys on `CLAUDECODE` / `CLAUDE_CODE_ENTRYPOINT` | Add `agent_session_id = os.environ["CLAUDE_CODE_SESSION_ID"]` when set and the agent is `claude`. Call-sites: none change. The two direct `runlog.record_attempt` callers (`swarm.py:415` setup failure, `swarm.py:681` `merged`) have no agent session and stay as they are. +2 core lines. |
| 2 | Keep the gate command on the attempt | **extend** | `src/dkify/gates.py:82` | `GateResult.record(self) -> dict` returns `{name, exit, passed, ms, log, outcome}` (+`reason`, `env_category`, `signature`); `GateResult.command: str` exists in memory and is dropped | Add `"command": redact(self.command)`. Call-sites (all additive): `gates.py:440`, `:445`, `:527`; `taskrun.py:633`, `:701`, `:824`, `:832`. `dk.run.v3` requires `gates[].command`; without this the projection would have to rebuild it from config that may have changed. +1 core line. |
| 3 | Append an attempt | **reuse-as-is** | `src/dkify/runlog.py:84` | `record_attempt(project: Path, **fields) -> dict`; requires `feature`, `task`, `outcome`; one `O_APPEND` write with fsync | Unchanged. `dk.task-attempt.v1` is "add fields, never rename" (`tests/unit/test_runlog.py:1`). |
| 4 | Read attempts | **reuse-as-is** | `src/dkify/runlog.py:100`, `:69` | `attempts(project, feature=None) -> list[dict]`; `read_jsonl(path) -> list[dict]` (a torn line is skipped) | Capture and export read through these. |
| 5 | Decide which lines are attempts | **reuse-as-is** | `src/dkify/report.py:234` | `attempt_lines(lines: list[dict]) -> list[dict]`: drops `merged`, and an `awaiting_merge` that restates a recorded attempt | Export uses it, so the report and the wire agree on what an attempt is. |
| 6 | Emit the usage record | **reuse-as-is** | `src/dkify/emit.py:30`, `:20` | `event(kind: str, message: str = "", /, *, log: bool = True, **data) -> None` appends to `.dk/runs/events.jsonl` through `append_line`; `configure(*, json_mode: bool, project: Path | None)` | `emit.event("task.usage", <human line>, **record)`. **The existing emit path. No new file, no new writer, no telemetry client.** |
| 7 | Find the project, dkify home, config | **reuse-as-is** | `src/dkify/paths.py:26`, `:18`; `src/dkify/config.py:107`, `:122` | `find_project(start=None) -> Path | None` (needs `.dk/config.toml`); `dk_home() -> Path` (honours `DKIFY_HOME`); `load(project) -> tuple[dict, dict[str,str]]`; `get(cfg, dotted, default=None)` | Tooling never hard-codes `~/.dk`, so tests never touch the real one. |
| 8 | Gate a shell write made through an MCP shell tool | **extend** | `src/dkify/hooks.py:56`, `:68`, `:40` | `is_shell(payload) -> bool` (tool name is `bash`); `edited_paths(payload) -> list[str]` reads `tool_input.patch|input|command`; `shell_targets(command) -> list[str]` | `is_shell` is also true when `tool_input.language == "shell"` or `tool_input.commands` is a list; `edited_paths` also feeds `tool_input.code` and each `commands[].command` to `shell_targets`. The `shell_targets` rule table is unchanged, so the OMP parity table is untouched. Call-sites: `hooks.py:77`, `:131`, `:139`, `:156`, `:167`, `:309` (no signature change). About +6 core lines. |
| 9 | The dkify hook command string | **reuse-as-is** | `src/dkify/context.py:106` | `hook_bin() -> str` (`"$HOME/.dk/bin/dkify"`, or the quoted `DKIFY_HOME` shim) | Guard-parity hook entries in the opt-in's settings call `<hook_bin()> hook plan-gate` / `tag-gate`. |
| 10 | Know what `dkify sync` keeps in Claude settings | **reuse-as-is** | `src/dkify/context.py:132`, `:16` | `merge_hooks(existing_text: str, agent: str) -> str` removes entries matching `OWN_HOOK` (`dkify … hook (plan-gate|tag-gate|brief|stop|session-end)`) and re-adds `hook_entries(agent)`; every other entry is kept | Consequence: a hook entry that calls `dkify hook …` and is written into `.claude/settings.local.json` is **stripped at the next sync**. So guard-parity entries live in the per-session settings file (R2-B), or in `hook_entries` itself (R2-A). **Decided, R2 = C: the per-session settings file; `hook_entries` is not touched.** |
| 11 | Run a child in its own process group and kill the group on timeout | **reuse-as-is** | `src/dkify/swarm.py:265` | `_shell(command: str, cwd: Path, env: dict, timeout: float, log) -> int | None` (`start_new_session=True`, `os.killpg` on timeout, `None` on timeout) | The replay's agent and setup children run through it. When DKOSPLAT-102's main port lands, the harness moves to that terminate helper in the same PR. |
| 12 | Worktree setup for a replay worktree | **reuse-as-is** | `src/dkify/swarm.py:240`, `:278`, `:55` | `setup_commands(cfg) -> tuple[list[str], int]`; `run_setup(wt, commands, timeout, env, log_path) -> str | None` (None = ready; a tracked-file change is a failure); `git(cwd, *args, check=True, …)` | The harness runs `[execution] worktree_setup` exactly as a swarm lane does. Worktrees are created one at a time (`swarm.py:506`). |
| 13 | Redact and cap captured text | **reuse-as-is** | `src/dkify/gates.py:200`, `:207` | `redact(text: str) -> str`; `cap(text: str, max_bytes: int) -> str` | Replay logs go through both. |
| 14 | Session id of the operator session at Stop | **reuse-as-is (not relied on)** | `src/dkify/nudge.py:335` | `remember_session(project, payload)` writes `.dk/runs/last-session.json` `{session_id, transcript_path, cwd, agent, ts}` | Not the source for attempts (it is the last session, not the attempt's). Named so nobody builds a second "current session" file. |
| 15 | Token accounting rules | **port (3.0 → 3.6)** | 3.0 `src/dkify/agents/claude.py:421-473` | `_count(value) -> int | None` (a bool is not a count); `_disjoint(output, thinking) -> (completion, thinking)`; "a bucket is an integer only when every entry carries it" | Port the two rules verbatim in meaning. The 3.0 *source* (`modelUsage` in a `claude -p` envelope) does not exist for an interactive session or a subagent; the 3.6 source is row G1. |
| 16 | Compaction boundary validation | **port (3.0 → 3.6)** | 3.0 `src/dkify/runtime/compaction.py:213-246` | `_boundaries(path, dropped) -> list[dict] | None`: `system`/`compact_boundary`, `compactMetadata.trigger ∈ {auto, manual}`, `preTokens`/`postTokens` ints ≥ 0, timezone-aware `timestamp` | Port the validation. **Do not port its `isSidechain` skip** (row G1). |
| 17 | `rereads_after` | **port (3.0 → 3.6)** | 3.0 `src/dkify/runtime/compaction.py:315`; `src/dkify/agents/runtime.py:255`; `src/dkify/agents/shell_reads.py:79` (dkify#531 + #537, open against `release/3.0`) | `count_rereads(...) -> list[int | None]` = `len(files_read(before) & files_read(after))`; `files_read(log) -> frozenset[str]`; `shell_reads(command: str, cwd: str | None = None) -> ShellReads` | One native 3.6 copy under `scripts/run_usage/`. Parity test: #537's own test table is vendored as fixtures and must give identical results. A 3.6 port of #531/#537 as separate PRs is **not** a prerequisite (3.6 has no CTXBG/REREAD consumer: 0 hits); their **final semantics** are, so the port pins #537's head sha. |
| 18 | The `dk.run.v3` contract | **vendor** | 3.0 `schemas/dk.run.v3.json` (sha256 `27421396…383467d` at `058858bb`; 13 required keys, 33 properties, `additionalProperties: false`) and `contracts/dk.run.v3.md` | Not yet on `release/3.0` (`git ls-tree origin/release/3.0 schemas/` → no `dk.run.v3`) | Copy the file byte for byte from the **`release/3.0` merge commit** of the 017 PR into `schemas/` (which already holds five vendored schemas). Never redefine it. Equality test below. |
| 19 | Golden vectors for `dk.run.v3` | **vendor** | 017 task T043 (`fixtures/contracts/`, being added on `release/3.0`; not in the 017 tree at `9bbda300`) | "recorded once in dkify; DK-OS and Rocksteady vendor it" | Vendor the valid and invalid vectors as test fixtures; the 3.6 export tests use them. Unchecked box until T043 merges. |
| 20 | Replay task list | **reuse-as-is (dk-os contract)** | dk-os 012 `contracts/pilot-files.md`: `dk.pilot.replay-tasks.v1` | `tasks[]: {spec, task_id, commit, base_sha, source_run_id, ts}`; "read by … the dkify replay harness" | The harness reads this file and nothing else for selection. |
| 21 | Verdict, statistics, decision rule | **reuse-as-is (dk-os owns)** | dk-os 012 `scripts/metrics/context-mode-pilot.mjs` (`--report`, rule K1–K4 / D1–D3, `dkify_default_recommended`) | reads `GET /v1/run-records` only; "no composite score" | dkify builds **no comparator and no rule**. 3.6 has none (0 hits), and must not grow one. |
| 22 | Transport to DK-OS | **reuse-as-is (dkify-ops owns)** | `src/dkify/connect.py` → `cli.extension("ops")` (`cli.py:135`); dk-os `python/dkify-ops` (spec 014, merged through Stage 4 at `05b2302`) | `dkify connect | disconnect | ops …` hand the argv to the `dkify.extensions` entry point `ops`; dkify-ops has auth, http, an idempotent outbox and capability negotiation, and **no run sync** | No HTTP in this brief. See "Run sync" under Constraints. |
| 23 | Repo-only tooling and its tests | **reuse-as-is (pattern)** | `scripts/bump_version.py`; `tests/unit/test_bump_version.py:14-17` | scripts are not in the wheel (`pyproject.toml`: `packages = ["src/dkify"]`); tests load them with `importlib.util.spec_from_file_location` | `scripts/run_usage/` and `scripts/context_mode/` follow it. |
| 24 | Capability ledger | **extend** | `capabilities.toml`; `tests/test_capabilities.py` | one table per capability: `status`, `stage`, `tests` (each node id must exist) | Add rows for the seam, capture, export, opt-in and replay, each naming its proving tests. |
| 25 | Record compaction attempts in the replay | **port (3.0 → 3.6)** | 3.0 `src/dkify/runtime/compaction.py:57`, `:80`, `:97`, `:105` | `HOOK_SCRIPT` (stdlib only, exits 0 whatever stdin holds, one `os.write` on an `O_APPEND` descriptor, keeps `hook_event_name`, `trigger`, `source`, `session_id`, `transcript_path` and its own UTC `at`); `HOOK_EVENTS = (PreCompact, PostCompact, SessionStart[compact])`; `recorder_command(events_path) -> str` (every part `shlex.quote`d, run with `-I`); `settings_fragment(events_path) -> dict` | Port into `scripts/context_mode/replay.py` for the **per-run** settings file only. The parity test feeds 3.0's own recorder test payloads through it. |
| G1 | Read tokens, compactions and tool reads for one attempt from Claude Code's transcript | **genuine-gap** | — | see "Transcript facts" below | Create `scripts/run_usage/transcript.py`. |
| G2 | Project an attempt to `dk.run.v3` | **genuine-gap** | — | mapping table below | Create `scripts/run_usage/project.py` (`export`). One projection, dkify-side. |
| G3 | Pinned Context Mode runtime (bootstrap, check, marker) | **genuine-gap** | — | 017 `contracts/context-mode-runtime.md` §2–3 is the source design; never built (no lockfile in the 017 tree) | Create `scripts/context_mode/runtime.py` + `package.json` + `package-lock.json`. |
| G4 | Generate the per-session MCP and settings files | **genuine-gap** | — | 017 `contracts/context-mode-runtime.md` §4 (source design) | Create `scripts/context_mode/wiring.py`. |
| G5 | Start a session with or without Context Mode | **genuine-gap** (shape decided by R2 = C: the launcher) | — | — | `scripts/context_mode/launch.py`. The project-scoped `enable`/`disable` (R2-A) is **not built**; it returns only with a "dkify default" verdict. |
| G6 | Forced-compaction replay | **genuine-gap** | — | 017 `contracts/replay-report.md` (source design) | Create `scripts/context_mode/replay.py`. |
| G7 | Check a document against a vendored JSON Schema with the standard library | **genuine-gap** | — | `src/dkify/validate.py:3`: "Hand-written (no jsonschema dependency)", and it validates dkify's own YAML formats only; the dev group is `pytest`, `pytest-xdist` | Create `scripts/run_usage/schema_check.py`: the keywords `dk.run.v3.json` uses (`type`, `enum`, `const`, `required`, `properties`, `additionalProperties`, `items`, `minimum`, `minLength`, `maxLength`, `pattern`, `format: date-time`), and it **raises on any keyword it does not implement**, so a schema change can never pass unchecked. Used by `export` and by the tests. |

**Counts:** 32 needs — 12 reuse-as-is in this repo (rows 3–7, 9–14, 23), 3 reuse of another
repository's contract or owner (20–22), 4 extend (1, 2, 8, 24), 4 port with a parity test
(15–17, 25), 2 vendor (18, 19), 7 genuine-gap (G1–G7). Plan-level duplication sweep: G1's shell-read
parser is row 17's port and nothing else; G4 is the only place hook commands are rewritten; G5 and
G6 both call G4 and never build their own files; G7 is the only validator and both `export` and
the tests call it.

**Genuine-gap proof.** Searched every system in the worktree at `dee5cb8c` that could hold the
capability — `src/dkify/` (core), `src/dkify/share/` (packaged skills, hooks, data, templates),
`tests/`, `scripts/`, `schemas/`, `.github/` (workflow content), `_research/`, `.dk/` — with
`grep -rIl -E`, files counted:

| Capability (pattern) | share | core | tests | scripts | schemas | .github | Finding |
|---|---|---|---|---|---|---|---|
| token buckets (`modelUsage|cache_read|cacheRead|cache_creation_input`) | 0 | 0 | 0 | 0 | 0 | 0 | absent |
| usage fields (`input_tokens|output_tokens|thinking_tokens|usage_source`) | 0 | 1 | 2 | 0 | 0 | 0 | the 1 is `jev.py`, Jev's own OpenRouter call cost; not agent usage |
| compaction (`compact_boundary|compactMetadata|PreCompact|PostCompact|preTokens`) | 0 | 0 | 0 | 0 | 0 | 0 | absent |
| tool-call reader (`tool_use|tool_calls|shell_reads|files_read`) | 0 | 1 | 3 | 0 | 0 | 0 | the 1 is `doctor.py`'s Codex event names (`pre_tool_use`); no reader |
| `CTXBG|REREAD` | 0 | 0 | 0 | 0 | 0 | 0 | absent (so #531/#537 have no 3.6 consumer) |
| MCP wiring (`mcpServers|\.mcp\.json|mcp-config|strict-mcp`) | 0 | 2 | 0 | 0 | 0 | 0 | `adopt.py:133` only *removes* 3.x servers; `nudge.py:235` passes `--strict-mcp-config` to stay text-only. No writer. `_research/native/plugins-harness.md:506`: "Writing agents' MCP config (D-016-10 deferred this)". |
| Context Mode (`context-mode|context_mode|ctx_`) | 0 | 0 | 0 | 0 | 0 | 0 | absent |
| run schemas / sync (`dk\.run\.v|run_sync|run-sync`) | 0 | 0 | 0 | 0 | 0 | 0 | absent in code (`_research/` and the port spec mention them) |
| transcript location (`\.claude/projects|CLAUDE_CODE_SESSION_ID`) | 0 | 0 | 2 | 0 | 0 | 0 | the 2 are hook payload fixtures carrying a `transcript_path`; no reader |
| node runtime (`npm ci|ignore-scripts`) | 0 | 0 | 0 | 0 | 0 | 0 | absent |
| comparator / replay (`compare_results|routing-comparison|replay`) | 0 | 0 | 1 | 0 | 0 | 0 | the 1 is `tests/unit/test_watch.py:1`, a fake `gh` that "replays the recorded watcher samples"; no comparator |
| JSON Schema validation (`jsonschema`) | 0 | 1 | 0 | 0 | 0 | 0 | the 1 is `validate.py:3` saying there is none |
| CPU budget (`gate_budget|gate-budget|dk\.gate-budget`) | 0 | 0 | 0 | 0 | 0 | 0 | absent on main (exists on `release/3.0`, #602) |

**All refs, not just main (L007).** `git grep` over the tip of each of the **45 remote branches**
whose tree holds `src/dkify/runlog.py` (the whole 3.5/3.6 line; `release/3.0` branches are a
different tree) for compaction, token-bucket, Context Mode, `dk.run.v`/`run_sync`, tool-call
reader, gate-budget and `.mcp.json` patterns in `src tests scripts schemas .github`: **0 branches
with a hit** for each. Other homes searched: `data-kinetic/dkify-plugins` (1 branch, empty
`plugins/`), `dkify-marketplace-private` (default branch empty; 3 open Plane PRs),
`dk-harnesses` (default branch: 12 connector directories, none for Context Mode or usage; its 3
other branches were **not** searched — `gh` tree listing sees one ref at a time), dk-os
`python/dkify-ops` at `05b2302` (modules `auth brief capabilities cli config connection creds
decisions egress http inbox`; no sync or usage module).

**Absent, or present and inert? (L006)**

| Claim | Class | Evidence |
|---|---|---|
| "3.6 records no tokens" | genuinely absent | table above, all refs |
| "3.6 has no run sync" | absent in core **by design**; the owner exists but has not built it | plan-lazarus §5 C3 assigns run sync to dkify-ops. dkify-ops **exists** (dk-os `python/dkify-ops`, spec 014) with no sync module. The port spec's blocker `T008-B001 — dkify-ops does not exist` is **stale**. |
| "the 3.5 port spec is unmerged" | **false** | dkify PRs #508–#512 are MERGED into main. They carried only DKOSPLAT-75's core half (the seam never drops or tears a line); the sync half is blocker B3. |
| "the SessionStart hook's `compact` matcher records compactions" | present and inert for this purpose | `context.py:125`: it re-runs `brief` only; nothing is recorded. |
| "`dkify ops status` tells you which workspace a checkout is bound to" | **false today** | dk-os spec 014 `contracts/cli.md`: `ops status` returns `{connected, org, principal, scopes, capabilities, config, model_key, inbox}`. Only `dkify connect`'s output carries `workspace_id`. Carried into X-B. |
| "a session can be opted in with the hook-side marker override alone" | **false** | see R1: the hooks read `CONTEXT_MODE_MCP_SENTINEL_DIR`, the server hard-codes `/tmp`. |

**New magic values introduced:** the pin `context-mode` `1.0.169` and its integrity
`sha512-94JIaFuLjF9SO2BsGTrbGtyT44K95+9OC8BdbaL/UT76xOkanJLfUR5CzmNw+GELXZQqH4nBrKg9wjBnSFkVnQ==`
→ `scripts/context_mode/package-lock.json` (the one place; verified against a lockfile resolved
from the registry). The proxy neutraliser `http://127.0.0.1:9`, the MCP server name
`plugin_context-mode_context-mode` and the forced-compaction defaults `100000` / `38` → named
constants at the top of `scripts/context_mode/wiring.py` and `replay.py`, each with the source of
the value in a comment. No value goes into `share/config.defaults.toml`: nothing here is a core
config key.

### Transcript facts the reader is built on (each verified on this Mac, 2026-10-06, read-only)

| Fact | Evidence |
|---|---|
| A subagent's Bash process sees `CLAUDE_CODE_SESSION_ID` = the **parent** session id, and `CLAUDE_CODE_CHILD_SESSION=1`. No variable names the subagent. | `env` inside a subagent of session `fbd55728…`, Claude Code 2.1.291 |
| The main transcript is `~/.claude/projects/<encoded-cwd>/<session>.jsonl`. Each subagent has its own `…/<session>/subagents/agent-<agentId>.jsonl` plus `agent-<agentId>.meta.json` (`agentType`, `toolUseId`, `spawnDepth`, `description`, …). | 2,192 `meta.json` files on this machine; none has `agentType` `dk-worker*` yet, so the worker's `agentType` value is an assumption (A-2) |
| Every line of a subagent file has `isSidechain: true` and its `agentId`. | 310 of 310 lines in one 2.1.289 file |
| **One API message is written as one line per content block, and each line repeats the message's usage.** Early blocks carry a placeholder `output_tokens`; the last block carries the final `output_tokens` and `output_tokens_details.thinking_tokens`. All lines share `message.id` and one `requestId`. | Subagent file: 130 usage lines, 46 message ids. Per-line sum of cache-read = 16,013,194; per-message = 5,555,400 (**2.88× over-count**). Main file: 7,963,817 vs 3,977,526 (2.0×). |
| `compact_boundary` lines carry `compactMetadata {trigger, preTokens, postTokens, durationMs, …}`, in main files **and in subagent files** (there with `isSidechain: true`). | 2.1.278, 2.1.283 (auto), 2.1.290 (manual, `preTokens 22743 → postTokens 2753`) |
| **The compaction call's own tokens are not in the transcript.** After a boundary comes a `user` line with `isCompactSummary`; no line carries that call's usage. | 2.1.283 and 2.1.290 |
| A session that loaded Context Mode has an `attachment` of type `deferred_tools_delta` whose `addedNames` include `mcp__plugin_context-mode_context-mode__*` (10 tools); a session without it has none. The same attachment has `failedMcpServers` and `pendingMcpServers`. | 2.1.289 (with) and 2.1.290 (without) |

### The mapping `dk.task-attempt.v1` (+ `task.usage`) → `dk.run.v3` (the contract G2 implements)

Fields are selected one by one; no sub-object is copied whole (L039: `dk.run.v3` is
`additionalProperties: false`).

| `dk.run.v3` | From | Rule |
|---|---|---|
| `schema` | — | `"dk.run.v3"` |
| `run_id`, `feature`, `attempt` | attempt | as is (`task` → `task_id`) |
| `command` | attempt | `"dk-swarm"` when `swarm_run` is set, else `"dk-implement"` |
| `kind` | — | `"task"` |
| `outcome` | attempt `outcome` | `done`→`done`; `gate_failed`→`gate_failed`; `blocked`→`blocked`; `timeout`→`timeout`; `env_failed`→`blocked` (3.6 files a blocker for every `env_failed`, `taskrun._env_failed`); `abandoned`→`cancelled`; `awaiting_merge`→`done`. `merged` lines are not attempts (`report.attempt_lines`) and produce no document. |
| `dry_run` | — | `false` |
| `revision` | `task.usage.revision` | `1`, or the usage line's `revision` after `--recompute` |
| `files_touched_count` | attempt `files` | `len(files)` |
| `gates[]` | attempt `gates[]` | `{name, command, exit_code: exit, elapsed_ms: ms, passed}`. `exit: null` is written only when a `changed_only` gate could not list the changed files and so never ran (`gates.py:363-365`); it projects as `exit_code: 2`, see A-5. |
| `agent`, `agent_session_id` | attempt | as is |
| `agent_profile` | — | `null` (the contract: "always `null` from dkify adapters"; DK-OS 012's dk-os lane filters on `null`) |
| `model_id` | `task.usage.model_id` | the model with the most output tokens in the window; `null` when unmeasured |
| `model_alias` | attempt `model` | as is, else `null`. The lane name is not a model alias. |
| `commit_sha` | attempt `commit` | as is |
| `started_at`, `ended_at` | attempt `ts`, `duration_ms` | `ended_at = ts`, `started_at = ts − duration_ms`, both rewritten to RFC 3339. **The attempt's `ts` is `%Y-%m-%dT%H:%M:%S%z` (`+0000`), which is not a valid `date-time`.** |
| `tokens` | `task.usage.tokens` | all five keys, `null` for unknown |
| `compactions` | `task.usage.compactions` | list, or `null` when not observable |
| `extensions` | `task.usage.extensions` | list; `[]` = none loaded |
| `cost_actual_usd`, `cost_estimate_usd`, `cost_is_stale`, `turns` | — | `null` (a subscription session reports no cost) |
| `parent_run_id`, `result_channel`, `workspace_id`, `repository_id`, `source_revision`, `remote_hash` | — | `null`; the workspace and repository ids are the transport's to add |

### The `task.usage` record (one line in `.dk/runs/events.jsonl` per measured attempt)

Pinned by `tests/fixtures/task-usage.v1.json`, as the attempt is pinned by
`tests/fixtures/task-attempt.v1.json`: fields are added, never renamed. `ts`, `event` and
`message` are `emit.event`'s own.

```json
{"ts": "2026-10-06T05:12:44+0000", "event": "task.usage", "schema": "dk.task-usage.v1", "revision": 1,
 "message": "T052 usage: 5.76M input (92 uncached), 38k output, 1 compaction",
 "run_id": "20261006T050044-5ebba2", "feature": "014-dkify-ops", "task": "T052", "attempt": 1,
 "agent": "claude", "agent_session_id": "<session uuid>", "context": "subagent",
 "claude_version": "2.1.291",
 "window": {"started_at": "2026-10-06T05:00:44+00:00", "ended_at": "2026-10-06T05:12:41+00:00"},
 "model_id": "<model id>", "models": ["<model id>"], "messages": 46,
 "tokens": {"prompt": 92, "completion": 38173, "thinking": 23, "cache_read": 5555400, "cache_write": 200048},
 "usage_source": "transcript", "usage_basis": "api-messages; compaction calls not included",
 "compactions": [{"at": "2026-10-06T05:08:02+00:00", "trigger": "auto", "tokens_before": 968296,
                  "tokens_after": 21036, "rereads_after": 3}],
 "extensions": [{"name": "context-mode", "version": "1.0.169", "patch_sha": null}],
 "context_mode": {"requested": true, "loaded": true},
 "unmeasured": null}
```

- `context` is `session` (the attempt ran in the main conversation) or `subagent`.
- **Unmeasured:** `tokens` holds five `null`s; `compactions`, `model_id` and `messages` are
  `null`; `unmeasured` is one of `no-session-id`, `transcript-missing`, `verify-call-not-found`,
  `window-empty`.
- **The cohort is decided separately from the numbers**, from the session's *main* transcript
  (P-9), because an MCP server belongs to the session, not to a subagent:
  - no `agent_session_id` → `extensions: []` (no agent session, so nothing was loaded);
  - main transcript readable → the proof of load decides;
  - a session id whose main transcript cannot be read → the cohort is **unknown**. `dk.run.v3`
    has no way to say that (`extensions` is a required array, and `[]` means "none loaded"), so
    `export` **does not emit that attempt**. It lists it as `cohort-unknown` and exits 1. A wrong
    cohort in DK-OS would be worse than a missing record that is announced.
- `context_mode` is `null` when the session was not started through the opt-in at all.
- No path, command or text of any kind.
- The example is illustrative, except its three input counts, which are the real per-message sums
  from one 2.1.289 subagent transcript.

### Files this brief creates

```
src/dkify/taskrun.py, gates.py, hooks.py         the three small extensions (rows 1, 2, 8)
schemas/dk.run.v3.json                           vendored, byte-equal to release/3.0's
scripts/run_usage/__main__.py                    capture | export | show
scripts/run_usage/transcript.py                  locate, usage, compactions, tool reads (G1)
scripts/run_usage/shell_reads.py                 the port of dkify#537 (row 17)
scripts/run_usage/project.py                     attempt + task.usage -> dk.run.v3 (G2)
scripts/run_usage/schema_check.py                the subset validator (G7)
scripts/context_mode/__main__.py                 bootstrap | check | run | replay
scripts/context_mode/runtime.py                  pinned install and marker (G3)
scripts/context_mode/wiring.py                   per-session mcp.json and settings.json (G4)
scripts/context_mode/launch.py                   the per-session launcher (R2 = C; G5)
scripts/context_mode/replay.py                   the harness and its recorder script (G6)
scripts/context_mode/package.json, package-lock.json   the pin; the package itself is never committed
tests/unit/test_run_usage_*.py, test_context_mode_*.py
tests/fixtures/transcripts/<claude-version>/*.jsonl    recorded from real sessions, reduced to structure
tests/fixtures/task-usage.v1.json, tests/fixtures/run-v3/*.json
capabilities.toml                                five new rows
```

### How it is run (from a dkify checkout; nothing here is installed with the tool)

```bash
DK=~/Code/dkify                                   # the checkout; `[feedback] source` already names it
cd <a dkify 3.6 project, e.g. dk-os>
uv run --project $DK python $DK/scripts/run_usage capture [--since 2026-10-05] [--recompute]
uv run --project $DK python $DK/scripts/run_usage export  [--since …] > records.ndjson
uv run --project $DK python $DK/scripts/context_mode bootstrap          # once per machine and node ABI
uv run --project $DK python $DK/scripts/context_mode check              # no network, no install
uv run --project $DK python $DK/scripts/context_mode run [--arm on|off] -- <claude args>     # the launcher (R2 = C)
uv run --project $DK python $DK/scripts/context_mode replay --tasks <replay-tasks.json> \
    --repo <dk-os checkout> --root <replay root> --out <dir> [--max-runs 20] \
    [--expect-workspace <uuid> --expect-api-base <url>]
```

`--project` (not `--directory`) is deliberate: uv takes dkify's environment from the checkout and
the working directory stays the project being measured. Every command prints human lines, or
NDJSON with `--json`, through `dkify.emit`, and exits 0 ok, 1 finding or failure, 2 usage or
precondition — dkify's own convention.

**When capture runs.** `run` waits for `claude` to exit and then captures the attempts that
name that session. Attempts from sessions started any other way are picked up by `capture
--since`, which is safe to run at any time, repeatedly, and from a schedule. Each run ends with
one line: how many attempts it measured, how many it marked `unmeasured` and why, and how many
still have no usage line (SC-1 requires that last number to be 0).

**The live lane's arm is set by date, not chosen per session.** `run` without `--arm` reads
`flip.on_from` from dk-os's `pilot/lanes.json` (`--lanes <path>`) and is `off` before it and `on`
from it. `--arm` is for the replay and for tests. Without either, `run` refuses and says which is
missing. This keeps the operator's judgement of "a task that would suit Context Mode" out of the
cohorts.

## Environment matrix (`[ENVSEP]` — derived before the design)

This change has no kustomize overlay. What decides reach is **how each piece is delivered**, so
that is what was derived:

```
grep -A3 'tool.hatch.build.targets.wheel' pyproject.toml   # packages = ["src/dkify"]: scripts/, schemas/, tests/ never ship
grep -n 'Installs come from' AGENTS.md; grep -n 'Main is the release' _research/plan-lazarus.md   # install.sh installs main@sha
git -C <dk-os> show origin/main:.github/dkify-tools.json    # dk-os CI pins dkify by sha (a4ac60e3 = v3.6.4)
git merge-base origin/main origin/release/3.0               # none: the hosted 3.0 line shares no history with main
```

| Environment | Reached by this change? | Topology there | Is the design correct there? |
|---|---|---|---|
| **Philipp's Mac, interactive dk-os sessions** (the pilot's live lane) | **Yes.** Core seam after the next `install.sh` from main; `scripts/` by running them from a dkify checkout. | Claude Code 2.1.291, Node 26.7.0, npm 11.19.0, 14 cores (all verified today). `~/.claude` and `/tmp` are shared by every session on the machine; several interactive sessions and worktrees run at once; one-minute load was 9.4 while this brief was written. | **Yes — this is the only environment where Context Mode is switched on.** The isolation constraints exist because `~/.claude` and `/tmp` are shared here. R1 exists because sessions are parallel here. |
| **Philipp's Mac, the replay root** | **Yes**, by the harness. | Throwaway worktrees at 3.6-era `base_sha`s, one headless `claude -p` at a time, its own DK-OS workspace binding. | **Yes**, with three preconditions stated under Constraints: the gate CPU budget on main, 3.6-era replay tasks, and — when connected — a binding proved to be the replay workspace and not the live lane's. |
| **Other developers' machines** | **Core seam only**, at their next install. `scripts/` only if they run them. Context Mode: no. | Unknown Claude Code and Node versions. | **Yes.** The seam adds one optional field; nothing else changes for them. Capture is never run for them, so nothing reads their transcripts. |
| **CI** (dkify's `ci.yml` on 3.12–3.14; dk-os's `dk.yml` → `dkify check`, pinned at `a4ac60e3`) | dkify CI: the new unit tests. dk-os CI: nothing until dk-os re-pins. | No Claude Code, no Node requirement, no `~/.claude/projects`, no network in tests. | **Yes.** `agent_session_id` is absent there by construction. Every new test runs from fixtures, offline, with `DKIFY_HOME` in a temp dir. No test starts `claude`, `node` or `npm`. |
| **Hosted runner** (E2B image on the 3.0 line; taken from this brief's premise, **not verified here**) | **No.** | dkify 3.x CLI, headless workers, dispatched executions. | **Scoped out**, and correctly: the 3.0 line gets `dk.run.v3` from feature 017, where Context Mode is forced off for dispatched runs. A hosted Context Mode needs R3's ruling first (ELv2's hosted-service clause) and a runtime that runs Claude Code; neither exists. |
| **DK-OS staging** (`api.staging.datakinetic.com`, pilot org) | **Not by this repo's code.** Only through dkify-ops once it has run sync. | Run records and `GET /v1/run-records` are spec 012 S1/S2, not yet deployed (012 stage-status at `c8f7c36`: every stage open — **unverified live**). | Yes: nothing here opens a socket to it. |
| **DK-OS prod** | **No.** | — | Scoped out: the pilot's keys and workspaces are staging's (012 O-2, O-3). |
| **Rocksteady VM** | **No.** | Its own lane and extractor (rocksteady#77). | Scoped out. |

**Asymmetries** — each with a decision:

| Thing | Where it exists | Where it does not | Decision |
|---|---|---|---|
| Claude Code transcripts (`~/.claude/projects`) | developer machines | CI, hosted runner | Deliberately not ported. Capture there yields `unmeasured`, never 0. |
| A usage envelope (`claude -p --output-format json`, `modelUsage`) | the replay (headless) | interactive sessions, subagents | The transcript is the source in **both**, so the lanes are comparable. The envelope is a cross-check in the replay only (SC-2). |
| Compaction-call tokens | the replay's envelope | every transcript | Excluded from the measure in both cohorts and said so on the record (`usage_basis`) and in the report. |
| Bailed compaction attempts | the replay (recorder hooks in its per-run settings) | interactive sessions | Deliberately not recorded interactively (decision AD-5). `attempts` is absent there, not 0. |
| Machine-wide gate CPU budget (`dk.gate-budget.v1`) | `release/3.0` (dkify#602, open) | `main` | **Tracked: DKOSPLAT-101's main port.** Prerequisite for the replay. |
| Task teardown and `dkify clean` | `release/3.0` (dkify#604, open) | `main` | **Tracked: DKOSPLAT-103's main port.** Until it lands the harness does its own leftover check and names what it could not remove; it does not grow a second cleaner. |
| Headless-worker isolation (`--setting-sources`, `--strict-mcp-config`, stdin `/dev/null`) | `release/3.0` (dkify#525, #527, open) | `main` has no headless worker; `nudge.py:234-235` is already isolated | The replay's `claude -p` carries the isolation flags itself (L034). |
| `.mcp.json` readers | Claude Code **and OMP** (`_research/native/omp.md:154`) | Codex | A project-scoped opt-in (R2-A) would hand OMP the server without the hooks. Carried into R2, and decided against for the pilot (R2 = C). |
| dkify-ops binding (`.dk/runs/ops/`, `[ops] enabled`) | checkouts where `dkify connect` ran | everywhere else | Unconnected is the normal state. Records stay local; nothing fails. |
| dkify line | 3.6 on developer machines and dk-os CI | 3.0 on the hosted runner | Two producers of one contract. The equality test holds the schema file identical. |
| Billing | subscription (`costBasis: list`) on this Mac | metered on the hosted runner | `cost_actual_usd` is `null` here; spend is quota, counted in runs. |

**Cross-environment reachability.** Nothing in `src/dkify` or `scripts/` opens a socket to DK-OS.
The only network action in this brief is the operator-run bootstrap, to `registry.npmjs.org`,
with every package's integrity fixed by the lockfile. The Context Mode server and its hooks run
with a proxy that points at a closed local port, so they cannot reach the registry. Records can
reach DK-OS only through a dkify-ops binding, and a binding names one API base and one workspace.
What keeps a replay record out of the live lane is therefore the replay root's own binding.
**Today that cannot be checked by a machine**: `dkify ops status` does not report the bound
workspace (dk-os spec 014 `contracts/cli.md`), and there is no run sync for a record to leave
through. So the rule is fail-closed in both states: unconnected, the harness runs and everything
stays local; connected, it **refuses to start** unless `dkify --json ops status` reports a
`workspace_id` equal to `--expect-workspace <uuid>` and an `api_base` equal to
`--expect-api-base <url>` (both taken from 012's `lanes.json`), which it can only do once X-B
ships those two fields. A workspace id is minted per environment, so matching it also pins
staging. This is an identity check made before the first agent starts; it does not rest on the
network. It does **not** stop an operator binding a checkout to prod by hand; that is dkify-ops's
and DK-OS's to refuse (012's pilot keys are minted on staging only).

**Documentation and checks assert their environment.** Every test fixture is named for the
Claude Code version it was recorded on. The reader's docstring says "Claude Code transcripts on a
developer machine, verified 2.1.278–2.1.291". No check added here claims anything about CI or the
hosted runner, and the fixture-only tests are run on CI precisely to prove they need neither
`claude` nor `~/.claude`.

## Runtime & health contract (backend processes — `[OPSRD]`)

**N/A as a backend process** — this brief adds no CronJob, Deployment, worker or service, and
nothing that runs in a cluster. It is classified **telemetry-only, plus a local install
footprint**. The two observability bullets are binding because it adds telemetry (`[OBSTK]`).

- **Runs as**: local, operator-started commands. The Context Mode MCP server is a child of the
  Claude session and dies with it. Replay children run one at a time, each in its own process
  group (reuse row 11).
- **Failure semantics** (`[LOUD]`): capture never invents a number — unknown is `null` with an
  `unmeasured` reason, and a warning on stderr. Export exits non-zero on an invalid document and
  prints nothing for it; there is no "pending" state. The opt-in refuses before Claude starts
  when the runtime is missing or mismatched. A requested-but-not-loaded session is recorded as
  such. The harness stops on a leftover it cannot remove and names it.
- **Observability — through the EXISTING stack only (`[OBSTK]`)**: the emit path is
  **`dkify.emit.event` → `.dk/runs/events.jsonl`** and **`runlog.record_attempt` →
  `.dk/runs/tasks.jsonl`**, which plan-lazarus §3 names "the only seam". From there the path is
  dkify-ops → `POST /v1/run-sync` → DK-OS `run_records`. dkify 3.6 has no OTel, Loki or metrics
  client and this brief adds none ("Removed from core: … telemetry", plan-lazarus §8). There is
  no Loki selector for a CLI; the DK-OS API's log selector and the "run records stopped arriving"
  alert are spec 012's (its X-4, `grafana/alerts/dk-os.yaml` in dk-alchemy, alerting on last run
  and last outcome per L038). **No alert is added here, deliberately**: there is no process to
  stall, and the local signal is the `task.usage` line itself, which `dkify report` already reads
  from the same file.
- **New observability paths introduced**: NONE. One new event kind (`task.usage`) and two added
  attempt fields travel the existing files.
- **Cluster reality checked**: not applicable, and not attempted (no cluster workload). The DK-OS
  staging rows above come from spec 012's own stage-status and are marked unverified.
- **Local install footprint** (what the opt-in leaves on a machine): `<dkify home>/runtimes/
  context-mode-1.0.169-<ABI>/` (141 packages in the lockfile resolved for 1.0.169 on
  2026-10-05); `<project>/.dk/runs/context-mode/` (gitignored with `.dk/runs/`); the server's own
  `/tmp/context-mode-mcp-ready-<pid>` while it lives. Nothing under `~/.claude`, `~/.npm` or the
  repo's tracked files.

## Constraints (non-negotiable — carry into requirements verbatim)

**Tags**

- `[ENVSEP]` The Environment matrix above is the list of environments this reaches. There is no
  rendered kustomize diff to show; the PR instead quotes, per stage, the `git diff --stat` split by
  delivery class (`src/dkify` ships to every machine; `scripts/`, `schemas/`, `tests/` do not).
- `[NODUP]` Build only through the Reuse map. No second seam writer (everything goes through
  `emit.event` / `runlog.record_attempt`), no second projection, no sync client, no comparator, no
  second "files read" definition, no second place that rewrites hook commands.
- `[LOUD]` Unknown is `null` with a reason, never 0 or `[]`; an unknown cohort is not exported at
  all, and is announced. No silent fallback from a missing transcript to an empty measurement.
  Export failures are final, not "pending" (L039).
- `[WHOLE]` When the tooling is promoted or retired (see "After the verdict"), the `scripts/`
  copy is deleted in the same PR, every removal listed. Completion greps run over **all refs** of
  the 3.6 line (`git grep` per branch tip, as in the gap proof), never `gh search code`.
- `[PROOF]` PR bodies quote the commands and their output. Live steps that were not run are
  unchecked boxes with what would unblock them.
- `[GATENEG]` Every new check ships with its planted violation (listed under Verification).
- `[NOSECRET]` No key, token or environment value in any file, fixture, event or log. Transcript
  fixtures are recorded from real sessions and reduced to structure (types, ids, counts,
  timestamps, tool names); no message text, no tool input, no real path.
- `[ATTRB]` Author `Dkify by Data Kinetic <dkify@datakinetic.com>`; every commit message ends
  with `Buy the ticket. Take the ride.` and `Co-Authored-By: Dkify <dkify@datakinetic.com>`. No
  `Co-Authored-By: Claude…` or "Generated with" line (the repo's commit-msg hook rejects them).
- `[WHY1]` Subjects carry the driver: `[DKDEVOPS-418] feat(runlog): …`.
- `[VERLOG]` as this repo applies it: **no version bump and no CHANGELOG edit in these PRs**
  ("Bump it only when asked", `AGENTS.md`; `scripts/bump_version.py` writes the changelog from what
  merged). `capabilities.toml` is the ledger that changes with the code.
- `[OBSTK]` as above: the existing emit path only.

**Core budget** (principle 8: budgets are gates)

- `src/dkify` is 11,846 non-blank lines against `CORE_LINES = 12000`
  (`tests/acceptance/test_budgets.py:16`); 154 are free. This brief may add **about 9**
  (rows 1, 2, 8; an estimate). Each PR quotes `test_core_line_budget`'s real result and its line
  delta.
- Nothing else goes into `src/dkify`. No CLI command, no config key, no hook name. A raise is the
  owner's ruling and **none is assumed here**: D004 (`.dk/memory/decisions.md`) refused one and
  moved logic out of core, and the three raises since (to 11,500, 11,700 and 12,000) were each
  granted "for the 3.5 epic", to be paid back by moving Jev (dkify#546) and the `gh` code (#547)
  out to connectors (`test_budgets.py:16-18`).
- Stdlib only, Python ≥ 3.12, in `scripts/` as in core. `node`, `npm`, `git` and `claude` are
  subprocesses.

**Privacy**

- Capture reads only the transcripts of the session named on the attempt. It keeps numbers,
  timestamps and model ids. Tool names and file paths are used inside the function only, for the
  re-read count. No path, command, message text, tool input or tool output is written anywhere.
- Context Mode's state directories hold tool output. They live under the gitignored `.dk/runs/`
  and nothing in them is ever projected. Only `extensions` leaves.

**Accounting rules (US-2)**

- **Source:** the transcript file that holds the attempt's own `dkify … task verify <task>` (or
  `task abandon <task>`) Bash call — the latest such call whose timestamp falls inside the
  window: the main session file, or one `subagents/agent-*.jsonl`. The
  session id is validated against `[A-Za-z0-9_-]+` before it is used in a glob. The transcript
  directory is `$CLAUDE_CONFIG_DIR/projects` or `~/.claude/projects`.
- **Window:** `[ts − duration_ms, ts]` of the attempt, with the transcript's UTC timestamps
  compared as instants.
- **One usage per `message.id`:** the last line written for that id. Never per line.
- **Scope is the file:** in a subagent file every line counts. Only when reading a main session
  file are lines marked `isSidechain` skipped (older releases wrote subagent turns inline). A
  session's subagents other than the attempt's own context are not added in; the measure is a
  lower bound in both cohorts and the report says so.
- **Buckets are disjoint:** `prompt` = `input_tokens`; `cache_read` = `cache_read_input_tokens`;
  `cache_write` = `cache_creation_input_tokens`; `completion` = `output_tokens − thinking` and
  `thinking` = `output_tokens_details.thinking_tokens` only when both are integers with
  `0 ≤ thinking ≤ output`, else `completion` is the whole output and `thinking` is `null`. A
  bucket is an integer only when every counted message carries it as an integer ≥ 0 (a bool is
  not one); otherwise it is `null`.
- **Recorded beside the numbers:** `usage_source: "transcript"`, `usage_basis: "api-messages;
  compaction calls not included"`, `messages`, `claude_version`.
- **`rereads_after`** counts exactly what #531/#537 count as a file read (a read tool naming a
  file; `cat`, `head`, `tail`, `nl`, `sed -n` and reads filtered through `grep`/`cut`). A read made
  through a Context Mode tool is not counted, so the `with` cohort can be under-counted more than
  `without`. It is reported and never gated on by this repo.

**Compaction capture (a fresh decision for 3.6)**

- 3.0 kept its recorder hooks out of project settings so they would not leak into interactive
  sessions. On 3.6 the interactive session *is* the run, so the question was reopened. Decision
  AD-5: **still no recorder hook in project settings.** The transcript's `compact_boundary` is
  authoritative for completed compactions in the operator session and in every subagent file, and
  the only thing a hook adds is bailed attempts, which no consumer reads (012's report uses
  completed compactions and `rereads_after`). A hook would also be a new dkify-owned hook name in
  core.
- The replay does record attempts: its per-run settings file (never a project file) carries
  017's recorder for `PreCompact`, `PostCompact` and `SessionStart(compact)` — stdlib only,
  always exit 0, one `O_APPEND` write, `custom_instructions` dropped at the source. Observed order
  on 2.1.290: PreCompact → SessionStart(compact) → PostCompact.

**Run sync (the one owner)**

- This brief builds **no** HTTP client, queue, envelope or receipt handling. Transport is
  dkify-ops C3 (plan-lazarus §5), which lives in dk-os by the owner's ruling of 2026-10-05
  (dkify#561) and is not built yet.
- The hand-off is `export`: NDJSON, one valid `dk.run.v3` per line, on stdout. dkify-ops wraps
  each in `dk.run.sync.v3` and posts it. **There is exactly one projection, and it is dkify-side**
  (decision AD-8). If dk-os prefers to project inside dkify-ops, the golden vectors are the
  contract and `scripts/run_usage/project.py` is deleted in that same change.
- Until dkify-ops has C3, records are local (`events.jsonl`, `tasks.jsonl`, and the replay's
  `records.jsonl`). That is the honest state, and it means **DK-OS's report cannot see the dk-os
  3.6 lane until C3 exists** (L033: verify the store, not the receipt).

**Context Mode opt-in: isolation and safety (each is a test)**

- **P-1, pin.** Exactly `context-mode` 1.0.169 with the integrity above, from
  `scripts/context_mode/package-lock.json`. Never `latest`, never a range. A version bump is its
  own PR and re-verifies every pinned internal below.
- **P-2, bootstrap runs no package script it does not need.** The commands, exactly:
  1. `npm ci --ignore-scripts --no-audit --no-fund --cache <generation>/.npm-cache`
  2. `npm rebuild better-sqlite3 --ignore-scripts=false`
  3. `<node> -e "new (require('better-sqlite3'))(':memory:').close()"`
  4. `<node> -e <fetch probe>` under `NODE_USE_ENV_PROXY=1 HTTPS_PROXY=http://127.0.0.1:9`, which
     must fail to fetch.
  Only `better-sqlite3` and `context-mode` have install scripts among the 141 packages of the
  lockfile resolved for 1.0.169 on 2026-10-05 (verified there; the committed lockfile is checked
  again by the P-2 test). Context Mode's `postinstall` writes `~/.claude/plugins`, the plugin
  cache and `~/.claude/settings.json`; it never runs. The runtime goes to
  `<dk_home()>/runtimes/context-mode-1.0.169-<ABI>/` with a marker `{version, lock_sha256,
  node_path, node_version, abi, platform, proxy_probe}`, built in a generation directory and
  swapped in with `os.replace`.
- **P-3, never `start.mjs`.** The server is `<marker node> <runtime>/node_modules/context-mode/
  server.bundle.mjs`, named exactly `plugin_context-mode_context-mode` (the hooks hard-code
  `mcp__plugin_context-mode_context-mode__*`), with env `CONTEXT_MODE_DIR=<state>/cm`,
  `CTX_FETCH_STRICT=1`, `NODE_USE_ENV_PROXY=1`, `HTTPS_PROXY=http://127.0.0.1:9`.
- **P-4, hooks are rewritten, never used raw.** Take `hooks/hooks.json` from the runtime, resolve
  `${CLAUDE_PLUGIN_ROOT}`, and prefix every command with `CLAUDE_CONFIG_DIR=<state>/cfg
  NODE_USE_ENV_PROXY=1 HTTPS_PROXY=http://127.0.0.1:9 <marker node>` (replacing a leading `node`).
  Without the prefix the hooks write `~/.claude/context-mode/` and copy `~/.claude/CLAUDE.md` into
  the session database. The pinned set in 1.0.169 is **14 commands** over six events:
  `PostToolUse` 1, `PreCompact` 1, `PreToolUse` 9 (`Bash`, `WebFetch`, `Read`, `Grep`, `Agent`,
  the three `ctx_*execute*` tools, `mcp__`), `UserPromptSubmit` 1, `SessionStart` 1, `Stop` 1. A
  different count, a hook outside the set, or a command without the prefix fails the build.
- **P-5, never `CLAUDE_CONFIG_DIR` or the proxy pair in Claude's own environment.** The first
  would move Claude's config, credentials and transcripts; the second would black-hole its API
  calls. Claude's environment gets only `CONTEXT_MODE_DIR` and `CTX_FETCH_STRICT=1`.
- **P-6, `ctx_upgrade` is denied** (`permissions.deny` in the per-session settings;
  `--disallowedTools` in the replay).
- **P-7, permission `ask` rules.** Context Mode's hooks honour `.claude/settings.json` rules, and
  an `ask` hard-blocks without a person. The replay refuses to start an `on` arm when
  `.claude/settings.json` or `.claude/settings.local.json` declares `permissions.ask`, naming the
  file and rules. The interactive opt-in warns, because a background subagent cannot answer.
- **P-8, a health probe before the session.** The opt-in starts the server once, sends an MCP
  `initialize`, and refuses to launch if there is no answer. Reason: Context Mode's `Agent` hook
  appends its routing text to **every** subagent prompt whether or not the server is up
  (`hooks/core/routing.mjs`, the `Agent` branch returns `modify` without the readiness guard), so a
  dead server means workers told to use tools that do not exist.
- **P-9, proof of load, from the transcript.** `extensions` is stamped only when the session's
  main transcript has a `deferred_tools_delta` whose `addedNames` contain the
  `mcp__plugin_context-mode_context-mode__` prefix and the server is not in `failedMcpServers`.
  The version and `patch_sha` come from the opt-in's request record
  (`<state>/request.json`). Loaded with no request record → stamped with `version: "unknown"`
  (a named state; DK-OS's cohort key includes the version). Requested but not loaded →
  `extensions: []`, `context_mode: {requested: true, loaded: false}` and a warning.
- **P-10, state location.** `<project>/.dk/runs/context-mode/<session-id>/{cfg,cm,request.json,
  mcp.json,settings.json}`. Never under `~/.claude`. `TMPDIR` is not overridden (deep per-run
  paths break tools that bind Unix sockets; macOS limits them to 104 bytes).
- **P-11, guard parity.** The per-session settings add `PreToolUse` and `PostToolUse` entries for
  the three `ctx_*execute*` tools that call `<hook_bin()> hook plan-gate` and `hook tag-gate`
  (reuse rows 8–10). Non-shell code run through those tools is in the class the hooks already
  document as uncatchable ("a script that writes files itself"); CI's `dkify check` and
  `task verify` remain the backstop.
- **P-12, the ELv2 package is never in this repository or the wheel.** Only `package.json` and
  `package-lock.json` are committed. A test fails if any path under the repo matches
  `node_modules/context-mode` or `context-mode-*.tgz`.
- **Known routing effects, stated to the operator before opting in:** Context Mode blocks
  `curl`/`wget` to stdout (localhost health checks included), `WebFetch`, `gradle`/`mvn`, and
  `requests.get` inside `python -c`, and it pins the working directory of its shell tools to the
  session's project directory when none is given. `pnpm`, `python3` and `git` run with a one-time
  hint.

**Replay method**

- **dk-os owns selection, statistics, the rule and the report.** The harness reads
  `dk.pilot.replay-tasks.v1`, runs, and writes a matrix. It draws no substitute, computes no
  verdict and prints, verbatim: "These metrics are reported independently. No overall score is
  calculated."
- **The unit on 3.6** is one headless session per task and arm:
  `claude -p "/dk-implement <feature> <task>" --output-format json --setting-sources project,local
  --mcp-config <run>/mcp.json --strict-mcp-config --settings <run>/settings.json
  [--disallowedTools mcp__plugin_context-mode_context-mode__ctx_upgrade] --model <lane model>
  --session-id <uuid> --dangerously-skip-permissions < /dev/null`, with
  `CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000`, `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=38` and
  `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. Each variadic flag is followed by another option, never by
  the prompt. The `off` arm gets an empty `mcp.json` and a settings file holding the recorder
  only; the `on` arm adds the server, the rewritten hooks, the deny rule and the guard-parity
  entries. Nothing else differs.
- **Preparation, identical in both arms:** `git worktree add <root>/<case>-<arm> <base_sha>`, one
  at a time; `dkify sync` there (agent renders are gitignored, so a fresh worktree has no skills
  or hooks); `[execution] worktree_setup` through reuse row 12; the same lane model, read from the
  task row's lane and `lanes.<lane>.claude`.
- **Arm order alternates** by case (even: off then on; odd: on then off) and is recorded per row,
  so nothing that warms up — the prompt cache, pnpm's cache — favours one arm systematically.
- **The task must be a 3.6 task.** `base_sha` must hold `.dk/config.toml`
  (`paths.find_project` needs it). A task whose base is a 3.0 tree is `unrunnable` with reason
  `not-a-3.6-project`.
- **Load and cleanup.** One agent process at a time. Before each case the harness waits while the
  one-minute load exceeds the machine's budget, and says so. The budget is the value X-D's key
  holds (half the cores by default), read through `config.get`; the harness keeps no number of
  its own. It refuses to run until the gate CPU budget exists on main (it does not re-implement
  it). After each run: mirror the run directory to
  `--out`, remove the worktree (`git worktree remove --force`, `prune`), remove the per-run state,
  and prove the process group is gone. The final report lists what was removed and anything that
  could not be.
- **Spend is quota.** Runs bill to Philipp's subscription (`costBasis: list`). The harness takes
  `--max-runs` (default: 2 × tasks, no retries) and stops at it. The envelope's `total_cost_usd` is
  recorded as a list-price figure, descriptive only.
- **Matrix** (`<out>/matrix.json`, schema `dk.context-mode-replay.v1`, defined here because 017's
  was never built): per row `{case_id, arm, order, outcome, gates_passed, tokens{5},
  input_total, envelope_input_total, peak_context, compactions, bailed_attempts,
  rereads_after[], wall_s, list_cost_usd, extensions, load_at_start}`. No path of any kind.
- **The report says what it does not say**: N = 10 on one repository; nondeterminism; the
  transcript measure excludes compaction calls; `rereads_after` is a lower bound that under-counts
  the `with` arm; the lead's orchestration tokens outside task windows are not measured.

**Delivery**

- **Stage 1 — the session seam.** Reuse rows 1, 2 and 24. One PR:
  `[DKDEVOPS-418] feat(runlog): every attempt names its agent session and its gate commands — 3.6
  can find the transcript`. Independent of R1–R3.
  - *Blast radius:* this is the only stage that ships to every machine (at its next install from
    main). It adds one optional key to attempt lines written inside Claude Code, and `command` to
    every `gates[]` entry and every `gate.result` event. Gate commands come from committed config
    and still pass through `redact`. Nothing is renamed or removed.
  - *Deliberately not touched:* `hook_entries`, `OWN_HOOK`, the hook names, `config.defaults.toml`,
    the CLI surface, `runlog.record_attempt`'s required fields, and the two swarm writers that
    record lines with no agent (`swarm.py:415`, `:681`).
- **Stage 2 — usage capture and the `dk.run.v3` export.** `scripts/run_usage/` (rows 3–7, 15–19,
  G1, G2, G7). One PR. Independent of R1–R3. Needs the 017 PR merged to `release/3.0` for the schema
  and vectors.
- **Stage 3 — the Context Mode opt-in.** `scripts/context_mode/` runtime, wiring, delivery
  (rows 8–10, G3–G5). One PR. R1 = A and R2 = C are recorded (2026-10-06), so this stage no
  longer waits on a decision; it builds option A's marker directory and the launcher.
- **Stage 4 — the replay harness and its run.** Rows 11–13, 20, 25, G6. One PR for the harness; the
  run itself is evidence committed under the spec's `verification/`. Needs Stages 2 and 3, the
  dk-os amendments and the DKOSPLAT-101 main port.
- Stages 2 and 3 touch disjoint directories and can be built in parallel after Stage 1.
- **What it takes** (one lead plus agents): Stage 1 about half a day; Stage 2 about two days;
  Stage 3 about two days; Stage 4 about a day and a half to build, then roughly 5–10 hours of
  serial wall time for 20 runs with dk-os's gates. The cross-repo work is listed with its owners
  below; DK-OS 012's own dates (its X-1 asked for the dkify half by 2026-10-09) are at risk and
  that is said here rather than hidden.

**After the verdict** (scheduled, not optional)

- **Capture is kept whatever the verdict.** Living under `scripts/` is a **stopgap**, labelled as
  one: a developer who has not cloned dkify has no capture. The real fix is one core module,
  possible once dkify#546 step 3 removes Jev (about 700 lines, per that issue). Estimated
  450–600 lines, most of it the shell-read parser. Stage 2's PR **files the dkify issue** for that
  move and names its number in the docstring of `scripts/run_usage/__main__.py` and in the PR
  body; the `scripts/` copy is deleted in the PR that closes it.
- **Context Mode on keep or default:** it becomes a `role: connector` plugin in `dk-harnesses`
  (the private marketplace, owner ruling on dkify#561), filed there as an issue with this brief's
  P-1…P-12 as its acceptance list. Entry gate: the Elastic-2.0 **ruling** that R3 = B set in motion is
  in, and recorded in `.dk/memory/decisions.md`. (The decision to seek it is made; the ruling is not.)
- **Context Mode on drop** (the rule's result for "inconclusive" too): `scripts/context_mode/`
  is deleted in one PR that lists every removal; the runtime directory's removal command is in the
  PR body.

## Decisions reserved for Philipp — all three decided 2026-10-06 (nothing is open)

| Id | Decided | What is built on it |
|---|---|---|
| **R1** | **A** — a per-session marker directory, with **no change to the package**. A wrapper starts the server and writes the marker into a per-session directory, which the hooks honour through `CONTEXT_MODE_MCP_SENTINEL_DIR`. `patch_sha` stays `null`. | Stage 3 builds A. The upstream issue is **drafted for Philipp to file; nobody else files it** (it is an external repository). If the first live two-session test disproves A's two pinned assumptions, the fallback is **B** (patch the bundle at bootstrap, stamp `patch_sha`). That is **reported first and never switched to silently**. |
| **R2** | **C** — a launcher now: `claude --session-id --mcp-config --settings`, per session, with **no core lines**. | Stage 3 builds `scripts/context_mode/launch.py` and nothing project-scoped. The project-wide surface (option A) is built **only if the verdict is "dkify default"**. |
| **R3** | **B** — the Elastic-2.0 ruling starts now, in parallel. Internal pilot use proceeds. | The four questions (download-not-bundle, the hosted-service clause, patching, customer-scoped marketplaces) go into the PR body as an **owner ask**. The package is never in the repository or the wheel, **enforced by a test** (P-12). The ruling itself is still outstanding: what is decided is that it is sought now. |

Decider: Philipp, 2026-10-06. The option tables below are kept as the record of what was weighed.
Each subsection ends with the decision, and the stages build on those decisions, not on the
recommendations. The preflight verdict beside this brief was written before the decisions and
still lists the three as open; it is left as the record of that pass.

### R1 — Context Mode's machine-global "server running" marker, with several sessions at once

**What is true** (read from the 1.0.169 package). The server writes
`/tmp/context-mode-mcp-ready-<pid>` (hard-coded on Unix in `server.bundle.mjs`). Every hook scans
a directory for any such file with a live pid, and if it finds one it treats *the* server as up
and starts denying `curl`, `WebFetch` and the rest in favour of `ctx_*` tools. So a session whose
own server has died keeps being steered to tools it does not have for as long as any other
session's server lives (upstream's own stuck-agent case, their #230). The hooks' scan directory
can be overridden with `CONTEXT_MODE_MCP_SENTINEL_DIR` (`hooks/core/mcp-ready.mjs`, documented
there as a test override). **The server does not read that variable.** Setting it alone would make
the hooks blind to their own server.

**Why this is reopened.** On 3.0 you chose "serialize": one Context Mode run at a time, which
suited headless workers that can queue. On 3.6 the run is your interactive session, and you run
several at once. Serializing them is not practical.

| Option | What it is | Cost | Forfeits |
|---|---|---|---|
| **A — per-session marker directory, no change to the package** *(recommended)* | The server is started through a one-line wrapper that writes `<state>/sentinel/context-mode-mcp-ready-$$` and then `exec`s node, so the file's pid is the server's pid. The hooks get `CONTEXT_MODE_MCP_SENTINEL_DIR=<state>/sentinel`. Each session sees only its own server. `patch_sha` stays `null`. Plus an upstream issue, **drafted for you to file** (it is an external repository), asking that the variable be official and honoured by the server. | An estimated 15 lines and three tests. Relies on two unpublished internals of the exact pinned version (the hook-side override, and "a marker is a file named so, containing a pid"), each pinned by a test that greps the package. | The server still writes its own `/tmp` file. Our sessions ignore it, but a *natively installed* Context Mode elsewhere on the machine would see it. With R2-A the directory can only be per worktree, not per session. |
| **B — patch the server at bootstrap, and send it upstream** | One expression in `server.bundle.mjs` is changed so the server honours the same variable; the patch's sha goes into `extensions[].patch_sha`; an upstream PR is drafted for you to open. | A patch against a minified bundle, re-derived at every version bump. It modifies ELv2 code, which adds a question to R3. | The pilot then measures a fork (`context-mode@1.0.169` + patch) that nobody else runs. |
| **C — serialize, as on 3.0** | One Context Mode session at a time, machine-wide, behind a lock. | Almost none to build. | Parallel interactive sessions; the live lane would have very little volume. |
| **D — accept the shared marker** | Document the failure and add a check that warns when more than one live marker exists. | None. | A session can get stuck, silently, exactly when its server has failed. |

**Recommendation: A**, falling back to B only if the first live two-session test shows A's two
assumptions do not hold on 1.0.169. *What would make A wrong:* a Context Mode already installed
natively in your own `~/.claude` (it would see our servers' `/tmp` files), or a version bump that
drops the hook-side override.

**Decided (Philipp, 2026-10-06): A.** A wrapper starts the server and writes the marker into a
per-session directory that the hooks honour (`CONTEXT_MODE_MCP_SENTINEL_DIR`); the package is not
changed. The upstream issue text is drafted for Philipp to file and is not filed by anyone else.
If the first two-session test disproves A, the fallback is B (patch the bundle at bootstrap, stamp
`patch_sha`): reported, never switched to silently.

### R2 — Does the opt-in apply to all dk-os Claude sessions, or only to sessions started through dkify?

This changes what Stage 3 builds, so it must be decided before Stage 3 starts.

| Option | What it is | Cost | Forfeits |
|---|---|---|---|
| **A — project-scoped: every Claude session in the checkout** | A `.mcp.json` entry plus hooks in `.claude/settings.local.json`, switched by an explicit enable/disable. | Either a second writer of Claude settings beside `dkify sync` (which keeps foreign entries but **strips** any entry calling `dkify hook`, so guard parity must then go into core's `hook_entries`), or new core render code for agent MCP config, which 3.6 deferred (D-016-10): an estimated 40–60 of the 154 free core lines. | A clean A/B in one checkout (it needs a config flip and a restart). Reach is wider than the pilot: every session in the checkout, `claude -p --resume` nudges, and **OMP, which reads `.mcp.json` and would get the server without the hooks**. The marker directory can only be per worktree (R1). |
| **B — per session, through a launcher** | `… context_mode run [--arm on|off] -- <claude args>` generates the session's files and starts `claude --session-id <uuid> --mcp-config … --settings …`. Nothing in the project changes. | No core lines. Per-session state and marker directory fall out of it. The replay uses the same code path. | Sessions started any other way (IDE, desktop app, a bare `claude`) are in the `without` cohort — truthfully stamped, but it relies on you starting pilot sessions through the launcher. `--resume` must go through it too. |
| **C — B now; A only if the verdict is "dkify default"** *(recommended)* | Build B for the pilot. Build the project-scoped surface only when the evidence says keep, as part of the connector, because a default is by definition scaffold-level. | B's cost now; A's cost later and only if earned. | Nothing the pilot needs. |

**Recommendation: C.** The pilot needs an arm that is reversible per session and recorded
honestly, and the replay needs per-run wiring anyway. A's wider reach is worth its cost only after
the evidence. *What would make C wrong:* if most of your dk-os sessions start from the desktop
app, an IDE or cmux and not from a terminal command, B leaves the `with` cohort nearly empty and
A is the better choice despite its reach.

**Decided (Philipp, 2026-10-06): C.** The launcher is built now (`claude --session-id
--mcp-config --settings`, per session, no core lines). The project-wide surface is built only if
the verdict is "dkify default".

### R3 — Elastic-2.0 licence sign-off before any "dkify default"

Internal pilot use is assumed fine. The questions a default raises: (1) may MIT-licensed dkify
ship wiring that downloads the ELv2 package at the user's request, never bundling it; (2) does a
hosted DK-OS runtime that runs Context Mode for customers' runs count as providing it "as a hosted
or managed service", which ELv2 forbids — this also gates the "Hosted Context Mode: licence ruling
+ E2B template" item that 017 moved here; (3) may we patch it (only if R1 falls back to B); (4) may a
customer-scoped marketplace entry reference it.

| Option | What it is | Forfeits |
|---|---|---|
| **A — sign off internal pilot use only; decide the rest at the verdict** | The pilot proceeds. | A "default recommended" result cannot be acted on until the ruling is in, and the ruling has lead time. |
| **B — start the ruling now, in parallel with the pilot** *(recommended)* | The four questions go to whoever rules on licences now; the pilot proceeds on the internal-use assumption. | Some of your time this week. |
| **C — rule out "default" now; keep it opt-in for good** | No ruling needed. | The second half of the verdict. |

**Recommendation: B.** Whatever is chosen, the boundary is enforced by mechanism and not by
promise: the package is never in the repo or the wheel (P-12, a test), the opt-in is off unless
asked for, and productising it has an entry gate that reads the recorded ruling.

**Decided (Philipp, 2026-10-06): B.** The ruling is started now, in parallel; internal pilot use
proceeds. The four questions above go into the PR body as an owner ask, to whoever rules on
licences for DK. 012's verdict is due 2026-10-19/20, so the ruling is needed before then. Until it
is in, a "default recommended" result cannot be acted on.

## Default readiness (US-6; filled at the verdict, never left blank)

| # | Condition for "make it a dkify default" | Proved by | Approver | State on 2026-10-06 |
|---|---|---|---|---|
| 1 | DK-OS's rule reports `dkify_default_recommended` | 012's `pilot-report.json` | Philipp | no data yet |
| 2 | R3's ruling recorded | `.dk/memory/decisions.md` | Philipp | R3 = B decided 2026-10-06: the ruling is being sought; **the ruling itself is not in yet** |
| 3 | Isolation holds (SC-4) | the differential change sets | Nick reviews | not yet tested (what the hooks write was established on 2026-10-05; the differential run never happened — 017 moved it here) |
| 4 | Guard parity holds (scenario 17) | the planted shell write is blocked | Nick reviews | not yet built |
| 5 | Workers stay confined (scenario 18) | lead's `git status` after a worker run | Nick reviews | not yet tested; a known risk (the shell tools' working directory is pinned to the project) |
| 6 | Sessions do not trust each other's server (scenario 19) | the two-session test under R1 = A | Philipp | R1 = A decided 2026-10-06; not yet built or tested |
| 7 | No fork is required, or the upstream change has merged | `patch_sha` is `null`, or the upstream PR link | Philipp | R1 = A: no fork intended (`patch_sha` `null`); holds unless the two-session test forces the fallback to B |
| 8 | The connector is sized and filed | the dk-harnesses issue | Philipp | not yet filed |

## Prerequisites and coordination in other repositories

Each repository's agent writes only in its own repository; these are asks, each with its owner.
The dates are derived from spec 012's calendar (live week 2026-10-12 → 10-18, flip 10-15, replay
10-14 → 10-17, verdict 10-19/20). They are 012's dates, not new promises, and with today at
10-06 several are at risk; the last column says what happens then.

| Id | What | Owner / where | Gates · needed by | If it is late |
|---|---|---|---|---|
| **X-A** | 017's contract-only PR merges to `release/3.0`: `schemas/dk.run.v3.json`, the golden vectors (T043), the inert opt-in removed (T044). This repo pins that **merge commit**, never a branch sha. | philipp, dkify `release/3.0` | Stage 2's equality test and vectors · 2026-10-08 | Stage 2 builds against `058858bb`'s file with the equality check as an unchecked box; it does not merge. |
| **X-B** | dkify-ops C3, run sync: read `export`'s NDJSON, wrap in `dk.run.sync.v3`, post with the existing http/outbox, verify the stored record and not only the receipt. Acceptance: (1) a `dk.run.v3` from a 3.6 attempt is returned by `GET /v1/run-records` with its tokens; (2) **`dkify ops status` reports `workspace_id` and `api_base`** (today only `connect` prints the workspace), so the replay can prove which workspace it is bound to. | dk-os (`python/dkify-ops`, a follow-up to spec 014), filed as a dk-os issue | DK-OS-side numbers for the dk-os lane; the whole of the verdict · 2026-10-11, before 012's live week (10-12 → 10-18) | The pilot has local records and a local matrix only. 012's report then has no dk-os lane and its rule returns `inconclusive` → drop. |
| **X-C** | Spec 012 amended for 3.6: (1) the dk-os lane is the interactive session with `dk-worker` subagents, not `dkos-headless` with `execution.mode: headless`; its identity can stay `{workspace, agent: claude, agent_profile: null, producer: dkify}`; (2) `O-3` uses `dkify connect`, not `dkify mesh enroll`; (3) **replay selection must draw 3.6-era tasks.** The frozen ten are 3.0 trees (no `.dk/config.toml` at `261d3ee`, `origin/feature/010-stage-2`, `origin/feature/002-stage-5`), and **both of those branches are gone from origin** (`git ls-remote --heads origin`, 2026-10-06: 28 heads, neither present). Candidates exist: 47 commits whose subject starts `T<nn>:` on dk-os main since the adoption commit `769736f` (one sampled, `060a652`, carries dkify 3.6's `Run-Id:` trailer). | dk-os spec 012 (philipp), amended before any pilot data exists | Stage 4's run · 2026-10-10 | No replay; SC-5 fails; the rule returns `inconclusive` → drop. |
| **X-D** | DKOSPLAT-101 on main: the machine-wide gate budget, speaking `dk.gate-budget.v1` (named for exactly this in `38c2c5ce` on the 3.0 branch). No main PR exists yet (#602 targets `release/3.0`). That PR names the config key the harness reads (on 3.0 it is `execution.gate_budget`, default half the cores). | dkify main, DKOSPLAT-101's owner | Stage 4's run · 2026-10-13, before 012's replay window (10-14 → 10-17) | The harness refuses to run. It does not set its own worker caps. |
| **X-E** | DKOSPLAT-102 and -103 on main: process-tree termination and task teardown / `dkify clean`. No main PRs yet (#603 and #604 are stacked on #602, on the 3.0 line). | dkify main, their owners | cleaner leftovers handling · not gating; wanted by 2026-10-13 | The harness uses reuse row 11 and its own leftover check, and moves to the shared helpers in the PR that lands them. |
| **X-F** | The final semantics of dkify#531 and #537 (the tool-call reader and shell reads). | dkify `release/3.0`, DKOSPLAT-87 | row 17's parity vectors · at #537's merge | The port pins #537's head sha and re-runs parity when it merges. |
| **X-G** | dk-os re-installs dkify from main after Stage 1, on the pilot machine. dk-os CI's pin does not need to move. | philipp | the live lane · 2026-10-11 | No session ids on attempts; every attempt is `unmeasured: no-session-id`. |

**Found while reading, to be filed and fixed in their own PRs (not in this feature):**

1. dkify main, docs drift: `.dk/specs/001-dkv3-port/memory/blockers.md` `T008-B001` says
   dkify-ops does not exist, and that spec's `stage-status.md` shows every stage open, though
   #508–#512 merged. Reconcile both to as-built.
2. dk-os 012: the replay branches deleted from origin, and the 3.0-shaped lane and selection
   (X-C). To be filed on dk-os; nothing has been filed by this brief.
3. 017 on `release/3.0`: `contracts/compaction-events.md` lists two hook events; the code records
   three (`PostCompact` too). One line in the contract-only PR.

## Out of scope (deliberate boundaries, each with its reason and where it is scheduled)

- **A run-sync client, envelope or receipt handling.** Owned by dkify-ops (X-B). Building a
  second one is the duplicate this brief exists to avoid.
- **A comparator, a decision rule, a composite score.** Owned by dk-os 012.
- **Usage capture for Codex and OMP.** The contract's Codex row is specified (DKOSPLAT-90); the
  pilot's lane is Claude. Their attempts export with `tokens` all `null`, which the report counts
  as unknown.
- **Context Mode on the hosted runner.** Needs R3's ruling on hosted use and a runtime that runs
  Claude Code. Scheduled behind R3's ruling.
- **A core CLI command, config key or rendered surface for Context Mode.** Scheduled in "After the
  verdict", behind the evidence and R3.
- **A session-level record** of the lead's orchestration tokens. `dk.run.v3` records are per
  task here; a command-level record would change what DK-OS's per-task medians mean. Stated in the
  report as not measured.
- **Version bump and CHANGELOG.** By this repo's rule, only when asked.

## Assumptions (each may be challenged with evidence)

- **A-1.** At the moment `dkify task verify` runs, the transcript already holds the Bash call
  that started it. If it does not (a write lag), the attempt is `unmeasured:
  verify-call-not-found` and the first live step shows it. Capture is lazy for this reason: it
  can run any time after the attempt, while the transcript exists (Claude Code keeps sessions for
  `cleanupPeriodDays`).
- **A-2.** A `dk-worker-<lane>` subagent's transcript looks like the `Explore` and
  `general-purpose` ones inspected. No `dk-worker` transcript exists on this machine yet.
- **A-3.** `claude -p "/dk-implement …"` invokes the rendered skill in headless mode, as
  `claude -p "/compact"` invokes a built-in. If not, the prompt names the skill in prose; the
  first replay run settles it.
- **A-4.** Interactive `claude` accepts `--mcp-config` and `--settings` together as headless
  does (the flags exist on 2.1.291; the combination was live-verified headless on 2.1.289/290).
- **A-5.** A gate recorded with `exit: null` never ran (`gates.py:363-365`: git could not list
  the changed files). `dk.run.v3` needs an integer, so it projects as `exit_code: 2` with
  `passed: false` — dkify's own code for "usage or precondition" (`AGENTS.md`, exit codes). A
  vector pins it. If DK-OS reads `2` as something else, the rule changes in the mapping table and
  the vector together.
- **A-6.** `--cache` under the runtime's generation directory keeps `npm ci` out of `~/.npm`.
- **A-7.** The forced-compaction settings behave on 2.1.291 as on 2.1.290
  (`CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000` with `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=38`; the first
  trigger often bails).
- **A-8.** `--plugin-dir` (present on 2.1.291: "Load a plugin … for this session only") could later
  replace the generated MCP and settings files with a generated plugin directory. Not used: it
  is unverified, and the raw package's own plugin files run `start.mjs` and un-prefixed hooks.
- **A-9.** The indicative single run from 2026-10-05 (−45% cost, −38% peak context, with a
  partly wrong answer) is one run. It sets no expectation for the replay.
- **A-10.** Existing readers of `events.jsonl` (`dkify report`, the dashboard, `watch`, the
  nudge packet's "last events") ignore an event kind they do not know. Stage 2 proves it: the
  report and the dashboard are run over a log that contains `task.usage` lines.
- **A-11.** The lane model for a replayed task is the task row's lane resolved through
  `lanes.<lane>.claude` at `base_sha`. If the original attempt ran one lane up after an
  escalation, the replay still uses the row's lane, in both arms.

## Autonomous decisions (audit trail)

Decided without asking, as instructed, so that the brief can be built. **AD-1 and AD-8 are
architecture-shaped**; they are the two to confirm or overrule when Stage 1 and Stage 2 are
reviewed, before anything depends on them.

*The strongest objection to AD-1:* a pilot tool that only works from a dkify checkout is not a
product, and capture is wanted whatever the verdict — so why not raise `CORE_LINES` by about 600
and put the reader in core now, or build the connector now? Either would be a cleaner end state.
The answer given here is that both are the owner's to grant (a budget ruling; another
repository's queue), neither is needed to get an honest verdict, and the move is scheduled with
its cost and its issue rather than left open. If you would rather spend the budget now, Stage 2
lands as `src/dkify/usage.py` instead and nothing else in this brief changes.

| # | Question | Chosen | Reasoning |
|---|---|---|---|
| AD-1 | Where does the code live? | Core gets the seam and the guard change only (about 9 lines). Capture and the pilot tooling are repo-only under `scripts/`. | `CORE_LINES` has 154 free; the reader with its shell-read parser is an estimated 450–600 lines. A raise is the owner's call and is not assumed (D004 refused one; later raises were granted against moving code out). A connector plugin belongs in dk-harnesses, another repository's queue, and is premature before a verdict whose default is "drop". |
| AD-2 | What is the 3.6 usage source? | The transcript of the context that ran the attempt, found through the session id the attempt now carries. | A subagent has no envelope. The session id is the only identity its shell can see (verified). |
| AD-3 | How are usage lines summed? | Once per `message.id`, last line. | Verified 2.0–2.9× over-count otherwise (L035's class). |
| AD-4 | Port 3.0's `isSidechain` filter? | No. Scope is the file. | On 3.6 the worker is the sidechain; the filter would discard all of its data. |
| AD-5 | Recorder hooks in project settings, now that the session is the run? | No. Transcript only, interactively; recorders in the replay's per-run file. | Completed compactions are fully observable without hooks; only bailed attempts are lost, and nothing reads them. |
| AD-6 | Count compaction-call tokens? | They are not observable in a transcript; excluded in both cohorts, stated, and cross-checked against the envelope in the replay. | "Account for every bucket" (L035): the bucket is named as missing rather than silently absent. |
| AD-7 | `rereads_after` on 3.6? | A native port of #531/#537's rules, one copy, with their tests as parity vectors. | 3.6 cannot import 3.0. No 3.6 consumer of a separate port exists. |
| AD-8 | Who projects to `dk.run.v3`? | dkify, in `export`. dkify-ops transports. | The attempt's semantics (`attempt_lines`, gate records, `ts` format) are dkify's, and dkify-ops imports nothing from dkify. 3.0 projects on the producer side too. One projection either way. |
| AD-9 | Run sync? | None here. Local records plus `export` until dkify-ops has C3. | A second client is the duplicate to avoid. The cost — DK-OS cannot see this lane until C3 — is stated, not hidden. |
| AD-10 | The seam's field name? | `agent_session_id`, the `dk.run.v3` name. | No rename between the record and the wire. |
| AD-11 | Proof of load? | The transcript's `deferred_tools_delta`. | Verified to discriminate; it is the file capture already opens; it cannot be stamped by intent alone. |
| AD-12 | Where does Context Mode's state go? | Under `<project>/.dk/runs/context-mode/`. | Gitignored, per project, removable, and nothing under `~/.claude` (L034, L036). |
| AD-13 | Where does the replay harness live? | dkify `scripts/`, reading dk-os's task list. | 012's contract already says the list is "read by … the dkify replay harness"; selection and report stay with 012. |
| AD-14 | What is replayed? | One headless in-session `/dk-implement` per task and arm, on 3.6-era tasks. | 3.6 has no headless worker; the frozen ten cannot be opened by a 3.6 CLI. |
| AD-15 | Arm order? | Alternating, recorded. | Removes a systematic warm-up advantage at no cost. |
| AD-16 | Load? | Serial, wait on load, refuse without the gate budget. | The half-cores rule; the budget is DKOSPLAT-101's and is not re-implemented. |
| AD-17 | `agent_profile` for 3.6 attempts? | `null`. | The contract says so for dkify, and 012's dk-os lane filters on it. |
| AD-18 | Version bump? | None. | The repo's rule. |
| AD-19 | The 12-month measure? | Tokens per verified task by cohort, not USD. | Cost is `null` on subscription sessions; tokens are 012's measure. |

## Verification

How the result is proven against reality. PR bodies quote commands and output; anything not run
stays an **unchecked** box with what would unblock it. On this Mac, suites run with at most three
xdist workers (`PYTEST_XDIST_AUTO_NUM_WORKERS=3`) until the gate budget is on main, and live steps
run one at a time.

1. **Stage 1, red first.** `uv run pytest tests/unit/test_runlog.py tests/unit/test_taskrun_units.py
   tests/unit/test_gates.py -q` fails before the change (new assertions on `agent_session_id` and
   `gates[].command`) and passes after. `test_core_line_budget` passes; quote the line count.
   The frozen fixture `tests/fixtures/task-attempt.v1.json` gains the two fields; no existing key
   changes. **Planted violation:** record the session id unconditionally; the "no key outside
   Claude Code" test must fail.
2. **Stage 2, fixtures.** Structure-only transcript fixtures (one main file, one subagent file,
   one with a compaction, each named for its Claude Code version) reproduce scenarios 4–9.
   **Planted violations:** per-line summing (scenario 5); the sidechain skip (scenario 6); count a
   path once per read instead of once per distinct path (scenario 7). Each must fail its test.
3. **Stage 2, the contract.** The equality test compares `schemas/dk.run.v3.json` with a pinned
   digest, and a CI step compares it with `git show <release/3.0 merge commit>:schemas/
   dk.run.v3.json`, failing closed if the file is missing there. The vendored valid vectors
   validate and the invalid ones are rejected by the test's validator, which fails on any schema
   keyword it does not implement. **Planted violation:** flip one byte of the schema.
   - [ ] X-A merged; digest and commit pinned.
4. **Stage 2, live, once.** In a scratch 3.6 project, one in-session task and one `--spawn` task
   (a `dk-worker` subagent). Quote both attempt lines, both `task.usage` lines and both exported
   documents. This settles A-1 and A-2.
5. **Stage 3, static.** The hook-set test (14 commands, six events, every one prefixed); the
   server-entry test; the deny rule; P-12's no-package test. **Planted violations:** one
   un-prefixed command; a 15th hook; a `node_modules/context-mode` path in the tree.
6. **Stage 3, live.** Bootstrap; quote the marker. Snapshot
   `find ~/.claude ~/.npm -path '*/projects/*' -prune -o -type f -print0 | xargs -0 shasum`
   before and after the same small task without and with Context Mode. The `with` change set must
   be a subset of the `without` one and `~/.claude/context-mode/` must be absent (SC-4). Then
   scenarios 16–19, each quoted. **Planted violation:** drop the `CLAUDE_CONFIG_DIR` prefix from
   one hook; `~/.claude/context-mode/` must appear.
   - [x] R1 and R2 recorded (Philipp, 2026-10-06: R1 = A, R2 = C).
7. **Stage 4, dry.** The harness against a two-task list in a scratch 3.6 repository, both arms:
   the matrix has four rows, the leftover check is empty, and a run killed with `kill -9`
   mid-flight leaves nothing after the harness's cleanup. **Planted violation:** skip worktree
   removal; the leftover check must fail.
8. **Stage 4, the replay.** Serial, on dk-os, from 012's amended task list. Commit
   `matrix.json` and the per-arm table under `.dk/specs/004-context-mode-36/verification/`.
   Quote the exercised and unrunnable counts, each metric per arm, the load at each case start,
   and the leftover report. Post on DKDEVOPS-418 with a mention of Philipp.
   - [ ] X-C merged (3.6-era tasks selected, before any data).
   - [ ] X-D on main.
   - [ ] X-B live: the same records are returned by `GET /v1/run-records` on staging. Quote one.
9. **The verdict.**
   - [ ] 012's report run; `result`, `deciding_condition` and `dkify_default_recommended` quoted.
   - [ ] "Default readiness" filled, row by row.
   - [ ] Philipp's decision recorded on DKDEVOPS-418; Nick's ACK (012 O-5).
   - [ ] The matching "After the verdict" PR opened.
10. **Full suite.** `uv run pytest -n 3 -m "not timing"`, then `uv run pytest -m timing`, on the
    PR head; CI green on 3.12–3.14. Quote the summary lines.

**Every constraint has a check** (a rule with no row here is a guideline, and none is intended):

| Constraint | Check |
|---|---|
| Session id only inside Claude Code; fields added, none renamed | the frozen-fixture test plus the "no key outside Claude Code" test |
| One usage per message; scope is the file; disjoint buckets; `null` not 0 | the fixture sums, with the three planted violations of step 2, and a fixture message missing one count (that bucket must be `null`) |
| Capture opens only the named session's files | a fixture tree with a decoy session beside the real one; the decoy's files must not be opened (the reader is given a recording opener) |
| No path, command or text leaves capture | a canary string planted in a fixture's tool inputs, paths and messages must not occur anywhere in `events.jsonl` or the export; the `task.usage` key set equals the pinned fixture's |
| One `task.usage` per run; `--recompute` appends | an idempotence test |
| Mapping, including outcomes, the `ts` rewrite and `exit: null` | one vector per table row under `tests/fixtures/run-v3/` |
| Invalid or cohort-unknown documents are never emitted | scenarios 12 and 13a as tests |
| Schema is 3.0's, byte for byte | the digest test and the CI comparison; planted one-byte change |
| No second seam writer | a test greps `scripts/` for `open(` on `events.jsonl` / `tasks.jsonl` and for `append_line`: only `dkify.emit` and `dkify.runlog` may write them |
| P-1 pin | the lockfile test: `context-mode` is `1.0.169` with the integrity above |
| P-2 bootstrap commands | the command-list test: `npm ci --ignore-scripts`, never `npm install`, `start.mjs`, or `npm rebuild` without `better-sqlite3` |
| P-3, P-5, P-6 server entry, environments, deny rule | a golden test of the generated `mcp.json`, `settings.json` and the argv and environment handed to `claude`, for the interactive opt-in and for the replay, each arm |
| P-4 hook set and prefix | the 14-command test, with a planted un-prefixed command and a planted 15th |
| P-7 `ask` rules | a refusal test (replay) and a warning test (interactive), for both settings files |
| P-8 health probe | a fake server that never answers `initialize`; the opt-in must refuse |
| P-9 proof of load | three fixtures: tools announced, none announced, server in `failedMcpServers`; plus "loaded with no request record" |
| P-10 state location | path assertions on everything the opt-in generates; none under the home directory |
| P-11 guard parity | `hooks.edited_paths` on recorded payloads of the three shell tools; the planted write is blocked |
| P-12 no ELv2 package in the tree | the repository scan, with a planted path |
| R1 = A | the two-session test of scenario 19, and a test that greps the pinned package for the hook-side override and the marker format |
| Replay: serial, alternating order, same model, `--max-runs`, not-a-3.6-project, load wait | harness unit tests with an injected clock, load function and a fake `claude` |
| Replay: nothing left behind | the leftover check, with planted leftovers of each kind |
| Replay: bound to the right workspace or not at all | the refusal test, with `ops status` output that lacks the two fields |
| Matrix has no path | its key set is pinned; the canary test covers its values |
| Core stays within budget and fast | `test_core_line_budget`, `test_version_is_fast`, `test_plan_gate_p95_latency` |
