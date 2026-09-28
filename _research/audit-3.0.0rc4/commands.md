# dkify command/hook/script audit (2026-09-28, dkify v3.0.0rc4)

Scratch project: scratchpad/audit/proj (HOME=scratchpad/audit/home), `dkify init . --no-interactive --no-runtime`, dev profile (19 skills, 103 KB of SKILL.md).
Raw reference extraction: refs.txt. v1.0 phase-0 bodies: v1/*.md (from 187e1448, old names dk.<x>.md).

## Commands (lines/bytes; ref = reference bundle)

| command | v1.0 (187e1448) | now (+ref) | executes | dkify deps | verdict |
|---|---|---|---|---|---|
| dk-specify | 75/3.1K | 97/4.7K | in-context | none (create-new-feature.sh) | KEEP |
| dk-clarify | 63/2.5K | 89/5.9K | in-context | none; headless result-file/payload prose | KEEP, trim headless prose |
| dk-plan | 132/5.2K | 151/6.6K | in-context | context refresh | KEEP, fix stale refs |
| dk-tasks | 71/2.4K | 115/5.0K | in-context | graph declarations (lint) | KEEP |
| dk-analyze | 68/1.9K | 168/7.3K | mixed | graph build/cycles/orphans/declarations; python3 jev_run.py (paid LLM call) | SIMPLIFY |
| dk-checklist | 54/1.6K | 69/2.2K | in-context | none | KEEP |
| dk-constitution | 91/3.4K | 105/3.9K | in-context | context refresh | KEEP |
| dk-implement | 76/5.1K | 213/9.5K + 26/1.5K | black box by default (execution.mode: headless → spawns `claude -p` per task) | implement run/next/verify/abandon/status/advise/recover, graph blast-radius, config get | SIMPLIFY (priority 1) |
| dk-swarm | 286/13.2K | 139/6.3K | black box | graph build/waves, swarm plan/run, implement run/advise | MERGE into dk-implement (parallel waves via native worktree subagents) |
| dk-auto | 302/12.0K | 99/4.4K | black box (headless agent per phase) | auto run/resume/status/show, commands show | DROP-TO-PLUGIN (or MERGE into conductor) |
| dk-graph | — (added 104f4825) | 90/4.1K | black box (operator of CLI) | graph build/waves/blast-radius/cycles/orphans/critical-path/why/render | MERGE into dk-tasks/dk-analyze |
| dk-conductor | — (1e42f09e) | 144/8.5K + 23/1.5K | supervisor delegating to CLI | graph triage/refine/waves/critical-path/blast-radius/import-triage/adopt, auto status, implement status/run, swarm plan/run, distributor run | MERGE with dk-stage |
| dk-distribute | 76/3.1K | 102/5.1K | black box (OpenRouter dispatcher) | distributor run/status/route/sync-models/report, upgrade --distributor | DROP-TO-PLUGIN |
| dk-allocate | 55/2.1K | 75/5.3K | black box | distributor allocate/status/route/run; jev_run.py | DROP-TO-PLUGIN |
| dk-stage | 279/15.3K | 81/5.3K + 252/12.8K | in-context | commands show | KEEP, fix contradictions |
| dk-tag | 80/2.7K | 103/4.4K | deterministic CLI (reasonable) | tag list/check/render/migrate, context refresh | KEEP (trim narration) |
| dk-taskstoissues | 62/1.9K | 76/2.4K | in-context (gh) | none | KEEP |
| dk-debug | 561/18.2K | 76/3.3K + 545/17.9K | in-context | check | KEEP |
| dk-nudge | — (08a9b465) | 171/8.0K | in-context | none | KEEP |
| dk-mesh | 206/10.1K | 97/3.8K | CLI | mesh *, auth login | DROP-TO-PLUGIN (full only) |
| dk-plane | 120/7.4K | 134/8.3K | CLI + vendored client | upgrade --plane | DROP-TO-PLUGIN (full only) |
| dk-bind / dk-business | 46/58 lines | 60/72 | in-context | none | DROP-TO-PLUGIN (full only) |
| dk-sweep | 279/11.3K | 107/5.4K + 217/8.0K | in-context | init, check | DROP-TO-PLUGIN (full only) |

v1.0 dk-implement/swarm/auto/analyze/graph referenced zero `dkify` subcommands; everything was done by the agent. The Python engine arrived later.

All dkify subcommands referenced exist (`--help` exit 0) except `dkify delivery …` in dk-plane (prose, false positive).

## Broken / stale references (evidence)

1. dk-implement L74-76: "`templates/scripts/read-stage-status.sh` was written to emit that as JSON … and until v1.0 nothing called it" — dkify-repo path, missing downstream (installed at .dk/scripts/bash/read-stage-status.sh); pure history.
2. dk-implement: "**`begin` must come first**" while the only documented flow is `next`/`verify`; leaks internal function name `implement_task`. "The gate half is new. … used to be …" narration.
3. dk-implement's `dkify implement run` has no range argument (`--task` single, or `--stage`), but dk-stage/modes.md L33,53 emits "Run /dk-implement T010-T017" and dk-conductor delegates `dkify implement run <range>`. Contradiction.
4. dk-distribute L65: "`--allow-self-review` is a **dkd** flag. `dkify implement` has no reviewer and no such flag" — `dkify distributor run --allow-self-review` exists; `dkify implement run --reviewer` exists.
5. dk-auto rendered Claude skill: `dkify auto run --agent claude …` followed by "The generated recipe supplies `--agent goose`" — goose text leaks into Claude/Codex surfaces. Description says "making every decision without user input" but body documents `--ask`/human answers. History para "This command used to be a 12KB prompt…".
6. `.dk/extensions.yml` referenced by dk-plan L135, dk-plane, dk-bind, dk-business — retired in 009 (src/dkify/scaffold/artifacts.py:97 RETIRED_SEEDED), not created by init.
7. dk-conductor references `.dk/scripts/bash/mesh-status-brief.sh` (not installed when mesh off; hedged). A separate `dkify conductor run/resume/status/cancel` CLI exists and the skill never mentions it — two conductors.
8. dk-plan L22 / dk-conductor: "read the current run ledger" — the ledger is sqlite (.dk/dkify.sqlite); no in-context way named.
9. dk-analyze "Findings report… `dkify auto` gates on this list… In your result file, set payload.findings" — only meaningful headless; confusing interactively (same in clarify/plan/specify).
10. dk-swarm duplicates the executor table from reference/dk-implement/choosing-the-executor.md verbatim; references internal `Graph.waves()`. "Five things this command used to do by hand" table = history.
11. dk-graph L14, dk-tag L18: "used to be…" narration.
12. Every body ends with an HTML comment "LAST ON PURPOSE … `## User Input` used to be the first section of all 22 commands" — shipped into every SKILL.md, loaded every invocation (19 × ~420 bytes), and the count is stale (24 bodies).
13. gate-changed.sh header narrates dkify-repo internals (D002, T159, B004, "781 and 809 findings", ci pack, dkplane) to every downstream project.

## Python black-box dependencies (what the agent cannot see into)
- `dkify implement run` (spawns an agent CLI per task, gates, commit/rollback) — default mode headless; a Claude session running /dk-implement spawns nested `claude` processes.
- `dkify implement next/verify/abandon` (interactive: snapshot + gates + commit).
- `dkify swarm plan/run` (worktrees, worker agents, merge, stash).
- `dkify auto run/resume` (headless agent per pipeline phase from .dk/pipelines/auto.yaml).
- `dkify distributor run/allocate/route` (OpenRouter/NVIDIA/OpenAI sub-agents, LLM judge, auto-commit).
- `dkify graph *` (deterministic parse of [needs:]/backtick paths; ~170 ms per call).
- `dkify implement advise`, `dkify graph triage/refine/adopt` (conductor).
- `python3 .dk/scripts/typesafe/jev_run.py coverage|kinds` (external paid model call).
- Deterministic and acceptable as tools: `dkify tag check`, `dkify context refresh`, `dkify check`.

CLI latency (scratch): --version 148 ms, graph build 167, graph waves 172, implement status 186, advise 193, tag check 248, namespace resolve 308, config get 286, distributor status --brief 567 (bare python3: 22 ms).

## Hooks (.claude/hooks, generated from src/dkify/agents/claude.py; identical in dkify repo)

| hook | event | stdin JSON | block semantics | latency | shells to | no dkify |
|---|---|---|---|---|---|---|
| plan-before-edit.sh | PreToolUse Edit\|Write | parses tool_input.file_path via python3 | **exit 1 → NOT blocking in Claude Code** (should be 2). Advertised as "enforced" in AGENTS.md | 35-41 ms | python3 | n/a (no dkify) |
| cross-repo-edit.sh | PreToolUse Edit\|Write | python3 | exit 0 + stderr → warning invisible to the model (needs exit 2 or JSON additionalContext/systemMessage) | 153-175 ms per edit | python3 + dkify namespace owns | exits 0 |
| tag-check.sh | PostToolUse Edit\|Write\|MultiEdit | ignores stdin | exit 1 → non-blocking and not fed to Claude (needs exit 2). **False "BLOCKED by a principle tag: SKIPPED zero tag checks ran." on every edit in a fresh project**: `dkify tag check` exits 2 when zero checks run and the hook treats any non-zero as failure | 191-204 ms per edit | dkify tag check | exits 0 |
| session-name.sh | SessionStart | python3 session_id | never blocks (correct) | 320-326 ms | python3 + 2× dkify | exits 0 |
| distributor-status-brief.sh | SessionStart (when distributor on — init turns it on by default) | ignores | never blocks | 592-616 ms | dkify distributor status --brief | exits 0 |
| session-end.sh | SessionEnd | python3 | n/a | 162-168 ms | dkify namespace session-end | exits 0 |

Other hook issues: matchers inconsistent (PreToolUse misses MultiEdit/NotebookEdit; PostToolUse includes MultiEdit); commands are `bash .claude/hooks/x.sh` relative to cwd rather than "$CLAUDE_PROJECT_DIR"; hooks call PATH `dkify` (~/.local/bin), not .dk/.venv/bin/dkify — the drift AGENTS.md warns about; ~30-line history comments in each hook. Per edit overhead ≈ 200 ms Pre (parallel) + 200 ms Post; session start ≈ 0.6 s.

## Bash helpers (macOS /bin/bash 3.2.57, zsh)
- create-new-feature.sh: works (branch feature/001-user-auth, spec, checklists, memory, conductor-status.md seeded). `--short-name "second one"` is not slugified → dir `.dk/specs/002-second one`. Every feature gets a conductor-status.md even if the conductor is never used.
- check-prerequisites.sh: works in bash 3.2 and zsh; `--require-tasks` errors correctly; on main it silently guesses the latest-mtime feature dir (no "guessed" flag). `--help` prints nothing.
- setup-plan.sh: works; header says it "prepares the plan.md scaffold" but only mkdirs contracts/; key `SPECS_DIR` means the feature dir here but `.dk/specs` in check-prerequisites; JSON is heredoc-built without escaping.
- **verify-feature-dir.sh: always fails once tasks.md exists** — greps `"FEATURE_DIR":"` but check-prerequisites prints `"FEATURE_DIR": "` (space); grep no-match under `set -euo pipefail` exits 1 silently. Referenced by dk-stage as the wrapper to use. Also ignores its argument.
- read-stage-status.sh: runs; on the shipped example-stage-status.md returns pipeline_state "unknown", current_stage "" (example lacks the fields the parser reads). `--help` is treated as a feature dir.
- gate-changed.sh: fails without .dk/.venv (expected with --no-runtime); `--help` is treated as a tool name.
- update-agent-context.sh: deprecated shim ("run dkify context refresh").
- All scripts executable (rwxr--r--), bash-3.2 clean in these runs.
