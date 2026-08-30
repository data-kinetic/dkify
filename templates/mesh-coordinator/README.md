# dk-mesh-coordinator

Shared filesystem-backed coordination repo for DK agent-mesh. Cloned by every
`dkify`-managed DK project whose `.dk/config.yaml:mesh.mode` is `on-gh-default`
or `on-gh-custom`.

This repo stores cross-project status, handoffs, and append-only decisions in
plain markdown. Humans can grep, read, edit, and push it directly. Agents use
the `dkify mesh ...` CLI (from [tumeke-stealth/tumeke-tools][1]) to write here
so format and attribution stay consistent.

[1]: https://github.com/tumeke-stealth/tumeke-tools

## Layout

```
mesh.yaml                               # registry: tags → { projects: {...} }
projects/<tag>/<name>.md                # one file per project (writer: that project)
handoffs/<tag>/open/*.md                # directed requests (writer: originator)
handoffs/<tag>/closed/*.md              # resolved requests (writer: closer)
handoffs/<tag>/closed/stale/*.md        # pruned handoffs (by `dkify mesh prune`)
decisions/<tag>/*.md                    # append-only cross-project decisions
templates/                              # reference schemas (this directory)
```

## Tags

The `<tag>` path component is a **scope** that isolates teams sharing this
repo. Each dkified project carries its own `.dk/config.yaml:mesh.tag` (default
`default`). Projects only write to their own tag; `dkify mesh status --tag all`
reads across tags.

Use tags to separate:

- Teams (`tumeke`, `alchemy`).
- Environments (`dev`, `staging`, `prod`).
- Experimental spin-offs that shouldn't mingle with main lines.

**Rule of thumb**: start with one tag per team. Split further only when one
team's mesh becomes noisy enough to bury another's signal.

## Write ownership

| Path | Writer | Readers |
|---|---|---|
| `projects/<tag>/<name>.md` | agents working in `<name>` | everyone |
| `handoffs/<tag>/open/*.md` | the originating project | everyone (esp. the target) |
| `handoffs/<tag>/closed/*.md` | moved there by the resolver | everyone |
| `handoffs/<tag>/closed/stale/*.md` | `dkify mesh prune` | everyone |
| `decisions/<tag>/*.md` | the proposing project; **append-only after creation** | everyone |
| `mesh.yaml` | humans + `dkify mesh enroll` | everyone |

No locking. Single-writer-per-path. Readers are lock-free.

A project may also participate **read-only** (`.dk/config.yaml:mesh.read_only: true`): it
pulls and reads everything here and writes nothing, until `dkify mesh enroll` clears the
flag. Read-only participants never appear in `mesh.yaml` and never push.

## Handoff expiry

An open handoff nobody answered is reported as **expired** once it has had no activity for
more than the reader's `mesh.handoff_expiry_days` (default 30). Expiry is:

- **Derived, never stamped.** No file in `open/` is rewritten to mark it expired — that would
  make a reader the writer of the originator's path and produce a merge conflict per sync.
- **Not removal.** The file stays in `open/`; the person who filed it is still blocked.
  `dkify mesh prune` only ever moves things inside `closed/`.
- **Measured from the file's own timestamps** — the `**Opened**:` line and the
  `### <ISO-ts> — <responder>` response headers — because git rewrites mtimes at checkout and
  a freshly cloned coordinator would otherwise look like it has no backlog at all.

A response resets the clock. If a handoff here is genuinely dead, close it with a reason
rather than deleting it.

## Conflict policy

- `dkify mesh sync` does `git pull --rebase` before pushing; rebase conflicts
  surface to the user (never auto-resolved).
- If two machines push to the same project's status file at the same second,
  one wins and the other rebases; the loser re-publishes.
- Decisions must not collide: two decisions with the same title on the same
  day are an error — pick a more specific title.

## Schemas

See:

- `templates/project-status-template.md` — per-project living status doc.
- `templates/handoff-template.md` — directed inter-project request.
- `templates/decision-template.md` — append-only cross-project decision.

All writes carry the Dkify attribution trailer (`Buy the ticket. Take the ride.`
plus `Co-Authored-By: Dkify <dkify@datakinetic.com>`) appended by the `dkify
mesh` CLI automatically. Do not hand-author trailers.

## Getting started

Enroll a dkified project in the mesh:

```bash
# From inside a dkified project (e.g. ~/Tools/dk-cli)
dkify mesh init --mode on-gh-default        # clones mesh.default_remote to ~/.dk-mesh
dkify mesh enroll                             # adds project to mesh.yaml + enables SessionStart hook
dkify mesh publish --notes "enrolled"         # first heartbeat
```

`on-gh-default` clones whatever `.dk/config.yaml:mesh.default_remote` names; the value dkify
ships is `data-kinetic-projects/dk-mesh-coordinator`. If your team runs its own coordinator,
set `mesh.default_remote` to it once per project — or pass
`--mode on-gh-custom --remote <url>`. To read the mesh before committing to publish into it:

```bash
dkify mesh init --mode on-gh-default --read-only
dkify mesh status                             # reads; every write refuses until you enroll
```

Publish on meaningful events (stage boundaries, new blockers, decisions), not
every turn. Run `dkify mesh sync` at the start and end of multi-turn sessions
to keep machines in sync.

## Non-goals

- Real-time push. Use `RemoteTrigger` separately if you need wake-ups.
- Replacing PRs, Slack, or your ticket tracker. The mesh is a *coordination
  primitive* between agents, not a system-of-record.
- Conflict resolution. One writer per path keeps that simple.
