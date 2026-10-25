# Contract: `proven_by` and the `dk.proof.v1` envelope

Owner: dkify. Consumers: any project whose `command` rule declares `proven_by`; first dk-os T030.
Schema: `schemas/dk.proof.v1.json` (public, principle 5). Status: planned for 3.11.0.

## Producer: `dkify proof run --junit <path> -- <command…>`

1. Runs the command through `proc.run` with stdout and stderr passed through, and exits with the command's own exit
   code (128 + n when signal n ended it). Wrapping a test step never changes whether it passes.
2. Not in CI (`GITHUB_ACTIONS` ≠ `true`, or no `GITHUB_RUN_ID`): runs the command and records nothing.
3. In CI: computes the identity before and after the command. If the tree id changed during the run, or either is
   None, it records nothing and emits `proof.refused` with the reason.
4. Writes the envelope atomically (temp file, `os.replace`) to `$RUNNER_TEMP/dkify-proof/<sha256 of the
   repository-relative junit path>.json`. `RUNNER_TEMP` is outside the checkout, so a pull request's tree cannot
   ship a proof; it starts empty for every job on GitHub-hosted runners and on the just-in-time self-hosted pool
   (`.dk/ground/tag-catalog.md`; observed in T005).

Exit codes: the command's. A usage error (no `--junit`, no command after `--`) is 2 before anything runs.

## Envelope fields and how the verifier binds each

| Field | Producer writes | Verifier requires |
|---|---|---|
| `schema` | `"dk.proof.v1"` | equal |
| `tree` | content id of every non-ignored file: copy the real index to a temporary `GIT_INDEX_FILE`, `git add -A`, `git write-tree`. None when any entry is assume-unchanged or skip-worktree (`git ls-files -v`) | equal to the tree id computed now, and not None |
| `checkset` | sha256 of the canonical JSON (sorted keys, no whitespace) of: the resolved active tag set (ids and resolved `enforce` after `use`, params and `also`), the producer argv and the junit path | equal to the value recomputed now from the current config with the envelope's argv and junit path |
| `build` | `dkify.build_receipt()["sha"]` | equal to the running build's, and non-empty: an unstamped (`None`) or invalid (`{}`) build is never reused |
| `producer` | `{tool: "dkify proof run", workflow_ref: $GITHUB_WORKFLOW_REF, argv}` | `workflow_ref` equal to the current one |
| `run` | `$GITHUB_RUN_ID` | equal |
| `job` | `{id: $GITHUB_JOB, runner: $RUNNER_NAME}`; the file sits in this job's `$RUNNER_TEMP` | equal; the verifier reads only `$RUNNER_TEMP/dkify-proof/` |
| `attempt` | `$GITHUB_RUN_ATTEMPT` | equal: a re-run never reads attempt 1's proof |
| `exit` | the command's exit code | 0 |
| `report` | `{path, sha256}` of the junit file after the command | the file still hashes to that value |
| `recorded` | ISO-8601 UTC time | informational |

## Verifier: before a `command` rule with `proven_by` runs

In order; the first that decides, decides:

1. **A declared proof test file is missing on disk → FAIL** "proof test file `<path>` does not exist", whatever the
   command would do. A `[ ! -f … ] ||` guard can never turn an absence into success.
2. Not in CI, no envelope for any report, unreadable JSON, wrong schema, any identity field unequal, `exit` ≠ 0,
   report hash changed → **run the real command**.
3. Parse each candidate report with `xml.etree.ElementTree` (stdlib). For every declared test file:
   - at least one testcase is attributed to it (attribution rules: §Attribution);
   - none of those testcases has a `failure`, `error` or `skipped` child;
   - no enclosing testsuite reports a suite-level `error`/`failure` (an `afterAll` or module teardown error) — how
     each runner surfaces these is settled by the T003 probe and pinned in `tests/fixtures/junit/`.
   Otherwise → **run the real command**.
4. All hold → **PASS**, detail "proven by `<junit>` (`<n>` tests, run `<run>`/`<attempt>`)"; the command does not run.
5. Any exception inside proof code → **run the real command**.

Each fall-back records its reason code in the rule result's `detail` and a `tag.proof` event:

| Reason code | Case | Test (one each, a sentinel command proves whether it ran) |
|---|---|---|
| — | valid proof (control) | PASS, sentinel not run |
| `missing-test-file` | declared test file absent | **FAIL**, sentinel not run |
| `not-ci` | `GITHUB_ACTIONS` unset or no `GITHUB_RUN_ID` | sentinel runs |
| `no-envelope` / `unreadable` / `schema` | no file, bad JSON, other schema | sentinel runs (3 tests) |
| `tree` | a tracked file edited, or a new untracked file, after record | sentinel runs (2 tests) |
| `tree-flags` | an assume-unchanged or skip-worktree entry | sentinel runs (2 tests) |
| `run` / `job` / `runner` / `attempt` / `workflow-ref` | that env value differs | sentinel runs (5 tests) |
| `build` | build sha differs; build unstamped | sentinel runs (2 tests) |
| `checkset` | a tag rule edited after record | sentinel runs |
| `exit` | producer exit ≠ 0 | sentinel runs |
| `report-changed` | report edited after record | sentinel runs |
| `unattributed` / `zero-tests` | test file absent from the report; report with zero testcases | sentinel runs (2 tests) |
| `failed` / `errored` / `skipped` | a testcase of a declared file failed, errored, was skipped | sentinel runs (3 tests) |
| `suite-error` | a suite-level error (afterAll / teardown) | sentinel runs |
| `exception` | an exception inside proof code (monkeypatched) | sentinel runs |
| producer: `tree-changed` | the tree changes while `proof run`'s command runs | no envelope; exit is the command's |
| producer: `not-ci` | `proof run` outside CI | no envelope; exit is the command's |

## Attribution

A testcase belongs to declared file `F` when any of these equals `F` (repository-relative, `/`-separated):
the testcase's `file` attribute; the enclosing testsuite's `file` or `name`; or the testcase's `classname` equals
`F`'s dotted module path (`tests/unit/test_x.py` → `tests.unit.test_x`, optionally followed by `.<Class>`).
Which of these vitest and pytest actually emit is **unverified** until T003's probe; the verifier keeps only the
rules the probe shows are needed, and a runner whose reports cannot be attributed simply never proves (its rules
run their real command).

## Threat model (stated in the spec and in the schema's description)

Same-job proof defends against staleness, skips, partial runs, zero-test runs, rebases, retries, edits after the
tests, and reuse across runs, jobs, runners or attempts. It cannot defend against code under test forging its own
results in the same job; no in-job mechanism can, because that code could equally edit the tests. That remains the
job of review, required checks and the post-merge full run before promotion (C6, C3).
