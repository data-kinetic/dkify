# Changelog

One section per version tag (`scripts/bump_version.py`). Newest first.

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
