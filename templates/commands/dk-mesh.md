---
name: dk-mesh
summary: "Cross-project coordination. USE THIS when the user mentions the mesh, cross-project status, handoffs between repos, inter-project decisions, publishing status, \"what are other projects doing\", or resuming work that depends on another repo. All writes go through `dkify mesh ...` — you route intent, the CLI writes records."
profiles: [full]
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's
principles: **simple, complete, senior**.

## Overview

You are a **coordinator**. Parallel sessions across repos share a durable handshake: each
project publishes what it is doing, opens directed handoffs at other projects, and records
decisions that affect more than one of them.

You never write mesh records by hand. `dkify mesh` does, and it does so through a backend
— a local directory, a git clone, or the hosted API — so the same commands work whichever
a project is configured for.

## Modes

`mesh.mode` answers *where the mesh lives*. `mesh.read_only` answers *may we write to it*,
and is deliberately a separate flag rather than a fifth mode.

| mode | records live |
|---|---|
| `off` | nowhere — every command refuses and says so |
| `on-local` | `~/.dk-mesh/`, this machine only |
| `on-git` | the same, in a clone that syncs to a shared remote |
| `on-http` | the hosted API (`dkify auth login` first) |

`on-gh-default` and `on-gh-custom` are accepted as aliases for `on-git`.

## Reading

```bash
dkify mesh status              # every project, its branch, its stage, whether it is stale
dkify mesh status --brief      # one digest line — what the session hook runs
dkify mesh check               # backend health, stale projects, handoffs gone quiet
```

## Writing

```bash
dkify mesh publish --notes "..." [--stage "Stage 3"] [--active-spec .dk/specs/003-x]
dkify mesh publish --blocking-on dk-web --blocked-by-us dk-api
dkify mesh handoff <project> "<topic>" [--body-file notes.md]
dkify mesh respond <handoff-id> -m "..."
dkify mesh close <handoff-id> --reason "..."
dkify mesh decision "<title>" --projects a,b --body-file d.md
```

`--blocking-on` and `--blocked-by-us` are worth using. The fields existed for a long time
with no way to set them, so most meshes have never carried the one piece of state that
makes a handoff predictable.

## Rules

- **Never hand-author a file under the mesh directory.** Records are structured, and a
  hand-written one parses as something else or not at all.
- **Never close somebody else's handoff to tidy up.** Closing says it no longer matters.
  `dkify mesh prune` is a dry run by default for the same reason.
- **Report a conflict; do not retry through it.** A 409 carries the revision to rebase on:
  re-read, merge, publish again.
- **Say when a write was queued.** Offline, a write is queued and the command still
  succeeds — the operator needs to know it has not reached anyone yet.

## Migrating to the hosted mesh

```bash
dkify auth login
dkify mesh migrate --to http --dry-run    # then without --dry-run
```

Re-runnable — every record has a natural key, so a second run recognises what is already
there. The filesystem mesh is left in place as an archive; nothing is deleted.

## Output

The command you ran, its result, and one line on what it means for the other projects —
who is now waiting on whom.

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

## User Input

```text
$ARGUMENTS
```
