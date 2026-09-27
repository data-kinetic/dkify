# Task15 implementation plan [NOLOG]
Approved controller mandate and task-15-brief govern this implementation.
1. Read prior interfaces and pin regression tests RED on previous HEAD, using isolated homes and fake HTTP.
2. Implement one bounded catalogue client and atomic identity-keyed snapshot; integrate shared projections into both layered readers and typed provenance.
3. Integrate automatic offline gates, manual drift/sync compatibility, read-only age diagnostics and test isolation.
4. Run frozen focused regression tests, self-review, and record exact results and interfaces for controller review. No commit or installed-wheel/full-CI run here.

Completed all four steps. See task-15-report.md for401 passing combined cases, two sandbox-only server failures retained for Group5, and47 final refresh tests passing. Product frozen; no commit.

## Review fix1 (BASE fa0a34f)
1. Reproduce final identity/provider/config-path override contamination with fake catalogue RED tests.
2. Use typed no-cache dependency resolution before projection; share roster projection with standalone while preserving its existing override semantics.
3. Verify focused refresh/resolver/layered/standalone tests, self-review recursion and provenance, append report. No broad suite or commit.
