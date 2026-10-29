# Changelog

One section per version tag (`scripts/bump_version.py`). Newest first.

## Unreleased

- A machine moves to the newest build on its channel by itself, at most once a day, through the one reviewed upgrade rather than a second updater (#916). `dkify upgrade --auto` is the check and `dkify upgrade --status` the line a person reads — `auto-forward: on; next check at …; last applied …; rolled back … (reason)` — and the policy applies nothing while something is in the way: a check already ran in the last 24 hours (the stamp `$DKIFY_HOME/auto-forward.json` is the gate, written before the attempt, so a failed check waits until tomorrow), a row is open in any registered project (a `task begin` no verify closed, a `task verify` running, a swarm run not merged), the machine opted out (`[upgrade] auto = false` in `~/.dk/config.toml`), or the repo opted out (`[dkify] hold = "<reason>"` in `.dk/config.toml`; the reason is printed, never parsed). Both keys carry their comment for `dkify config explain`. The build goes through `upgrade --apply` and then proves itself — `dkify --version` must run and `dkify doctor` at machine scope must report no error (a warning is not a reason to roll back, and a repo that was already red cannot roll back a good build); when it does not, the run’s own `recovery-command.txt` rolls it back and the stamp records `rolled_back` with the reason, so nothing surprising happens mid-row. The trigger is the session start every agent fires first — `dkify hook brief` — which starts `dkify upgrade --auto` detached, one process with its own session and its output in `$DKIFY_HOME/auto-forward.log`, under a lock (`$DKIFY_HOME/auto-forward.lock`) the child keeps so two sessions on one machine never race; it starts nothing when the policy would refuse (the stamp, `upgrade.auto`, `dkify.hold`, an open row), and a child that cannot start or a rollback never reaches the hook's stderr or its exit status.
- The seeded `dk.yml` gives the agent steps one explicit GitHub identity instead of inheriting whatever `gh` holds: when the repository carries the secrets `DKIFY_APP_ID` and `DKIFY_APP_PRIVATE_KEY`, a step mints the `dkify` App's short-lived installation token with a commit-pinned `actions/create-github-app-token`, exports it as `GH_TOKEN`/`GITHUB_TOKEN` for the job's steps and hands it to the first checkout, so a push, PR or comment is authored by the App rather than by a person, and the required approval can come from a human instead of the author. Without those secrets one warning line names the `DKIFY_TOKEN` fallback, so a project seeded before the App keeps working. No template or doc offers admin merge or a ruleset exemption, and [the App's one-time setup](docs/dkify-agent-app.md) is written for the person who does it. To adopt it, delete `dk.yml` and `.github/dkify.pin` and run `dkify init --force --ci` (#899, #937).
- `task verify` no longer writes the shared ledger: on green it writes only the task's own tick, `.dk/specs/<feature>/memory/ticks/<task>.json` (feature, task, attempt, lane, model, agent, files, run id, base), and commits it with the task's paths. Two lanes of one swarm wave therefore write no common file and merge without the `wave_conflict` on `tasks.md`. The host folds the ticks once — `swarm merge` in its one tick commit, `heal --apply` in the heal worktree, and `task begin`/`task rebegin` in the serial flow, where the next row's begin ticks the last one in a `tasks.md`-only commit and folds nothing when there is nothing to fold — so the row is still ticked exactly once; the fold is idempotent (a stale duplicate tick is one row) and a lane on an older build that still ticks `tasks.md` keeps working, since the merge keeps the target's copy and folds that lane's ids too (#936).
- `setup --sync-all` (which `install.sh` runs) ends with a per-project report and a summary naming the projects that need attention, each with its reason (refused, unreachable, deferred, still on 3.x), and a project that refused no longer decides the exit status: `--fail-on-attention`, or `DKIFY_FAIL_ON_ATTENTION=1` for the installer, makes it 1, and the default stays 0, so one peer project's state cannot turn a working install into `dkify setup failed` (#920).
- A command whose reader has left dies of SIGPIPE even when its answer never reached the buffer's end: `--help` writes through `emit`, which swallows `EPIPE`, and a hook met the same pipe as a `BrokenPipeError` it reported on stderr, so `dkify --help | head -0` exited 0 and `dkify hook brief` exited 1 where #655 promised 141. `main` asks `emit.reader_left()` once on the way out, and `hooks.run` raises a `BrokenPipeError` it meets with no reader, so nothing is said and nothing is recorded (#948).
- The seeded `dk.yml` builds dkify from a commit written in its text (`DKIFY_COMMIT` and the checkout's `ref:`, which `dkify init` renders from its own build commit), pins every action to a commit and checks every download against a hash; the job fails when the commit, the checkout and `.github/dkify.pin` disagree, and names `DKIFY_TOKEN` when the private checkout fails. To adopt it, delete `dk.yml` and `.github/dkify.pin` and run `dkify init --force --ci` (#825).
- `task verify` no longer takes another session's work: an undeclared edit to an existing file, or any undeclared staged file, changed since `task begin` is named and left alone, neither committed nor rolled back (#752, #754). A new, unstaged undeclared file (a helper or test the task wrote) is committed with the task, but a red verify or abandon never removes it, since it may be another session's. `[verify] undeclared` is `new` (default), `leave` (every undeclared change left alone) or `commit` (the old sweep); a row with no declared files and a swarm lane's own worktree commit everything.
- `dkify task rebegin <id>` adopts commits that landed since `task begin` without touching a file, replacing the `git reset --soft` hint that agents' permissions block and that pulled staged bookkeeping into the task commit (#874, #875).
- `task verify`'s red path keeps the whole attempt: `diff-at-failure.patch` carries new files with their content, so `git apply` brings them back (#872). A green verify archives the `environment failure` blockers verify recorded for that task to `memory/archive/blockers-resolved.md`, leaving a pointer line (#796). A deleted tracked file under an ignored directory (`__pycache__/`) commits instead of failing `git add` (#888).
- A red verify's hint restores only the attempt's own files: `git restore --source=<attempt-ref> -- <the task's paths>`, or `git apply .dk/runs/<run>/diff-at-failure.patch` when the attempt created a file. The old `git checkout <attempt-ref> -- .` restored the whole attempt tree and silently reverted uncommitted edits outside the task (#918).
- plan-gate judges a Codex shell call's relative writes in its `workdir` when the hook payload carries one (#889), and a `gh … --jq`/`-q`/`--template` filter is data, so a `>` in it is no write; a redirect after it still is.
- `dkify stage status` lists open due lines from verification notes, and the tasks the build plan or no stage names (#757).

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
