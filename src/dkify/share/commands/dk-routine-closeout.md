---
name: dk-routine-closeout
description: Routine (twice weekly) — name work sitting in a ref, worktree, issue or declared pin that the record does not account for, with its proof and owner verb; writes only marked issues.
argument-hint: "[--tier read|file] [--verdict] [--from <dir>] [--repo owner/name] [--dry-run]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record, run through `dkify routine`.

- **Cadence**: twice weekly. A person may run it by hand at any time; nothing in dkify schedules it.
- **Tier**: ceiling `file`; a run **defaults to `read`** and files nothing. `--tier file` raises it to the ceiling,
  where its only permitted write is one marked issue per at-risk cause.
- **The proof**: a row is landed only when its commit is in `origin`'s default branch; a branch is sweepable only when
  `merge-base --is-ancestor` says so and no pull request or worktree holds it; a pin is accounted for only when a
  published verdict names its digest. Everything else is reported without a claim.
- **Fail closed**: an unreadable origin, PR list, tracker or verdict is recorded `unavailable`, classifies nothing it
  would have proved, and the run exits 1. A source that did not answer never reads as clean.
- **Never**: tick a row, close a stage, delete a ref, prune a worktree, merge, open a pull request, move a pin, or read
  a cluster. Each belongs to the verb named on the finding's line.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/closeout/`, never committed.

## Steps

1. Read the current state of the feature or repository you are asked about, then run a dry run first:
   `dkify --json routine closeout --dry-run`. Read the `findings` and `sources` it records; a source with
   `"status": "unavailable"` means the report is partial, and the run exits 1 for that reason alone.
2. Report every finding with its class, its proof and its owner verb. The mapping is fixed:

   | kind | classes | owner verb |
   |---|---|---|
   | row | `landed-but-unticked`, `stranded`, `awaiting-ref`, `record-ahead-of-refs` | `dkify stage close` |
   | intent | `in-progress-to-complete`, … | `dkify intent sweep` |
   | ref | `sweepable`, `open-pr`, `worktree`, `unnamed`, `unmerged` | `dkify routine sweep` |
   | worktree | `dirty` | a person |
   | issue | `unnamed` | a person |
   | pin | `ungraded` | the promoter |

3. When asked to file: `dkify --json routine closeout --tier file`. It creates one issue per at-risk cause
   (`dirty`, `stranded`, `unnamed`) carrying `<!-- dk-routine:closeout:<cause> -->`; a second run on the same facts
   creates, comments and reopens nothing.
4. Add `--verdict` only when a published `verdict-<sha>` exists for the repository: it compares the declared prd pins
   in `k8s/overlays/prd/kustomization.yaml` against that verdict's `images{}` and reports each digest nothing names.
5. With no GitHub credential, pass `--from <dir>` holding `heads.json`, `issues.json`, `open-issues.json` and
   `verdict.json`; the run then reads and writes those files only, and no network is touched.
6. Report from `dkify --json routine show closeout`: sources, findings, any `issue.*` action and its outcome, and the
   record's path. Never re-run to see what a run did.
7. Hand each line to its owner verb; do not act on it here. When the report names an irreversible decision — deleting a
   squash-merged branch, closing a stale intent, moving a pin — say so and stop.

## Output

```
dk-routine-closeout: <run_id> on <repo> [<tier>] — <n> source(s), <m> unaccounted, <k> write(s)
  row      893-x/T004: landed-but-unticked — commit abc123 is in origin/main → dkify stage close
  ref      leftover: unnamed — origin/main does not contain it, and nothing names it → dkify routine sweep
  worktree wt: dirty — 2 uncommitted file(s) on wt; no intent or feature names it → a person
  record: .dk/runs/routines/closeout/<run_id>.json
Next: <the owner verb for the first finding, or nothing unaccounted>
```

## User input

$ARGUMENTS
