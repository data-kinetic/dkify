# Mesh

> Cheat-sheet for cross-project agent-mesh coordination.
> Edit freely — changes take effect immediately; no regeneration needed.

## What

The mesh is a filesystem-backed primitive shared across all dkified DK projects. It lets a Claude session in one repo see what other repos are doing, open durable handoffs, and record cross-project decisions — without Slack, without human ferrying.

Every DK repo with `mesh.mode != off` in its `.dk/config.yaml` reads and writes to the same mesh directory (local or git-backed).

## Where

- **Default**: `~/.dk-mesh/` (override with `$DK_MESH_DIR`)
- **Default git-backed coordinator**: `.dk/config.yaml:mesh.default_remote`, shipped as <https://github.com/data-kinetic-projects/dk-mesh-coordinator>

That shipped URL is **one organisation's private repo**. If it is not yours, `on-gh-default` cannot clone it — set `mesh.default_remote` to your team's coordinator (or use `on-gh-custom`). A failed clone says so in a sentence and names both fixes; it is an expected outcome, not a crash.

Layout (scoped by tag):

```
<mesh-root>/
├── README.md
├── mesh.yaml                           # registry of enrolled projects per tag
├── projects/<tag>/<name>.md            # one file per project
├── handoffs/<tag>/open/*.md
├── handoffs/<tag>/closed/*.md
└── decisions/<tag>/*.md                # append-only
```

## Who writes what

| Path | Writer | Readers |
|---|---|---|
| `projects/<tag>/<name>.md` | agents working in `<name>` | everyone |
| `handoffs/<tag>/open/*.md` | the originating project | everyone (esp. target) |
| `handoffs/<tag>/closed/*.md` | moved there by the closer | everyone |
| `decisions/<tag>/*.md` | the proposing project; append-only after creation | everyone |
| `mesh.yaml` | humans + `dkify mesh enroll` | everyone |

Single-writer-per-path. No locking. Readers are lock-free.

## Four modes

Set in `.dk/config.yaml:mesh.mode`:

| Mode | Behavior |
|---|---|
| `off` | Mesh disabled for this project. `mesh-status-brief.sh` exits 0 silently. |
| `on-local` | `~/.dk-mesh/` is a plain filesystem dir. No git sync. Solo single-machine only. |
| `on-gh-default` | `~/.dk-mesh/` is a clone of `mesh.default_remote` (shipped: `data-kinetic-projects/dk-mesh-coordinator`). |
| `on-gh-custom` | `~/.dk-mesh/` is a clone of a user-supplied remote. |

Switch modes by re-running `dkify mesh init --mode <...>`.

## Read-only participation

Mode answers *where the mesh lives*. `mesh.read_only` answers a second, independent question: *may this project write to it?* It is a flag on any mode, not a fifth mode — so every `mode`-based check keeps its meaning.

```bash
dkify mesh init --mode on-gh-default --read-only   # sets mesh.read_only: true
dkify mesh status                                  # reads peers — works
dkify mesh publish --notes "hi"                    # refuses, and says how to enroll
dkify mesh enroll                                  # registers + clears mesh.read_only
```

Use it when you land on a new machine, or on someone else's project, and want to orient before you start publishing.

| Under `read_only: true` | |
|---|---|
| `status`, `check` | work; both print a read-only banner |
| `publish`, `handoff`, `respond`, `close`, `decision` | refuse with one sentence naming `dkify mesh enroll` |
| `sync` | pulls, never pushes |
| `enroll` | allowed — it *is* the way out, and it clears the flag |

## Handoff expiry

An open handoff nobody answered six weeks ago buries the live ones. `dkify mesh status` and `dkify mesh check` report any open handoff with no activity for more than `mesh.handoff_expiry_days` (default 30) as **EXPIRED**:

```
EXPIRED handoff 2026-06-20-dk-cli-to-dk-alchemy-auth — no activity in 52d
        (> mesh.handoff_expiry_days=30), 0 response(s); still open — respond or close it
```

Two rules make this safe:

- **Expiry is derived at read time, never written.** `handoffs/<tag>/open/*.md` has one writer — the originator. If readers stamped expiry into it, every reader would become a writer of someone else's file (and, on `on-gh-*`, a merge conflict per sync).
- **Expired never means gone.** The file stays in `open/`; somebody is still waiting on it. `dkify mesh prune` only ever touches `closed/`.

The clock runs from the file's own `**Opened**:` stamp and its `### <ts> —` response headers, not from mtime — git rewrites mtimes at checkout, so an mtime rule would tell a colleague who just cloned the coordinator that the whole backlog is brand new. A response resets the clock: the defect being flagged is *nobody answered*, not *this is old*.

## Tags

Every mesh path is scoped by `.dk/config.yaml:mesh.tag`. Teams sharing the same coordinator repo pick distinct tags so their files never collide (e.g., `tumeke`, `alchemy`, `default`).

- Your writes always go to your tag.
- `dkify mesh status --tag all` reads across tags.
- Cross-tag mutations are not supported (and are a v2 concern).

## When to publish

Publish on meaningful events, **not** every turn:

1. Entering or exiting a `/dk-stage` stage.
2. Opening or resolving a blocker on another project.
3. A cross-project decision is accepted.
4. The user explicitly asks for a bump.

Stale statuses (> `mesh.stale_days` days old; default 7) are flagged by `dkify mesh check`, as are open handoffs with no activity for > `mesh.handoff_expiry_days` (default 30).

## Commands

The slash command is `/dk-mesh`, rendered into each configured agent's surface; `dkify commands show dk-mesh` prints its body. Every mutation goes through the `dkify mesh` Typer CLI — `/dk-mesh` is a thin intent router, not a file-writer.

| Verb | Purpose |
|---|---|
| `dkify mesh init` | Initialize the host-level mesh dir (`--read-only` to read without publishing). |
| `dkify mesh enroll` | Register this project + enable the SessionStart hook + clear `read_only`. |
| `dkify mesh status` | Digest of peer statuses and handoffs (live vs expired). |
| `dkify mesh publish` | Update this project's status file. |
| `dkify mesh handoff <to> <topic>` | Open a directed request. |
| `dkify mesh respond <file>` | Append a dated response to a handoff. |
| `dkify mesh close <file>` | Move a handoff to `closed/`. |
| `dkify mesh decision <title>` | Create an append-only decision. |
| `dkify mesh check` | Audit stale statuses + open handoffs involving us. |
| `dkify mesh prune` | Move old `closed/*.md` to `closed/stale/`. |
| `dkify mesh sync` | Pull + push (on-gh-* modes). |

All writes carry the dkify attribution trailer automatically.

## Session start

When `mesh.session_start_hook: true` (set by `dkify mesh enroll`), every Claude session starts with `bash .dk/scripts/bash/mesh-status-brief.sh` — a terse digest of peer state. If the mesh is off or missing, the hook exits 0 silently.

## On-gh-* sync etiquette

- Run `dkify mesh sync` before a long read session so the digest is current.
- Run `dkify mesh sync` after every burst of writes so peers on other machines see them.
- If `git pull --rebase` surfaces a conflict, **stop** and ask the user — never auto-resolve.
