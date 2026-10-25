# Contract: plan-gate wave guard messages

Applies only in the lead checkout (the project that owns `.dk/runs/swarm-active.json`), only while its current branch (read from disk) is an entry's `lead_branch`.

## Block (exit 2, stderr)

For an edited path inside the lead checkout that overlaps (`graph.overlaps`) a path in an entry's `lanes`:

```
BLOCKED by dkify swarm guard: a.py is declared by T001 of swarm run <run> (wave <n>), which is in flight; a lead edit here conflicts at merge. Wait for `dkify swarm merge --run <run>`; to take the task back, `dkify swarm report --run <run> --task T001 --outcome abandoned`, then merge or `dkify swarm abort --run <run>`.
```

Paths resolved inside a lane worktree (a nested project under `.dk/runs/<run>/worktrees/`) are never judged by this guard.

## Tell once (exit 0; stderr plus one JSON line on stdout)

Once per session id per run (marker `.dk/runs/<run>/lead-told`), for a Bash command running a history-changing git verb (`commit`, `merge`, `cherry-pick`, `rebase`, `reset`, `revert`, `am`, `pull`) or an edit of the entry's `tasks_rel`:

```json
{"systemMessage": "<text>", "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "<text>"}}
```

`<text>`: `dkify: swarm run <run> (wave <n>) is in flight on <branch> from base <sha12>. Lanes do not see commits made now; edits to their files are blocked; the merge keeps this tasks.md and adopts a lane's own-row edit only where you left that row alone. Change a lane's declaration with \`dkify swarm amend\`. Said once a session.`

The command or edit then continues through the plan gate as before. A session without an id is told every time (as `not_judged` does).
