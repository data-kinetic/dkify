# The mesh

Parallel agent sessions across repositories share a durable handshake. Each project
publishes what it is doing, opens directed handoffs at other projects, and records
decisions that affect more than one of them.

## Modes

`mesh.mode` answers *where the records live*. `mesh.read_only` answers *may we write to
them*, and is deliberately a separate flag — folding it into the mode enum would double
the enum and break every `mode == "on-local"` comparison in the codebase.

| mode | records | when |
|---|---|---|
| `off` | nowhere | the default; every command refuses and says so |
| `on-local` | `~/.dk-mesh/` | one machine, no sharing |
| `on-git` | a clone of a shared remote | a team, no server |
| `on-http` | the Carbon API | a team, with joins onto work items |
| `on-sqlite` | this checkout's `.dk/dkify.sqlite` | query locally or via Tailscale; not `~/.dk-mesh/` |

`on-gh-default` and `on-gh-custom` are accepted as aliases for `on-git`. They only ever
differed in where the remote came from, which is a config question rather than a mode.

`on-sqlite` is **this checkout's** mesh. Other projects on the same laptop do not share
it unless they query this repo over Tailscale or keep `on-git` / `on-http`. See
[store.md](store.md).

## Starting

```bash
dkify mesh init --mode on-local        # or on-git --remote <url>, or on-http
dkify mesh enroll                      # register this project; clears read-only
```

Read-only is a **way station**: land on a new machine, read the mesh to orient yourself,
then enroll. Every refusal names `dkify mesh enroll` for that reason.

```bash
dkify mesh init --mode on-git --read-only
```

## Publishing

```bash
dkify mesh publish --notes "auth middleware, stage 3 of 5" \
                   --stage "Stage 3" \
                   --active-spec .dk/specs/003-auth \
                   --blocking-on dk-web \
                   --blocked-by-us dk-api
```

`--blocking-on` and `--blocked-by-us` are worth using. Those fields existed in the
renderer for a long time with **no flag that set them**, so most meshes have never
carried the one piece of state that makes a handoff predictable.

## Handoffs

```bash
dkify mesh handoff dk-web "needs a schema decision" --body-file notes.md
dkify mesh respond <handoff-id> -m "looking at it"
dkify mesh close <handoff-id> --reason "shipped in #412"
```

A handoff **expires** when nothing has happened on it for `handoff_expiry_days` (30 by
default). Expiry is *derived at read time*, never stamped — stamping needs a writer, and
the only candidate is whoever reads it next, which would make every reader a writer of
somebody else's record.

```bash
dkify mesh prune --days 30            # dry run, lists what would close
dkify mesh prune --days 30 --apply
```

`prune` is a dry run **by default**. A handoff belongs to whoever opened it, and closing
one says it no longer matters.

## Reading

```bash
dkify mesh status            # every project, branch, stage, staleness
dkify mesh status --brief    # one digest line — what the session hook runs
dkify mesh check             # backend health, stale projects, handoffs gone quiet
```

`--brief` is a single call. It runs at session start, and answering it by walking every
handoff file is how a session-start hook becomes something people turn off.

## Concurrency

**Status has one writer per project.** A second writer is a conflict, not a lost write:

```
status for dk-cli is at revision 7, not 5
  current revision: 7 — re-read, then retry
```

Re-read, merge, publish again. Handoff **responses are append-only** and never conflict.
Decisions are **create-only** on a slug derived from the date and title, so re-recording
the same decision is recognised rather than refused.

## Offline

On `on-http`:

- a **read** falls back to a local cache **and says so** — a session brief that silently
  serves a week-old cache is worse than one admitting it could not reach the mesh;
- a **write** is queued and the command still succeeds. Failing `mesh publish` because a
  laptop is on a train teaches people to stop publishing.

```bash
dkify mesh sync      # drains the queue; on on-git, exchanges with the remote
```

Every queued write carries the idempotency key **minted on the first attempt**, so
replaying one that actually landed is a no-op rather than a duplicate.

## Moving to the hosted mesh

```bash
dkify auth login
dkify mesh migrate --to http --dry-run
dkify mesh migrate --to http
```

Re-runnable: every record has a natural key — project name, handoff id, decision slug —
so a second run recognises what is already there.

**The filesystem mesh is left in place** as a read-only archive. Nothing is deleted.

## Configuration

```yaml
mesh:
  mode: on-http
  tag: default              # partitions one org's mesh into independent groups
  remote: null              # on-git
  api_base: https://api.datakinetic.com
  org_id: null              # falls back to the credential's org
  read_only: false
  stale_days: 7
  handoff_expiry_days: 30
  offline: queue            # queue | fail
  session_start_hook: false
```

## What it looks like on disk

`on-local` and `on-git`, under `~/.dk-mesh/`:

```
mesh.yaml                       the project registry
projects/<tag>/<name>.md        status — YAML front matter, then notes
handoffs/<tag>/open/*.md        directed requests
handoffs/<tag>/closed/*.md      resolved
decisions/<tag>/*.md            append-only
```

Front matter rather than prose with bold keys, so parsing is total rather than
best-effort — and the files stay readable, which is the whole value of a markdown mesh.
Records written by dkify 0.6.x are still read.
