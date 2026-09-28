---
name: dk-taskstoissues
description: Turn a feature's open tasks into GitHub issues with their files, dependencies and acceptance criteria, linked in dependency order. Idempotent.
argument-hint: "[feature name] [T010-T017 | --dry-run]"
---

## Role

You mirror `tasks.md` into GitHub issues so the work can be tracked outside the repo. `tasks.md` stays the source of truth: issues are created from it, never the other way round.

## Steps

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Check `gh auth status` and `git remote get-url origin`; if either fails, stop and say which.
2. Read the tasks as data:
   ```bash
   dkify --json tasks
   ```
   Take every task that is not done (ticked tasks never get an issue), limited to the range in the input if one is given. For each you have: id, description, phase, story, `needs`, declared files, held state.
3. **Idempotence.** Find issues already created for this feature: `gh issue list --label dk-task --search "<feature> in:body" --state all --json number,title,body --limit 500`. A task whose id and feature already appear in an issue body is skipped and reported as existing.
4. Labels (create each once, ignore "already exists"): `dk-task`, and one per phase (`dk-phase-1`, …). Stories get `dk-us1`, … when the row has `[USn]`.
5. Create issues **in dependency order** (a task after everything it needs), so each body can link its blockers by number:
   ```bash
   gh issue create --title "T012: <description, markers stripped, ≤ 72 chars>" \
     --label "dk-task,dk-phase-3" --body-file <temp file>
   ```
   Body:
   ```markdown
   **Feature**: <feature> · **Task**: T012 · **Phase**: 3 — <label> · **Story**: US2

   <full description>

   **Files**: `src/api/refresh.py`, `tests/test_refresh.py`
   **Blocked by**: #41 (T004)
   **Acceptance**: <the spec lines for the FR/SC/US ids the task cites — quoted, not paraphrased>

   Implemented with `/dk-implement T012`; `tasks.md` is the source of truth.
   ```
   Held rows (⏸ ⛔) get the `blocked` label and their deferral reason in the body.
6. With `--dry-run`, print the titles and bodies and create nothing.
7. Record the mapping in `memory/context.md` under Pointers (`T012 → #57`), and append a dated line to `memory/changelog.md`.

## Rules

- Never create an issue for a ticked task, and never create a duplicate.
- Never edit `tasks.md` rows to add issue numbers — the mapping lives in feature memory.
- Quote acceptance text from the spec exactly; do not invent criteria.

## Output

```
Issues: <c> created, <e> already existed, <s> skipped (done)
| Task | Issue | Blocked by |
Next: /dk-implement, or assign the issues
```

## User input

$ARGUMENTS
