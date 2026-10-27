# T017 evidence: the product model on the private repository behind #711

Run on 2026-10-27, signed off on the day ("Yes, names removed"). The run used a scratch clone made with `gh repo clone` and stored outside this repository and outside the real checkout of the private repository; its push URL was set to a dead value and nothing was pushed. dkify was this branch's code (`uv run --frozen`, version string `dkify 3.10.1`, branch 742-t017-real-repo-proof on aac4d8c5) with `DKIFY_HOME` pointing at an empty scratch directory, so nothing on the machine changed.

Names: every job is `job-<letter>` (a to v, in the order the scheduler config lists them), both channels are `channel-a` and `channel-b`, every feature branch is `<feature-n>`. No path, job, feature, channel, person or commit id of the private repository is in this file, nor is its name. The one path kept, `scripts/model/jobs.py`, is the renderer written for this run. Counts, exit codes and dkify's printed strings only.

## The project before the run

| Fact | Value |
|---|---|
| Scheduler config | 22 jobs (19 enabled, 3 disabled), 6 retired identities |
| Run kinds | 15 command, 7 agent-turn |
| Schedules | 20 cron, 2 at a fixed interval (every 4 h and every 1 h), 1 with a stagger |
| Delivery | 5 announce to a channel (all to `channel-a`), 17 none (12 of those name `last` as a default target) |
| Channels | 2 (`channel-a` for the ordinary posts, `channel-b` for one job) |
| Hand-kept inventory | one table in a hand-written document, 22 rows, 6 retired identities named in prose |
| Existing feature specs | 4, none citing a node |
| `.dk/` layout | the 3.x layout: `.dk/config.yaml` and `.dk/manifest.json`, no `.dk/config.toml`, no `.dk/ground/` |

Counts and shape against `tests/fixtures/model-example/README.md` (22 jobs, 19 enabled, 3 disabled; 20 cron, 2 interval; 15 command, 7 agent-turn; 5 post to a channel, 17 post nothing, 12 of those name a default target; 2 channels, every posting job on the same one): they match on every item (SC-005). The fixture's one difference is that its interval jobs are 2 with one carrying jitter; the real config's one carries a stagger. The other fixture item, "6 more removed and kept by name only", matches the 6 retired identities, all 6 named in the hand-kept document.

## Setup: what `dkify init` did on a 3.x project

| Command | Exit | Printed |
|---|---|---|
| `dkify init --agents claude` (as cloned) | 2 | `has a dkify 3.x install (.dk/manifest.json): migrate it first, see UPGRADING.md (...)` |
| same, after `git rm .dk/manifest.json` in the scratch clone (the 3.x install record: `dkify_version`, `entries` with 118 items, `schema`, `tombstones`) | 0 | `dkify 3.10.1: <project> ready for claude -- 29 files, 0.22s` |

The triage said "`dkify init` first". On the clone as it stands init refuses (exit 2) and points at UPGRADING.md; the scratch run removed the install record and kept every other legacy file. It then wrote `.dk/config.toml` (one line, `agents = ["claude"]`), `.dk/intents/`, `.github/dkify.pin`, `.github/workflows/dk.yml`, `.gitattributes`, and changed `.env.example`, `.gitignore`, `AGENTS.md`, `CLAUDE.md`. `dkify check` after init: `FAIL sync renders drifted: run dkify sync: AGENTS.md`; after `dkify sync` (`1 file(s) changed; 1 kept (see warnings)`, the kept one a hand-written skill file) every leg passed. Both are the migration path of a 3.x project, not the model.

## The renderer and the `command` tag

`scripts/model/jobs.py` (about 40 lines) reads the scheduler config and the channel config and rewrites the lines between two markers in `.dk/model/jobs/inventory.md` as a table: job, enabled, schedule, runs as, posts to, timeout. `--check` writes nothing and exits 1 when the lines differ. The tag in `.dk/config.toml`:

```
[tags.MODELGEN]
severity = "error"
enforce = [{ command = "python3 scripts/model/jobs.py --check", must_exit = 0 }]
```

| Command | Exit | Result |
|---|---|---|
| `python3 scripts/model/jobs.py` | 0 | node written: 22 rows, 19 `yes`, 3 `no`, 15 `command`, 7 `agent`, 5 rows with a channel (all `#channel-a`) |
| `python3 scripts/model/jobs.py --check` | 0 | nothing printed |
| `dkify model render` | 0 | `INDEX.md is current` after the first `rewrote .dk/model/INDEX.md` |
| `dkify check` (nodes committed, branch = default) | 0 | `PASS` on config, sync, tags (`1 pass, 0 fail, 0 skip`), graph (`4 feature(s)`), harness, model |

Two nodes: `jobs/inventory` (generated section, cites the scheduler config, the channel config and the renderer) and `jobs/job-c` (hand-written, cites that job's script, the job the #711 contradiction was about).

## The generated inventory against the hand-kept one

A script outside the repository parsed the hand-kept table (22 rows) and the generated table (22 rows):

| Comparison | Count |
|---|---|
| job names in both | 22 |
| only in the hand-kept table | 0 |
| only in the generated table | 0 |
| rows whose enabled/held state matches | 22 of 22 |
| rows whose schedule matches (hand `every 4h` read as `every 240 min`) | 22 of 22 |
| rows whose delivery matches (announce against a channel, or none) | 22 of 22 |
| rows whose timeout matches | 22 of 22 |
| rows matching on all four | 22 of 22 |
| differing | 0 |

What the generated table does not carry and the hand-kept one does: prose after each row (for example "none (command; posts its own summary)") and which jobs post by their own script; a config states neither, so those 3 command jobs show `-` under "Posts to".

## Hand edit and drift (SC-001, SC-004)

All on local branches of the scratch clone, whose remote-tracking default branch was moved to the scratch head with `git update-ref` (dkify takes the base from `origin/main`).

| Case | Exit | Printed |
|---|---|---|
| a committed hand edit of one inventory cell | 1 | `FAIL tags 0 pass, 1 fail, 0 skip`; `dkify check: FAIL -- tags`; the renderer's `--check` exit 1, then after running the renderer exit 0 and `dkify check` exit 0 |
| a committed change to the scheduler config, node not touched | 1 | `FAIL tags 0 pass, 1 fail, 0 skip` and `FAIL model jobs/inventory: its cited code changed (<scheduler config>) but .dk/model/jobs/inventory.md did not` |
| the same, after running the renderer (node changed in the working tree) | 0 | `dkify check: pass` |
| a commit to the code cited by `jobs/job-c` | 1 | `FAIL model jobs/job-c: its cited code changed (<job-c script>) but .dk/model/jobs/job-c.md did not`; `dkify check: FAIL -- model` |
| a commit to a script no node cites | 0 | `dkify check: pass` |

## Two open specs citing the same node (SC-002)

Four local branches, each with a `.dk/specs/<feature-n>/spec.md`: `<feature-1>` and `<feature-2>` cite `jobs/job-c` (changes) and `jobs/inventory` (relies on); `<feature-3>` cites `jobs/job-c` and changes its node; `<feature-4>` says `no product change`.

On `<feature-2>`, with `<feature-1>` a local branch (`dkify check` exit 0):

```
PASS  model    [model: jobs/job-c] is cited by <feature-2> on <feature-2> and by <feature-1> on <feature-1>; [model: jobs/inventory] is cited by <feature-2> on <feature-2> and by <feature-1> on <feature-1>
dkify check: pass
```

| Where `dkify check` ran | Exit | Pair named |
|---|---|---|
| on `<feature-2>` | 0 | 2 warnings, one per shared node, naming both features and both branches |
| on `<feature-1>` | 0 | the same 2, reversed |
| detached checkout of `<feature-2>` | 0 | 2 warnings, `... on HEAD and by <feature-1> on <feature-1>` |
| `<feature-1>` only as a remote-tracking ref | 0 | 2 warnings, `... and by <feature-1> on origin/<feature-1>` |
| on `<feature-3>`, with `<feature-1>` remote-tracking and `<feature-2>` local | 0 | 2 warnings, both for `jobs/job-c`: one against `<feature-2>` on `<feature-2>`, one against `<feature-1>` on `origin/<feature-1>` |
| on `<feature-4>` (cites nothing), same refs present | 0 | `PASS model` with no warning |

The contradiction is reported as a warning in the `model` row of a passing check, not as a failure: exit 0 in every case, `--json` carries 2 entries in `warnings` and `ok: true`. The overlap is found with no network: all refs read offline. Observations for the lead: (1) `relies on [model: x]` counts as a citation, so a spec that only reads a node is named beside one that changes it; (2) the finding does not say which of the two changes the node.

## `dkify model show` (SC-003)

After `<feature-3>` changed `jobs/job-c`'s node: `jobs/job-c  [<commit>  <subject>]  spec: <feature-3>  cites: <job-c script>  tests: -` and `jobs/inventory ... spec: not recorded` (that node was committed outside a feature), exit 0, `2 node(s)`.

## What did not run

- `/dk-model init` seeding from grounding notes: the project has no `.dk/ground/`; `dkify ground status` printed `no .dk/ground/: nothing to check`, exit 3. Recorded as not run.
- `**Tests**:` resolution (SC-006) was not exercised: neither node declares an invariant test, because the project's tests are a Python test suite whose names were not mapped to invariants in this run.
- The branches stayed local; no pull request, no fetch.

## Names grep (SC-002, SC-005)

A list of 390 names was built from the clone at run time and kept outside this repository: all 22 job names and 6 retired names, the channel keys, ids and names, the people's names, chat ids and code-host logins, the 4 feature directory names, every remote branch name, every file stem under three folders, the repository name, and 236 commit ids. `grep -F -i -f <list>` (substring, case-insensitive: stricter than whole-word) over this file was run before saving: 0 matches (the first pass found 2, a person's first name in the sign-off sentence and one channel key used as an English word; both were reworded and the grep re-run, exit 1, 0 lines). The file also contains no `/home` path, no scheduler or channel config file name, and not the repository's name.
