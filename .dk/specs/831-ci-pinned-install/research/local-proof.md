# Local proof (T006), 2026-10-25, head 1166268d (T001-T005 landed)

- Gates: `dkify task verify T006` runs the project's gates (lint, tests, the budget test) on this head through the verify-slot wrapper; its result is the commit of this row. Rows T001-T005 passed the same gates; T004 passed on its second run after an unrelated failure of `test_existing_run_review_preconditions_and_partial_rollback` ("Installed distribution changed during read", under `-n auto`) that did not repeat.
- Core lines: 18,406 non-blank Python lines in `src/dkify` (18,397 on f87126ed): delta +9, the estimate; CORE_LINES 20,000 unchanged.
- `git diff f87126ed -- src/dkify/doctor.py src/dkify/config.py`: empty.
- `research/repro_825.py` copied to `tests/acceptance/test_repro_825.py`, run, deleted by name: 4 passed (before: 4 failed).
- Install-step trial (`research/install_step_trial.py`, final template, python3 3.14.5 and uv 0.12.23 only on PATH, scratch clone at f87126ed, network): pyyaml and dkify 3.10.1 installed with hashes, `pip check` clean, `dkify 3.10.1 (f87126edc81f)`, source moved out of the workspace.
- `dkos-harness prove B3 --target dkify --local <this checkout>`, harness built from dk-os origin/main 64319ec3, run from a scratch working directory (not stored in CI):

```
B3 dkify (831-ci-pinned-install @ 1166268d529f44a6f0e933f961046836f6716cfb): proven
  PASS  tag-step — expected a step runs the tag gate: `dkify check`, or `dkify tag check` over every active tag; observed "\"dkify check\" in job check runs `dkify check --format github`"
  PASS  checker-passing — expected the step succeeds with a dkify whose checks pass; observed "exit=0, output: dkify check: pass"
  PASS  checker-absent — expected the step fails with no dkify; observed "exit=127, output: <tmp>/dkos-harness-prove-1Aai6E/b3/target/absent/step.sh: line 2: dkify: command not found"
  PASS  pinned-install — expected dkify installed from an immutable ref (commit or sha256 digest) before the check; observed "pinned: data-kinetic/dkify@f87126edc81f9fc31cc3d2fceb76e8b1929f1d22"
  PASS  planted-violation — expected the step fails on a secret-logging violation planted at src/__b3_plant__.py; observed "exit=1, output: dkify check: FAIL — tags"
  PASS  skipped — expected the step fails when zero tags are active and the checker reports a skip; observed "exit=1, output: dkify check: FAIL — tags"
  planted (`exit 0` inserted as the first line of the tag step in src/dkify/share/templates/github-ci.yml): disproven
  control: proven
  sha on main: not-evaluated
```
