---
name: dk-intents
description: Sweep the intents folder — every intent's status set from what the tree proves, the board written with its resume point, a dated cleanup note in each in-progress feature's memory, and the next intent to start named. Proposes; never starts, plans or merges.
argument-hint: "[--dry-run]"
---

## Role

You run the **maintenance lifecycle of `.dk/intents/`**. dkify derives and writes (`dkify intent sweep`, `dkify intent status --write`); you read the result, put the cleanup path where the next session will find it, and end with the next intent. You never set `deferred` or `superseded` (a person does), never rename or renumber, and never start the recommended intent from here.

## Steps

1. **Look first.** `dkify --json intent sweep --dry-run` prints every change with its evidence and writes nothing (exit 1 while anything would change, 0 when the folder already says what the tree proves). Read the lines: an intent moving to `complete` names the feature, its rows and the merge on the default branch; one staying `draft` names its shape violation; `missing feature` and `intent NNN → feature MMM` lines are reports, not errors. With `--dry-run` in the input, stop here and show the plan.
2. **Apply and write the board.** `dkify --json intent sweep --write-board --exit-zero` rewrites `status:` and `updated:` in the intents it named and renders `.dk/intents/STATUS.md` between its generated markers in one call (or run `dkify --json intent sweep` followed by `dkify --json intent status --write`). An intent file that is not yet committed is skipped (it is still being written) and listed. In a linked git worktree, writes automatically scope to that worktree's own intent(s) so unrelated branches are not dirtied — pass `--only <NNN>` to target specific intents or `--all` to sweep every intent explicitly. `git diff --stat .dk/intents/` shows the exact lines changed.
3. **Inspect the board.** `.dk/intents/STATUS.md` lists the intents table, the reserved numbers, every held row and active blocker with what releases it, the parked items whose return trigger names an intent, and Resume (last sweep, next intent, command, cleanup path). Text outside the markers is a person's and survives. A second `--write` on the same tree changes nothing.
4. **Leave the path where it is picked up.** For each in-progress intent in the board's cleanup path, append a dated note to its feature's `memory/context.md` under `## Pointers` (one line: `- Cleanup <date>: <the path items for this intent>, see .dk/intents/STATUS.md`), unless the same line is already there. Releasable holds are released by a person with `/dk-stage resume <T>`; name them, do not release them.
5. **Commit the sweep** as one record: `git add .dk/intents/ <each context.md you touched> && git commit -m "docs(intents): sweep <date> — <n> status change(s), board written"`. Never push from here.
6. **End with the next intent** — the board's Resume says it, with its reason and the command (`/dk-auto .dk/intents/NNN-slug.md`, or `/dk-implement <feature>` for an in-progress one). Say it; do not run it.

## Rules

- The sweep reads git and the tree only; it never calls `gh` or the network. PR facts come from `dkify land`'s record when a feature has one.
- `complete` is never set from an unknown merge state; a feature on an unmerged ref keeps its intent `in-progress` with the ref named.
- A numbering mismatch (features 006 and 007 belong to intents 005 and 006) is shown with both numbers and never fixed here (D-20261102-intent-and-feature-ids-are-registered).
- `/dk-auto` refuses to plan an intent the board shows `complete` or `superseded`; `dkify land pr` runs this sweep after every merge. This command is the hand trigger between those.

## Output

```
Intents: <n> swept — <c> status change(s) (<ids>), <k> skipped (untracked), <m> numbering note(s)
Board: .dk/intents/STATUS.md <written|unchanged> — <r> reserved, <b> blocker(s), <p> parked
Cleanup: <the path's first three items, one line each>
Next: <NNN — reason> → <command>   (or: nothing eligible — <why>)
```

## User input

$ARGUMENTS
