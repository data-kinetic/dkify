# Contract: the grounding note format

A grounding note is a committed markdown file `.dk/ground/<area>.md`. Agents and people write it by hand from `templates/ground.md` (`dkify path templates/ground.md`). dkify writes only digests into it (`dkify ground pin`).

## Files

- One file per area: `.dk/ground/<area>.md`, where `<area>` matches `^[a-z0-9][a-z0-9-]*$`.
- Any other file in `.dk/ground/` (`README.md`, `notes.txt`, a subdirectory) is ignored, with one warning per file: `ignoring .dk/ground/<name>: not an area note (<area>.md, lowercase letters, digits and hyphens)`.
- No index file. `dkify ground status` lists the areas.

## A fact

```
## <id>: <claim>
<optional prose, any markdown except a level-1 or level-2 heading>
<one or more source lines>
```

- The heading matches `^## (?P<id>[a-z0-9][a-z0-9-]*): (?P<claim>\S.*)$`.
- A level-2 heading that does not match (for example `## Overview`) ends the previous fact and starts no new one; its text is prose of the area.
- A fact runs until the next level-1 or level-2 heading or the end of the file.
- The id is unique within the file. It is cited as `<area>/<id>` (for example `scheduler/cron-update-merges-delivery`).
- The claim is one line: what is true of the system today, stated so that it can be checked.

## A source line

```
<label>: `<path>`[, `<path>` …] @ <commit>[ (digest <digest>)][ — <note>]
```

- It matches:
  ```
  ^(?P<label>Sources|Proof): (?P<paths>`[^`]+`(?:, `[^`]+`)*) @ (?P<commit>[0-9a-f]{7,40})(?: \(digest (?P<digest>[0-9a-f]{12})\))?(?: — .*)?$
  ```
- `<label>`:
  - `Sources` — the system's own files the fact describes (code, configuration, schemas);
  - `Proof` — the file that proved a fact about an external system: a test fixture holding a captured answer, the captured output of a probe, or the evidence file of the feature that ran the probe.

  Both are judged by the same rule.
- `<path>`: relative to the repository root, no leading `/`, no `..`. A trailing `/` cites a directory and everything under it. `#<symbol>` after the path names the function, class, key or section the fact is about. The symbol is shown but not checked: the whole path is judged.
- `<commit>`: the commit the writer read the paths at, abbreviated (at least 7 hex) or full. Use `git rev-parse --short HEAD` when reading the working tree's committed state.
- `(digest <digest>)`: written only by `dkify ground pin`. 12 lowercase hex characters: the first 12 of the SHA-1 of the lines `<path> <object id at the commit>\n` for each cited path, without its symbol, sorted by path, as UTF-8.
- `— <note>`: free text, for example how a probe was run.
- A line that starts `Sources:` or `Proof:` inside a fact but does not match, or that cites a path starting with `/` or holding a `..` segment, is malformed. It makes the fact `invalid` with the reason `line <n>: not "<label>: `path`, … @ <commit>"`.

## States

A source line is judged (`contracts/seam.md`, `ground.check`):

| State | When | Reason text |
|---|---|---|
| `fresh` | every path has the same object id at HEAD as at the commit, and `git status` lists nothing at or under it | — |
| `stale` | a path's object id at HEAD differs from the commit's | `<path> changed since <commit>` |
| `stale` | a path is not at HEAD (deleted, or moved) | `<path> is gone at HEAD` |
| `stale` | `git status` lists the path, or a file under a cited directory (modified, staged, untracked) | `<path> has uncommitted changes` |
| `stale` | the commit is not in the clone, the line has a digest, and HEAD's content gives another digest | `changed since its digest <digest>` |
| `fresh` | the commit is not in the clone, and HEAD's content gives the line's digest | — |
| `invalid` | the commit is in the clone and a path was not at it | `<path> is not at <commit>` |
| `unknown` | the commit is not in the clone (or the abbreviation is ambiguous) and the line has no digest | `commit <commit> is not in this clone` |
| `unknown` | no git, or git failed | `git could not be read here` |
| `unknown` | the commit comparison found it fresh, but `git status` failed | `uncommitted changes could not be read` |

A fact's state is the worst of its lines', in this order: `invalid`, `unsourced`, `unknown`, `stale`, `fresh`. A fact is:
- `unsourced` when it has no source line (reason `no Sources or Proof line`);
- `invalid` when one of its lines is malformed, or its id appears twice in the file (reason `id <id> is used twice (lines <a> and <b>)`).

Only `fresh` facts are trusted.

## Example

```markdown
# Ground: scheduler

How scheduled jobs are defined, updated and delivered today. Facts are trusted only while `dkify ground status scheduler` says fresh.

## cron-update-merges-delivery: `cron.update` merges `delivery` and keeps `toolsAllow` across a payload kind change
Updating a job with only `delivery` leaves the old `toolsAllow` in place, even when the payload kind changes.
Sources: `src/scheduler/cron.py#update`, `tests/test_cron_update.py` @ 4230778 (digest 1a2b3c4d5e6f)

## workboard-comment-rpc: the Workboard has no comment CLI; the `workboard.cards.comment` RPC works
Proof: `tests/fixtures/eng-reports/workboard-comment-rpc.json` @ 20f3da6 — probe: a comment on a scratch card (feature 004, T004)
```
