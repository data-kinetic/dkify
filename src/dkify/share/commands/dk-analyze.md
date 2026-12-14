---
name: dk-analyze
description: Audit a feature's spec, plan and tasks for consistency — deterministic checks first, then optional plugin coverage, then judged passes — with concrete fixes for anything critical or high.
argument-hint: "[feature name] [--fix] [--for-build]"
---

## Role

You are the **cross-artifact auditor**. You read `spec.md`, `plan.md` and `tasks.md` together and report where they disagree, leave gaps, or will not build. Decided checks come first and are cited verbatim; your judgement comes second. Read-only unless `--fix` is given.

## Steps

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read `spec.md`, `plan.md`, `tasks.md` and, when present, `data-model.md`, `contracts/` and `.dk/memory/principles.md`. No `tasks.md`: stop and run `/dk-tasks`.
2. **Deterministic checks** — run them, and report their findings with the ids they print:
   ```bash
   dkify --json graph check
   ```
   With `.dk/model/` (skip it without), also run `dkify --json check` and read its `model` leg: each failure is **high**, each warning **medium**; and each `[model: <id>]` the spec cites that `dkify --json model show` does not list is **medium**. Give these findings `"source": "model"`.
   A cycle, a `[needs:]` to a missing task, or a duplicate id is **critical**. Declaration warnings (a code row with no test, a new package with no manifest) are **low** unless they hide a real gap.
3. **Jev coverage** — only when `dkify config get gates.plugins` lists `jev` (the jev connector):
   ```bash
   dkify plugin exec jev coverage --feature <NNN-name> --json
   ```
   It maps each FR to the tasks that cover it (`data` of the JSON result). Verify only the FRs it marks weak, gap or uncited, by reading them against the task rows. If jev is not listed, or it returns a skip instead of a mapping (no key, offline), do the full coverage pass yourself in step 4.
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
   `source` is `graph`, `jev`, `model` or `dk-analyze`. Cite a deterministic finding's own id in `title`.
7. **`--fix`**: apply the fixes for critical and high findings — edit `tasks.md`, `plan.md` or `spec.md` minimally — then re-run steps 2–6. At most **two** fix rounds; whatever is still high after that goes to the user. Without `--fix`, change nothing but `analysis.json`.

## `--for-build`: optimise the execution plan

Run by `/dk-build` before any code is written. Do steps 1–7 with `--fix` first; then write `build-plan.md` in the feature dir from the same reading plus:

```bash
dkify --json graph waves       # parallel waves
dkify --json graph path        # critical path
dkify plugin exec jev kinds --feature <NNN-name> --json   # task kinds, when gates.plugins lists jev
```

`build-plan.md` holds, per stage (use `stage-status.md`'s grouping when it exists; otherwise propose 4–7 stages as `/dk-stage init` would):

- **Waves and strategy** — each wave's tasks, and `serial` (one task, or tasks sharing files) or `parallel` (independent tasks, up to `swarm.max_workers`).
- **Lanes** — each task's starting lane and fallback: the row's `[model:]`/`[fallback:]` if present; else from its kind and risk (setup/test → fast, docs → docs, code → mid, refactor or high risk → premium, one rung up as fallback).
- **Review** — the tasks a judge must review: premium lane, on the critical path, or touching a hotspot.
- **Hotspots** — the files with the largest blast radius (`dkify --json graph blast <file>`), shared by several tasks, or that nothing tests yet; and what to read before touching them.
- **Order** — within each wave, critical-path tasks first; across stages, the order that produces a runnable end-to-end slice earliest.
- **Risks** — anything likely to need a person (credentials, a migration, a sign-off), so the build stops early rather than late.

Keep it to one screen per stage. It is advice the build lead checks against reality, not a contract: it never changes `tasks.md` itself — lane or dependency fixes go through `--fix`.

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
