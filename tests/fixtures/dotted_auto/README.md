# `dotted_auto` — the 2026-09-19 break, frozen

A project-shaped overlay whose `.dk/pipelines/auto.yaml` names its phases in the
**legacy dotted spelling** (`dk.specify`) rather than the canonical kebab one
(`dk-specify`). This is what a project scaffolded before the 2.5.1 rename still
has on disk today, because that rename shipped without a migration.

It is an overlay, not a whole project: a test scaffolds a real project with
`dkify init` and then copies this tree over it, so the fixture stays about the
one file whose contents are the defect, and does not rot every time the
scaffold gains an artifact.

Use `tests/fixtures/__init__.py:overlay()` to apply it.

## What it reproduces

`pipeline/auto.py` stores `phase.command` as the raw string from this file and
then compares it against canonical spellings:

    arguments = phase.arguments or (brief if phase.command == "dk-specify" else (feature or ""))

With `command: dk.specify` that equality is False, so the brief is replaced by
`feature or ""` — an empty string. The pipeline runs, every phase reports
success, and `dk-specify` was handed nothing. `dkify check` and `dkify doctor`
both pass clean.

Covered by T002 (`tests/test_auto_pipeline.py`) and T003
(`tests/test_doctor_config.py`).
