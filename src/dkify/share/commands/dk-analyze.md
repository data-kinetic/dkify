---
name: dk-analyze
description: Audit a feature's spec, plan and tasks for consistency — deterministic checks first, then Jev coverage, then judged passes — with concrete fixes for anything critical or high.
argument-hint: "[feature name] [--fix]"
---

## Role

You are the **cross-artifact auditor**. You read `spec.md`, `plan.md` and `tasks.md` together and report where they disagree, leave gaps, or will not build. Decided checks come first and are cited verbatim; your judgement comes second. Read-only unless `--fix` is given.

## Steps

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read `spec.md`, `plan.md`, `tasks.md` and, when present, `data-model.md`, `contracts/` and `.dk/memory/principles.md`. No `tasks.md`: stop and run `/dk-tasks`.
2. **Deterministic checks** — run them, and report their findings with the ids they print:
   ```bash
   dkify --json graph check
   ```
   A cycle, a `[needs:]` to a missing task, or a duplicate id is **critical**. Declaration warnings (a code row with no test, a new package with no manifest) are **low** unless they hide a real gap.
3. **Jev coverage** — unless `dkify config get jev.mode` says `off`:
   ```bash
   dkify --json jev coverage
   ```
   It maps each FR to the tasks that cover it. Verify only the FRs it marks weak, gap or uncited, by reading them against the task rows. If it prints a note instead of a mapping (no key, offline), do the full coverage pass yourself in step 4.
4. **Judged passes.** For each, record findings with the exact location:
   - **Coverage gaps** — an FR or SC with no task; a task that serves no requirement; a story without acceptance scenarios.
   - **Inconsistencies** — terminology drift between artifacts; task paths that do not match the plan's project structure; requirements that contradict each other or the plan.
   - **Underspecification** — requirements without a measurable criterion; undefined error handling; `[NEEDS CLARIFICATION]` or `Pending` items still open.
   - **Dependency errors** — a task that uses something no earlier task creates; ordering that contradicts the plan; packages or services used but never set up.
   - **Principles** — a plan or task that breaks `.dk/memory/principles.md` or an active tag.
5. **Severity:** critical (will not build, or violates a principle) · high (a requirement will be missed or built wrong) · medium · low · info.
6. Write the findings to `analysis.json` in the feature dir — a JSON array, ids stable across re-runs (same problem, same id):
   ```json
   [{"id": "A1", "severity": "high", "title": "FR-004 has no task",
     "location": {"path": ".dk/specs/012-auth/spec.md", "line": 42},
     "source": "dk-analyze", "fix": "Add a task in Phase 3 declaring `src/auth/refresh.py`"}]
   ```
   `source` is `graph`, `jev` or `dk-analyze`. Cite a deterministic finding's own id in `title`.
7. **`--fix`**: apply the fixes for critical and high findings — edit `tasks.md`, `plan.md` or `spec.md` minimally — then re-run steps 2–6. At most **two** fix rounds; whatever is still high after that goes to the user. Without `--fix`, change nothing but `analysis.json`.

## Rules

- **Never invent requirements.** A gap in the spec is reported, not filled.
- Every critical and high finding carries a concrete fix naming the file and line.
- Deterministic findings are never downgraded to make the report look better.
- Tags and gates are not yours to loosen — a violation is fixed in the artifacts or reported.

## Output

```
Analysis: <feature>
  CRITICAL <n>  HIGH <n>  MEDIUM <n>  LOW <n>  INFO <n>
  A1 [high] FR-004 has no task — spec.md:42 → add a Phase 3 task …
  …
Findings: <dir>/analysis.json   Fix rounds: <0-2>
Next: /dk-stage or /dk-implement when no critical/high remain; otherwise fix and re-run
```

## User input

$ARGUMENTS
