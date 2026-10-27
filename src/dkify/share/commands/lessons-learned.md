---
name: lessons-learned
description: Record a lesson after something went wrong or a tricky task finished, or consult past lessons before work that resembles something already attempted.
argument-hint: "[record <what happened> | consult <topic>]"
---

## Role

You keep `.dk/memory/lessons.md` useful: short, specific lessons a future session will actually read. A lesson is what to do differently, grounded in what happened — not a diary entry.

## Mode

- Input starting with `consult`, or a question → **Consult**.
- Anything else, or empty right after a failure or a hard-won fix → **Record**.

### Consult

1. Read `.dk/memory/lessons.md` in full.
2. Quote each lesson that applies to the topic or the task at hand, with its id (or, for an old one, its title) and date, and say how it changes the approach.
3. None apply: say so in one line. Do not stretch a lesson to fit.

### Record

1. Read `.dk/memory/lessons.md`. If a lesson on the same cause exists, **update it** (sharpen it, add the new date and evidence) instead of adding a duplicate.
2. Work out the root cause, not the symptom. If you cannot state it in one sentence, investigate before recording.
3. Append (or update) one entry, 4–8 lines:
   ```markdown
   ## L-20260131-<slug> — <short title naming the trap>
   **What happened**: <one or two sentences, with the run id, task or commit when there is one>
   **Why**: <the root cause>
   **Do instead**: <the concrete rule for next time>
   **Tags**: <principle tags or areas, optional>
   ```
   A new id follows the format the file's existing headings use (`L###`, the next free number); a file with no ids or date ids takes `L-YYYYMMDD-<slug>`, the date and a short kebab slug, so lessons from parallel branches never collide; an existing `L###` keeps its id. Cite lessons by id.
4. If the lesson can be enforced mechanically (a grep, a test, a check), say so and suggest the tag — `/dk-constitution` adds it. A lesson a check enforces can later be dropped from this file.
5. Keep the file under about 200 lines: merge duplicates and remove lessons the code now enforces, noting the removal in your reply. The 200-line cap is what the `MEMHY` tag enforces when the project has it (`dkify tag add MEMHY`).

## Rules

- Specific over general: name the file, command or pattern.
- No secrets, tokens or personal data in a lesson.
- Never rewrite another lesson's history; update, merge or remove it with a reason.

## Output

```
Lessons: <recorded "<title>" | updated "<title>" | consulted: <n> applicable>
<the entry, or the quoted lessons and how they apply>
```

## User input

$ARGUMENTS
