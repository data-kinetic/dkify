# Plan: dev feedback capture — run bundles, watchers, issue drafts, review log

Date: 2026-09-26 · Status: plan for decision (no code yet)
Evidence: `2026-09-26-dev-feedback-capture-emit-map.md` (every emit with file:line), plus the watcher pattern used in the dkify maintenance session of 2026-09-25/26.

## 0. What worked in the maintenance session, and why

The session ran ~20 PR fix rounds across 5 PRs with one controller and many implementer/reviewer agents. The capture pattern that made that workable:

| Pattern | What it did | Why it worked |
|---|---|---|
| **`watch.sh <pr>`** (background shell, one per PR head) | polls `gh pr checks` until nothing is pending, then prints ONE block: head SHA, merge state, commits-behind-main, Bugbot conclusion, every Bugbot finding as `[commit] file:line title` | one structured block per event, not a stream; findings attributed to a commit; the controller is woken by completion, never polls itself |
| **Report files, not chat** | implementer and reviewer reports written to `tasks/<id>.output`, diffs packaged to a file, the controller reads only the report | the controller's context stays small; rounds are replayable; 742 task outputs accumulated without loss |
| **Round ledger** | each fix round = (findings in) → (commit, tests-that-fail-before, suite line out) | every round has the same three facts, so "is it done" is a comparison, not a judgement |
| **Fail-first tests as the contract** | every fix must name tests that fail on the previous commit | reviewers verify a claim by running two commits, not by reading prose |

What went wrong, and is worth designing against: the watcher initially listed findings only on the head commit, which hid two Bugbot findings on #450 for three rounds. Lesson: **capture is per event, never per latest state.**

dkify already has most of the substrate for this (§1) but no spine that joins it, no full-fidelity capture, no structured read surface for runs, and no exporter. This plan adds those.

## 1. What dkify emits today (summary of the emit map)

- **Authoritative record:** the `runs` row in `.dk/dkify.sqlite` (D026), with `run.json` and `index.jsonl` as redacted projections (`ledger/store.py:178`, `store/runs.py:69`). Rich `result.*` detail already exists: diagnostics, recovery, reviewer, escalation, waiting, `untouched_declared`, `base_sha`.
- **Per-run dir** `.dk/runs/<run_id>/`: `run.json`, `transcript.jsonl` (run_start/end, timeouts, worktree_setup), `interactive.json`, `pipeline.lock`.
- **Gates:** only the last 4 KB per stream, in the run payload; the SQLite `gates` table drops even that (`pipeline/gates.py:355-381`).
- **Agent output:** 2–16 KB tails only; native session id but no log path (`runtime/invoke.py:337,420,431`).
- **dkd (distributor)** has richer telemetry — full transcript with tool calls, `.attempt.diff`, reviewer scores — under `.dk/telemetry/runs/`, keyed by its OWN run ids, joined only by `store ingest`.
- **Telemetry outbox** is a consent-gated, whitelist-scrubbed projection (`telemetry/project.py:72-114`): no error, no tails, no files. Right for DK-OS counts; wrong as a capture spine.
- **Join keys:** `run_id` (+ `parent_run_id` tree) is shared by SQLite, run dir, attempt refs (`Run-Id:` trailer), Jev rows (`DK_RUN_ID`), `sent.jsonl`. NOT shared by dkd telemetry, `~/.dk/sessions.jsonl`, `lessons.md`, stage-status, dk-debug issues.
- **Structured read:** `--json` exists on graph/tag/store/distributor/upgrades/configure; NOT on `implement status`, `recover`, `conductor status`, `auto status`; MCP has no runs tool.
- **Retention:** nothing prunes `.dk/runs/`, SQLite, transcripts, `gate.jsonl`, attempt refs (#333), dkd rejected worktrees (#296).

The 15 gaps are listed in the emit map §6. The ones that matter most for issue filing: no dkify argv, no dkify version/SHA, no config snapshot, truncated gate/agent output, no diff at failure, lost worktree transcripts, no phase timings, weak correlation, no JSON read surface.

## 2. Design

### 2.1 Spine: the ledger run + `.dk/runs/<run_id>/capture/`

Keep the SQLite run row as the source of truth. Add a **capture bundle** directory per run and a pointer `result.capture` on the row. Nothing about the schema of the row changes; the bundle is files.

```
.dk/runs/<run_id>/
├── run.json                     # existing projection
├── transcript.jsonl             # existing; gains phase spans (below)
└── capture/
    ├── identity.json            # dkify {version, sha, provenance, dirty} via release_baseline.installed_identity();
    │                            # agent CLI {name, binary, version}; host {os, python, git, PATH-resolved tools}
    ├── invocation.json          # dkify sys.argv, cwd, feature, task, lane/model resolution, env allowlist (names only, values redacted)
    ├── config.snapshot.json     # effective config + DIFF vs registry defaults (config.yaml, models.yaml, gates.yaml, escalation)
    ├── gates/<name>.{stdout,stderr}.log   # FULL gate output (capped at N MB with head+tail marker), cwd, env names, exit, elapsed
    ├── agent.{stdout,stderr}.log          # full agent output (same cap) + native session log PATH when known
    ├── diff-at-failure.patch    # `git diff` of retained work when outcome ∈ {failed, rejected, reviewer_rejected, timeout}; attempt ref name
    ├── spans.jsonl              # phase timings: setup, agent, gates (per gate), review, commit, rollback, queue wait
    └── verdicts.json            # retry ladder (every attempt, not just the last), environment classifier verdict, reviewer verdict
```

Rules:
- Written by the same code paths that already save the run (`runtime/invoke.py`, `pipeline/implement.py`, `pipeline/gates.py`, `pipeline/escalation.py`): capture is a side effect of running, never a separate step the user can forget.
- Redaction reuses `ledger/store.py`'s `redact()`; secrets never land in a bundle. Bundles are gitignored and local (they live under `.dk/runs/`, already ignored).
- **Worktree lanes mirror their run dir** (bundle + transcript) into the main tree at lane end, before the worktree is removed (`swarm.py:387,414`; `implement.py:1680-1691`). This fixes gap 12.
- Size cap per run (`capture.max_mb`, default 20) with head+tail truncation markers, and a global retention policy (§2.6).
- `capture.mode: off | failures | all` (default `failures`: full bundle only when outcome is not `done`; identity/invocation/config always).

### 2.2 Watchers as a first-class command: `dkify watch`

Generalise the session's `watch.sh`:

```
dkify watch pr <n> [--until merged|clean] [--json]      # GitHub checks + Bugbot/reviewer comments per commit
dkify watch run <run_id> [--json]                        # ledger run + children: outcome changes, gate results, waiting, escalation
dkify watch feature <name> [--json]                      # task_view deltas: landed/waiting/blocked, new blockers, stage changes
dkify watch ci <workflow-run-id> [--json]
```

Behaviour, copied from what worked:
- Polls with backoff; emits **one event block per state change** (never a stream), to stdout and to `.dk/runs/watch/<key>.jsonl` (`{ts, source, key, event, data}`).
- PR events: `checks_settled {head, merge_state, behind, failed[]}`, `review_finding {commit, path, line, title, severity, author}` for EVERY commit seen (never head-only), `merged`, `head_moved`.
- Run events: `outcome {run_id, task_id, outcome, from}`, `gate {name, passed, exit, elapsed}`, `waiting[]`, `escalation {attempt, lane}`, `blocker {id}`.
- Exits on the `--until` condition or a timeout; exit code encodes the terminal state so a background caller can branch on it.
- No sleeping controller: a watcher is something you start in the background and get woken by.

### 2.3 Issue drafts: `dkify capture issue <run_id>`

Turns a bundle into the issue shape dkify's consumers already agreed on (From, version, repro, expected/actual, acceptance, priority):

```
dkify capture issue <run_id> [--create -R owner/repo] [--title …] [--attach] [--dedupe]
```

- Sections: **From** (project, agent, lane/model), **Version** (dkify version + SHA, agent CLI version), **Repro** (exact `dkify …` argv, cwd, feature/task, config diff from defaults), **Expected / Actual** (outcome, error, the failing gate's output excerpt with a link to the full log in the attached bundle), **Diff at failure** (stat + patch excerpt), **Timeline** (spans), **Retry ladder / environment verdict**, **Related** (parent run, sibling attempts, blockers, existing issues by signature).
- **Signature**: `sha256(command, outcome, normalised error, failing gate name)`; `--dedupe` searches open issues for the signature marker and appends a comment ("also seen: run X, version Y") instead of filing a duplicate.
- `--attach` uploads a redacted `capture.tar.gz` as the issue's asset (or a gist when the repo forbids assets). Never attaches when `telemetry.private_source` / customer scope applies (ties into the plugin leak rule).
- Ends with the project's attribution trailer from `attribution.md` (mode-aware after #436).
- dk-debug's prompt-only `gh issue create` (`templates/commands/dk-debug.md:24-25`) switches to calling this, so issues from agents and from humans have one shape.

### 2.4 Review log: `dkify capture log`

```
dkify capture log [--feature F] [--since 24h] [--session <ref>] [--json|--md]
```

- One digest per feature or session: runs (tree), outcomes, lanes/models used, cost and tokens, timings per phase, gates failed/passed, escalations, blockers opened/closed, untouched-declared warnings, review verdicts, PR watch events.
- Markdown for humans (`docs`-style, pasteable into a PR description or a stage-status note); JSON for agents.
- `lessons-learned` entries gain an optional `run: <run_id>` line so a lesson links to its evidence; the log lists lessons recorded in the window.
- `~/.dk/sessions.jsonl` gains `run_ids[]` per session event (bridge from agent session ref → dkify runs), so `--session` works.

### 2.5 Agent-aware surfaces

- **MCP `dk_runs`** tool (`mcp/tools.py`): `list(feature, since, outcome)`, `get(run_id)` → run + capture pointers, `issue_draft(run_id)` → markdown, `log(feature|session)`. Today no MCP tool exposes runs at all.
- **`--json` on `implement status`, `implement recover`, `conductor status`, `auto status`** via the existing `output.emit_json` helper, so a controller agent reads state instead of scraping Rich tables.
- **SessionStart brief** (already injected, `agents/claude.py:20-56`): add a "since you last looked" digest — new failed runs, unmerged lanes awaiting merge, open watch events, new blockers — capped at ~8 lines.
- **PostToolUse hook on `Bash` for `dkify …` commands** (claude, opt-in): records `{session_ref, argv, run_id (parsed from output), exit}` into `~/.dk/sessions.jsonl`, giving the session → run bridge for free.
- **Watch events as notifications**: `dkify watch … --notify` writes a completion file the harness can pick up; mesh users get the event on their inbox (#420) later.

### 2.6 Retention and privacy

- `dkify capture prune --keep-days N --keep-failed M` prunes run dirs (bundles first), SQLite rows older than N, attempt refs (#333) and dkd rejected worktrees (#296) in one command, with `--check`.
- Default retention: bundles 14 days (failed 60), transcripts 30, rows never (they are small).
- Nothing in a bundle leaves the machine unless the user runs `capture issue --attach` or telemetry is on; telemetry gets only a **counts-only summary** (versions, outcome, gate names + exits, spans) as an additive field.

## 3. Phasing

| Phase | Content | Size | Fills gaps |
|---|---|---|---|
| **P0 — capture the facts** | `identity.json`, `invocation.json`, `config.snapshot.json`; full gate logs; full agent output; `spans.jsonl`; `verdicts.json` (every attempt); worktree run-dir mirroring; `capture.mode` | M | 1–8, 10–12 |
| **P1 — read and watch** | `--json` on status/recover/conductor/auto; MCP `dk_runs`; `dkify watch pr|run|feature|ci` with the per-event JSONL | M | 13, 14 |
| **P2 — export** | `dkify capture issue` (+dedupe, attach, attribution), dk-debug switched to it; `dkify capture log` (md/json); lessons ↔ run_id; sessions ↔ run_ids; SessionStart digest | M | 13 |
| **P3 — hygiene and platform** | `capture prune` (+#333, #296); counts-only telemetry summary to DK-OS (additive `dk.run.sync.v2` field); hook-based session bridge | S–M | 15 |

P0 and P1 are independent of the plugins/harness work and can go in the 3.0.x hygiene batch. Each phase is one PR with fail-first tests; the review round shape from §0 applies.

## 4. Tests that define done

- A failed gate run produces `capture/gates/<name>.stdout.log` with the FULL output and `run.json.result.capture` pointing at it; the 4 KB tail is unchanged.
- A swarm lane that fails leaves its bundle in the main tree after the worktree is removed.
- `dkify capture issue <run_id>` for a fixture run renders every section, contains the exact argv, dkify SHA and config diff, no secret, and the attribution trailer per mode.
- `--dedupe` finds an existing issue by signature and comments instead of creating.
- `dkify watch pr` on a recorded `gh` fixture emits one `review_finding` per comment per commit, including comments on non-head commits (the #450 regression).
- `implement status --json` round-trips through `json.loads` and matches the Rich table's rows.
- `capture prune --check` reports exactly what the real run deletes; refs under `refs/dkify/attempts` older than N are removed only when their run row is terminal.
- Bundles never exceed `capture.max_mb`; the truncation marker names the omitted byte range.

## 5. Questions for the owner

1. Default `capture.mode`: `failures` (recommended) or `all`? `all` costs disk on long swarms.
2. May `capture issue --create` file directly to GitHub from an agent run, or should agents only ever produce the draft for a human to file? (Recommended: agents draft; humans, or the conductor with an explicit flag, file.)
3. Should the counts-only summary go to DK-OS by default when telemetry is on, or stay opt-in?
4. Is `~/.dk/sessions.jsonl` the right place for the session → run bridge, or should it be per project under `.dk/runs/sessions/`?
5. Retention defaults above acceptable?
