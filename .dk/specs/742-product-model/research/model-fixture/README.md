# The reduced model fixture

A small project with a product model, for the tests of 742-product-model. T003 copies it into `tests/fixtures/model-example/`.

It uses v3.9's model format (`src/dkify/ground.py:8-12`): one file per node, `.dk/model/<area>/<name>.md`, with `**Cites**:` and `**Tests**:` lines. Re-shaped on 2026-10-20 from the first plan's area files.

## Where it comes from

It keeps the shape and the counts of a real repository's scheduler config and its hand-kept job inventory (the example in #711). Every name is replaced: the repository, its files and folders, its jobs, its channels, its features and its commits. No person is listed.

What is kept from the original:
- 22 jobs: 19 enabled, 3 disabled, and 6 more removed and kept by name only;
- schedules: 20 cron, 2 at a fixed interval, one of those with jitter;
- run kinds: 15 commands, 7 agent turns;
- reports: 5 post to a channel, 5 post nothing, 12 post nothing and name a default target;
- 2 channels, and every posting job uses the same one;
- one inventory that lists every job, kept beside the config.

What is new: the inventory is the generated part of a model node. The project's own renderer writes it, and a `command` tag checks it.

## Layout

| Fixture path | Copied to | What it is |
|---|---|---|
| `config/jobs.json` | `config/jobs.json` | the scheduler config |
| `config/channels.json` | `config/channels.json` | the channels jobs report to |
| `scripts/model/jobs.py` | `scripts/model/jobs.py` | the renderer. It rewrites the inventory node's generated lines from the two configs, and with `--check` exits 1 when they differ |
| `src/job_a.py`, `src/job_b.py` | same | the code two hand-written nodes describe |
| `tests/jobs.sh` | `tests/jobs.sh` | the checks that hold `JOBS-1` to `JOBS-3`, which the nodes' `**Tests**:` lines name |
| `model/jobs/inventory.md`, `model/jobs/job-a.md`, `model/jobs/job-b.md` | `.dk/model/jobs/` | three nodes: `jobs/inventory`, `jobs/job-a` and `jobs/job-b` |
| `ground/jobs.md`, `ground/channels.md` | `.dk/ground/` | two grounding notes in v3.9's grammar, for `/dk-model init` |
| `specs/001-job-inventory/`, `specs/002-job-b-quiet-days/` | `.dk/specs/` | two finished features whose specs cite the nodes |
| `dk-config.toml` | `.dk/config.toml` | the project config, with the `MODELGEN` tag that runs the renderer's check |

The fixture holds no `.dk/` folder of its own, so a dkify run inside the feature folder never takes it for a project.

## How a test uses it

1. Copy the files to a temp project as the table says.
2. Commit each finished feature on its own (its spec folder with the nodes it changed), so `dkify model show` names it.
3. Replace every `@ 0000000` in `.dk/ground/` with `@ <short HEAD>`. The placeholder matches the grounding grammar and names no real commit.
4. Run `dkify model render` (it writes `.dk/model/INDEX.md`) and commit. `dkify check` now passes its `model` and `tags` legs.

`python3 scripts/model/jobs.py --check` exits 0 on the fixture as it is, and `sh tests/jobs.sh` passes from the project root.

Checked on 2026-10-20 with v3.9 plus a prototype of T020 (research.md R2): a clean copy passes; a commit to `src/job_a.py` fails the `model` leg naming `jobs/job-a`; a hand edit of one inventory cell fails the `tags` leg; a committed change to `config/jobs.json` fails both until the renderer runs; two branches whose specs cite `jobs/job-b` give one warning naming both, also from a detached checkout.

## Names

Every job is `job-<letter>`, every channel `channel-<letter>`, and every removed job `removed-<letter>`. Every feature is `NNN-<plain words>`. Every commit is `0000000` until a test replaces it. The fixture's own test asserts these patterns for every name and path in it.
