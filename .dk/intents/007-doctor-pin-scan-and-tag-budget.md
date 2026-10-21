---
id: "007"
title: "Plan: doctor reads only dkify pins, and budgets dkify's own AGENTS.md prose (2026-10-20)"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-doctor-pin-scan-and-tag-budget.md"
---

# Plan: doctor reads only dkify pins, and budgets dkify's own AGENTS.md prose (2026-10-20)

**Branch**: `fix/doctor-pin-scan-and-tag-budget`   **Found by**: dk-os (`dk-os-v3` session), local feedback.

## Problems

1. **CI pin scan (#764, my 0ec2e228).** `doctor.ci_findings` took every 40-hex string from any `.github` file that
   mentions `data-kinetic/dkify`. dk-os pins its actions by sha (`uses: actions/checkout@<sha>`), so doctor reported
   six "dkify pins" (`000000000000, 3d3c42e5aac5, 4eb049eea05a, …`) where only `4eb049ee` (dkify-tools.json) is one.
2. **AGENTS.md block budget.** The 8192 B budget counts the rendered `### Principle tags` table, which grows with the
   project's active tags (dk-os: 30 tags, 9267 B). The budget is for dkify's own prose.

## Changes

- `ci_findings`: a pin is a sha in `.github/dkify.pin`, a `sha`/`commit` value of a JSON object that names
  `data-kinetic/dkify`, or a sha on the same line as `data-kinetic/dkify` or `dkify@`. Action shas are never pins.
- Doctor's block budget leaves out the `### Principle tags` section; the warning says so.

## Tests

- `tests/unit/test_codex_guards.py`: a workflow with action shas plus a dkify-tools.json yields only the dkify sha; a
  long tag table no longer trips the block budget, a long prose block still does.
