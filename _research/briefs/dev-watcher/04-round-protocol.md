# The fix-round protocol used in the 2026-09-25/26 maintenance session

This is the controller/implementer/reviewer loop that landed #405, #412, #415, #422, #423, #426, #427 (9 rounds), #431 (3), #436 (3), #447, #450 (4) and #451, reconstructed so `dkify watch` / `capture` can reproduce it mechanically. Nothing here is dkify code yet; it is the working practice the plan (`00-plan.md`) formalises.

## Roles

| Role | Model tier | Context it gets | Output contract |
|---|---|---|---|
| **Controller** (one session) | — | issue text, reports, watcher blocks. Never the diff, never the transcript. | rulings, dispatches, merges |
| **Implementer** (one per PR, resumed across rounds) | opus for multi-file; sonnet for single-file mechanical | the brief (issue + rulings), the repo, the suite command | under 200 words: PR/commit, tests that fail on the previous head, suite line(s), rulings it disagrees with |
| **Reviewer** (fresh per PR; resumed for scoped re-reviews) | opus for anything that changes behaviour; sonnet for a small diff | read-only clone, the implementer's claims, the exact repros to re-run | under 300 words: RESOLVED/NOT RESOLVED per item, new findings with file:line + scenario, APPROVE / CHANGES REQUIRED |
| **Watcher** (one shell per PR head) | — | PR number | one block per settled head: head, merge state, behind-main, Bugbot conclusion, every finding per commit |

## One round

1. **Findings in.** Union of: reviewer findings + Bugbot findings on EVERY commit of the PR (not just head) + the controller's own checks. Each gets a ruling ("fix as X", "not for 3.0 → issue N", "accepted deviation").
2. **Implementer brief** = the findings, the rulings, the repro commands, the test contract ("must fail on `<prev head>`"), the suite command, attribution rules, "merge origin/main first if it moved".
3. **Implementer report** = commit(s), which new tests fail on the previous head, the suite line(s), any deviation with its reason.
4. **Watcher** on the new head + **scoped re-review** of `prev..new` with the reviewer's own repros re-run.
5. **Merge gate** (all required): CI green · Bugbot success with no unaddressed finding on any commit · reviewer APPROVE (or the controller's explicit adjudication of residual minors into a follow-up issue) · branch not behind main (else `gh pr update-branch` and re-run CI) · squash with the Dkify trailer.
6. Findings the review ranks Minor and non-blocking go to a numbered follow-up issue (#437, #438, #448 were made this way) so the PR closes on the substantive items only.

## Invariants that kept it honest

- **Fail-first tests are the claim.** A fix is "the tests that fail on the previous head", not a description. Reviewers verify by running the two commits.
- **Per-event capture, never per-state.** The watcher lists findings for all commits (the #450 lesson: head-only hid two Medium findings for three rounds).
- **Same repros every round.** The reviewer keeps its scratch experiments and re-runs the exact ones; rounds 4–9 of #427 were judged on the same folding fixtures and the same 300-task timing harness.
- **Spec before patch when a rule keeps flipping.** Row folding (#427 rounds 2–5) stopped churning only once the rule was written as a docstring spec plus one 27-case table shared by dkify and dkd.
- **The controller owns rulings, not code.** Implementer disagreement is expected and was right twice (the per-worktree setup in #450; the conductor "done + waiting" in #427).
- **Read-only where it must be.** DK-OS-v3 is never written; copies exclude `.env*`; no real model calls in reviews. One reviewer once copied `.env.local` and may have made a single Jev call — the brief template now forbids it.

## Commands the rounds depend on

CI-form suite (matches the workflow; the only accepted local failure is `test_doctor::test_a_venv_behind_the_declared_dependencies_is_reported`, plus known signal/timing flakes re-run alone):

```
uv sync -q --extra dev && uv run --with-editable 'templates/scaffold-distributor[dev]' python -c "import os,subprocess,sys; r=subprocess.run([sys.executable,'-m','pytest','tests','-q','-p','no:cacheprovider','-n','auto'],start_new_session=True,stdin=subprocess.DEVNULL,capture_output=True,text=True,env={**os.environ,'COLUMNS':'80','GIT_CONFIG_GLOBAL':'/dev/null','GIT_CONFIG_NOSYSTEM':'1'}); print('\n'.join(l for l in r.stdout.splitlines() if l.startswith(('FAILED','ERROR')))); print(r.stdout.splitlines()[-1])"
```

dkd standalone: install `templates/scaffold-distributor[dev]` into a venv with dkify NOT importable and run its tests; wheel acceptance: `scripts/build-release.py` then `scripts/verify-installed-standalone.py`.

Watcher: `02-watch.sh <pr>` (see `03-watch-output-samples.md`). Release runs were watched with a plain `gh run view <id> --json status,conclusion,jobs` loop; the package job runs the suite serially and takes ~40 min.

## What the plan turns into code

| Practice above | Plan item |
|---|---|
| watcher block per head, findings per commit | `dkify watch pr` (§2.2), JSONL events |
| implementer/reviewer report files | `capture/` bundle + `capture log` (§2.1, §2.4) |
| "tests that fail on prev head" | `verdicts.json` + `spans.jsonl` per attempt; `capture issue` "Repro" section (§2.3) |
| minors → follow-up issue | `capture issue --dedupe` signatures (§2.3) |
| merge gate checklist | `dkify watch pr --until clean` exit codes (§2.2) |
