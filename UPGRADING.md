# Installing and upgrading dkify

There are no wheels. **Versions are git tags** (`vX.Y.Z`, listed in [CHANGELOG.md](CHANGELOG.md)), and `main` is always installable. Installing and updating are the same command; `DKIFY_REF=vX.Y.Z` pins a machine to a version. A project's CI has its own pin: it runs the dkify commit in `.github/dkify.pin` (see [CI](#ci)).

## Install, or update

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
```

The repo is internal, so the one-liner goes through `gh`'s auth; run `gh auth login` first if it asks. The installer:

1. clones `main` (or `DKIFY_REF`) and stamps the build with its commit, so `dkify --version` shows `<version> (<sha>)`, e.g. `3.8.0 (8cd2f750abcd)`;
2. `uv tool install`s it, with Python 3.14 from uv, and fails without touching an existing install;
3. runs `dkify setup --sync-all`, which:
   - writes the central share (`~/.dk/share`) and the hook shim (`~/.dk/bin/dkify`);
   - re-renders every project registered on this machine (`~/.dk/projects.txt`; `init` and `adopt` register one). A project with a task open is skipped, and says so. An entry is dropped from the registry only when it is certainly no project: its directory is there without a `.dk/`, or it is under the temp directory. Each dropped path is named. One that cannot be reached (an unmounted volume, a share that is down) or has no `.dk/config.toml` for now is kept, listed and skipped. `dkify sync` in a project registers it again.

Needs `uv` and `git`; `gh` for the private repo. Re-run the same line to update.

| Variable | Effect |
|---|---|
| `DKIFY_REF=<branch or tag>` | install a version tag (e.g. `v3.8.0`) or another branch (`release/3.0`, the frozen 3.x line) |
| `DKIFY_SOURCE=~/Code/dkify` | install from a local checkout instead of GitHub |

`init`, `adopt` and `sync` never register a project under the temp directory (`$TMPDIR`) or a `pytest-of-*` directory, and say so: they are throwaways. Set `DKIFY_REGISTER_TEMP=1` in the environment to register one anyway.

Check it: `dkify --version` and `dkify doctor`. Doctor flags a missing hook shim, or a different `dkify` earlier on your PATH.

A `sync` that fails on a dkify bug restores the tree and records an incident with its traceback and the step it was on: `dkify feedback show <fp>` (it names the fingerprint).

**A second dkify beside the default one.** `DKIFY_HOME` moves dkify's home (share, shim, project registry) away from `~/.dk`. A hooks file that git may track (`.codex/hooks.json`, and `.claude/settings.json` when `commit_renders = true`) then still holds no path of your machine. Its commands read `PATH="${DKIFY_HOME:-$HOME/.dk}/bin:$PATH" dkify hook …`, so the file works for everyone who has it: the shim of the session's `DKIFY_HOME` answers, else the one in `~/.dk`, else the `dkify` on `PATH`. Start your agent with the same `DKIFY_HOME`, or keep a `dkify` on `PATH` that reaches that install; if neither is true, a hook reaches another dkify or none. `.claude/settings.local.json` is yours alone and keeps the shim's full path. With dkify in `~/.dk` nothing changes: the hooks stay `"$HOME/.dk/bin/dkify" hook …`.

## A new project

```bash
cd your-repo
dkify init                              # agents from ~/.dk/config.toml (default claude, codex)
dkify init --agents claude,codex,omp    # or choose; add --ci for .github/workflows/dk.yml
```

Then, in your agent: `/dk-constitution`, and `/dk-specify <brief>`, or `/dk-auto <brief>` then `/dk-build`.

### CI

`--ci` (or a repo that already has `.github/`) writes `.github/workflows/dk.yml` and `.github/dkify.pin`. Both are
yours from then on; `sync` never rewrites them. The workflow never passes without having checked:

- It installs the `data-kinetic/dkify` commit the pin names, the commit of the dkify that ran `init`. A branch would
  change what checks your project without a change to it. Bump the pin (a 40-hex commit) to upgrade CI's dkify; a pin
  that is not one fails the job. A dkify not installed by `install.sh` has no commit to write: `init` says so, and the
  job fails until you write one.
- `dkify check` fails when no error-severity tag is active: a run that enforced no tag is not a pass. Add or activate a
  tag, or set `check.require_tags = false` in `.dk/config.toml` if the project has none on purpose. The workflow also
  requires a `PASS` for the tags leg, so a pinned dkify older than this rule (3.7.2 and before reported no tag as
  `SKIP` and passed) cannot pass it either.

A `dk.yml` seeded before the pin installs `main`'s tip and passes with no tag. To take the new one, delete it and run
`dkify init --force --ci`.

## A project already on dkify 3.x (`.dk/config.yaml`, `.dk/manifest.json`)

After installing 3.5, 3.x projects still carry the old skills and hooks. Inside one, dkify's commands say to run `dkify adopt` (not `dkify init`), and `dkify init` refuses the tree (exit 2, even with `--force`): 3.5 rendered beside a live 3.x install is a half-migration. That is a tree with `.dk/manifest.json` beside `.dk/config.yaml` (or a `.dk/config.toml` you wrote), which is exactly what `adopt` takes. A `.dk/manifest.json` alone gives `adopt` nothing to read: `init`, `adopt` and the other commands call it a stray and name the fix, `rm .dk/manifest.json`, then `dkify init`. The hooks fail harmlessly and never block edits, but the old `/dk-*` skills call commands 3.5 removed (`dkify implement run`, `conductor`, `distributor`, `mesh`, `namespace`). Migrate each project once:

```bash
cd your-repo
git status                  # start clean, or at least know what is yours
dkify adopt --dry-run       # read the plan: what is created, deleted, kept, set aside
dkify adopt
git status                  # review, then commit it on its own
```

**`adopt` keeps:**

- `.dk/specs/`, `.dk/plans/`, `.dk/bugs/` and all of `.dk/memory/`, including `attribution.md` and the `README.md` 3.x seeded into `bugs/` and `plans/`;
- your content outside the generated markers in `AGENTS.md` and `CLAUDE.md`;
- your own hooks and settings;
- `.env.example` and `.gitignore`. 3.x's `.env.*` rule also hid `.env.example`, so `dkify sync` adds `!.env.example` to its block and the template can be committed. While the file holds values it stays ignored, and sync names each variable to move to `.env.local`.

**`adopt` converts:**

- `config.yaml` + `tags.yaml` → one `.dk/config.toml`. Tags keep their checks; manual legs keep their notes.
- Jev → the jev gate plugin (`[gates] plugins = ["jev"]`), only if 3.x ran it. Jev ran as a row of `.dk/gates.yaml`; `jev.mode: shadow` in `config.yaml` is 3.x's default and does not mean it ran. With the row switched off or missing, `adopt` carries nothing and says so: a listed plugin that is not installed fails every `dkify task verify`.
- Tag commands that ran tools from `.dk/.venv` → your project's `.venv`. Run `uv sync`.

**`adopt` tells you** when a tag leaves the edit hook. 3.x ran a tag's `command` check on every edit. 3.5's edit hook runs one only for a tag with `scope.include`, to keep an edit fast; a command with no scope runs in `dkify tag check` and `dkify check` (CI) instead. `adopt` converts such a tag unchanged and prints a note for each one. To keep it on every edit, add `scope = { include = ["**"] }` to the tag; the edit then waits for the command.

**If you already wrote a `.dk/config.toml`** while the 3.x install was still live, `adopt` runs the same sweep and keeps your file byte for byte. It prints one note for each tag or setting that `config.yaml` and `tags.yaml` carry and your `config.toml` lacks or states differently, with the TOML to add. Until then `dkify sync` writes nothing in that project, and `dkify doctor` and the sync row of `dkify check` name the 3.x install and `dkify adopt`: 3.5 rendered beside 3.x's hooks and skills is a half-migration.

**`adopt` removes** 3.x machinery that dkify wrote and you never changed: the manifest, rendered skills, scripts, templates, make files, the sqlite ledger, `.dk/.venv`, goose files and the `dkify mcp` server entries. A file counts as unchanged when its hash is the manifest's. A file whose hash an earlier `.dk/manifest.json` in your git history recorded for that same path (an older dkify's render a later one never rewrote) is not deleted: up to 3.0.0rc1, dkify could record a file you had edited as its own, so `adopt` moves it to `.dk/adopt-review/<path>` and lists it with the commit whose render it matched. The same goes for every file the manifest lists (generated, seeded or any other class; `.dk/memory/` is always kept, and merged files only lose dkify's block) when `.dk/manifest.json` itself was written by dkify 3.0.0rc1 or earlier, or names no version (`dkify_version`): its hashes may be your edits, so nothing it calls unchanged is deleted; each is set aside and listed, `--dry-run` included. Review those, and delete what holds nothing of yours. A directory that this empties is removed with its last file. The `kept` lines name only what is still there afterwards.

**`adopt` also looks for legacy `dk.*` renders** that dkify before 2.5.1 wrote and no `.dk/manifest.json` lists any more: `.claude/skills/dk.*/`, `.codex/skills/dk.*/`, `.agents/skills/dk.*/` and `.claude/commands/dk.*.md` (2.5.1 renamed them `dk-*` and left the old ones behind). A file whose bytes an earlier manifest in your git history recorded for that same path, or that match one of dkify's own 2.x renders (`share/data/legacy-renders.json`, every hash taken from a manifest in dkify's history and checked against the file committed beside it), is set aside in `.dk/adopt-review/<path>` like any older render and listed with what it matched; it is never deleted, since those manifests could record an edit as dkify's own. Anything else is kept and listed as "legacy dk.* render, not dkify's to remove: review and delete by hand". `--dry-run` lists both, and `--json` carries them as `legacy_renders` (`path`, `to`, which is null when the file was kept, and `matched`). A `dk.*` entry that is a symlink is never followed or moved: it is kept and named. If `adopt` cannot read a file, it stops before writing anything and names that file. On a project that has already been adopted, `dkify doctor` names a leftover `dk.*` render only when its bytes are provably dkify's (the same proof `adopt` uses), and gives the fix: review it, then `git rm -r` it. A `dk.*` skill of your own is never reported.

**`adopt` sets aside** your *edited* copies of dkify's own commands in `.dk/adopt-review/commands/`. It does not make them live, because a 3.x body would replace the 3.5 one and call removed commands. Read them, and move anything you still want into `.dk/overrides/commands/<name>.md`.

**A 3.x block with no 3.x install behind it** (`<!-- dk:generated:begin … -->` left in `AGENTS.md` or `CLAUDE.md` after `.dk/manifest.json` was deleted by hand) needs no `adopt`: `dkify sync` puts the 3.5 block in its place in `AGENTS.md`, removes it from `CLAUDE.md`, keeps everything outside it, and copies the file as it was to `.dk/runs/backup/` first.

**After adopting:**

1. `dkify doctor` and `dkify check`.
2. If your tags run tests against a database or service, check their commands in `.dk/config.toml` still point at the right one.
3. Port any custom gates from the old `.dk/gates.yaml` into `[gates]` (`dkify config explain gates.extra`).
4. Codex users: open the repo in codex once, trust it, and approve dkify's hooks in `/hooks`.
5. OMP or Codex users: pin real models per lane, or every lane runs the session's model: `dkify config set --machine lanes.mid.omp <model id>`, and so on.

## Going back to 3.x

The 3.x line lives on branch `release/3.0`, with its own installer:

```bash
gh api -H 'Accept: application/vnd.github.raw' 'repos/data-kinetic/dkify/contents/install.sh?ref=release/3.0' \
  | DKIFY_REF=release/3.0 bash
```

A project you have already adopted stays on 3.5's layout. Revert its adopt commit to go back.

## Upgrading to 3.8.0

Re-run the installer, then do this once in each project:

1. **`dkify doctor`.** 3.8.0 refuses config values that 3.7 read silently: a misspelt choice (`plan_gate = "brnch"`), the wrong type (`commit_renders = "false"`, `max_workers = "4"`) or a file that won't parse. Each refusal names the file and the `dkify config set`/`unset` that fixes it. Until it is fixed, the plan and tag gates block every edit except one to the config file itself.
2. **`dkify check` fails when no error-severity tag is active.** Run `/dk-constitution` to add tags, or set `check.require_tags = false` if the project has none on purpose. A seeded `dk.yml` now installs the dkify commit in `.github/dkify.pin`, not `main`'s tip.
3. **Plugin gates time out.** A `[gates] plugins` judge that runs past `plugin_timeout_s` (300 s) fails the task. Raise the value if a judge needs longer.
4. **Children have no controlling terminal.** A plugin or hook that opens `/dev/tty` now gets an error.
5. **3.x trees:** `dkify init` refuses a tree holding a 3.x install and names `dkify adopt`. A lone stray `.dk/manifest.json` is named, along with how to remove it. `adopt` sets aside, and never deletes, any file that a 3.0.0rc1-or-older manifest (or an earlier render in git) recorded, because those versions recorded edited bytes as dkify's own. Review `.dk/adopt-review/` after adopting.

### 3.7.0: Jev is a connector

Jev left dkify core. To keep it judging tasks:

1. Point dkify at the marketplace that holds it: `dkify config set marketplace.sources '["data-kinetic/dk-harnesses"]'` (or add it to your list).
2. Run `dkify plugin add jev`, then `dkify config set gates.plugins '["jev"]'`.
3. Move any `[jev]` settings (mode, model, on_error) to `.dk/plugins/jev/jev.yaml`. `dkify doctor` flags a leftover `[jev]` table.

Without the connector, `task verify` runs your gates as before, with no Jev.

## What changed in 3.5, in one screen

- **The agent does the work; dkify reports and verifies.** There is no headless implement, swarm or auto runner: `/dk-implement`, `/dk-swarm` and `/dk-build` run in your agent's own session, and spawn its own subagents.
- **One config file**, `.dk/config.toml`, layered over `~/.dk/config.toml`. `dkify config explain <key>` documents every key. A key with a fixed set of values (`guards.plan_gate`, `nudge.mode`, `capture.mode`, `agents`, …) takes no other: `dkify config set` writes nothing, `dkify check` fails, `dkify doctor` names the value and its layer, and what reads the key stops instead of reading a misspelt value as a default (`plan_gate = "brnch"` used to mean `feature`; it now blocks every edit but one to a config file, and says why). A value of the wrong type gets the same four refusals: a key takes the type of its default, so `commit_renders = "false"` (a string, which used to mean true) and `swarm.max_workers = "4"` are refused; seconds, megabytes and days also take a fraction. A config file that cannot be read, in any layer (`.dk/config.toml`, `.dk/config.local.toml`, `~/.dk/config.toml`), stops every command with the file, the line and the parse error (exit 2), and the plan-gate and tag-gate hooks block until it is fixed; an edit to a config file itself always passes, and the Stop hook skips its nudge and says so once. Every refusal names the file that holds the value and the `dkify config set`/`unset` that mends it. Run `dkify doctor` once after updating.
- **Installed once, overridable per repo.** Shared commands and templates live in `~/.dk/share`; a file at the same path under `.dk/overrides/` wins.
- **Hooks block** (exit 2) edits without a plan, and feed tag violations back, on Claude Code, Codex (after trust) and OMP. Where the plan gate has no branch to judge by (no git, a detached HEAD, no default branch) a code edit passes: the gate says so once a session in the agent's own interface, and records each such edit as `hook.unjudged` in `.dk/runs/events.jsonl`.
- **Every task attempt is logged** to `.dk/runs/tasks.jsonl`: `dkify report review`, `dkify dashboard --serve`, `dkify watch`, and nudges to keep work moving.
- **Decisions are files, and lessons merge by union** (#706). `sh "$(dkify path --packaged scripts/decisions.sh)" new "<title>"` writes `.dk/memory/decisions/<yyyy-mm-dd>-<slug>.md`, cited as `D-<yyyy-mm-dd>-<slug>`, so two branches that each record one merge without a conflict or a renumber. Its `list` and `show` read the numbered `.dk/memory/decisions.md` too, so `D014` still resolves; no command rewrites that file, and a new project no longer gets one. `dkify sync` also keeps a block in `.gitattributes` giving `.dk/memory/lessons.md` git's union merge driver: commit that file once. A lesson removed beside another branch's append comes back after the merge. Codex asks before running the script, as it does for `stage-evidence.sh`.
- **A merge or rebase of the default branch is NOT VERIFIED until a full run** (#708). `dkify tasks`, `dkify stage close`, the dashboard and `dkify report log` say `NOT VERIFIED: HEAD took in origin/main at <fork> …` when HEAD took in the default branch and no run of every gate covers the merged tree, and `stage close` refuses. `dkify gates run` records a clean full run (no `--only`, no `--base`, a tree clean outside dkify's own paths); on such a tree its changed-only gates check the branch's files since the fork instead of nothing. A full `task verify` and `swarm merge` count too. The record is `.dk/runs/full-gates.jsonl`, per checkout, so a fresh clone shows nothing until its first run. `/dk-build` merges the default branch in and runs `dkify gates run` before `stage close`.
- **A signal to dkify ends what it started.** Gates, `[gates] teardown`, `worktree_setup`, tag commands, `plugin exec` (uv and the plugin), the harness CLI probe, nudge generators and dkify's own git calls (with their hooks) each lead their own session. SIGINT, SIGTERM or SIGHUP sent to dkify alone reaches all of it: the same signal, 5 s, then SIGKILL, and the command exits 128 + the signal. `gates run` and `task verify` report the gate as `interrupted`; nothing is committed or rolled back. Such a child has no controlling terminal, so a plugin or hook that opens `/dev/tty` gets an error.
- **Plugin gates (`[gates] plugins`) are bounded and never silent.** Each may run `[gates] plugin_timeout_s` (300 s); then it and all it started are stopped, and the gate is a `timeout` that fails the task. One that exits 0 without judging (a `skipped`, `error` or no verdict) is named in `task verify`'s result, under "Did not judge" in `dkify report review`, in `dkify report log` and on the dashboard. A Ctrl-C during `plugin add`, `update` or `remove` restores the tree, as before, and now exits 130 instead of 1.
- **A git worktree belongs to its main checkout's DK-OS connection.** dkify reads the connection (`.dk/runs/ops/`: server config, locks, egress, the session brief) in the main checkout, the parent of `git rev-parse --git-common-dir`, and copies nothing of it into the worktree. A plugin gets the worktree as `DK_PROJECT_ROOT` and the main checkout as the new `DK_CONNECTION_ROOT`; a connector reads its connection there. While connected, no plugin gets `OPENROUTER_API_KEY` (D034).
- **Attempt refs are counted and can go once landed.** `dkify doctor` reports how many `refs/dkify/attempts/*` there are, their size (what `git rev-list --disk-usage` says only they reach) and the oldest's age, and warns past `retention.attempt_refs_warn` (200). `dkify report prune --landed` also deletes the refs of tasks that have landed as `dkify tasks` sees it: the row ticked, or the done commit in HEAD (a lane whose merge conflicted keeps its refs). A ref no attempt record names is kept, and a ref git refuses to delete is reported as a failure (exit 1).
- **A JS lockfile without `[execution] worktree_setup` is named.** `dkify doctor` names `pnpm-lock.yaml`, `package-lock.json`, `yarn.lock` or `bun.lock(b)` when nothing sets up a swarm or lane worktree, with the frozen install to set (`pnpm install --frozen-lockfile --prefer-offline`, `npm ci --prefer-offline`, `yarn install --immutable` for Yarn 2+ or `--frozen-lockfile` for classic, `bun install --frozen-lockfile`). It is a warning once a swarm has run here or `[build] mode` is `swarm` or `lane`, and an info line before that. A gate whose tool is missing in a worktree, with no `worktree_setup`, says the worktree may be missing its dependencies.
- **The Stop hook's nudge is paced and bounded, and never strands a session.** A stop that ends the agent's own turn always gets its nudge; `max_per_hour` is a ceiling on every stop, and `nudge.min_interval_s` (120 s, doubled for each nudge in a row without progress) holds only continuations (`stop_hook_active`). A gate counts as progress only when it failed in the task's previous attempt and passes now. Because a hold ends the turn and nothing re-runs the hook, every hold in the hook tells a human once per stall ("dkify paused nudges: last one 30 s ago; next allowed in 90 s"), and so does a stop hook with no allowed generator. When the state packet is the last nudge's and nothing progressed, no model call is made: a continuation is held (`no change`, counted toward `max_consecutive`), the agent's own stop hands off. Progress is a commit run that is not only `docs(...)` checkpoints, a row's status, a blocker's status, the stage pointer or pipeline state, `memory/build.json` without its timestamps, a passing gate, or a judge verdict that passes or changes. The packet leaves out failures of tasks that have landed since and the hook's own `hook.block` events, reads only the tail of `events.jsonl`, and during a swarm wave reads the worker worktrees' runs (their gate logs in their worktree). In the hook the generator gets at most the hook's 30 s timeout less 5 s and its time is not charged to the 80 ms hook budget (`hook_slow` records it as `generator_ms`, beside `tag_commands_ms`); `nudges.jsonl` records `generator_ms`, and `dkify doctor` says what the hook allows. Every string of the packet is redacted before it leaves: secrets, then every `must = "absent"` grep of an active error-severity tag (line-anchored). `nudge.allowed_via` (default: the configured agents, plus an explicit `via`) bounds where it goes: a set `OPENROUTER_API_KEY` or a DK-OS connection alone sends nothing; no call (claude, codex, OpenRouter, or `nudge --send`) goes through the DK-OS gateway unless the list has `"dkos"`, so a connected project adds it, and a `via` not in the list is refused when the config is read. On Claude Code, `/dk-build` claims `.dk/runs/nudge.auto` for its session (a new UserPromptSubmit hook, rendered with `|| true` so an older dkify never blocks a prompt: run `dkify sync`; an unknown `dkify hook` name now exits 1, not 2); a marker another session claimed, or one idle past `nudge.auto_ttl_hours` (12), is ignored, and `dkify doctor` names a stale one, or one claimed by a session that is no longer the latest. `dkify report review` and the dashboard show nudges held (by rail), handed off, followed by progress, whether a nudge's named task or command was acted on, model calls avoided and the median generator time.
- **Swarm verify waits are deterministic** (3.8.1). `dkify swarm prepare` writes into each brief the shell-tool timeout for `task verify`, from `[gates]` (every gate's `timeout_s`, the budget wait, plugin gates, the teardown and a minute, at most 600000 ms; `dkify --json gates list` reports it as `verify_timeout_ms` for `/dk-implement`). Workers run verify in the foreground and never write their own wait loop. If it is backgrounded anyway, `dkify task wait <T> [--timeout S]` blocks until the attempt is recorded and prints it: exit 0 done, 1 not done, 2 no verify running or recorded, 4 timed out (run it again). A worker sends its final line once; verify leaves `.dk/runs/current/<T>.reported`. `[gates] lane` (e.g. `["typecheck", "test:changed"]`) is the cheaper set a swarm lane's verify runs; `dkify swarm merge` then runs every configured gate on the merged head (run it with the prepare result's `merge_timeout_ms`). Anything but a pass is exit 1 naming the gate and leaves the run `unverified` (`NOT VERIFIED` in `swarm status`, `full_gates` in `swarm.json`; the lanes stay merged and ticked); the next `swarm prepare` and `stage close` refuse, `dkify tasks` and the dashboard flag it, until `swarm merge --run <run>`, re-run on a clean, committed lead branch, passes. Attempts carry `verify_ms`; `dkify doctor` warns when the median outlasts Claude Code's 120 s tool timeout, or when the gates' timeouts add up past 600 s.
- **`swarm prepare` refuses an uncommitted `tasks.md`** (3.8.1, #669). The lanes start from HEAD, and prepare used to stash every uncommitted change, so a row you had just added was missing from the lanes and from your tree until merge or abort. Now, when the feature's `tasks.md` or a file the wave's tasks declare has uncommitted changes, it exits 2 naming them and the commit that fixes it (`git add -- <files> && git commit …`), and stashes and creates nothing. Other uncommitted work is stashed and restored as before.
- **`feature new` counts the specs on every branch it holds, and names the branches it has not fetched** (#704). The number now also covers `.dk/specs/` at the tip of every local and remote-tracking branch, of every live branch of origin this clone holds, and on disk in this clone's other worktrees, so a spec on a branch whose name carries no number is no longer invisible. Two warnings are new, and the feature is created either way: `origin has <n> branch(es) this clone has not fetched (<names>): their specs were not checked, so the number may be taken there; fetch to check it (git fetch origin)`, and `could not read .dk/specs on this clone's branches; the feature number was checked against branch names only`. Run `git fetch origin` first; `/dk-specify` now does.
- **Removed:** the distributor/dkd, the mesh and fleet, the sqlite store, packs, releases and pins, per-project venvs, and goose. DK-OS connection moves to `dkify-ops` (`dkify connect`).
