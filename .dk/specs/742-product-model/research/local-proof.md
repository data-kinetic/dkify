# Local proof: 742-product-model (T016)

Run 2026-10-20 on the head after `origin/main` (v3.9.1 and after) was merged at a85eb93a.

## Full gates

`PYTEST_XDIST_AUTO_NUM_WORKERS=2 uv run --frozen dkify gates run`, once, on the clean committed head 8132c0af:

```
  gate pytest       pass         480.1s
full-gates record for 8132c0afa829: pass
gates: pass
exit 0
```

The record covers the merge, so `dkify --json tasks` shows `merged_head` null. T016's own `task verify` runs the full pytest gate once more.

## Core budget

- `src/dkify` is 15099 non-blank Python lines against `CORE_LINES = 15100`; `test_core_line_budget` passes. T001 measured 15,093 before any code, so this feature's delta is +6, against its cap of 8 (plan, Core budget): `ground.py` +6, `validate.py` +0, `check.py` +0.

## Body sizes (limit 9,216 bytes) and the AGENTS block (limit 8,192)

| Body | Bytes |
|---|---|
| `dk-model.md` (new) | 2976 |
| `dk-specify.md` | 3031 |
| `dk-plan.md` | 3940 |
| `dk-tasks.md` | 4366 |
| `dk-stage.md` | 6084 |
| `dk-analyze.md` | 6016 |

The AGENTS block is 5,282 bytes (5,129 before).

## Hook paths do not import `ground`

`grep -n "ground" src/dkify/hooks.py src/dkify/nudge.py` prints nothing:        0 of the 2 modules on a hook path mention it.

## The example's names

At run time I read #711's text with `gh issue view 711` (title, body and comments) and took every backticked span, every `owner/name` token, every 7 to 40 character hex id and the parts of those at least 4 characters long: 13 tokens, 32 parts. 11 of the parts are absent from `origin/main`. I searched the added lines of this branch's diff, its changed file names and its commit messages (author lines included) for each of the 11: 0 matches, once the one match that is dkify's own command, `dkify model show <area>`, which the issue quotes, was set aside. The names are not written here.

## quickstart.md, by hand

Sections 0 to 6 in a scratch repository (section 7 is T014's record, `dk-model-proof.md`):

```
## 0
rewrote .dk/model/INDEX.md
INDEX.md is stale or hand-edited
## 1
PASS  tags     1 pass, 0 fail, 0 skip
PASS  model    
## 2
FAIL  model    jobs/job-a: its cited code changed (src/job_a.py) but .dk/model/jobs/job-a.md did not
dkify check: FAIL — model
## 3
FAIL  tags     0 pass, 1 fail, 0 skip
dkify check: FAIL — tags
PASS  tags     1 pass, 0 fail, 0 skip
## 4
warning: [model: jobs/job-b] is cited by 006-job-b-command on 006-job-b-command and by 005-job-b-control on 005-job-b-control
PASS  model    [model: jobs/job-b] is cited by 006-job-b-command on 006-job-b-command and by 005-job-b-control on 005-job-b-control
warning: [model: jobs/job-b] is cited by 006-job-b-command on HEAD and by 005-job-b-control on 005-job-b-control
PASS  model    [model: jobs/job-b] is cited by 006-job-b-command on HEAD and by 005-job-b-control on 005-job-b-control
## 5
jobs/inventory  [c6d6241 T002: render the inventory]  spec: 001-job-inventory  cites: config/jobs.json, config/channels.json, scripts/model/jobs.py  tests: tests/jobs.sh::JOBS-1
jobs/job-a  [c6d6241 T002: render the inventory]  spec: 001-job-inventory  cites: src/job_a.py  tests: tests/jobs.sh::JOBS-2
jobs/job-b  [c3d52f1 T003: update jobs/job-b]  spec: 002-job-b-quiet-days  cites: src/job_b.py  tests: tests/jobs.sh::JOBS-3
3 node(s)
{"event": "result", "nodes": [{"id": "jobs/inventory", "path": ".dk/model/jobs/inventory.md", "cites": ["config/jobs.json", "config/channels.json", "scripts/model/jobs.py"], "tests": ["tests/jobs.sh::JOBS-1"], "last": "c6d6241 T002: render the inventory", "spec": "001-job-inventory"}, {"id": "jobs/j
## 6
FAIL  model    .dk/model/INDEX.md is stale or hand-edited: run `dkify model render`; jobs/job-b: **Tests** names tests/jobs.sh::JOBS-9, which is not there
dkify check: FAIL — model
```

Section 1 passes both legs. Section 2 fails the `model` leg naming `jobs/job-a` and `src/job_a.py`. Section 3 fails `tags` (MODELGEN) until the renderer runs. Section 4 gives one warning naming both features, from the branch and from the detached checkout (`on HEAD`), and nothing names `mid`. Section 5 names the spec of each node. Section 6 fails with the `**Tests**` finding.
