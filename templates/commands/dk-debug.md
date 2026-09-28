---
name: dk-debug
summary: "End-to-end app audit — health checks, route discovery, user story generation, Chrome DevTools testing, GitHub issue filing, and fix loop until zero issues remain. Config-driven — works with any project."
profiles: [dev, full]
---

## Overview

An end-to-end audit of a running application: discover its routes, write user stories for
them, drive them through Chrome DevTools, file what breaks, fix it, and re-test until the
list is empty. It is long-running and stateful — every phase checkpoints, and a dead
session resumes from that checkpoint rather than starting over.

Start with Phase 0 below. When `.dk/debug-e2e-config.json` is absent, Phase 0 seeds
it with `dkify check --debug-config`, then introspects the project and confirms the
completed configuration with the user. A fresh seed is only a template.

## The phases

Run them in order. **Read the reference file for the phase you are in, and only that one**
— each is self-contained, and the others describe work that is either done or not yet
reachable.

| phase | reference | what it produces |
|---|---|---|
| 0 · config | `.dk/commands/reference/dk-debug/config.md` | `.dk/debug-e2e-config.json`, confirmed with the user |
| 1 · reconnaissance | `.dk/commands/reference/dk-debug/phase-1-recon.md` | health, routes, categories, observability, saved state |
| 2 · user stories | `.dk/commands/reference/dk-debug/phase-2-stories.md` | one GitHub issue per story |
| 3 · testing | `.dk/commands/reference/dk-debug/phase-3-testing.md` | a bug issue per failure, with evidence |
| 4 · fix loop | `.dk/commands/reference/dk-debug/phase-4-fix-loop.md` | fixes, each regression-checked |
| 5 · verification | `.dk/commands/reference/dk-debug/phase-5-verification.md` | a full re-test, the audit, the summary |

`.dk/commands/reference/dk-debug/error-handling.md` covers what to do when a phase cannot
complete. Read it when one does not.

## Argument Parsing

Parse the user input to extract:

- **`--env <name>`** (optional): Environment to test — must match a key in `CONFIG.deployment.environments`. Defaults to `CONFIG.deployment.default_environment`.
- **Email**: Any argument containing `@` (e.g., `nick@example.com`)
- **Password**: The argument immediately following the email
- **`--resume`**: If present, load saved state from `.dk/debug-e2e-state.json` and skip to the last incomplete phase
- **`--service <name>`** (optional): Test only a specific service (e.g., `--service app`). Defaults to all services.

Example invocations:
- `/dk-debug nick@example.com MyPassword`
- `/dk-debug --env production nick@example.com MyPassword`
- `/dk-debug --env local --service app`
- `/dk-debug --resume`

If credentials are not provided and `CONFIG.auth.provider` is not `none`, warn that auth-protected flows cannot be tested automatically and ask whether to proceed with public-only testing.

---

## Resume Check

If `--resume` was passed:

1. Read `.dk/debug-e2e-state.json`
2. Parse `current_phase` and skip completed phases
3. Restore `urls`, `user_stories`, `bugs_found` from state
4. Jump to the incomplete phase below

If the state file does not exist, warn and start from Phase 1.

---


## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).
