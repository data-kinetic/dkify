# Contract: dkify's block in `.gitattributes`

Written by `scaffold._sync` (and so by `init`, `sync` and `setup --sync-all`), next to the `.gitignore` block (`scaffold.py:523–541`). It goes through the existing `merged()` helper (`scaffold.py:465`), so a symlinked `.gitattributes` is refused with the #430 warning and never written through.

## Content

The same markers as `.gitignore` (`context.SH_START` and `context.SH_END`, `context.py:14`):

```
# dk:generated:start
# Append-only memory: git keeps both sides' lines on merge (dkify#706)
.dk/memory/lessons.md merge=union
# dk:generated:end
```

- **The block depends only on the dkify version.** It never contains anything branch- or machine-specific, so two branches that each add it merge cleanly (research R5, E7).
- **The project's own pattern wins.** When a line outside the block (not a comment) already starts with the pattern `.dk/memory/lessons.md`, the block leaves the pattern out, so the project's choice stands (research R7). If that leaves no rule, the block holds only its comment line, so the markers stay stable and `sync --check` stays quiet.
- **Lines outside the markers are kept byte for byte.** That includes 3.x's own union lines for feature memory.
- **`.dk/memory/decisions.md` is never listed** (FR-012, research R4 E6).

## Behaviour

| Case | Result |
|---|---|
| No `.gitattributes` | created with the block (`create` in the sync listing) |
| A file without the block | the block is appended after a blank line (`context.replace_block`) |
| A stale block (another dkify version) | the block is replaced in place |
| `sync --check` with a missing or stale block | listed as `write`/`create`; exit 1 (as for `.gitignore`) |
| A symlinked `.gitattributes` | kept; warning `.gitattributes is a symlink to …; dkify neither replaces nor writes through it`; counted in `refused` |
| A task open while a background sync rewrites it | not counted as the task's work unless the task declares `.gitattributes` (`taskrun.SYNC_MANAGED`, `taskrun.py:47`) |

## dkify's own repository

`.gitattributes` is committed with this render. `tests/acceptance/test_dogfood.py` `BLOCKS` gains `.gitattributes`, so a clean checkout's `dkify sync` changes nothing, and a planted copy without the block is drift.

Running sync in a dkify checkout installs dkify's commit-msg hook into the **shared** `.git/hooks` (`attribution = "dkify"`, `scaffold.py:462`). The implementer renders with the hooks directory claimed, in two lines (see `quickstart.md`).
