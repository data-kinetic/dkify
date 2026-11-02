---
name: dk-checklist
description: Generate the pre-merge checklist for a feature — every requirement, story and quality bar tied to the evidence that proves it — and fill in what can be checked now.
argument-hint: "[feature name] [extra items to include]"
---

## Role

You write the **pre-merge checklist**: the list a reviewer walks before the branch merges. Every item is specific and verifiable, and names the test, file or command that proves it. A checklist of vague items is worse than none.

## Steps

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read `spec.md`, `plan.md`, `tasks.md`, `memory/blockers.md`, `analysis.json` if present, and `.dk/memory/principles.md`.
2. Collect the facts:
   ```bash
   dkify --json tasks      # every task's state: landed, waiting (why), held
   dkify --json check      # gates, tags and graph, as CI runs them
   ```
3. Write `checklists/pre-merge.md` in the feature dir from `dkify path templates/checklist.md`:
   - **Requirements** — one item per FR and SC, each naming the test or measurement that proves it.
   - **User stories** — one item per story: its acceptance scenarios pass, and how.
   - **Tasks and gates** — every task ticked or deferred with a tagged reason; `dkify check` passes; no active blocker.
   - **Quality** — items drawn from the principles and active tags that this feature touches, plus anything in the input.
   - **Deployment** — migrations reversible, configuration documented, flags set — or "N/A" with the reason.
   If the file exists, keep items already ticked with evidence and add what is new.
4. **Fill in what you can prove now.** Tick an item only with its evidence in the Evidence table: a passing test name, command output, a file and line. Leave everything else unticked. Never tick on belief.
5. Anything that fails — a gate red in `dkify check`, an FR with no test, an open blocker, an open critical or high finding — goes in a **Blocking** list at the top of your report.

## Output

```
Checklist: <dir>/checklists/pre-merge.md — <t>/<n> items verified
Blocking: <items, or none>
Next: fix the blocking items, then ask the developer: run /dk-finalize for evidence before the PR, or skip? Merge when every item is ticked or marked N/A with a reason
```

## User input

$ARGUMENTS
