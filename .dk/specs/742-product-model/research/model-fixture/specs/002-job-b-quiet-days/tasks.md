# Tasks: 002-job-b-quiet-days

## Phase 1 — Quiet days

- [x] T001 [kind:test] [model:mid] [fallback:premium] Check that job-b returns no lines when nothing changed (JOBS-3) — `tests/jobs.sh`
- [x] T002 [needs:T001] [kind:code] [model:mid] [fallback:premium] Return no lines when nothing changed — `src/job_b.py`
- [x] T003 [needs:T002] [kind:docs] [model:fast] [fallback:mid] Update `jobs/job-b` and record this feature in it — `.dk/model/jobs.md`
