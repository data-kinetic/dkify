# Hook Contract: `.claude/hooks/plan-before-edit.sh` (Stage 3)

The hook is rendered from `PLAN_BEFORE_EDIT_HOOK` (`src/dkify/agents/claude.py`) and is
manifest-tracked. Claude Code runs it as a PreToolUse hook on `Edit|Write`, with the tool
payload on stdin and cwd = project root.

## Decision table

| # | Edited path | Condition | Exit | stderr |
|---|---|---|---|---|
| 1 | planning artifact under `.dk/specs/<f>/` (spec, plan, research, …) | — | 0 | — (T130 unchanged) |
| 2 | `.dk/specs/<f>/tasks.md` | `<f>/plan.md` missing | 1 | names `<f>` and `/dk-plan` (T130 unchanged) |
| 3 | any other path | feature resolved (`DK_FEATURE`, `feature/<name>`, or only one spec dir) and its `plan.md` exists | 0 | — |
| 4 | any other path | feature resolved and `plan.md` missing | 1 | `plan-before-edit: <f> has no plan — create .dk/specs/<f>/plan.md with /dk-plan` |
| 5 | any other path | no feature resolved, and a branch plan exists (research R7) | 0 | — |
| 6 | any other path | no feature resolved, and no branch plan | 1 | `plan-before-edit: no plan for this branch — add .dk/plans/<YYYY-MM-DD>-<topic>.md (or run /dk-plan)` |
| 7 | any | not a git repo, no merge-base, or `dkify` not on PATH | T131 rule (any plan anywhere) | one line: `plan-before-edit: <reason>; using the project-wide rule` |
| 8 | any | payload unreadable | 0 | as today |

## Task scope (row 3 with `DK_TASK_ID` set)

The hook calls `dkify feature context "$DK_FEATURE" --json --task "$DK_TASK_ID"`:

- The path is in `declared_paths`: exit 0, silent.
- The path is not in them: exit 0 and warn `plan-before-edit: <path> is outside <T>'s declared outputs (<paths>)`.
- `declared_paths` is empty: exit 0 and print one note, `<T> declares no outputs`.
- The call fails: exit 0 and print one note. It never blocks on the warning path.

## Non-functional

- p95 wall time under 300 ms on this repo over 20 runs (FR-034). Only bash and git run on the
  common path.
- `DK_PLAN_HOOK_RESOLVE_ONLY=1` prints the resolved feature (or empty) and exits 0. It exists
  for the parity test only.
- The file on disk equals the constant
  (`test_every_scaffolded_hook_on_disk_matches_the_constant_it_renders_from`).
