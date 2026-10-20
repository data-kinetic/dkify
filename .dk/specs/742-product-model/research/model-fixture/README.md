# The reduced model fixture

A small project with a product model, for the tests of 742-product-model. T003 copies it into `tests/fixtures/model-example/`.

## Where it comes from

It keeps the shape and the counts of a real repository's scheduler config and its hand-kept job inventory (the example in #711). Every name is replaced: the repository, its files and folders, its jobs, its channels, its features and its commits. No person is listed.

What is kept from the original:
- 22 jobs: 19 enabled, 3 disabled, and 6 more removed and kept by name only;
- schedules: 20 cron, 2 at a fixed interval, one of those with jitter;
- run kinds: 15 commands, 7 agent turns;
- reports: 5 post to a channel, 5 post nothing, 12 post nothing and name a default target;
- 2 channels, and every posting job uses the same one;
- one inventory that lists every job, kept beside the config.

What is new: the inventory is a generated section of a model node instead of a hand-kept page.

## Layout

| Fixture path | Copied to | What it is |
|---|---|---|
| `config/jobs.json` | `config/jobs.json` | the scheduler config |
| `config/channels.json` | `config/channels.json` | the channels jobs report to |
| `scripts/model/jobs.py` | `scripts/model/jobs.py` | the renderer: prints the inventory table from the two configs |
| `src/job_a.py`, `src/job_b.py` | same | the code two hand-written nodes describe |
| `tests/jobs.sh` | `tests/jobs.sh` | the checks that cite `JOBS-1` to `JOBS-3` |
| `model/jobs.md` | `.dk/model/jobs.md` | the area file: nodes `inventory`, `job-a` and `job-b` |
| `ground/jobs.md`, `ground/channels.md` | `.dk/ground/` | two grounding notes, for `/dk-model init` |
| `specs/001-job-inventory/`, `specs/002-job-b-quiet-days/` | `.dk/specs/` | two finished features that changed the nodes |

The fixture holds no `.dk/` folder of its own, so a dkify run inside the feature folder never takes it for a project.

## How a test uses it

1. Copy the files to a temp project as the table says, with `dkify init` or a minimal `.dk/config.toml`.
2. Commit.
3. Replace every `@ 0000000` with `@ <short HEAD>`. The placeholder matches the grounding grammar and names no real commit.
4. Run `dkify model render jobs`. It renders the inventory, cites HEAD and pins every line.
5. Commit. `dkify check` now passes, with no finding and no overlap.

`python3 scripts/model/jobs.py` prints the same table that `model/jobs.md` holds, and the end marker's digest matches it. `sh tests/jobs.sh` passes from the project root.

## Names

Every job is `job-<letter>`, every channel `channel-<letter>`, and every removed job `removed-<letter>`. Every feature is `NNN-<plain words>`. Every commit is `0000000` until a test replaces it. The fixture's own test asserts these patterns for every name and path in it.
