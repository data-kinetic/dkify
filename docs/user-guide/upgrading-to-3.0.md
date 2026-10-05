# Upgrading from 2.x to 3.0

> **Prerelease.** `v3.0.0rc1` and `v3.0.0rc2` are tags whose release runs did not complete, so neither has a GitHub prerelease; `3.0.0rc3` is the next candidate and carries the hygiene batch described in the first section below. The stable `v3.0.0` tag has not been cut and still needs the shared certification gate in [release-baseline.md](../release-baseline.md). The latest stable release is 2.6.0.

dkify 3.0 changes the default model roster, the routing rules, where gates are
configured, and the vendored dkd tree. It also adds a network-backed review gate that is
on by default. Most projects upgrade with two commands and a short review. This page
covers what changes, what is kept, and how to opt back out. The full change list is in
the [3.0 release notes](../releases-3.0.md).

The steps below were rehearsed on projects scaffolded by dkify 2.5.1: an untouched one,
and one with an edited `distributor.yaml` or `gates.yaml`.

**The `dk` command is gone.** 3.0 retires the `dk` compatibility entry point and the
TypeScript dk-cli credential importer (dkify#90) — there is one CLI now. Use `dkify auth
login` / `logout` / `status` in place of `dk login` / `logout` / `whoami`. Platform
operations that were never fully covered by the shim (provisioning, preview, promote,
data/LLM management) live in DK-OS, not in a `dk` command.

## 1. Install the new CLI

There is one `dkify` per machine, and every session on it shares that binary. Install
from `main`:

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
```

To pin a tag or an exact commit, set `DKIFY_REF` for `bash`. A commit must be given as
its full 40-character sha:

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | DKIFY_REF=v3.0.0 bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | DKIFY_REF=<full-sha> bash
```

The installer needs `uv`. It stamps the build with its commit and warns if `PATH`
resolves `dkify` to some other install. See [install.md](install.md) for the certified
`DKIFY_MANIFEST` channel.

> A build from `main` now reports `dkify v3.0.0` (#418) even though no `v3.0.0` tag or
> release exists yet. The stamped commit in the installed `_build.json` tells you which
> build you have.

## 2. Upgrade each project

Start from a clean working tree, so the upgrade is one reviewable diff:

```bash
git status                  # commit or stash first
dkify upgrade --check       # report only; exits 1 while anything is pending
dkify upgrade               # apply
dkify upgrade --check       # now exits 0 ("Up to date")
dkify check                 # validate the result
```

A project with no `.dk/manifest.json` (scaffolded before 2.x recorded one) reports its
files as `untracked` under `--check`. Record them first, then upgrade:

```bash
dkify upgrade --adopt       # writes .dk/manifest.json and nothing else; lists what is pending
git add .dk/manifest.json && git commit -m "chore: record the dkify manifest"
dkify upgrade               # applies the pending adds and updates
```

`--adopt` records what dkify would have written for each file already on disk, so your
edits stay yours. Before 3.0 it also applied the whole upgrade in the same step (#287).

`upgrade --check` counts every pending write, including goose's `.goose/` extras
(`dk-status.yaml`, `slash-commands.yaml`, `env.sh`), which it used to skip (#297).

Then finish the one-time steps that apply to you:

```bash
bash .dk/scripts/bash/setup-runtime.sh     # build .dk/.venv (dkify check FAILs without it)
dkify distributor bootstrap --force        # if the distributor is on: rebuild the dkd venv
dkify graph build                          # existing graphs read as stale once
```

- `setup-runtime.sh` is needed when `.dk/gates.yaml` uses the default ruff, mypy and
  pytest gates. They resolve their tools through `.dk/.venv`, and `dkify check` now
  FAILs until that venv exists. Gates that run something else, such as `uv run …`
  against your own venv, are unaffected. With `uv` on PATH the script builds the venv with
  uv and takes its interpreter from `uv python find 3.12` (installing one if uv has none),
  so a machine whose system `python3` is older than 3.11, such as Ubuntu 22.04, still
  builds it. Without uv it falls back to the newest system `python3.11+` and pip (#273).
  `DK_UV=` forces the pip path; `PYTHON=/path/to/python` still overrides the interpreter.
- `distributor bootstrap --force` replaces an old `dkify-engine.pth` that put the
  engine's stdlib on dkd's path (#294).
- `graph build` is needed because the graph fingerprint changed (#303). Rebuild once and
  commit the result.

Commit the upgrade, including the new `.gitattributes`. The union-merge rule for
`blockers.md` works only once that file is committed.

## 3. What `dkify upgrade` changes, and what it keeps

`dkify upgrade` never overwrites a seed or generated file you have edited. The vendored
dkd tree is the exception (see the table). For the seeds below, dkify refreshes a file only when both are true: its bytes match the manifest, and they match a
version that dkify actually shipped. Otherwise it keeps your file and says so:

```
kept your .dk/distributor.yaml; dkify ships an updated one — compare with <installed template>
```

| file | untouched | edited |
|---|---|---|
| `.dk/distributor.yaml` | replaced by the OpenRouter roster | kept; upgrade warns about a `gates:` block, dkd about `by_phase_label` |
| `.dk/prices.yaml` | replaced (five OpenRouter rows) | kept |
| `.dk/models.yaml` | kept for a 2.5.1 render (see below); missing bands (`bulk-mechanical`) are appended | kept; missing bands are appended |
| `.dk/gates.yaml` | replaced; gains the `jev` gate | kept; a hint shows how to add the `jev` gate; a scaffolded `reviewer.prompt_template` is deleted |
| `.dk/config.yaml` | never replaced: `execution:` and `jev:` are backfilled, the dead `distributor.gates_path`, `distributor.last_bootstrapped` and `distributor.venv_path` keys are removed (until then they load with a warning), comments are kept | same |
| `.env.example` | gains `OPENROUTER_API_KEY=` (the Jev gate's key) while `jev.mode` is not `off`; left alone if it already names the key | same |
| `.dk/extensions.yml` | deleted (nothing ever read it) | kept as an orphan |
| `.dk/distributor/` (vendored dkd) | refreshed; `verify/gates.py` and `tests/test_gates.py` deleted | edits to shipped files are **overwritten**. A file the template doesn't carry, or an edited `verify/gates.py`, blocks the refresh. The venv inside the tree is kept. |
| commands, skills, hooks, scripts | refreshed | kept, reported as conflicts |

If you have patched the vendored dkd, save the patch first (`git diff -- .dk/distributor/`).
The refresh replaces those files with no conflict report.

It also adds files. `.dk/scripts/typesafe/` holds the Jev gate, its tests and its
calibration cases. `/dk-nudge` is rendered for every configured agent. Claude projects
also get the session hooks `session-name.sh`, `session-end.sh` and `cross-repo-edit.sh`,
merged into `.claude/settings.json` without removing your own hooks. The new
`.gitattributes` line is `.dk/specs/*/memory/blockers.md merge=union`. `.gitignore`
gains `.goose/slash-commands.yaml`, `.claude/scheduled_tasks.lock` and `*.egg-info/`.
A rule has no effect on a file git already tracks. So if your project committed
`.goose/slash-commands.yaml`, which holds this machine's absolute paths, `upgrade`
untracks it with `git rm --cached`. The file stays on disk. Commit the staged removal with
the rest of the upgrade. `upgrade --check` reports it as `would untrack`, and `dkify doctor`
reports it as `DK049` until it is done (#452).
Pre-2.5.1 dotted command spellings in `.dk/pipelines/auto.yaml` (`dk.specify`) are
rewritten in place.

In the rehearsal, an untouched 2.5.1 `models.yaml` was reported as `kept`. Only the
`bulk-mechanical` band was appended. This rehearsal predates the three-target
catalog; compare retained goose rows with a fresh `dkify init` if you use goose.

## 4. Config keys: added, changed, removed

`dkify configure --list` shows every option, where its value comes from, and the command
that changes it. `dkify config validate` checks every file.

### `.dk/config.yaml`

Added: `execution:` and `jev:`. Removed: two distributor keys that nothing read.

```yaml
# 2.5.1
distributor:
  mode: 'on'
  config_path: .dk/distributor.yaml
  prices_path: .dk/prices.yaml
  gates_path: .dk/gates.yaml        # removed in 3.0
  telemetry_dir: .dk/telemetry
  venv_path: .dk/distributor/.venv
  last_bootstrapped: null           # removed in 3.0
```

```yaml
# 3.0
distributor:
  mode: 'on'
  config_path: .dk/distributor.yaml
  prices_path: .dk/prices.yaml
  telemetry_dir: .dk/telemetry
  venv_path: .dk/distributor/.venv
execution:
  mode: headless                    # headless | interactive
  escalate: 'off'                   # on | off; upgrade writes off, init writes on
  max_escalations: 1
  escalation_chain:                 # lanes, cheap to premium (the same as dkd's)
    code: [mid, premium]            # and setup, test, refactor, docs
  # worktree_setup: pnpm install --prefer-offline && pnpm -r build   # optional (#424)
  # worktree_setup_timeout_s: 600
  # goose:                          # optional (#453); these are the defaults
  #   max_turns: 100                # goose run --max-turns
  #   max_tool_repetitions: 5       # goose run --max-tool-repetitions
jev:
  mode: shadow                      # off | shadow | enforce
  model: ~typesafe/jev-latest
  fallback_model: typesafe/jev-1.13
  on_error: open                    # open | block
```

Added in 3.0.0: `attribution: dkify | none` (#434). `upgrade` writes `attribution: dkify`
into a project that lacks it, which keeps its current behaviour, and it never changes a value
that is already set. `none` means dkify adds no author, trailer or banned-phrase rule; the
repository's own policy applies. See **Attribution** under section 5.

`.dk/memory/principles.md` §6 now points at `.dk/memory/attribution.md` instead of
restating the Dkify rule, so a switch of `attribution:` reaches it. `upgrade` replaces §6
only when it is byte for byte a section dkify shipped. If you edited §6, upgrade leaves it
and prints a warning naming the file.

Changed:

- **Keys are typed.** A key dkify does not declare makes `config validate` fail, makes
  `config get` fail for every key in the file, and is a `DK006` FAIL in `dkify doctor`.
  Remove your own keys from `.dk/config.yaml`, or keep them in a file of your own.
- `mesh.mode` accepts `on-local`, `on-git`, `on-sqlite`, `on-gh-default` and
  `on-gh-custom`. `mesh.api_base`, `mesh.org_id` and `goose` are declared.
- `dkify config set jev.mode off` (and `mesh.mode off`) now works. Before, YAML read
  `off` as `false` and the write was refused.
- `execution.timeout_s` and `execution.idle_timeout_s` (#373) limit one headless agent.
  They are optional, and `upgrade` does not write them. `timeout_s` is the wall clock and
  defaults to 1800. `idle_timeout_s` stops an agent that has gone that many seconds with
  no output, no file change in its working tree and no CPU use. `0` disables either one. See
  **Hung agents** below for what the idle default is and the trade-off in setting it.
- `execution.escalate`, `execution.max_escalations` and `execution.escalation_chain`
  give `dkify implement run` and `dkify swarm run` the retry policy
  `dkify distributor run` already had: a task that fails for a model reason runs again
  on its row's `[fallback:]` lane, else the next lane of its kind's chain, told what went
  wrong. **`upgrade` writes
  `escalate: 'off'`** into an existing project, along with `max_escalations: 1` and the
  default chains, so an upgrade never changes what a project spends. A project created
  by `dkify init` gets `'on'`. To turn it on, run
  `dkify config set execution.escalate on`, and edit `escalation_chain` if the default
  lanes (`mid` → `premium` for code, `fast` → `mid` for setup and tests, `docs` → `mid`
  for docs) are not the ladder you want. A row's `[model:]` marker is the lane its first
  attempt runs on and the rung a failed task climbs from, not a pin. Only
  `--force-model` on the command line pins a run. See
  [One model-lane vocabulary](#one-model-lane-vocabulary) and
  [Escalation](implement.md#escalation).
- `execution.worktree_setup` and `execution.worktree_setup_timeout_s` (#424) are new and
  optional. `upgrade` does not write them, and without them nothing changes. Set
  `worktree_setup` to the command (or list of commands) that builds your gitignored
  outputs, such as `pnpm install --prefer-offline && pnpm -r build`, `uv sync --frozen` or
  `go mod download`. It then runs in every fresh task worktree before the agent starts:
  `implement run`, `swarm` lanes and `distributor run --parallel` waves. A sequential
  `distributor run` runs it once. `worktree_setup_timeout_s` defaults to 600 seconds. The
  setup may only write gitignored files, and one that fails stops the task as an
  environment failure that never escalates. See
  [Worktree setup](implement.md#worktree-setup).
- `execution.goose.max_turns` and `execution.goose.max_tool_repetitions` (#453) are new
  and optional. `upgrade` does not write them. Every headless `goose run` now passes
  `--max-turns` (default 100) and `--max-tool-repetitions` (default 5), so a looping goose
  run stops before the wall clock does. A looping run keeps printing, so the idle stop never
  fires on it; 100 turns stays inside `timeout_s` (1800s) at up to 18 seconds a turn. Both
  must be positive integers; `config validate` and `doctor` (`DK006`) reject anything
  else. `dkify agents plan goose <command>` shows the flags. A turn cap is not a budget:
  `--budget` stays advisory for goose. Older scaffolds wrote `goose.max_turns`, which
  nothing read. A positive value there is now honoured, with a deprecation warning, until
  `upgrade` moves it to `execution.goose.max_turns`. `upgrade` also drops a
  `goose.max_turns: null`, and `upgrade --check` reports either change as `would migrate`.

### `.dk/gates.yaml`

Added: the `jev` gate, which must stay last. The header now documents the variables
every gate sees: `DK_TASK_ID`, `DK_FEATURE`, `DK_PRE_SHA`, `DK_RUN_ID` and `DK_VENV`.

```yaml
  - name: jev
    command: "python3 .dk/scripts/typesafe/jev_gate.py"
    must_exit: 0
    timeout_s: 90
```

A NEW project's file follows its stack (#269): `dkify init` activates the Python gates
only when it finds `pyproject.toml` or `setup.cfg`, the Node gates for `package.json` with
a pnpm/npm/yarn lockfile, the Go gates for `go.mod`, and none for anything else. An
existing project's file is never re-targeted; `upgrade` prints a `dkify config set
gates.preset <stack> --force` hint when a Node or Go repo still runs the Python gates. The
CI workflow `init` writes gains a `project` job running the same Node or Go checks. In a
repo whose root `Makefile` is its own (dkify leaves it alone), that workflow reaches dkify's
targets through `make -f "$RUNNER_TEMP/dk.mk"` instead of running the repo's `make test`,
and its suite guard now fails unless `lint-suites` names the planted suite — a missing
target no longer passes it (#417). An existing `ci.yml` is never rewritten; compare it
with a fresh `dkify init` if your repo has its own Makefile.

Removed: `reviewer.prompt_template`. Scaffolds wrote it from 2026-08-29 (187e1448) until
2026-09-11 (4556d5c1), and nothing ever read it. A file that still has it loads with a
one-line warning, `doctor` reports it (`DK006`, warn), and `upgrade` deletes the line along
with dkify's own comment above it. Until rc5 such a file stopped `dkify implement` with
`reviewer.prompt_template: is not a declared key` (DKOSPLAT-92). Any other undeclared key
still stops it.

This file is now the only gate definition. dkd, `dkify implement` and swarm all run it.
Two keys you can address through `dkify config` are new. `gates.reviewer.enabled` and
`gates.reviewer.agent` are stored in the file. `gates.preset` (`python`, `ts`, `go`,
`none`) is derived from the `gates:` list. Changing the preset rewrites gate rows, so it
needs `--force`.

### `.dk/distributor.yaml`

Removed: `routes.by_phase_label`, the `gates:` block, the NVIDIA and OpenAI providers
from the default, and `routes.planner` from the default.

```yaml
# 2.5.1
providers: {nvidia: …, openai: …, openrouter: …}
routes:
  default: deepseek-flash
  planner: plan-premium
  by_task_kind: {setup: deepseek-flash, code: deepseek-flash, refactor: claude-sonnet-impl,
                 docs: gemini-flash-lite, test: deepseek-flash, review: gpt-codex-reviewer}
  by_phase_label: {"User Story": claude-sonnet-impl, "Polish": gemini-flash-lite}
policy:
  budget_usd_per_run: 5.00
gates:
  - {name: ruff, command: "ruff check .", must_exit: 0, timeout_s: 60}
allocator:
  rules: []
```

```yaml
# 3.0
providers:
  openrouter: {base_url: https://openrouter.ai/api/v1, api_key_env: OPENROUTER_API_KEY, …}
  # nvidia / openai: commented out, opt-in
# no models: block — dkd's registry is the `dkd` column of .dk/models.yaml's lanes
routes:
  default: mid
  by_task_kind: {setup: fast, test: fast, code: mid, refactor: premium, docs: docs, review: judge}
policy:
  budget_usd_per_run: 15.00
# gates: live in .dk/gates.yaml; a gates: block here is ignored, with a warning
allocator:
  rules:                       # mirrors by_task_kind; complexity and risk come first
    - {alias: premium, when: {complexity: high}}
    - {alias: premium, when: {risk: high}}
    - {alias: fast,    when: {kind: setup}}
    …
escalation_chain:
  setup: [fast, mid]
  test:  [fast, mid]
  code:  [mid, premium]
  docs:  [docs, mid]
  refactor: [premium]
```

Changed and added:

- A lane's `dkd` block (in `.dk/models.yaml`) needs `ctx`, as a positive integer. A
  `models:` block here still works for an extra alias no lane covers.
- `reasoning_effort` on a `dkd` block (`low`, `medium` or `high`; default `medium`) is new.
- `provider_preferences` is new. You can set it on the `openrouter` provider or on
  one model. The default is `{quantizations: [fp8, fp16, bf16, fp32, unknown],
  require_parameters: false, allow_fallbacks: true}`. Setting it on a non-OpenRouter
  provider is a load error.
- `policy.retry.on:` now takes effect. YAML read the key `on` as `True`, so retries never
  ran before. Unknown values warn, and `max_attempts` is clamped to 1–10.
- `routes.planner` still works if you set it. `--plan-first` without it uses the
  heuristic allocator.
- `dkify config set` reaches `distributor.routing.mode`, `distributor.policy.*`,
  `distributor.routes.by_task_kind.<kind>` and `distributor.escalation_chain.<kind>`.

If you keep a 2.5.1 file, move its gates into `.dk/gates.yaml` and delete the `gates:`
block. Also delete `by_phase_label`, and check that every model has `ctx`. Several 2.5.1
ids were retired by the provider (#176). `dkify distributor drift` lists them.

### `.dk/prices.yaml` and `.dk/models.yaml`

`prices.yaml` has one row per lane, and `thinking_per_mtok` equals
`completion_per_mtok`. `_meta.last_synced` ships `null`. `models.yaml` has one row per
lane (`fast`, `docs`, `mid`, `premium`, `judge`), each with a `dkd` column, and goose's
default rows move to `provider: openrouter`, so a goose project needs
`OPENROUTER_API_KEY`. `dkify doctor` reports a missing key as `DK007`.

### One model-lane vocabulary

2.x named the same capabilities twice: `.dk/models.yaml` said `impl-mid`, `impl-premium`,
`docs-cheap` and `bulk-mechanical` for the agent CLIs, and `.dk/distributor.yaml` said
`sonnet`, `opus`, `flash` and `docs` for dkd. `/dk-allocate` wrote the second into
tasks.md, the engine could only resolve the first, and without a `.dk/routing.yaml`
every allocated row ran on the agent CLI's default model. 3.0 has one vocabulary,
**lanes**, mapped once per backend in `.dk/models.yaml` (#414):

| 2.x name | lane | why (capability tier, as shipped) |
| --- | --- | --- |
| `flash` (dkd), `bulk-mechanical` | `fast` | bulk: deepseek flash / claude haiku |
| `docs` (dkd), `docs-cheap` | `docs` | cheap: gemini-3.5-flash-lite / claude haiku |
| `sonnet` (dkd), `impl-mid` | `mid` | mid: claude-sonnet-5 / claude sonnet |
| `opus` (dkd), `impl-premium` | `premium` | premium: claude-opus-5.5 / claude opus |
| `judge` (dkd) | `judge` | the reviewer, dkd only |

**What `dkify upgrade` does.** It renames every 2.x name to its lane, with the
comment-preserving writer `dkify config set` uses (a renamed key keeps its line's
comments), and `dkify upgrade --check` reports each rename as drift:

- `.dk/models.yaml` — row keys become lanes; each lane gets a `dkd` column holding the
  provider block dkd used for it in `distributor.yaml` (your own ids move with it);
  `judge` becomes a lane row. A file dkify wrote and you never edited is simply
  replaced by the 3.0 render.
- `.dk/distributor.yaml` — `models:` entries that name a lane move to `.dk/models.yaml`
  (an alias of your own, for an opt-in provider, stays); `routes`, `allocator.rules` and
  `escalation_chain` are renamed. If you set a lane's `dkd` column by hand AND kept a
  different 2.x entry for it here, the entry is left in place and reported, and dkd reads
  `.dk/models.yaml`'s.
- `.dk/config.yaml` — `execution.escalation_chain`.
- `.dk/prices.yaml` — row keys. `.dk/routing.yaml` — candidate, default and reviewer
  aliases.

**When `.dk/distributor/` can't be refreshed.** The migration and the vendored dkd move
together. A dkd older than 3.0 reads `distributor.yaml`'s `models:` and the old names, so
while that dkd stays on disk — the refresh is blocked because `.dk/distributor/` holds a
file the new dkd doesn't carry, or the distributor is off — `distributor.yaml` and
`prices.yaml` keep their pre-3.0 shape, and `upgrade` says why. The block names the files.
Upstream them, or run `dkify upgrade --force`, which copies them to
`.dk/.upgrade-backup/` before removing them. Then `dkify upgrade` finishes the migration.
A stock 2.6.0 project isn't blocked: the files 2.6.0 shipped and 3.0 retired
(`src/dkd/verify/gates.py`, `tests/test_gates.py`) are recognised and removed.

**What it never touches: tasks.md.** Your `[model:sonnet]` and `[model:impl-mid]`
markers keep working — every reader maps them to their lane — so there is nothing to
re-run and no refinement certificate or graph goes stale. New rows should name lanes.

**What changes when a task runs.**

- A row's `[model:<lane>]` is its first attempt's model on **both** paths, with or
  without `.dk/routing.yaml` (routing's candidate rules still apply when it exists). A
  lane the agent can't resolve is an error before anything is dispatched.
- `/dk-allocate` also writes a fallback lane for every row (the sidecar's `fallbacks`),
  and a row may carry `[fallback:<lane>]` itself. A failed task retries there first, then
  one rung up its kind's chain — never down. The engine uses it only with
  `execution.escalate: on`, which `upgrade` leaves `off` in an existing project. Each
  entry is bound to its own row, so a landed (ticked) task keeps the others' lanes.
- A 2.x dkd alias in a marker (`[model:deepseek-flash]`) is ignored by the engine, as it
  was in 2.x, with a warning naming the lane to use; dkd still honours it while its
  registry defines it.
- `implement status` shows each attempt's lane and where it came from (`override`,
  `escalation`, `marker`, `routing`, `default`).

**Flags.** `--model` is replaced on `dkify implement run`, `dkify swarm run` and
`dkify distributor run` (`dkd run`):

| 2.x | 3.0 |
| --- | --- |
| `--model <alias>` | `--force-model <lane>`: every task on that lane, pinned, no escalation; it warns that it overrides the allocation. `--model` still works, with a deprecation warning. |
| — | `--escalate-to <lane>`: stuck tasks retry on that lane instead of their fallback/chain; first attempts untouched |
| — | `--no-escalate`: one attempt per task for this run |

Note one behaviour change for dkd: 2.x `dkd run --model` let a task escalate up the chain
from the forced model; `--force-model` pins it.

### tasks.md markers

```markdown
- [ ] T004 [model:claude-sonnet-impl] Implement the parser — `src/parse.py`   <!-- 2.5.1 alias: now "unknown alias" -->
- [ ] T004 [model:mid] Implement the parser — `src/parse.py`                 <!-- 3.0 lane -->
- [ ] T004 [model:sonnet] Implement the parser — `src/parse.py`              <!-- 2.x name: read as mid -->
- [ ] T004 [model:mid] [fallback:premium] Implement the parser — `src/parse.py` <!-- retry lane -->
- [ ] T005 [kind:code] Update the email template — `src/templates/email.md`  <!-- new: pin the kind -->
- [ ] T006 [kind: code] …      <!-- 3.0: parse error (near miss); 2.5.1 ignored it -->
- [ ] T007 [kind:review] …     <!-- 3.0: rejected; review is the reviewer's route -->
```

Re-run `/dk-allocate` (or `dkify distributor allocate`) after upgrading. Allocation
sidecars written by 2.5.1 (schema v1) are ignored.

## 5. Behaviour changes you will notice

**`AGENTS.md` is the one context file; `CLAUDE.md` is a pointer to it (#299).** dkify
renders the full block into `AGENTS.md` only, and it describes every configured agent —
including Claude's plan-before-edit hook and goose's `/dk-status`, even on a codex
project. `CLAUDE.md` holds just `@AGENTS.md` between dkify's markers: Claude
Code reads `AGENTS.md` by itself only on the Anthropic API from v2.1.277, not on Bedrock,
Vertex or Foundry, not on older versions, and not with a CLAUDE.md-only `/config`.
`.goosehints` gets a copy of the block. Legacy `GEMINI.md` and `QWEN.md` generated
blocks are retired while prose outside them is preserved. `dkify upgrade`
never touches a byte outside the `dk:generated` markers:

| your `CLAUDE.md` | what `upgrade` does |
|---|---|
| the full 2.x block | the block becomes the pointer (a warning if you edited inside it) |
| your notes, with or without dkify's block | notes kept; the pointer block is added or replaces the old one |
| deleted | recreated as the pointer only — it is one dkify-owned line |
| a symlink (e.g. to `AGENTS.md`) | left alone; nothing is written through it |

The same rule holds for every context file dkify manages (`AGENTS.md`, `CLAUDE.md`,
`GEMINI.md`, `QWEN.md`, `.goosehints`): a symlink is never written through. A link to the
real `AGENTS.md` is fine and silent. The 2.x `AGENTS.md -> CLAUDE.md` link is repaired only
when `CLAUDE.md` holds nothing but dkify's block: `AGENTS.md` becomes a real file with the
block and `CLAUDE.md` the pointer. With your notes in `CLAUDE.md` it is left alone, and
`DK028` gives the manual fix. Any other link, or a loop, is reported by `DK028`.

Line endings are kept, and a file with two dkify blocks collapses to one. `dkify doctor`
reports a `CLAUDE.md` that is not the pointer as `DK028`. To render the full block into
`CLAUDE.md` instead, set `dkify config set claude.context_file CLAUDE.md`.

**Hung agents.** A headless agent is stopped when it passes the wall clock
(`execution.timeout_s`, 1800s) or goes idle (`execution.idle_timeout_s`). Its whole process
group is stopped: SIGTERM, then a 5-second grace period, then SIGKILL. The run is recorded
as `timeout`, and the `implement` table says which limit it hit, for example
`timeout (idle): no output, file change or CPU use for 900s`. The work is saved under
`refs/dkify/attempts/`, and `--keep-going` moves on to the next task.

An agent is idle only when, for the whole limit, all of these hold:

- Its output did not grow.
- Nothing changed in its working tree.
- Its process group used less than about 1 second of CPU per 15 seconds. A test suite
  or build running inside a silent tool call keeps it alive.
- For claude, its session log and its subagents' logs did not grow.

A working tree with more than 20,000 entries (after skipping `.git`, `node_modules`,
`.venv` and caches) is too large to watch for writes. The transcript says so once. File
changes are then ignored, and output, CPU use and the transcript decide. So in a tree that
size, an agent that only writes files, with its output and CPU quiet, can be stopped as
idle. That is the accepted risk. When the file walk is the agent's only signal (an
explicit idle limit on a buffered agent whose CPU time cannot be read), the agent is
treated as alive instead, and only the wall clock can stop it.

If `idle_timeout_s` is unset, the idle stop is armed at 900s only for agents that show
they are alive while they work. 900s is above claude's 600s limit for a single Bash call.

- claude: armed from when its session log for this run is first found. If the log is
  never found, for example because the agent uses a different `CLAUDE_CONFIG_DIR`, the
  idle stop never starts, and the transcript says so.
- codex: its streamed JSONL events.

Agents that buffer all their output until they exit (gemini, qwen, cursor, goose) have
no such signal. A silent agent that is working looks exactly like a hung one, so these
agents keep only the wall clock. Stopping legitimate work by mistake is worse than a
slow hang. The run's transcript has an `idle_timeout` event that says whether the idle
stop was armed, and why not. The direct provider runtime (`dkd`) never gets an idle
stop; it has its own per-task wall clock.

Setting `idle_timeout_s` applies it to every agent, buffered ones included. That is the
trade-off: with a buffered agent, a long silent stretch of real work that uses little
CPU (reading, waiting on the model) is stopped too. Pick a limit longer than that
agent's longest quiet stretch.

**Jev shadow logging, and the `OPENROUTER_API_KEY` warning.** Every task runs the `jev`
gate last. In `shadow` mode it logs to `.dk/telemetry/jev/gate.jsonl` and always exits 0.
The first run fetches `typesafe-sdk` through `uv`, and each run calls OpenRouter, which
can add up to the gate's 90-second timeout per task. Without a key, the gate prints
`jev: OPENROUTER_API_KEY not set; failing open`. `dkify check` prints one line:
`WARN env var unset: OPENROUTER_API_KEY (needed by the distributor and Jev)`. With the
distributor off, the line reads `(needed by Jev, jev.mode=shadow) — the gate fails open
without it`. With `jev.mode: off` and the distributor off, it goes away.

**Jev on large tasks.** The gate sends Jev at most 40k chars of diff, cut per file so every
file is still represented. A diff Jev still rejects as too large is retried once at 10k;
if that fails too, the row says `decision: skipped_too_large` (not `error`) and stdout says
the task was not reviewed. `on_error` decides the exit code, as for an outage.

**Jev judges each file, and an unclear extra file no longer holds a task.** The gate
splits the diff into files. Which files the task row lists is decided in code; Jev is
asked, in one call, whether the changes implement the task and how complete they are,
whether each file the task does *not* list serves the task, and whether each file adds a
stub. On 40 DK-OS-v3 tasks this moved the result from 30 `uncertain` / 4 `pass` (with 6
docs tasks never reviewed) to 15 `uncertain` / 25 `pass`, at the same cost per call.

| | before | now |
|---|---|---|
| Questions | `implements`, `only_task`, `placeholder`, `completeness` over the whole diff | `implements`, `completeness`, plus `scope_Fn` per unlisted file and `stub_Fn` per file |
| A file the task does not list, relation unclear (scope 0.30–0.70) | `uncertain` | `pass`, with `notes: ["unlisted, relation unclear: <paths>"]` |
| A file the task does not list, scope < 0.30 | `uncertain` | `uncertain`: `unlisted and not for this task: <paths>` |
| A docs task's `.dk/specs/**` deliverable | filtered out, never reviewed | reviewed when the task row names it |
| `pnpm-lock.yaml`, `yarn.lock`, `go.sum` | `pnpm-lock.yaml` was reviewed | dropped as noise |

**Jev also helps `/dk-analyze` and allocation, and both still work without it.** `dkify
upgrade` adds `.dk/scripts/typesafe/jev_run.py`, a stdlib launcher for two new advisory
commands:

- `/dk-analyze` runs `jev_run.py coverage --feature <f>` first. It saves
  `.dk/specs/<f>/coverage.jev.json`, and the agent reads only the FRs marked `weak` or
  `gap` instead of checking every FR. That costs about $0.008 for 150 rows and 65 FRs.
- `dkd allocate` runs `jev_run.py kinds` for rows with no `[kind:]` marker. It takes
  Jev's kind at confidence 0.8 or higher, and dkd's regex otherwise. It records the source
  (`marker`, `jev` or `regex`) under `kinds` in `tasks.routing.json` and caches the
  answers in `.dk/specs/<f>/kinds.jev.json`. That costs about $0.001.

With `jev.mode: off`, no key, no `uv` or a timeout, each command prints one `jev: …` note
and the old path runs: a manual FR sweep, or the regex kind. The details and measured
accuracy are in `.dk/scripts/typesafe/README.md`.

Rows in `gate.jsonl` gain `notes`, `files` (`{"F1": path, …}`, to read the `scope_Fn` and
`stub_Fn` answers), `listed`, `unlisted`, `questions` and `skipped_questions`; `decision`,
`reasons` and `answers` stay. Anything that read `answers.only_task` or
`answers.placeholder` should read `scope_Fn` and `stub_Fn` instead. For a diff with
hundreds of files, the per-file questions are capped to Jev's 64k-token question budget —
scope questions first, then stubs for the largest code files — and what was dropped is in
`skipped_questions`.

**Routing.** Tasks go to the lane for their kind: setup and test to `fast`, code to
`mid`, refactor to `premium`, docs to `docs`, and review to `judge`. A task that names
an implement or test verb is routed as `code` or `test`, even when every path it
declares is markdown. Allocate never routes below the kind's route, and escalation
only climbs the chain. To see where a task's kind came from, run dkd from its venv:

```bash
.dk/distributor/.venv/bin/dkd route --feature 001-name --explain T012
```

```
T001  (Phase 1 – Setup)
  implementer: flash → deepseek/deepseek-v4.1-flash (provider: openrouter)
    via by_task_kind['setup'] = flash (kind from phase)
```

dkd prints load warnings, such as a leftover `by_phase_label`, on stderr. `dkify check`
doesn't show them yet (#274).

**The ledger: latest record wins.** A task's newest ledger record decides whether it
has landed. `done`, `deferred` and `blocked` count as landed. `interrupted`,
`discarded` and `dependency_unmet` read as pending. A plain run still skips deferred and
blocked tasks, so bring one back explicitly:

```bash
dkify implement run --task T012 --rerun                      # re-attempt a deferred/blocked task
dkify implement recover <run> --discard T012 --reason "…"   # drop retained work; T012 is pending again
```

`--task T` on a deferred or blocked task without `--rerun` exits 2 and names the flag.
On a `done` task, it warns and skips.

**`--keep-going` skips unmet dependencies.** A task whose `[needs:]` dependency did not
land is recorded as `dependency_unmet` instead of running on a HEAD without that code.
The summary lists the skipped tasks, the order to retry them in, and the command to
resume. Without `--keep-going`, the run still stops at the first failure.

**Saved attempts.** Before rolling a failed task back, `dkify implement` commits its work
to `refs/dkify/attempts/<run_id>/<task>`, and dkd uses `refs/dkd/attempts/<run_id>`.
`dkify implement recover <run>` lists them, and `--adopt-commit <task>` cherry-picks one
back. Nothing prunes these refs yet (#333, #296).

**`create-new-feature.sh --no-branch`.** Creating a feature used to ignore a branch it
couldn't reach and write the spec wherever you were. It now stops before writing
anything, with a message that names `--no-branch`. `--no-branch` keeps the spec on the
current branch. `/dk-specify` passes it when asked.

**Also:**

- `dkify implement next` and `begin` with no `--agent` refuse in a project with
  several agents. Rendered `/dk-implement` bodies pass the flag.
- `upgrade --check` exits 1 on any pending change, including a vendored-tree refresh or
  a settings merge, so it works as a CI gate.
- `dkify init` builds `.dk/.venv` (network, capped at 15 minutes). Use `--no-runtime` or
  `DKIFY_SKIP_RUNTIME_SETUP=1` to skip it.
- `dkify init` in a repo that already has a workflow in `.github/workflows/` (any
  `*.yml`/`*.yaml`, not only `ci.yml`) adds no `ci.yml`. It prints one line naming the
  existing workflows. `--github-ci` installs dkify's workflow beside them (#433).
- **Attribution.** `dkify init` sets `attribution: none` when the repo already forbids
  co-author or tool trailers, and prints the file and line where it found the rule. A
  sentence or list item in `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING*` or the PR template has
  to both prohibit something and name co-authors or tool attribution. A ban on one named
  tool, such as `Co-Authored-By: Claude`, is not a conflict. commitlint `never` rules,
  and husky, lefthook or workflow lines that fail when a commit carries `Co-authored-by`
  also count. A check that requires the trailer does not.
  With `none`, the generated Attribution section and `.dk/memory/attribution.md` say to
  follow the repository's own policy. Commits dkify makes use the repository's git identity
  and carry no trailer. `--attribution dkify|none` overrides the check, and `init --force`
  keeps an existing setting (#434).
- `init --interactive` walks the `dkify configure` steps and then packs. Scripts that
  pipe answers into it need new answers. Prefer
  `dkify init … --no-interactive` followed by `dkify configure --non-interactive key=value …`.

## 6. Opting back out

**Turn Jev off**, or make it blocking:

```bash
dkify config set jev.mode off         # no uv, no network, no API call; the gate exits 0
dkify config set jev.mode enforce     # block a confident fail
dkify config set jev.on_error block   # treat "Jev unreachable" as a failure
```

`dkify init <name> --jev off` scaffolds a project with the gate off. `DK_JEV_MODE=off`
overrides the file for one shell. To remove the gate entirely, delete the `jev` row
from `.dk/gates.yaml`.

**Add NVIDIA or OpenAI back.** The 3.0 `distributor.yaml` carries both as commented-out
blocks:

1. Uncomment the provider under `providers:`, and set `NVIDIA_API_KEY` or `OPENAI_API_KEY`
   in your shell or `.env.local`.
2. Point a lane's `dkd` column in `.dk/models.yaml` at it, or add an extra alias under a
   `models:` block in `distributor.yaml` with `provider: nvidia` (or `openai`), a fixed
   `id`, `ctx`, and exactly one `family:<name>` tag. The file has a commented
   `deepseek-pro` example.
3. Add its row to `.dk/prices.yaml`.
4. Name the alias in a route or an escalation chain, for example with
   `dkify config set distributor.escalation_chain.code "[mid, deepseek-pro]"`.

`dkify check` then WARNs if the key is missing. Keep the reviewer's family out of your
implementer routes, or `[FAMLY]` refuses the task. The default judge is `family:openai`,
so an OpenAI implementer needs a different judge. On the direct `openai` provider,
reasoning models reject the `max_tokens` dkd sends (#282). Use the OpenRouter id until
that is fixed.

**Keep your own roster.** An edited `distributor.yaml` is never replaced. If the upgrade
replaced an untouched one and you want the old roster back, restore it from your
pre-upgrade commit (`git checkout <pre-upgrade-commit> -- .dk/distributor.yaml`). Then
make the edits from section 4: add `ctx`, drop `gates:` and `by_phase_label`, and swap
retired ids for ones `dkify distributor drift` accepts.

**Other defaults:** `dkify config set execution.mode interactive`, `dkify config set
distributor.policy.budget_usd_per_run 5`, and `dkify configure` for the rest.

## Known gaps

These are the open issues in the GitHub milestone
[`3.0.0`](https://github.com/data-kinetic/dkify/milestone/3), as of this release:

| issue | gap |
|---|---|
| #335 | `implement run --task T` (without `--keep-going`) and `dkd run <task>` still launch T when its `[needs:]` dependency hasn't landed. |
| #330 | `implement next` and the conductor read tasks.md, not the ledger, so they count deferred tasks as pending. |
| #311 | The engine's worktree landing makes a `dkify: merge` commit; dkd's path is linear. |
| #260 | Task and merge commits from `dkify implement` skip the attribution trailer, and merges use the local git user. |
| #326 | `kept your X; dkify ships an updated one` doesn't say what changed. It also fires after `config set` edits, and on every run. |
| #323 | Small Jev gaps: quoted `"no"`/`"false"` modes are read differently by `dkify check`, the parse note prints twice, and early signals aren't handled. |
| #261 | dkify's own gate can't go green, and the `DK_VENV` the gate sets breaks one of its tests. |
| #248 | Goose on macOS: the config path is fixed (#251), but the error still suggests `config set goose.provider`, which `config set` refuses. |
| #245 | There's no project default for staying on the current branch (`feature_branch: new \| current`), so `dkify auto` can't do it without a flag. `--no-branch` shipped (#339). |
| #243 | `dkify auto` can't run with a human answering clarify questions. |
| #290 | Command-kind tags ignore scope, so plan-activated tags can block edits before their targets exist. |
| #225 | The tag check walks build output and tool caches. |
| #224 | `command` tags can't run in a stack-neutral CI job (exit 127). |
| #332 | The exported `dk.pack.v1` schema says `requires.mcp_servers` is a string list; the validator requires a mapping. |

Related follow-ups tracked in the `3.x backlog` milestone include pruning saved attempt
refs and preserved worktrees (#333, #296), and showing dkd load warnings in
`dkify check` (#274). They also include the ledger's text-ordered timestamps (#329) and
the direct OpenAI `max_tokens` issue (#282).

## 3.0.x: the distributor now runs from the installed dkify

`dkify upgrade` retires the legacy `.dk/distributor/` directory, whether the
feature is enabled or disabled. Distributor code comes from the installed dkify
package; `dkify distributor bootstrap` prepares its shared runtime. Estimates and
`run --dry-run` work before bootstrap.

Unmodified released files are removed. Local edits, added files, old `.venv`
contents and symbolic links are saved under
`.dk/.upgrade-backup/<UTC-stamp>/.dk/distributor/` before removal. Links are saved
as links; their targets are never traversed. Upgrade reports every backup path
and ignores backups in Git. Review these backups before removing them yourself.
If a backup cannot be verified or a source changes during retirement, upgrade
reports the blocked path and keeps the old version pin. Resolve the reported
problem and rerun; prior backups are never overwritten.

The obsolete distributor make registration and exact generated cache-ignore
rules are removed. Custom make targets, other ignore patterns, and the project's
`.dk/distributor.yaml`, prices and model settings are retained. `upgrade --check`
previews retirement and backup filenames without writing files or changing the
Git index.

### Command bodies and local overrides

Core command instructions now live in the installed dkify package. Fresh projects
keep `.dk/commands/reference/` and their Claude, Codex, and Goose surfaces, but no
longer receive `.dk/commands/*.md` copies. Inspect effective instructions with
`dkify commands show dk-plan --source`.

Upgrade removes legacy copies only when their bytes match recorded generated output
or known shipped bytes. Edited and unrecorded copies become
`.dk/overrides/commands/<command>.md`, preserving their exact bytes before any source
is removed. Overrides are project-owned: upgrade renders agent surfaces from them
without rewriting them. Commit these overrides before hosted execution.

If an override and a legacy copy differ, upgrade reports both paths and stops the
command migration, including under `--force`. Reconcile the two copies explicitly
and rerun upgrade. Unknown command names and unsafe paths also require manual
resolution. `--check` previews the same preserved instructions without writing;
`--adopt` writes only manifest bookkeeping and does not complete this migration.
Migration completion is recorded only after required upgrade work succeeds.

## From 3.0.0rc1 to 3.0.0rc3

rc3 changes what your project carries. Take these in order, on a clean tree, one commit
per step so each is reviewable and revertible.

1. **Install rc3, then read the preview.** `uv tool install --force 'dkify==3.0.0rc3'`,
   then `dkify upgrade --check` in the project. It exits 1, names every file it would
   add, update, retire or back up, and writes nothing. Nothing below should surprise you
   after reading it.
2. **Retired agent targets.** If `ai:` lists cursor, gemini, qwen or opencode, upgrade
   rewrites it to the supported subset (a project with none left gets claude) and retires
   that target's generated files. Pristine files are deleted; edited ones are kept and
   listed as "kept local retired-target file". Decide per file whether to keep or delete
   them yourself; upgrade will not.
3. **The version pin.** After `dkify upgrade` succeeds, `config.yaml: version` reads
   `3.0.0rc3` and a wheel install of any other version refuses to run here (DK054) with
   the remedy printed. Runner images and CI must install the pinned version; the
   `install.sh` flow already does. If a required migration is blocked, the pin stays at
   rc1 and upgrade names the blocked path; fix it and rerun.
4. **`.dk/distributor/` goes.** Covered in the 3.0.x section above. Runner images bake
   `~/.dk/runtimes/dkd-<ver>/` or allow one `dkify distributor bootstrap`; estimates and
   `run --dry-run` need neither.
5. **`.dk/commands/*.md` goes.** Also above. Any edit becomes
   `.dk/overrides/commands/<name>.md`; commit it. Hosted (E2B) images must set
   `DK_TRUSTED_COMMANDS_DIGEST` from the release's `commands-digest.txt` or hosted runs of
   wheel bodies are refused; overrides still run.
6. **Prices, models and gates shrink.** `--check` shows the reduction first. After upgrade
   the files hold only your differences under an explicit `layered` or `replacement`
   marker; effective values are unchanged, comments survive, and a packaged gate you had
   deleted reappears as `enabled: false` rather than silently re-enabled. Air-gapped
   runners set `DK_NO_REFRESH=1` so startup never reaches OpenRouter.
7. **Verify.** `dkify upgrade --check` exits 0 and reads "Up to date"; `dkify doctor`
   shows no DK054; `make test` still parses. Then commit.

Compatibility paths kept for the 3.x window and removed in **4.0.0** are listed by
`dkify doctor`. Plan to leave the sibling `.dk-<slug>/` pack layout and `pack add` before
then.

