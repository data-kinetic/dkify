# Changelog

One section per version tag (`scripts/bump_version.py`). Newest first.

## 3.27.0 (2026-12-26)

- **OMP is the default agent.** The packaged `agents` is now `["omp", "claude", "codex"]`, and every OMP lane ships an
  OpenRouter model, so a workflow lane runs on OMP by default. A project that sets `agents` keeps its own list. Claude
  Code, Codex and Antigravity stay supported. See
  [UPGRADING.md](UPGRADING.md#omp-is-the-default-agent).
- **OMP reads its own skill text beside another agent.** `sync` renders `.omp/skills/`, which OMP takes before
  `.claude/skills` and `.agents/skills`; before, OMP followed Claude's or Codex's dispatch instructions.

## 3.26.2 (2026-12-23)

- **Public open-source release and standalone publishing.** `publish-dkify` gained `sync_mode=1` to append a snapshot commit onto the clean orphan public `main`, fetching the public parent before `git commit-tree`. Standalone CI pins its actions and uses the repository's uv pin, and the dkify package is published under MIT/MIT-0 with a clean public history.

## 3.26.1 (2026-12-14)

- **Standalone CI parity for `data-kinetic/dkify`.** Guarded monorepo-coupled tests (`test_ci_workflow.py`,
  `test_publish_workflow.py`, `test_hub_app_toml.py`, `test_log_contract.py`, `test_schema_copies.py`,
  `test_tenant_registry.py`, `test_registry_render.py`, `test_registry_render_cli.py`, `test_app_pin_cli.py`,
  `test_app_contract.py`, `test_ci_ladder.py`, `test_workflow.py`, `test_telemetry_cli.py`, and
  `test_intent_cli.py`) so tests requiring `data-kinetic/dk` monorepo root files skip cleanly in standalone
  `data-kinetic/dkify` checkouts while continuing to run in full inside the monorepo.

## 3.26.0 (2026-12-13)

- **Open-source readiness under `MIT AND MIT-0`.** Switched dkify-owned code, documentation, and the vendored
  `dkav3` schema/conformance corpus from Apache-2.0 to the **MIT License** (`LICENSE` byte-identical to
  `LICENSES/MIT.txt`), keeping **MIT-0** (`LICENSES/MIT-0.txt`) on the exact reviewed scaffold paths in
  `REUSE.toml`. Updated `pyproject.toml`, `NOTICE`, `LICENSING.md`, `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`,
  `README.md`, `docs/`, and `containers/dkify/Dockerfile`. Pruned internal `.dk/` specs, numbered intents, plans, and
  grounding notes, scrubbed internal hostnames/IPs/paths from test fixtures and `.github/runners/`, added an automated
  OSS hygiene regression guard (`tests/unit/test_oss_hygiene.py`), and documented the clean squashed public initial
  commit procedure in `PUBLISHING.md`.
- **Faster CLI, batched `dkify preflight`, and cross-agent DX across Claude Code, Codex, OMP, and Antigravity.**
  `cli.py` now lazy-loads only the invoked command module (`build_parser(only=...)`), trimming CLI startup overhead
  across hooks and interactive invocations; added `dkify [--json] preflight [--write] [--no-check]` to batch intent
  status, sweep, and `dkify check` in one call; added `--write-board` and `--exit-zero` to `dkify intent sweep`;
  enhanced `intent.budget` violations with the top-3 heaviest sections and a fitting appetite suggestion; and allowed
  `[kind:ops]` and `docs/`/`.dk/` evidence rows to skip `TASK-NO-TEST` lint in `graph.py` and `taskrun.py`. Propagated
  these updates to `AGENTS.md` (`agents-block.md`), `dk-auto`, `dk-build`, `dk-intents`, `dk-tasks`, `dk-analyze`,
  Codex read-only allow rules (`codex-dkify.rules` now allows `intent check` and `intent budget` while keeping mutating
  `preflight` prompted), and Antigravity rules (`agy-dkify.rules.md`).
- **Security and isolation fixes.** Removed the shared `dk-platform` namespace from tenant `AppProject` destinations
  so tenant ArgoCD projects cannot target platform secrets or workloads (`#1333`); added reserved database/role name
  checks (`postgres`, `template0`, `template1`, `streaming_replica`, `app`) and cross-tenant DB/role uniqueness guards
  per cluster in `tenant_db.py` (`#1334`); and guarded `publish-dkify.yml` with a `git merge-base --is-ancestor` check
  against `origin/main` so unmerged commits cannot be published (`#596`).
- **Worktree-safe `intent sweep` and symlink preservation.** `intent_sweep.py` and `intent.py` now write through
  symlinks (`_write_through()`) instead of replacing them with detached files; inside linked git worktrees,
  `dkify intent sweep` auto-scopes writes to the worktree's own intent(s) unless `--all` is passed (with `--only <NNN>`
  for explicit targeting), and `land.sweep_after_landing()` scopes to the landed feature's intent without creating an
  untracked `STATUS.md` in linked worktrees.
- **Feedback and reliability fixes.** Single-file `tag-gate` skips repo-wide `grep` rules with `must = "present"` so
  per-edit hooks stop false-positiving on rules like `IDMPT`; `check.leg_harness()` now includes each failing check's
  `message`/`detail`; `github-ci.yml` triggers on `merge_group` in addition to `pull_request` and `push`;
  `feature new --brief` reuses the current branch when already on the matching `<NNN>-slug` branch with no spec dir
  yet; `intent split` (`needs_split()`) flags appetites outside the allowed tiers (e.g., `"four stages"`);
  `task verify` auto-includes modified companion lockfiles (`uv.lock`, `pnpm-lock.yaml`, etc.) when a task edits a
  declared package manifest; `scaffold.seed_ci()` refuses to pin a local or non-`data-kinetic/dkify` `_build.json` SHA
  into `DKIFY_COMMIT` and falls back to the packaged pin with a warning; `onboard` normalizes `created` to a boolean
  and adds `-H "X-DK-Org: $DK_ORG_ID"` to `re_read()` (`#742`); `dkify auth` prints a hint pointing to
  `dkify api connect|status|clear` (`#382`); and `test_upgrade_receipts.py` flips `root-mode` deterministically
  regardless of runner umask (`#995`).

## 3.25.0 (2026-11-25)

- **The nudge stops quoting itself, `[intent:verify]` rows get no worker, a lane keeps its evidence, and a landing's
  timeout says what the queue is doing.** A hook telemetry incident and the stop hook's own blocks are no longer
  "unexplained" evidence, and a plan-gate block still is (#894); a runnable row's `intent` reaches the packet with a
  rule that a `verify` row is a person's, so the advice is never `task verify` on one (#883); `swarm prepare` refuses
  to put an `[intent:verify]` row in a worker wave and names it as hand-acceptance (#940); a fresh lane is seeded with
  the lead's run records, and the mirror starts past them, so evidence from before the wave travels with the lane
  (#942); `land pr`'s timeout reports the PR's `mergeStateStatus`, the merge-group run and that a replay is not a
  merge (#973); `intent sweep --github` derives `complete` for an intent whose work landed as pull requests, and says
  so when it cannot read them (#989); and `check --trace` accepts a feature-qualified citation (`005 FR-015`) and
  prefers it over a bare id, while a plugin gate's `DK_CHANGED_FILES` is passed to that child instead of set in
  `os.environ` (#747).
- **One identity for an intent and its feature, and an allocator that sees every worktree.** `feature new --brief`
  carries the brief's own number when that number is free, so an intent 026 no longer creates feature 024 (#975, #988);
  a branch whose name merely contains a number — `docs/062-log-contract` — no longer holds 062 forever (#986); a
  sibling worktree's uncommitted intent owns its number, so `intent create` cannot reallocate it (#976); and a
  project-owned `dk-` alias is accepted under the same `[marketplace] dk_names = true` the `dk-` name already honoured
  (#951).
- **A proven-landed row is reconciled, and two parallel verifies stop colliding.** `dkify task tick <T>` ticks a row
  whose latest attempt records a done or merged commit that the default branch contains, and refuses anything less —
  the verb the closeout routine's `landed-but-unticked` finding names (#941). `tasks.md` joins the union-merge set, so
  two lanes ticking their own rows merge instead of conflicting, and a feature's `memory/build.json` is machine-local
  bookkeeping that a task never commits (#936).
- **A landing refuses before it pushes, and an OMP session is attributed to OMP.** `land pr` renders the review body
  before any push, so a repository without `.github/pull_request_template.md` is stopped with nothing moved (#987); and
  `detect_agent` prefers OMP's own variables over `CLAUDECODE`, which a wrapper or an inherited shell can carry into
  an OMP session (#974).
- **Six reports that could not be believed, from a replayed gate to an unpinned action.** `platform-compat.yml` pins
  every action by SHA, reads `.github/dkify-tools.json` before `.github/dkify.pin`, and waits on the boot process so its
  exit is evidence rather than a timeout (#859); `app check` says when the packaged schema is not the tag the app pins
  (#871); a passing gate whose output says `FULL TURBO` warns that it replayed a cache instead of running (#877);
  `doctor` refuses a bare omp lane model, which omp answers from the agent's own account — the `gpt-5.5` refusal
  (#742); `stage-evidence.sh` reads runs through the REST route, which every `gh` has (#886); and `task begin` inside a
  swarm lane names the declared files the lead checkout has already changed, so a worker whose tools resolve paths
  there finds out before its work lands in a tree nothing verifies (#840). `dkify.md` documents the machine-wide gate
  budget and the whole-budget lever that serialises a full suite (#870).
- **A hook that cannot run, a peer that will not sync, and a gate that timed out under load all say so.** `doctor`
  resolves every rendered hook's program and warns when it is gone (`doctor.hook-binary`), and a sync under a
  temporary `DKIFY_HOME` renders the portable `PATH="${DKIFY_HOME:-$HOME/.dk}/bin:$PATH" dkify` form instead of a path
  that dies with the temp directory (#921). `dkify setup --sync-all` reports a per-project summary and exits 0 when a
  registered peer refuses, naming it; `--strict` (and `DKIFY_STRICT_SYNC=1` in `install.sh`) makes that a failure
  (#920). A gate timeout's reason carries the machine's gate budget — `gate budget: 3 of 4 held by pid …` — so a
  timeout under load is not read as a slow gate (#785).
- **A prepared lane verifies what the lead approved, and a lane on a node stack can run the gates at all.** Each
  worktree gets the lead's effective `[gates] lane`, `budget`, `budget_timeout_s`, `plugins` and `plugin_timeout_s` in
  its own gitignored `.dk/config.local.toml`, so a lane no longer runs the full suite with the packaged slot budget
  (#832, #846); with no `[execution] worktree_setup`, a lane links the lead's `node_modules` in, so `tsc` resolves
  without a network install (#841). The SessionStart brief names a `prepared` wave whose branch has moved since it was
  cut, which is a lead commit mid-wave (#787); `report review` labels its lane table as **declared** lanes, since a
  fallback is not in the record (#795); and `stage status` flags a stage still ⏳ over rows that are all landed (#824).
- **A merge run says `merged` only when every lane it lists is.** The manifest's status follows the lanes, not the
  invocation's row list, so a retry that merged nothing cannot report a success while a verified lane stays
  `merge_failed`; a run that lists no lane is refused rather than merged (#943). A lane that expanded only its own
  `tasks.md` row keeps that text through the merge (#873). A `hook_slow` record carries the measured ms, the budget
  and the load average, so thirteen fingerprints can be told apart (#836); and every changed-file set is
  project-relative, so a project inside a git subtree stops reporting "0 changed file(s)" (#970).
- **`stage close` holds the stage's own exit gate.** When the recorded `**Exit gate**` names a merge, closing needs the
  merge sha; when it names a pull request, it needs the PR. A placeholder (`PR: not opened`, `Merge sha: —`) is not
  evidence, and `--no-evidence` still closes it as a claim (#876).
- **The merge verdict carries the principle tags, and a quoted `;` no longer splits a shell command.** `gates run` and
  `swarm merge` append a `tags` leg to the full-gates verdict, so an `IMMUT`/`SECRT`/`NOGRN` breach fails the last
  check before the default branch instead of surfacing a wave later (#939); the legacy shell-target reader — and its
  mirror in the OMP extension — split only outside quotes, so `sed -i 's/a;b/c/' f` no longer reads as a write to
  `push)/` (#919); and a task row whose declaration clause sits on the next line keeps it instead of parsing
  `declared: []` (#884).
- **A task's commit covers what the gates changed, and a rollback puts the sync record back.** A declared file a gate
  rewrites (a lockfile) lands with the task instead of being left uncommitted (#962); a declared path dkify does not
  own (a gitignored render) is named and left out, so `git add` can never fail a commit after the gates passed (#960);
  a red verify restores `.dk/.sync.json` with the renders it puts back, so the next `sync` does not refuse the tree as
  hand-edited (#964); and a `[intent:verify]` row is documented in `/dk-tasks` with the evidence pre-check in
  `/dk-plan` (#833).
- **The routine set is complete: `dk-routine-factory`, `dk-routine-system` and `dk-routine-reliability` ship, and
  `.dk/docs/dkify.md` names all of them.** The three are skill-driven routines with a ceiling in `CEILINGS` and no
  built-in runner, like `dk-routine-security`: the skill drives `dkify routine begin|source|finding|action|finish`
  itself. Pinned `.dk/config.toml` renders take `omitempty` only where the schema allows it (#999).
- **Five silent failures from the open-issue registry.** A red `task verify` now prints
  `git diff <pre> <attempt> | git apply`, so bringing an attempt back cannot revert unrelated work (#918); closing a
  stage leaves the pointer on the earliest stage still open, so closing a later one never writes
  `Pipeline state: done` past an open stage (#827); a row declaring `NOTICE` or `./src/x.ts` declares
  `NOTICE` and `src/x.ts` instead of dropping the file silently (#838); `gates list` also emits
  `verify_timeout_required_ms` and warns when one shell call cannot wait for the gates (#780); and a lane mirror
  copies a symlink as a symlink rather than dereferencing it into a second file (#847).
- **`routine closeout` classifies only what origin proves, and files each cause once.** The runner fetches origin
  `--prune` before reading refs and records `git-fetch-failed` instead of classifying stale refs; a verdict's artifact
  must name a commit that is an ancestor of the default branch (`verdict-commit-not-an-ancestor`, or
  `verdict-commit-unknown`) before any pin is compared; a declared pin matches only its own component's name and digest;
  and one at-risk unit is recorded once - filing reconciles from the record instead of appending a second copy (#897).
  `dkify intent offload` and `intent status` name the onboard command, an intent that does not exist, and a deployed API
  without the intent routes instead of one stale 047 message, print no invented `created` field, and read the deployed
  `prNumber` key first (#1171).
- **`dk-routine-closeout` names work that sits outside the record, and proves the rest.** The sixth built-in runner
  folds every feature's rows against `origin`'s default branch (`landed-but-unticked`, `stranded`, `awaiting-ref`,
  `record-ahead-of-refs`), reports intent status lag from the existing dry derive, classifies refs and worktrees with
  the sweep's own proof, lists open issues no intent or feature names, and compares the declared prd pins against a
  published verdict's images behind `--verdict`. It ticks, deletes, merges and moves nothing; a run defaults to the
  `read` tier and `--tier file` files one marked issue per at-risk cause, none on a rerun. Cadence: twice weekly.

## 3.24.1 (2026-11-16)

- **A merged swarm run accounts for every lane worktree.** `swarm merge` keeps a run out of `merged` when a lane
  worktree cannot be cleaned, names the retained path, branch and reason with the command that removes it, and
  `swarm abort` removes the left-behind lane; `doctor` reports stale lane worktrees (a warning when dirty, an info
  note when clean) with inspect and remove commands (#922).
- **`sync` reports a changed directory source.** A tracked `dir:` source whose render is stale now says
  `dir: source changed` instead of "up to date", and `sync --check` exits 1; `plugin update` refreshes the render from
  the same resolver (#961).
- **The herdr docs describe the runtime that exists.** `.dk/docs/herdr.md`, its shipped copy and the supervisor
  runbook name `hc` / `herdr-app` window actions and drop the removed `herdr workspace create` / `herdr run` (#992).
- **The ground notes are true again.** `dkify-tree`, `observability`, `publish` and `stage` were re-read and re-cited:
  3.24.0 and 43 verbs, Loki OTLP structured metadata, nine workflows and the six-input checkset, the prd overlay and
  the available Runner (#1008).

## 3.24.0 (2026-11-16)

- **`feedback send` files one incident, and never a self-timing record.** `send <fp>` files that fingerprint alone;
  `hook_slow` over 80 ms is a local measurement of dkify's own time, kept in `~/.dk/feedback/` and never filed as an
  upstream issue (#981, #983, #984, #990, #1000, #1003, #953, #856).
- **A tag's child output survives a configured message.** A failing command rule keeps its last output line beside the
  rule's own message; a `must: present` grep with no in-scope file is SKIP, not FAIL, until the first file it governs
  exists (#985, #994).
- **The intent board reads the roadmap the repo actually has.** `[intents] roadmap` names the file, with
  `common/plan/roadmap.md` as a fallback; both reserved-row shapes (`| \`NNN-slug\` |` and `| NNN | \`slug\` |`) list as
  reserved (#1007, #993).
- **`task verify` names what it committed and rejects a no-op docs row.** A green row with undeclared new files warns
  and names them; a docs or verify row that touched nothing is rejected like any other empty done (#1005, #1006).
- **Named refusals instead of tracebacks.** A malformed `_build.json` is refused by name at setup; `intent submit`
  refuses a target outside the project; `verification/` is exempt from the plan gate (#1002, #971, #997).
- **Robustness across the seams.** `git` output decodes with replacement instead of raising on a non-UTF8 byte; Codex's
  `SessionEnd` hook declares its 3 s clamp; `bun x tsc` resolves the local binary; non-file schemes (`xd://`, `http://`)
  are ignored by the plan gate; a bad YAML frontmatter block is a named error, not a raw PyYAML traceback
  (#891, #952, #945, #958, #979).

## 3.23.0 (2026-11-16)

- **An org API key now reaches every route.** `ApiClient` sends both `x-dk-org` and `x-dk-org-id` when an org is
  configured, so the guard and the ingest controller agree (#444). `dkify api connect` accepts `DK_API_ORG`; a
  credential file readable by others is refused rather than warned about (#391); onboard reruns key on the commit,
  not the clock (#393).
- **Daily operations get their own plan.** An `ops` intent with `status: ready` or `in_progress` satisfies the
  branch plan-gate for the whole day, however many commits ago it was written; before, on `main` with no upstream,
  the gate compared against `HEAD~1` and the second ordinary commit of the day lost its plan.
- **`dkify upgrade --path` installs a local tree.** The copied checkout has no `.git`, so the commit is taken from the source identity and the stamp's `ref` is `local` instead of null (which the stamp validator rejected).
- **`guards.record_paths`** (default empty) exempts record globs such as `state/**`, `team/**` and `reports/**`
  from the gate; source and config paths stay gated.
- **An ops brief needs no workstreams**: its `Log` is the plan (`dkify intent check` passes with zero workstreams).
- **The ops appendix is a `Log`**: dated bullets with the command and output that prove each change, and an
  optional `Access` section. The old `Environments and access (kind: ops)` heading is still accepted.

## 3.22.0 (2026-11-16)

- **`dkify workflow run` executes real steps.** A declared `workflow.yaml` now dispatches each step: a prompt step
  to its lane's agent (`omp`, `codex`, `claude`) with the lane's pinned model, and a `kind` step to the installed
  plugin's runtime through `plugin exec`. `--dry-run` validates lanes and kinds and prints the plan, writing no
  record; `--stub` walks the gates only, so no model is called. A run records its `run_id`, every step's state,
  exit, seconds and attempts, and the executor that produced it (`executor.dkify`, with `sha` and `ref` when the
  build is stamped).
- **A plugin's step kinds are a contract.** A plugin declares `steps:` with a schema per kind; `plan` resolves each
  kind, maps its declared `inputs` and refuses a missing, uncached or schema-mismatched kind by name before the
  first dispatch.
- **Budgets and failure policy are honoured.** `budget.minutes` bounds each attempt; `stop` leaves the remaining
  steps `skipped`, `continue` carries on and `retry` makes exactly one more attempt. A lane whose agent binary is
  not on PATH fails the run before any step starts.

## 3.21.3 (2026-11-11)

- **The shipped CI stops importing a module 3.21 removed.** `packages/py/dkify/.github/workflows/ci.yml` still
  asserted `dkify.upgrade_bootstrap.installed_bytes` on every sync, a check from the standalone repo's own era;
  the first two publishes ran it and `main` went red on `ModuleNotFoundError` while every consumer gate passed.
  The step is now `uv sync --locked`, which is the assertion that still means something in this tree.

## 3.21.2 (2026-11-11)

- **The package lockfile is regenerated where it is used.** 3.21.1 tried to refresh `uv.lock` from inside the
  monorepo, where `uv` resolves against the workspace root and leaves `packages/py/dkify/uv.lock` untouched — so
  the published tree still failed `uv sync --locked` and its CI stayed red. The lock is now regenerated in the
  standalone tree and copied back, and the publish workflow checks it with `uv lock --check` before pushing.

## 3.21.1 (2026-11-11)

- **The package lockfile is regenerated for the published tree.** `packages/py/dkify/uv.lock` still described
  3.10.1, so the standalone repo's CI failed `uv sync --locked` on its first build after the 3.21.0 publish.
  The lock now matches `pyproject.toml`, and a published tree builds `--locked` on its own.
- **`PUBLISHING.md` documents how a release reaches `data-kinetic/dkify`.** Source of truth, the split, the
  dispatch, the tag and image chain, the consumer's `.github/dkify.pin` contract, and the checklist for making
  the repository public.
- **The README no longer advertises 3.10.1** on a 3.21 tree.

## 3.21.0 (2026-11-08)

- **`dkify init --docs` renders `.dk/docs/`.** A new project gets `README.md`, `dkify.md`, `mini-factory.md` and
  `herdr.md` under `.dk/docs/` in one scaffold pass, and `AGENTS.md` carries a line telling every agent to read them
  before the first command instead of rediscovering the verbs on each run. The line is rendered only when `docs`
  is on for the project.
- **`dk-ntfy` bridges agents over a topic.** The command and its rendered skill create or confirm the topic, subscribe
  to it and publish bounded lifecycle messages, with the credential in a header and never in argv, a URL, a pane
  command or a log. It is informational: a subscribe read is not native state or proof of a gate.
- **The repo renders what its own scaffold renders.** `AGENTS.md` and `.env.example` in the dk tree and in
  `packages/py/dkify/` now carry their current blocks, so a clean clone's first `dkify sync` changes nothing. The
  `dk-ntfy` body gained the `$ARGUMENTS` placeholder and closed with a `## User input` section like every other
  command.
- **The version guard follows the line.** `test_the_version_stays_inside_the_3_21_line` asserts 3.21, not 3.20.

## 3.20.0 — the clean break

- **A gate run says what it checked, and a wave reaches the remote once.** `dkify ci checkset` is the one
  implementation of "the inputs of a gate run" (the `[gates]` block, both locks, the pinned interpreter and node,
  the dkify tree), and CI publishes the gate list it ran as `checkset-<sha>`. `dkify gates run` reports a gate whose
  `changed_only` scope matched nothing as `skipped` — green, never executed, kept in the run's list and counted in its
  summary — instead of a `pass` with "nothing to check". `dkify report review --ci` compares a commit's published
  list with the local attempt's (0 equal, 1 differs, 3 nothing comparable), and the report shows the median, the
  first-pass ratio and each pair. `dkify swarm push` sends a merged wave in one push and refuses a dirty tree;
  `dkify swarm pr` opens its PR draft and `--ready` (or `dkify stage close --ready-pr`) marks it ready, with a
  missing `gh` skipped rather than fatal. `merge_group` and `schedule` take no `paths:` filter, so a `changes` job
  decides which `proof` jobs run and a docs-only change is exempt.
- **Intents have verbs and a gate.** `dkify intent create|check|split|submit` allocates the next free number and writes `.dk/intents/NNN-slug.md` from the template with only the chosen kind's appendix, answers "is this brief plannable" with the first violation and its fix, proposes the split when one intent is too big, and commits a passing intent as `ready`. `dkify feature new --brief <intent>` runs the check before it writes anything, so `/dk-auto` and `/dk-specify` refuse an unshaped brief instead of planning it.
- **The self-upgrade machinery is gone.** `upgrade.py`, `upgrade_bootstrap.py` and `upgrade_ui.py` (2,982 lines), the
  three `dk.upgrade.*` contract documents and the eighteen test files that proved them are deleted. `dkify upgrade` is
  now a reinstall: `--check` reports the difference and prints the exact command, `--ref`/`--path` choose the target,
  and the command runs `uv tool install` followed by the new binary's `setup --sync-all`. Nothing is planned, resumed
  or rolled back; `--plan`, `--apply`, `--resume`, `--rollback`, `--yes`, `--project` and `--all` are refused as
  unknown arguments. `install.sh` is unchanged and needs no change.
- **`dkify --help` and `dkify hook` obey the closed-pipe contract.** With a reader that has gone (`dkify … | head -1`)
  both now end as every other command does — quietly, by SIGPIPE — instead of exiting 0 and 1. argparse's buffered
  message is flushed inside the command, so EPIPE reaches the handler that already turns it into that exit; and a hook
  that finishes after its reader left records no incident, so a slow hook on a busy machine stays silent, as the
  contract says.
- **The `dk-upgrade` skill teaches the reinstall**, and both `AGENTS.md` lines say so: look with `--check`, reinstall
  on the person's word, then prove the identity and the doctor findings.
- **The marketplace command group is gone.** `dkify marketplace` and its `new|validate|build|publish` subcommands
  (560 lines) are deleted; authoring a marketplace repo is writing `marketplace.yaml` and `plugins|harnesses/<name>/`
  by hand and tagging `<name>--v<version>`, which is what the verbs did. The `dk.marketplace.v1` schema and
  `dkify validate`'s acceptance of such a document stay, because a project can carry one written by an earlier dkify;
  the project lock (`.dk/dkify.lock`, `dk.lock.v1`) is untouched, and `dkify plugin add` / `dkify harness add` keep
  resolving entries through `gitsrc` and `install` exactly as before. The leak rule and its network inventory moved to
  `tests/unit/test_leak.py`; the capability ledger names them there.
- **A verdict is published, and an app declares itself.** The hub's `.github/workflows/publish.yml` writes
  `verdict-<sha>` when a `ci` **push** run for protected `main` concludes success, and only then: its subject is that
  run's head commit, and the merge queue's proof for the same landing is checked separately, so a verdict cannot claim a
  proof that never ran. The artifact names the commit in its file name and fails when the file is missing.
  `dkify app check` validates `.dk/app.toml` against `dkav3.app.v1` **v1.1.0**
  (`role_identifiers`, `pg_role`) — re-vendored in this line, `SCHEMA_SHA256` moved from the 1.0.0 pin, and a
  `platform-v1.0.0` pin is still judged by the published 1.0.0 asset, so an older pin keeps its older meaning.
  `dkav3.verdict.v1` lands with that producer: exactly the eight fields it writes, all required, `additionalProperties:
  false`.
- **The verdict's trigger is the landed push, and its proof is the queue's.** `publish.yml` is notified by the completed
  `ci` **push** run for protected `main`; its subject is that run's head commit, and the merge queue's proof of the same
  landing is verified from the queue run's `proof-receipt-<queue head>` artifact by exact tree and `checkset` equality,
  plus authenticated linkage when the merge method rewrote the SHA. `verdict-<landed sha>` holds `verdict.json` — exactly
  the pinned reader's `dkav3.verdict.v1` field set, with no `stage` — and `proof.json` with the queue and stage linkage.
  `node tools/scripts/publish-subject.mjs` resolves the subject and refuses what does not hold, and
  `node tools/scripts/verdict.mjs --write|--verify` composes the document and resolves every image digest. The platform
  pin is written by `dkify app pin` from the released dkav3 bytes it installs as `.dk/platform/` and checked by
  `dkify app check`, which refuses a tag that is not a published release or a sha256 that is not in that release's
  `SHA256SUMS`. The pinned reader is vendored with its provenance and digest in `tests/conformance/vendor/`, so
  `tests/conformance/test_alchemy_reader.py` runs every case offline; with `DK_ALCHEMY_REF` set it fetches the same
  file and refuses any byte that is not the vendored sha256.

## 3.20.1 (2026-11-02)

- The seeded `dk.yml` builds dkify from a commit written in its text (`DKIFY_COMMIT` and the checkout's `ref:`, which `dkify init` renders from its own build commit), pins every action to a commit and checks every download against a hash; the job fails when the commit, the checkout and `.github/dkify.pin` disagree, and names `DKIFY_TOKEN` when the private checkout fails. To adopt it, delete `dk.yml` and `.github/dkify.pin` and run `dkify init --force --ci` (#825).
- `task verify` no longer takes another session's work: an undeclared edit to an existing file, or any undeclared staged file, changed since `task begin` is named and left alone, neither committed nor rolled back (#752, #754). A new, unstaged undeclared file (a helper or test the task wrote) is committed with the task, but a red verify or abandon never removes it, since it may be another session's. `[verify] undeclared` is `new` (default), `leave` (every undeclared change left alone) or `commit` (the old sweep); a row with no declared files and a swarm lane's own worktree commit everything.
- `dkify task rebegin <id>` adopts commits that landed since `task begin` without touching a file, replacing the `git reset --soft` hint that agents' permissions block and that pulled staged bookkeeping into the task commit (#874, #875).
- `task verify`'s red path keeps the whole attempt: `diff-at-failure.patch` carries new files with their content, so `git apply` brings them back (#872). A green verify archives the `environment failure` blockers verify recorded for that task to `memory/archive/blockers-resolved.md`, leaving a pointer line (#796). A deleted tracked file under an ignored directory (`__pycache__/`) commits instead of failing `git add` (#888).
- plan-gate judges a Codex shell call's relative writes in its `workdir` when the hook payload carries one (#889), and a `gh … --jq`/`-q`/`--template` filter is data, so a `>` in it is no write; a redirect after it still is.
- `dkify stage status` lists open due lines from verification notes, and the tasks the build plan or no stage names (#757).
- **3.20 is the hub line.** From this version dkify is developed at `packages/py/dkify` in `data-kinetic/dk`
  (imported by `git subtree` with its full history on 2026-11-02); `data-kinetic/dkify` becomes a mirror at the
  public split. The jump from 3.10 marks the break: 3.20.x keeps every `requires.dkify: ">=3.x,<4"` plugin and
  harness manifest valid while the 3.20 series removes what the hub no longer needs (the self-upgrade and
  recovery machinery, the release-image workflow, the marketplace commands) and adds `dkify intent`. Each removal
  is its own entry below when it lands; nothing is removed in this version.

## 3.10.1 (2026-10-21)

- `/dk-specify`, `/dk-plan` and `/dk-auto` read `.dk/ground/` notes through `dkify ground status`, trust only fresh facts and write back what they learn, citing the merge-base when the cited paths are unchanged on the branch. `/dk-auto` commits `.dk/memory/decisions.md` and `.dk/ground/` with the plan. Codex runs `dkify ground status` without a prompt. `scripts/ground_cost.py` measures a planning run's grounding cost from a dkify checkout (Claude Code only).

- docs: reconcile 45 released backlog issues and the remaining delivery queue (#814)
- fix(feedback): preserve source-agent attribution without changing v1 exports (#798) (#812)
- planning grounding notes and measured cost (#710) (#802)
- docs: agent onboarding and handoff for dkify-v3 (#811)
- docs: how to set up the dkify-updater GitHub App (#810)
- fix(sync): refuse malformed ownership records before rendering (#813)

## 3.10.0 (2026-10-20)

- dkify app check, PLATFORM_PIN, platform-compat and the pin updater (#792 C8) (#807)
- only dkify pins count as CI pins, and the block budget leaves out the tag table (#805)
- docs(runners): slot 4 is shared again (#804)

## 3.9.2 (2026-10-20)

- a central share of another dkify version never renders (#801)

## 3.9.1 (2026-10-20)

- gh in the trinity image and a dedicated dk-alchemy-v3 slot (#793)
- plan-gate judges a branch as itself, and a quoted '>' is no write (#794)
- a repeat setup blocker is a no-op, not a failed empty commit (#791)

## 3.9.0 (2026-10-20)

**3.9.0 consolidation (feature 005, dkify#738).** Core line budget 15,100 (owner rulings; #740 brings it down in 4.0).

- Legacy purge: `dkify adopt` retired to `scripts/archive/adopt_3x.py`; an app-owned `.dk/manifest.json` is an ordinary file (#733); pre-#546 Jev readers removed; `dkify clean --legacy` and `dkify setup` delete dkify 3.0 leftovers from `DKIFY_HOME`.
- 7-day backlog: `sync --check` fails closed (#731); harness leg fails on a nested `fail` (#721, #722); FIFO gate budget, bounded preset workers and nested-verify grant reuse (#730, #734); `pnpm run --if-present lint` (#727); `proc.run` returns when the leader exits (#720); tail-read hooks and truthful nudges (#715, #716, #723, #735, #736); plugin runtime files never task work, `DK_CHANGED_FILES` for plugin gates, `rm --cached -f` rollback (#714, #726, #728, #729); swarm mirror skips nested `.git` (#718, #719); `graph waves --stage` (#717); full PR URLs (#713, #724); paths with spaces (#737); cold-cache plugin hydrate (#725, #732); feature numbers on every ref and `feature rename` (#704, #705); date-slug ids (#706); NOT VERIFIED after merging the default branch (#708).
- New: the 8-tag dictionary and `tag check --self-test`; `dkify constitution`; `dkify usage` in core (#615); DK-OS contracts (digest, incident, heal patch, dkify-ops pulls); the Status UI dashboard; `dkify check --trace` (#709); `dkify ground` and `dkify model` (#710, #711, first step); `dkify heal`.

- remove(adopt): `dkify adopt` and `share/data/legacy-renders.json` leave the package for `scripts/archive/adopt_3x.py` (not packaged); migrate 3.x projects with 3.8.x's `adopt` (UPGRADING.md)
- fix(scaffold,doctor,check): a dkify 3.x install is recognised by the 3.x keys in `.dk/manifest.json`, never by the filename; an app-owned manifest.json no longer blocks `sync` (#733)
- remove(report,nudge): the pre-#546 Jev readers (`jev.jsonl`, a top-level attempt `jev`) are gone; Jev results come from `plugin_gates.jev` (the writer and `dk.task-attempt.v1` are unchanged)
- dk-os (#760–#765): `check`'s sync leg checks committed renders when the rest are gitignored; doctor counts any workflow running `dkify check`, compares the CI pin with the install, budgets the whole AGENTS.md against Codex's 32 KiB and names other tools' blocks, points stale fixes at their release tag, and warns (naming the layer) when every lane runs one model; Codex rules allow each read with and without `--json`.
- Codex: lanes pin `model_reasoning_effort` (`lanes.<lane>.codex_effort`); model ids come from DK-OS's server layer or the machine, never packaged; SessionEnd and UserPromptSubmit hooks; `$dk-build` claims the nudge; skills name `spawn_agent`; `build.codex_sandbox = "danger-full-access"` for unattended /dk-build.
- Lanes: `<gate>:affected` (or `changed_only = "affected"`) runs a change's tests, never a source file; a change with no test of its own runs the whole gate (#759 C2).
- Fixes: gate preflight skips shell builtins (`cd` on Linux); `feedback add --command` on Python 3.12.3; swarm worktrees never registered; doctor names missing skills/hooks and an unregistered project; stage close replaces 🔄 (#774, #777, #779); stage-evidence ignores Dependabot runs (#773); merge keeps a lane reported blocked (#782); identical untracked files restore (#781, #784); scope-split deferrals hold no later phase (#771, #776); harness commands end at the closing backtick (#786).

- bump_version lists merged PRs and folds Unreleased notes (#789)
- <gate>:affected lanes run a change's tests (#759 C2 lane fix) (#788)
- v3.9 stage 4/4 — trace, grounding, model, heal, ledger; dk-os #760–#765; Codex alignment (#746)
- v3.9 stage 3/4 — tag dictionary, constitution, usage in core, contracts, Status UI (#745)
- v3.9 stage 2/4 — the 7-day feedback backlog (#704–#737) (#744)
- v3.9 stage 1/4 — 674 memory hygiene, adopt retired, legacy purge (#743)

## 3.8.1 (2026-10-13)

- fix(hooks): text inside a heredoc or a quote is not a shell write target (#673) (#700)
- test(budget): core line budget 13,250 → 13,500 for the plan-gate lexer (#701)
- fix(swarm): prepare refuses an uncommitted tasks.md instead of stashing the rows it is about to run (#669) (#699)
- fix(nudge): no stale or self-referential packets, no call when nothing changed, back-off pacing, bounded latency and egress (#665) (#695)
- test(budget): core line budget 13,000 → 13,250 for 3.8.1 (#698)
- fix(exec): a signalled swarm never hangs — a pool thread took the signal (#697)
- feat(swarm): verify waits are deterministic — a timeout in the brief, dkify task wait, one report per task (#666) (#694)
- fix(adopt,doctor): legacy dk.* renders no manifest lists are named, and set aside only when proven dkify's (#445) (#696)

## 3.8.0 (2026-10-13)

- docs: README and UPGRADING for 3.8.0 — versions are tags, how to pin, what to do when upgrading (#690)
- fix(scaffold,adopt): the registry prunes itself, 3.x trees name adopt, rollback keeps modes, adopt never deletes an old-manifest edit (#608) (#687)
- feat(doctor): attempt refs are counted and prunable once landed, a lockfile without worktree_setup is named (#333, #605) (#686)
- fix(tags,marketplace): /dk-constitution's example validates, pnpm -s gets a hint, the seeded marketplace CI validates the Claude catalog (#386) (#689)
- [DKDEVOPS-418] feat(context-mode): a measured Context Mode lane on 3.7.2 — run usage, dk.run.v3 export, opt-in and replay (#662)
- test(plan-gate): read only hook.unjudged events, so a loaded machine is no failure (#688)
- fix(config): a value of the wrong type is refused, and a config nobody can read stops every command and guard (#661)
- fix(adopt): adopt carries over what 3.x really ran, and says where 3.5 differs (#650)
- fix(gates,plugin,connect): plugin gates that never hang, never vanish, and work in a task worktree (#651)
- test(budget): core line budget 12,100 → 12,500 for the 3.8.0 queue (#685)
- fix(config): a misspelt value of an enumerated key is refused, never read as one of its values (#658)
- [DKOSPLAT-99] fix(exec): a signalled dkify ends its children instead of orphaning them (#646)
- fix(adopt,check): adopt leaves .dk/bugs and .dk/plans alone and reports only what it keeps; check names adopt (#644)
- fix(attribution): a phrase a <placeholder> ends bans its prefix only before an AI or agent name (#656)
- fix(adopt,sync): a project with config.toml and a 3.x install migrates instead of crashing (#641)
- fix(hooks): a tag's own command is not a dkify slow-hook incident (#653)
- fix(gates): forbid_output and the test counts ignore case again, as in 3.x (#649)
- test(gates): the budget tests wait for a grant's content, not for its file (#654)
- fix(hooks): an edit the plan gate cannot judge is said where the agent host shows it, and recorded (#659)
- fix(gates): a gate kept at the budget's turnstile says so, and then says who holds the slots (#657)
- fix(cli): a command nobody reads any more stops quietly, as cat and git do (#655)
- fix(attribution): commit-msg leaves a message that already ends with the trailer as it is (#648)
- fix(plugin): `plugin exec` passes what follows `--` to the plugin, `--json` included (#664)
- [DKOSPLAT-60] docs: the plane plugin's home is dk-harnesses, and the leak rule knows both private marketplaces (#663)
- fix(sync): a hooks file git may track never carries this machine's dkify path (#652)
- fix(check,ci): a run that enforced no tag fails, and the seeded CI installs a pinned dkify (dk-os B3) (#647)
- docs: three records on main that stopped being true when the 3.x drafts closed (#645)
- test: make the local implement gate green — dkify's own gate runs CI's Tests step (main) (#643)
- [DKOSPLAT-98] fix(scaffold): adopted projects commit their .env.example — and sync refuses to un-ignore one holding values (main) (#642)
- [DKOSPLAT-97] fix(dogfood): dkify's own repo matches its scaffold, and CI keeps it that way (main) (#640)
- [DKOSPLAT-83] fix(claude): headless runs no longer load the developer's personal config (main) (#639)
- [DKOSPLAT-100] test(omp): the skill test passes on macOS, and CI finally runs the OMP fixtures (#544)
- fix(nudge): a stalled handoff tells the human once, until progress (#432) (#638)
- fix(swarm): a lane's non-tick tasks.md edits are named, and a renamed tasks.md is a conflict (#390) (#637)
- fix(features): feature new skips numbers other clones already use (#523) (#636)
- fix(report): issue --dedupe searches an explicit --repo, never the cwd's (#547) (#635)
- docs(jev): the upgrade note and doctor hint name marketplace.sources (#633)

## 3.7.2 (2026-10-07)

- fix(tags): the tag-gate hook skips repo-wide commands, so an edit stays within budget (#631)

## 3.7.1 (2026-10-07)

- fix(task): a red verify no longer crashes when its task pointer is gone (#629)
- fix(plan-gate): a swarm lane resolves its feature from its run, so planned lanes can edit (#628)
- fix(marketplace): validate hashes tracked files, so ignored files are no MK009 (#627)

## 3.7.0 (2026-10-07)

**Upgrading (breaking):** Jev is no longer in dkify core. It is the jev connector from the dk-harnesses marketplace (`jev--v0.1.0`). To keep Jev judging tasks: point dkify at that marketplace if it isn't already (`dkify config set marketplace.sources '["data-kinetic/dk-harnesses"]'`, or add it to the list you have), run `dkify plugin add jev`, then `dkify config set gates.plugins '["jev"]'`, and move any `[jev]` settings (mode, model, on_error) to `.dk/plugins/jev/jev.yaml`. `dkify doctor` flags a leftover `[jev]` table. Without the connector, `task verify` runs your gates as before, with no Jev.

- feat(nudge): DK-OS model egress for every nudge model call (seam S-B, #581) (#625)
- feat(jev)!: Jev leaves core — the jev connector judges tasks (#546 step 3) (#624)
- [DKOSPLAT-103] feat(gates): tasks clean up after themselves — teardown hook, run labels, dkify clean (main) (#610)
- [DKOSPLAT-102] fix(runtime): a cancelled or timed-out task takes its whole process tree with it (main) (#609)
- [DKOSPLAT-101] fix(gates): one machine-wide CPU budget — half the cores, shared by every gate and session (main) (#607)
- fix(runners): back off on fast container failures; keep the token out of argv (#623)
- test(budget): core line budget 12,000 → 12,100 for the #607/#609/#610 stack (#622)
- [DKDEVOPS-418] feat(schemas): dk.run.v3 and dk.run.sync.v3 contracts on main (R0) (#617)

## 3.6.7 (2026-10-06)

- fix(omp): hooks run with --agent omp; live OMP smoke test passes (#549) (#619)

## 3.6.6 (2026-10-06)

- fix(task): commit declared new files that existed before task begin (#616)
- fix(omp): register / commands from .agents/skills too (#549) (#614)

## 3.6.5 (2026-10-06)

- fix(hooks): plan-gate follows cd in shell writes (#611)
- feat(marketplace): a dir: source installs entries from a marketplace working tree (#600)
- feat(doctor): name every unpinned lane, and a hook shim on another build (#599)
- feat(render): a harness's or plugin's agents/ registry renders for every agent (#598)
- feat(plugins): dkify plugin new scaffolds a plugin or connector that validates (#597)
- feat(plugins): plugin.yaml may declare role: connector (#596)
- feat(hooks): DK-OS messages in the brief, quoted; session start/end to dkify-ops (seam S-C) (#595)

## 3.6.4 (2026-10-06)

- test(budgets): raise CORE_LINES to 12,000 (owner ruling 2026-10-06) (#593)
- fix(init): name a protected agent directory and the fix, not a bare Errno 1 (#592)
- fix(task): a declared file already changed before task begin is the task's (#591)
- feat(config): a server layer from DK-OS, whose locked keys win (dkify-ops seam S-A) (#590)
- feat(harness): requires.plugins takes version ranges ({plugin: range}) (#589)
- fix(task): verify commits a declared .dk/plans/ file with the task (#588)
- chore(adopt): finish removing goose; list 3.x leftovers adopt keeps (#586)
- feat(names): allow dk-<category> harness and plugin names for DK (owner ruling) (#585)
- fix(gates): the pytest preset counts tests whatever a repo's addopts say (#584)
- feat(feedback): offer dkify's own incidents upstream, only on --yes (#583)

## 3.6.3 (2026-10-06)

- test(budgets): raise CORE_LINES to 11,700 (owner ruling 2026-10-06) (#578)
- fix(attribution): ban AI credit however it is spelled, and stop banning "written by hand" (#577)
- feat(gates): plugins can judge a task in task verify (dk.plugin-gate.v1) (#576)
- fix(task): verify commits a deletion the task already staged; say where Run-Id goes (#575)
- feat(feedback): dkify records its own incidents on this machine, with a local fix loop (#574)

## 3.6.2 (2026-10-06)

- feat(codex): gate shell writes, report Codex trust in doctor, re-approval notice, read-only allow rules (#572)
- fix(codex): name dkify commands as Codex runs them ($dk-plan, not /dk-plan) (#571)
- feat(plugins): plugin runtimes resolve sha-pinned private git deps (dk-core from dk-os) (#570)

## 3.6.1 (2026-10-05)

- feat(templates): intent.md brief template for /dk-auto and /dk-build (#568)
- fix(release): dkify --version reports 3.6.0; bumps write __version__ too (#567)

## 3.6.0 (2026-10-05)

- fix(release): the changelog skips only earlier bump commits
- chore(release): version bumps on request (tag-only), release freeze documented (#565)
- chore(python): run on 3.14, support 3.12+ (#564)
- ci: self-hosted runner pool on trinity (switched by the CI_RUNNER variable) (#563)
- [DKOSPLAT-96] fix(ci): pin uv on main too — 3.5 CI stops floating with uv's latest (#541)
- [DKOSPLAT-64] fix(context): memory merges, scoped blockers, and a context block that never lies (3.5 port) (#512)
- [DKOSPLAT-60] feat(stage): pinned stage view for the Plane plugin — stage = work item lives in the plugin (3.5 port) (#511)
- [DKOSPLAT-77] feat(stage): closure from recorded evidence; plan gate for code off feature branches (3.5 port) (#510)
- [DKOSPLAT-61] feat(attribution): one finalizer, commit-msg hook, CI check; read 3.x rule files (3.5 port) (#509)
- [DKOSPLAT-75] fix(runlog): the run seam never drops or tears a line — #484's failure class (3.5 port) (#508)
- omp: never let a hook-less dkify block edits; expose Claude skills as `/` commands (#514)
- Python 3.11/3.12 parity: config options anywhere, --version fast path, CI matrix
- plan-runtime: build the runner in dk-os (RD1), reusing its E2B templates, sandbox provider and contracts
- UPGRADING.md: install from main, adopt 3.x projects, go back to release/3.0
- AGENTS.md: point at _research/plan-lazarus.md
- plan-runtime: the DK-OS hosted runtime (OpenHands on E2B), stages R0–R6
- Unwiring a dropped agent finds dkify's hooks in JSON-escaped settings
- Manifests accept extensions: owner keys pass through, shape and secrets checked
- adopt never deletes project memory
- adopt: dropped 3.x core commands are reviewed, not revived; .dk/.venv checks repointed
- adopt: edited 3.x copies of shipped commands are set aside, manual tag legs keep their note
- OMP review: real lanes, louder guard, wider write detection, one hook call per tool
- Feature docs a task changes land in its commit; planning and stage-close commits
- Tasks never absorb undeclared sync-managed changes; sync --all waits for open tasks
- /dk-build: build a planned feature to completion, with spawned multi-agent modes
- task verify commits a task's own edits to sync-managed files
- Feedback #2 fixes and .env.example on init
- Repos without git: feature new records the active feature; feature use/show
- Ship the install.sh commit stamp in the wheel
- Ledger: plugins-harness green
- L0 spike fixes: hook shim, dkify allow rule, OMP extension committed, nudge without --bare
- Tests: --json fixed on main; render budget counts non-render files
- --json anywhere on the line; attribution seeded only when attribution = dkify
- graph.check(project, feature) for the CI leg
- Core seams: tasks.md parser, features, task-attempt log, command registry, hook fast path
- L1: skeleton — config, init, sync, render for claude/codex/omp
