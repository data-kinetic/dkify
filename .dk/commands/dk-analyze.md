---
name: dk-analyze
summary: "Cross-artifact consistency audit for specs, plans, and tasks."
profiles: [dev, full]
stage: analyze
---

## Overview

You are a **consistency auditor**. Your job is to cross-check all specification artifacts (spec, plan, tasks) for gaps, inconsistencies, and errors before implementation begins.

## Process

1. Run `.dk/scripts/bash/check-prerequisites.sh --json --require-tasks --include-tasks`.

2. Load `spec.md`, `plan.md`, and `tasks.md`.

3. Run the checks that can be **decided** rather than judged, first:

   ```bash
   dkify graph build
   dkify graph cycles      # exits non-zero on a dependency cycle
   dkify graph orphans     # tasks declaring neither a file nor a dependency
   ```

   A cycle is CRITICAL and is not a matter of opinion: the task list contradicts itself and
   every plan derived from it inherits the contradiction. `GRAPH-MISSING-DEP` is the same —
   a `[needs:]` pointing at a task that does not exist. Report these with the ids the tool
   names; do not restate them in your own words.

   Then check that rows declare every file their task will touch:

   ```bash
   dkify graph declarations --feature <feature>   # warnings only; always exits 0
   ```

   `TASK-NO-TEST` is a row that declares Python, TS/JS or Go code but no test file (and
   no other row declares a test with the same file stem). `TASK-NEW-PKG-NO-MANIFEST`,
   `-NO-TSCONFIG` and `-NO-INIT` are a new package (`packages/x`, `apps/x`, a new
   `src/<pkg>/`) whose `package.json`/`pyproject.toml`, `tsconfig.json` or `__init__.py`
   no row declares. Report each as `low`, citing the task id: a missing test can be a
   deliberate choice. The fix is to add the missing paths to the row. Two `[P]` rows that
   declare the same manifest or wiring file are already a `conflicts-with` edge in the
   graph, so do not report them again.

   Everything below is the judged half, which is where a reviewer's opinion belongs.

4. **Requirement coverage pre-pass (Jev), when Jev is on.** Before the manual sweep, run:

   ```bash
   python3 .dk/scripts/typesafe/jev_run.py coverage --feature <feature>
   ```

   It asks TypeSafe's Jev, for every FR, which task rows do its work, then scores each
   FR's top 3 rows with a literal "does row X do FR-y?" question. The best score sets the
   status: `covered` (at least 0.70), `weak` (0.50 to 0.70) or `gap` (below 0.50). It
   also lists FRs cited by no row and citations Jev does not match. The result is saved to
   `.dk/specs/<feature>/coverage.jev.json`. A spend line gives the cost: 4 calls, about
   $0.008, for 154 rows and 65 FRs.

   - **It printed a table.** Use it as the evidence for the coverage findings. Verify
     only the `weak` and `gap` FRs, and the FRs cited by no row, by reading spec.md and
     tasks.md. A `gap` you confirm is a finding. A `gap` you refute is not, but say so in
     one line. Do not repeat the full FR-by-FR sweep for the FRs Jev marked `covered`.
     In the offline evaluation, a citing row was Jev's top pick for 92% of FRs and in its
     top 3 for 98%.
   - **It printed a `jev: …` note instead**, such as off, no key, uv missing, a timeout or
     an error, or the script is missing (a project not yet upgraded). Do the full manual
     coverage pass below as usual, and report the note in one line.
   - Jev is a filter, not an approver. `covered` means Jev found no gap, not that the task
     is right. The rest of this audit is unchanged.

5. Run detection passes:

   **Coverage gaps** (from step 4's table when it ran; otherwise a full manual pass):
   - Requirements with zero tasks
   - Tasks with no mapped requirement
   - User stories without acceptance criteria

   **Inconsistencies**:
   - Terminology drift between spec, plan, and tasks
   - File paths in tasks that don't match plan's project structure
   - Conflicting requirements

   **Underspecification**:
   - Vague requirements without measurable criteria
   - Missing acceptance scenarios
   - Undefined error handling

   **Dependency errors**:
   - Tasks referencing artifacts not yet created
   - Ordering contradictions in the dependency graph
   - Circular dependencies

   **Missing dependencies**:
   - Packages referenced in tasks but not in setup tasks
   - Services referenced but not provisioned

6. Assign severity: `critical`, `high`, `medium`, `low` (or `info` for a note that needs no action).

7. For CRITICAL and HIGH issues, suggest specific fixes with file paths and line references.

8. If the user input contains `--fix`, apply fixes directly to the affected files.

## Output

```
Analysis Report:
  CRITICAL: <count>
  HIGH:     <count>
  MEDIUM:   <count>
  LOW:      <count>
  INFO:     <count>

  <detailed findings with suggested fixes>
```

## Rules

- Every finding must reference specific files and content
- Suggest concrete fixes, not vague recommendations
- Do not create new requirements — only validate existing ones
- Re-analyze after applying fixes to verify resolution (max 2 iterations)

## Findings report (machine-readable, required)

`dkify auto` gates on this list, not on the prose report: `loop_until: no_high` passes only
when `payload.findings` exists and holds no `critical` or `high` item. A missing or malformed
list counts as unmet — it never passes.

In your result file, set `payload.findings` to a list — `[]` when there are none — of:

```json
{"id": "A1", "severity": "high", "title": "FR-004 has no task", "location": {"path": ".dk/specs/<feature>/spec.md", "line": 42}, "source": "dk-analyze"}
```

- `id` (required): unique within this report; keep the same id for the same issue on a re-run.
- `severity` (required, lowercase): `critical`, `high`, `medium`, `low` or `info` — the same buckets as the counts above.
- `title`, `location` (`path` required, `line` 1-based) and `source` are optional.
- The shape is the exported schema `dk.findings.v1` (dkify's `schemas/dk.findings.v1.json`).

Computed findings from external analysers may already be in `.dk/specs/<feature>/findings/*.json`
(the same schema, one document per tool). Read and cite them in your report, but do not copy
them into `payload.findings`: the harness merges those documents itself. An external findings
document stays in force until its tool rewrites it or you delete
`.dk/specs/<feature>/findings/<tool>.json`.

Findings can block progress but never approve it. A `critical` or `high` item — yours or an
external tool's — holds the loop. An empty or all-low external document is never an approval:
it does not replace your own review or your `payload.findings`, and it does not skip any
review or approval step. Audit the artifacts yourself even when an external tool reports
nothing.

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).
