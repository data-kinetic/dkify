# dkify 3.0.0

> **Prerelease.** `v3.0.0rc3` is the published pilot; `3.0.0rc4` is the next candidate. `v3.0.0rc1` and `v3.0.0rc2` are tags whose release runs did not complete. The stable `v3.0.0` tag has not been cut and still needs the shared certification gate in [release-baseline.md](release-baseline.md). The latest stable release is 2.6.0.

Built from main at `2297b56` (#339): 95 commits since v2.5.1, #166 through #339. The
default distributor roster, the routing rules, the gate configuration and the vendored
dkd tree have all changed shape, so this is a major release. Upgrade steps, before and
after config examples and opt-outs are in
[Upgrading to 3.0](user-guide/upgrading-to-3.0.md).

## Since 3.0.0rc4

Merged after the `v3.0.0rc4` tag. The version is not bumped here; the next release declares
it. Entries are appended, one per stage of spec 030.

- **`/dk-plane`: a stage is one work item, and dkify never writes Done (DKOSPLAT-60).**
  Each stage in a feature's `stage-status.md` is now one Plane work item, `F · Stage <n> —
  <title>`, parented to the feature's epic and keyed by `stage:F/<n>`, with the stage's
  tasks parented to it. A second push changes nothing. Stages were previously mapped to
  cycles, and a synthetic cycle was generated for every feature; that cycle is gone, and
  `plane.cycles` in `.dk/config.yaml` now emits only the cycles you declare.
  - A merged stage or a ticked task moves to the project's Verifying state, or gets the
    `dk:verifying` label when the project has none. Any write whose state falls in Plane's
    completed group (resolved by group, falling back to the name) is refused before the
    request with `DoneStateRefused`, and `push --dry-run` fails on a manifest that asks
    for Done. Only the validator moves work to Done.
  - `plane-cli link stage:F/<n> <PROJECT>-<seq>` adopts a hand-made item instead of
    creating a duplicate. `plane-cli ref` prints an item's `<PROJECT>-<seq>` from the API,
    and with `--subject` the `[<PROJECT>-<seq>] <subject>` PR title. `plane-cli reconcile
    --merged <item>` moves a merged item to Verifying and drops `dk:in-flight`.
    `--stage-items link-only` (config `plane.stage_items`) creates no stage item and no
    epic; a push refuses (exit 7, nothing written) while one is unlinked, and names the
    `link` command to run. `plane-cli` reads `plane.stage_items` and `plane.task_items`
    from `.dk/config.yaml` itself; the flags only override. `link specs/F/ <PROJECT>-<seq>` adopts the
    feature's epic the same way, and several stages may be linked to one item, which is
    then planned once and is Verifying only when every stage on it is closed.
    `--task-items none` (config `plane.task_items`) gives tasks no work items; each
    stage item carries their progress.
  - An item already in Done stays there: `push` and `reconcile --merged` leave its state
    and labels alone and report it as validator-owned. A Cancelled item is left alone
    the same way.
  - `dkify upgrade` migrates `plane.stage_maps_to: cycle` to `work_item` and says so. Any
    other value is left alone with a warning. `plane-cli doctor --stage-maps-to <value>`
    reports anything but `work_item` as an error. Existing `plane:` blocks gain
    `stage_items`, `task_items`, a `verifying` label and a `verifying` state mapping.
  - Until stage evidence lands (DKOSPLAT-77), closure is read from the ✅ mark and the
    report says `closure_source: mark`. Without `dkify` on `PATH`, stages are read from
    the headings and tasks are not parented; the report says that too.

## 3.0.0rc4

A maintenance candidate on top of rc3. There is nothing to migrate: `dkify upgrade` only moves the pin.

- **ARC server no longer loses SIGTERM (#485, #489).** `dkify.execution serve` could very
  rarely ignore SIGTERM and never exit. That happened when the signal landed while Python
  was running a weakref callback, which swallowed the handler's exception. Under heavy CPU
  load it hit 2 runs in 100. A supervisor then fell back to SIGKILL, and the execution store
  was not closed. The handler now only sets an event, and a waiter thread shuts the server
  down: 0 hangs in 300 runs under the same load. The problem was present since rc2.
- **`dkify distributor sync-models` works (#472).** It had passed dkd a command dkd never
  had (`list-models`) since v1.0, so every real call failed. It now calls `dkd route
  --list-models`.
- **Groundwork for app harnesses (#486).** A command registry now decides who owns a command
  ID, and the `app_harness` model, validator and exported `dk.app-harness.v1` schemas are in
  place. Nothing user-visible changes yet; rendering app harnesses arrives with the rest of
  spec 015 in 3.1.
- **Release pipeline.** The release run now builds once and tests the exact wheel across six
  shards, in about 13 minutes instead of 65 (#482, already in rc3's tagged commit).

## 3.0.0rc3: the hygiene batch

rc3 is what rc1 consumers upgrade into. (`v3.0.0rc2` carried the same code, but its release run failed on install-mode-dependent tests; tags are never moved, so the release is rc3.) It changes what a project carries and what
`dkify upgrade` writes, deletes and migrates; the steps a live rc1 project takes are in
[Upgrading to 3.0, "From 3.0.0rc1 to 3.0.0rc3"](user-guide/upgrading-to-3.0.md#from-300rc1-to-300rc3).

- **Three supported agent families: Claude, Codex and Goose.** Cursor, Gemini, Qwen and
  OpenCode are no longer rendered or offered by `init`, `configure` or `--ai`. Remote MCP
  (`dkify auth mcp`) keeps Claude Code and Claude Desktop as separate targets plus Codex
  and Goose. Upgrade migrates a project configured for a retired target to the supported
  set and retires that target's generated surfaces, subject to the preservation rule below.
- **Retirement never silently replaces user work.** A file dkify retires is deleted only
  when its bytes match something dkify is known to have shipped (manifest hash, retired
  release hash or known pristine hash). An edited copy is backed up under
  `.dk/.upgrade-backup/<UTC-stamp>/` or, for a command body, preserved as an override, and
  is reported by name. `upgrade --check` previews every retirement and writes nothing.
- **`config.yaml: version` is enforced (DK054).** A wheel install refuses to run a project
  pinned to a different dkify version, prints the remedy (`uvx dkify@<pin>` or
  `dkify upgrade`) and never echoes private arguments. `upgrade`, `doctor` and `--help`
  stay reachable so the pin can be repaired; an editable install warns and continues.
  Upgrade moves the pin only after every required migration succeeds; a blocked
  migration keeps the old pin.
- **dkd runs from the installed wheel.** `.dk/distributor/` leaves the project. The
  runtime lives once per machine under `~/.dk/runtimes/dkd-<ver>/` with locking, atomic
  publication and an immutable generation per version. `dkify distributor bootstrap`
  builds it; estimates and `run --dry-run` need no bootstrap.
- **Command bodies live in the wheel.** `.dk/commands/*.md` is no longer written. Edited
  legacy copies become `.dk/overrides/commands/<name>.md`, which upgrade renders from and
  never rewrites. `dkify commands show <name> --source` names the body in use. Hosted
  workers run a wheel body only when the installed commands digest equals the trusted
  digest baked into the runner image (`DK_TRUSTED_COMMANDS_DIGEST`); a missing digest
  refuses rather than trusts.
- **Prices, models and gates are sparse overrides.** Packaged defaults ship in the wheel
  and a project keeps only its differences, marked explicitly as layered or replacement.
  Upgrade migrates full copies and proves the effective configuration is identical before
  and after; a packaged gate the project had deleted comes back as `enabled: false`.
  Comments survive the rewrite.
- **Bounded OpenRouter catalogue refresh.** Startup refreshes metadata and prices for the
  models a project already configures, never chooses new model IDs, and publishes one
  identity-bound snapshot atomically. `--no-refresh` or `DK_NO_REFRESH=1` makes zero
  network calls; explicit commands such as `distributor sync-models` keep theirs. See
  [openrouter-refresh.md](config/openrouter-refresh.md).
- **Init, upgrade and doctor are tables.** Each is a list of steps or checks; a failing
  doctor check is reported and the rest still run. Output is escaped consistently, and
  seven compatibility paths are formally registered with a **4.0.0** removal date
  (`dkify doctor` lists them): the mesh bold-key reader, `linear:` config,
  `plane.spawn_cmd`, the legacy refinement digest, pre-3.0 lane aliases, the sibling
  `.dk-<slug>/` pack layout and `pack add`.
- **Smaller projects.** A fresh dev scaffold is 100 files with the distributor on and 97
  off (from 273 and 142); an upgraded rc1 project drops from 402 to 146.
- **Test-suite speed, honestly.** The batch asked for a 40% reduction in suite time from
  a cached pristine scaffold; the measured gain was 3.9% (552.75s to 531.05s). Correctness
  was kept and the target was explicitly not met. Further work is separate.
- **Not in rc3.** Specs 009 (config authority), 010 (runtime split), 011 (identity and
  attribution) and 012 (one routing decision) remain research kits, not implemented work.

## Breaking changes

- **One model-lane vocabulary; markers are honoured; `--model` becomes `--force-model`
  (#414).** Models are named by lane — `fast`, `docs`, `mid`, `premium`, and `judge` for
  dkd's reviewer — mapped once per backend in `.dk/models.yaml` (a column per agent CLI,
  and a `dkd` column that is dkd's registry; `distributor.yaml` no longer has a `models:`
  block). The vocabulary lives in `dkd/lanes.py`, the one standard-library file the engine
  and the vendored dkd both read. A row's `[model:<lane>]` is its first model on the
  engine and on dkd, with or without `.dk/routing.yaml`; an unresolvable lane is an error
  before dispatch. `/dk-allocate` writes a per-row fallback lane, which escalation uses
  before the kind's chain (one rung, never down). `--force-model` pins every task and
  warns that it overrides the allocation, `--escalate-to` sends stuck tasks to one lane,
  `--no-escalate` gives one attempt; `--model` is a deprecated `--force-model`. The run
  records the lane and its source. `dkify upgrade` renames every 2.x name (`sonnet`→`mid`,
  `opus`→`premium`, `flash`→`fast`, `impl-mid`→`mid`, `impl-premium`→`premium`,
  `docs-cheap`→`docs`, `bulk-mechanical`→`fast`) in config, never in tasks.md, whose
  old markers keep resolving. See
  [Upgrading](user-guide/upgrading-to-3.0.md#one-model-lane-vocabulary).
- **The default roster is OpenRouter-only (#270).** The scaffold `distributor.yaml`
  declares one provider, `openrouter`, and five aliases: `flash`, `sonnet`, `opus`, `docs`
  and `judge`. NVIDIA and OpenAI are commented-out, opt-in blocks that no route or
  chain names. Every 2.5.1 alias is gone (`deepseek-flash`, `claude-sonnet-impl`,
  `gpt-codex-reviewer` and the rest). A `[model:<old alias>]` marker in a tasks.md
  fails with `unknown alias` once the new file is in place. `routes.planner` is no
  longer in the default file, so `--plan-first` uses the heuristic allocator until you
  name a planner alias. `policy.budget_usd_per_run` goes from 5.00 to 15.00. `dkify
  check` now WARNs only for the keys of providers that a model alias uses, and reports
  the others as `INFO … optional, not configured`.
- **`routes.by_phase_label` is removed (#278).** It was unreachable: every task has
  a kind, and every kind has a `by_task_kind` route. A file that still sets it loads,
  ignores it, and warns on stderr.
- **distributor.yaml `gates:` no longer runs (#286).** dkd runs `.dk/gates.yaml`
  through the dkify gate engine, the same way `dkify implement` and swarm do. A
  `gates:` block in distributor.yaml is ignored with a load warning, and `dkify
  upgrade` also warns while one remains. An invalid gates.yaml makes dkd exit 2 before
  it spends anything.
- **Task kind comes from markers first, and malformed markers are errors (#278,
  #337).** The order is `[kind:x]`; `[docs]` / `[intent:verify]`; a `Setup` phase heading
  (an en dash now counts, as in `Phase 1 – Setup`); declared paths; an anchored leading
  verb; then `code`. `[kind:review]` is rejected, since review is the reviewer's
  route. A near miss such as `[kind: code]` or `[Kind:code]` is now a parse error; before,
  it was ignored without a warning. An implement or test verb now beats an
  all-markdown path list. "Implement `src/templates/email.md` renderer" is `code`,
  where 2.5.1 sent it to the docs model (#337). `dkd route --explain` shows where each
  kind came from.
- **Allocate and escalation follow the kind (#278).** When no allocator rule matches,
  allocate falls back to `by_task_kind[kind]`, not `routes.default`. The sidecar moves
  to schema v2, and v1 sidecars are ignored. An escalation retry only uses chain
  entries after the alias that failed. A task pinned off its kind's chain does not
  escalate, and dkd says why.
- **Every model alias needs `ctx` (#284).** A model entry without a positive integer
  `ctx` fails to load. The error names the file and the line to add. dkd now checks the
  prompt size in tokens before it makes a call.
- **The Jev gate is on by default, in shadow mode (#322).** New projects, and upgraded
  projects whose `.dk/gates.yaml` is untouched, gain a last gate: `python3
  .dk/scripts/typesafe/jev_gate.py`. With `jev.mode: shadow`, each task's diff is sent
  to TypeSafe Jev through OpenRouter, and the verdict is logged to
  `.dk/telemetry/jev/gate.jsonl`. It never blocks. This adds network use: `uv run
  --script` fetches `typesafe-sdk` from PyPI on first use, and each gate run calls
  OpenRouter. It fails open. A missing `uv`, a missing `OPENROUTER_API_KEY`, or an
  unreachable Jev all exit 0 unless `jev.on_error: block`. The launcher has an 80-second
  deadline, inside the gate's 90-second timeout. `jev.mode: off` makes no call at all.
- **New config blocks: `jev:` and `execution:` (#229, #322, #327).** `init` writes both,
  and `upgrade` backfills any missing keys without touching comments or key order.
  `execution.mode` is `headless` (the default) or `interactive`.
- **Config files are typed (#202, #205–#210, #239).** `.dk/config.yaml`,
  `gates.yaml`, `distributor.yaml` and the other `.dk` files are checked against a
  schema. A key dkify does not declare fails `dkify config validate`, fails
  `dkify config get` for every key in that file, and is a `DK006` FAIL in `dkify doctor`.
  Upgrade removes the two dead keys, `distributor.gates_path` and
  `distributor.last_bootstrapped` (#207).
- **`init --interactive` asks more questions, in a new order (#327, #328).** It runs
  the same steps as the new `dkify configure`: agents and profile, execution mode,
  reviewer, gate preset, distributor, Jev, mesh, Plane, telemetry, GitHub CI, then
  packs. A bad answer re-prompts instead of exiting. Scripts that pipe answers into it
  must be updated. A blank packs answer means none (#328).
- **`init` builds `.dk/.venv`, and `dkify check` needs it (#286).** `init` runs
  `setup-runtime.sh` by default (network, 15-minute cap, never fatal; `--no-runtime` or
  `DKIFY_SKIP_RUNTIME_SETUP` skips it). `dkify check` FAILs while the default
  ruff/mypy/pytest gates resolve their tools through a `.dk/.venv` that doesn't exist.
- **The vendored dkd tree is reshaped (#286, #284, #294, #278).**
  `.dk/distributor/src/dkd/verify/gates.py` and `tests/test_gates.py` are retired. Upgrade
  deletes them only when they are unmodified; an edited copy blocks the refresh. New
  modules: `dkd/errors.py`, `dkd/retry.py`, `dkd/envscrub.py` and
  `dkd/providers/preferences.py`. The refresh overwrites every file the template ships,
  so local edits to vendored dkd files are lost. Any other file in the tree that the
  template doesn't carry blocks the refresh. `dkify distributor run` warns when the
  vendored `src/` differs from the dkd this dkify ships (#338).

## Routing and the distributor

- OpenRouter host preferences: requests carry `provider: {quantizations: [fp8, fp16,
  bf16, fp32, unknown], require_parameters: false, allow_fallbacks: true}`, so fp4 hosts
  are excluded. You can set this per provider and per model with `provider_preferences`
  (#278).
- Thinking on OpenRouter: reasoning tokens are recorded separately, streamed
  `reasoning_details` are passed back on tool turns, and `reasoning_effort` can be set
  per alias (#284). Gemini's thought signature is kept when echoed back (#317).
- Errors keep their HTTP status and message, redacted. Same-model retry covers 429,
  408, 409, 5xx and network errors, and honours `Retry-After`. The `policy.retry.on:`
  key was always read as empty, because YAML parses `on` as `True`; it now works.
  `model_error`, `timeout`, `stuck_loop` and `turn_halt` escalate. A missing key or a
  401/402/403 becomes `config_error` / `auth_error` and does not escalate (#284, #317).
- `--plan-first` runs the LLM planner again. A broken line had made it fall back to the
  heuristic allocator every time (#284).
- `dkd report` prices runs from `.dk/prices.yaml`, and telemetry records a cost (#284).
  `dkify distributor drift` checks configured ids and prices against the live
  OpenRouter catalogue (#176).
- `dkify distributor status`/`check` and `dkify doctor` resolve keys the way dkd does:
  a key set in the environment wins, even when empty; otherwise `.env.local` (#284).
- The wrapper forwards every `dkd run` flag, and `--parallel` now reaches dkd. `--model`
  applies to every task in a walk, and `--estimate` honours it (#286).
- The judge uses strict structured outputs on OpenRouter. A malformed verdict is a
  reviewer contract error, retried once, and the raw reply is saved to
  `.dk/runs/<review-rid>/reviewer-response.txt` (#293). The judge sees gate results,
  acceptance criteria and the implementer's evidence (#305, #317).
- `[intent:verify]` tasks can pass through dkd (#314).
- The implementer's grep skips `.dk/telemetry/`, `.dk/runs/`, `.git/`, venvs and caches.
  Grep lines are capped at 300 characters, and every tool result at 20k characters
  (#314). A max-turns halt is `turn_halt`, not `budget_halt`, and it escalates (#314,
  #317).
- Parallel escalation keeps good work. Each attempt starts clean, and its work is
  saved to `refs/dkd/attempts/<run_id>`. Merge-back is a rebase plus fast-forward, with
  no merge commits. Bookkeeping survives a crash or Ctrl-C (#305). An in-place run
  commits the blockers it recorded (#308). Concurrent `git worktree` admin is
  serialised (#315).
- A second Ctrl-C no longer breaks wave bookkeeping or strands worktrees. Orphaned
  task worktrees are swept at walk start, and ones with changes are kept (#324, fixes
  #312).
- Engine import paths no longer leak into gates, hooks or agent shells. The agent's
  shell refuses global installs, interpreter changes and `sudo` (#294).
- A vendored dkd older than the engine prints a one-line error naming `dkify
  upgrade`, instead of raising `KeyError` (#338).
- `dkd allocate` labels a kind-route fallback "by kind" and no longer counts it as a
  write (#337).

## Implement, swarm and auto

- **A task's latest ledger record decides (#331).** A task has landed only if its
  newest record is `done`, `deferred` or `blocked`. `implement run --task T --rerun`
  re-attempts a deferred or blocked task. `implement recover <run> --discard T
  [--reason …]` records `discarded`, so the task reads as pending again.
- **A rollback saves the attempt first (#334).** Failed work is committed to
  `refs/dkify/attempts/<run_id>/<task>` before the tree is reset. `recover` lists it,
  and `--adopt-commit <task>` cherry-picks it back.
- **`--keep-going` skips a task whose `[needs:]` dependency did not land (#336).** The
  skip is recorded as `dependency_unmet`, and the summary prints the retry order and
  the resume command.
- `blockers.md` uses git's union merge driver (via `.gitattributes`), so parallel
  appends no longer conflict. `recover --adopt-commit` accepts a task id (#318).
- Gate commands see `DK_TASK_ID`, `DK_FEATURE`, `DK_PRE_SHA` and `DK_RUN_ID` (#264).
  Worktree gates test the worktree's code (#286).
- Interactive execution: `execution.mode: interactive` and `dkify implement next |
  begin | verify | abandon | advise` (#229). A retried verify is no longer blocked by
  dkify's own runs log (#237). The ledger records the agent that ran the task (#238),
  and the reviewer runs for real (#249).
- `dkify auto adopt <run> --feature <dir> --reason <text>` lets an interrupted run take
  over the feature it created (#265).
- Held rows: `⏸` deferred and `⛔` blocked rows are parsed and never scheduled.
  Refinement certificates and the graph fingerprint ignore ticks, glyphs and routing
  markers, so allocating or ticking no longer stales them. `dk.findings.v1` findings can
  block but never approve (#303).
- Declared outputs are read from the declaration clause only, and a trailing slash
  declares a directory (#226). Every success status counts as success, and a swarm
  wave actually runs in parallel (#228).
- A `change` row that touched at least one of its declared outputs lands on green gates;
  the outputs it left unchanged are recorded as `untouched_declared` and shown as a
  warning by `implement run`, `implement status` and dkd. A row that touched none of them
  is still rejected (#435).
- `/dk-nudge`, a scheduled watchdog command, is in the `dev` profile (#226).

## Configuration

- `dkify config get | set | validate | explain`, with provenance down to file and line
  (#206). `config set` keeps comments and unrelated lines (#257).
- File-qualified keys reach `.dk/gates.yaml` (`gates.reviewer.*`, `gates.preset`) and
  distributor.yaml (`distributor.routing.mode`, `distributor.policy.*`,
  `distributor.routes.by_task_kind.<kind>`, `distributor.escalation_chain.<kind>`)
  (#325).
- `dkify configure`: `--list [--json]` shows every option with its value, source,
  allowed values and the command that changes it. The bare command walks each option.
  `--non-interactive key=value …` applies all or nothing (#327). Every config.yaml
  writer, including upgrade, keeps comments (#327, fixes #321 and #255).
- `config set <key> off` works for `jev.mode` and `mesh.mode` (#322). The `mesh.mode`
  schema accepts `on-local`, `on-git`, `on-sqlite` and `on-gh-*` (#327). `mesh.api_base`,
  `mesh.org_id` and `goose` are declared (#239).
- `doctor` checks: `DK006` (a config value that does not resolve), `DK007` (a configured
  agent's provider credential), `DK048` (a venv behind its pyproject), `DK049` (a
  machine-local file tracked by git, #452) and `DK050`–`DK053` (session names) (#175,
  #185, #206).
- `.dk/extensions.yml` is retired: nothing ever read it. `tags.yaml` `applies_to` is
  now enforced (#207). `upgrade` rewrites retired dotted command spellings in
  `auto.yaml` (#210).

## Upgrade and scaffold

- `dkify upgrade` refreshes `.dk/distributor.yaml`, `.dk/prices.yaml`,
  `.dk/models.yaml` and `.dk/gates.yaml` only if nobody has edited them, and only if
  their bytes match a version dkify recorded as shipped. Any other seed is kept, with
  `kept your <file>; dkify ships an updated one`. A 2.5.1 `models.yaml` falls in this
  group, and only its missing `bulk-mechanical` band is appended (#176, #270, #322).
- `upgrade --check` exits non-zero when a vendored tree or a settings merge is pending
  (#298).
- Session hooks reach existing projects and share matchers correctly; a hook wired
  twice is deduplicated (#193, #194, #306). The goose extras are manifest-tracked
  (#213).
- `create-new-feature.sh` numbers features in base 10 past 007 (#289). It stops before
  writing anything if the feature branch can't be reached, and `--no-branch` keeps the
  current branch (#339).
- `.gitignore` gains `.goose/slash-commands.yaml`, `.claude/scheduled_tasks.lock` and
  `*.egg-info/` (#176, #286, #306). A project that committed `.goose/slash-commands.yaml`
  before the rule has it untracked by `upgrade` (`git rm --cached`; the file stays on
  disk, `--check` reports `would untrack`), and `doctor` reports it as `DK049` (#452).
- Headless `goose run` gets `--max-turns` and `--max-tool-repetitions` from
  `execution.goose.max_turns` (default 100) and `execution.goose.max_tool_repetitions`
  (default 5). goose declared the turn cap but never received it (#453). A pre-3.0
  `goose.max_turns` is honoured with a deprecation warning, and `upgrade` moves it there.

## Install, sessions and attribution

- `install.sh` has a dev channel: with no `DKIFY_MANIFEST`, it builds `DKIFY_REF`
  (default `main`, or a tag or full commit sha) and stamps it. It requires `uv`, and
  warns when `PATH` resolves to a different `dkify` (#173, #232, #240).
- Agent session naming, `~/.dk/namespace.yaml` and `dkify namespace` (#185, #186).
- `.dk/memory/attribution.md` is read: commits dkify makes use its identity and
  trailer, and the rule is written inline into every agent's context file (#220–#222).
- `attribution: dkify | none` in `.dk/config.yaml`. `init` picks `none` when the repo
  already forbids co-author or tool trailers, and `--attribution` overrides it. `upgrade`
  backfills `dkify` and never flips the value (#434).
- `init` adds no `ci.yml` to a repo that already has any GitHub workflow, unless
  `--github-ci` is passed (#433).

## Other fixes

- `--json` output is never styled, even under `FORCE_COLOR` (#227).
- Goose's config is read from `~/.config/goose` on macOS (#251).
- Telemetry repo identity ignores the reader's `insteadOf` rewrites (#214).
- Fleet recognises a squash-merged branch as merged (#215).
- The ARC file-size limit no longer truncates the shared bytecode cache (#204).
- Command kinds classify the same in dashed or dotted spelling (#178). The executor
  admits commands by their `headless:` frontmatter (#217). The plan-before-edit hook is
  judged per feature (#219).
- Build stamping ignores tool caches, and `stamp-build.py` checks its Python version
  before it runs (#174, #175).
- Schemas: `dk.run.v2` and `dk.plugin.registration.v1` are defined (#182, #192). The
  run outcomes `config_error`, `auth_error`, `discarded` and `dependency_unmet` are
  added locally. The frozen fleet-sync wire enum is unchanged (#284, #331, #336).

## Release and adoption

`v3.0.0rc1` and `v3.0.0rc2` were tagged but their release runs did not complete;
`3.0.0rc3` is the next candidate. Releases are now tested, then tagged: `release.yml` is
dispatched on the merged commit first, and a tag push refuses any tag that does not match
`pyproject.toml` or that names a commit no successful dispatched run has tested. It then
builds the wheel and source archive, runs the suite in parallel against the exact
installed wheel, and for an `rc` tag publishes a GitHub prerelease. Pull requests run the
same wheel-mode suite, sharded. The procedure is in
[release-baseline.md, "Cutting a release"](release-baseline.md#cutting-a-release-test-then-tag). The stable
`v3.0.0` tag additionally needs the shared certification in
[release-baseline.md](release-baseline.md). The open issues in the `3.0.0` milestone are listed under
[Known gaps](user-guide/upgrading-to-3.0.md#known-gaps).
