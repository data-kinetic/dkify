# Contract: operator signals

## 1. Due lines in `verification/<TID>.md`

```
- [ ] Due 2026-10-20T05:40Z — 24 h re-check: read the production log for refusals
- [ ] Due 2026-10-26 — 7-day numbers
- [x] Due 2026-10-19T12:00Z — first smoke
```

- One item per line, anywhere in the note. `[ ]` is open; `[x]` or `[X]` is done and never listed.
- `<time>`: ISO 8601. `YYYY-MM-DDTHH:MM[:SS]Z`, the same with an offset (`+02:00`), a naive date-time (read as UTC), or a bare date (due at the end of that UTC day, 24:00Z).
- The separator after the time is an em dash, an en dash or a hyphen, with spaces.
- The task id is the note's file stem (`T002` for `verification/T002.md`).
- dkify only reads these lines. Agents write and tick them (`/dk-stage defer`, by hand).

## 2. `dkify stage status`

### JSON (`--json`), added keys

```json
{
  "due": [
    {"task": "T002", "due": "2026-10-20T05:40Z", "what": "24 h re-check: read the production log for refusals", "overdue": true},
    {"task": "T002", "due": "2026-10-26", "what": "7-day numbers", "overdue": false},
    {"task": "T007", "due": "next tuesday", "what": "ask ops", "overdue": null}
  ],
  "build_plan_missing": ["T003"],
  "unstaged": ["T003"]
}
```

- `due`: open items from every `verification/*.md` of the feature, sorted by time; unreadable times (`overdue: null`) last. `[]` when none.
- `build_plan_missing`: `null` when the feature has no `build-plan.md`; otherwise the ids in `tasks.md` the plan does not name, singly or inside a range (`T010-T017`), in id order. `[]` when it names them all.
- `unstaged`: the ids in `tasks.md` that no stage's `**Task range**` contains, in id order. `[]` when none.
- Every existing key keeps its name, type and value. The result is the last line of stdout.

### Human output

After the task rows and before `Next action:` (which stays the last line):

```
Due: T002 2026-10-20T05:40Z OVERDUE — 24 h re-check: read the production log for refusals
Due: T002 2026-10-26 — 7-day numbers
Due: T007 next tuesday UNREADABLE TIME — ask ops
build-plan.md does not name T003: re-run /dk-analyze --for-build
not in any stage: T003 — /dk-stage replan
Next action: Wait for the operator to sign off T002, then close Stage 1.
```

Lines appear only when their list is non-empty (and, for the plan, when `build-plan.md` exists).

### Exit codes

Unchanged: 0, or 1 when the Next action line is missing or not last, 2 on a usage or state error, 3 with no `stage-status.md`. No signal changes them.

## 3. Zero enforcing tags

"Enforcing tag": `active` and `severity = "error"`, as `dkify check`'s tags leg counts them. "Unenforced": no enforcing tag and `check.require_tags` is not `false`.

### AGENTS block, `### Principle tags`

| Configuration | Section text |
|---|---|
| unenforced, no active tag | `No principle tags are active.` + the sentence below |
| unenforced, only warn-severity tags active | the table as today + the sentence below |
| `require_tags = false`, no active tag | `No principle tags are active. \`dkify tag list\` shows what can be added.` (today's text) |
| at least one enforcing tag | the table as today |

The sentence:

> `dkify check` fails its tags leg until an error-severity tag is active: `/dk-constitution` adds them (`dkify constitution recommend` lists them), or `dkify config set check.require_tags false` if this project has none on purpose.

An empty table (header without rows) is never rendered.

### `dkify doctor`

```
code   doctor.tags-unenforced (warning, requires-choice)
warn   no active error-severity tag: `dkify check` fails its tags leg (check.require_tags = true)
       fix: /dk-constitution (`dkify constitution recommend` lists the tags), or `dkify config set check.require_tags false` if this project has none on purpose
```

One finding, only when unenforced and the config loaded, returned by `doctor.collect()` with no output. Doctor's exit rule is unchanged (1 when any finding).

Guided upgrade: the code is newer than any installed upgrade controller, so a guided upgrade must not mark a tag-less project `failed` because of it (N1, Nick's decision: B filters it in `upgrade.validation_v1`; A registers it in the schemas, catalog and advisory list).

### `dkify check`

Unchanged (FAIL on zero enforcing tags with `require_tags` true; SKIP with false).

## 4. Skill sentences (meaning, not exact bytes)

- `/dk-stage`, defer mode, `operator-sign-off:` bullet: a time-based follow-up goes in that note as `- [ ] Due <UTC time> — <what>`; tick it when done; `dkify stage status` lists the open ones.
- `templates/stage-status.md`, parser comment: `verification/<TID>.md` lines `- [ ] Due <ISO time> — <what>` are listed by `stage status` (due, overdue).
- `/dk-build`, Start step 1: `dkify --json check` must not fail its tags leg for want of a tag; if it does, stop and ask (`/dk-constitution`, or `check.require_tags = false`).
- `/dk-build`, Phase 1: re-run the build plan when `dkify stage status` says it does not name a task (replacing "whenever `tasks.md` is newer than `build-plan.md`").
- `/dk-build`, Stop list, the sign-off item: report `stage status`'s due items and stale signals with it.
- `/dk-constitution`, after the tag proof: with no active error-severity tag, say `dkify check` fails its tags leg and offer both fixes; record the answer.
