# Installing and upgrading dkify

There are no published wheels or GitHub Releases while the owner’s release freeze remains. **Versions are git tags** (`vX.Y.Z`, listed in [CHANGELOG.md](CHANGELOG.md)), and `main` is the default source for authorized installations. The repository is currently internal and restricted. The installer accepts branch/tag names (`DKIFY_REF=vX.Y.Z`), not arbitrary commit SHAs. A project's CI has its own pin: it builds the dkify commit written in `.github/workflows/dk.yml` and `.github/dkify.pin` (see [CI](#ci)).

## Install, or update

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
```

That one-liner uses optional `gh` authentication; the account must currently have repository access. Git and uv are required. Ordinary Git credentials also work, without `gh` or `curl`:

```bash
git clone https://github.com/data-kinetic/dkify.git
cd dkify
bash install.sh
```

Once the repository is public, the same route needs no GitHub account or authentication. These instructions do not claim current anonymous access. The installer:

1. clones `main` (or `DKIFY_REF`) and stamps the build with its commit, so `dkify --version` shows `<version> (<sha>)`, e.g. `3.8.0 (8cd2f750abcd)`;
2. force-installs it with `uv tool install`, using Python 3.14 from uv; this existing installer path has no guided-upgrade recovery guarantee;
3. runs `dkify setup --sync-all`, which:
   - replaces the central share (`~/.dk/share`) and writes the hook shim (`~/.dk/bin/dkify`), preserving existing machine `config.toml` and `constitution.md`;
   - deletes dkify 3.0's leftovers from `~/.dk` (`mesh-cache/`, `mesh-queue/`, `namespace.yaml*`, `services/`, `sessions.jsonl`, `dkify-install.json`, `upgrade.log`, `credentials.json`) and names each one. Nothing since 3.5 reads them; a dkify 3.0 CLI on the same machine loses its registry and DK-OS token. `dkify clean --legacy --dry-run` lists them first, and `dkify clean --legacy` deletes them on its own;
   - re-renders every project registered on this machine (`~/.dk/projects.txt`; `init` registers one). A project with a task open is skipped, and says so. An entry is dropped from the registry only when it is certainly no project: its directory is there without a `.dk/`, or it is under the temp directory. Each dropped path is named. One that cannot be reached (an unmounted volume, a share that is down) or has no `.dk/config.toml` for now is kept, listed and skipped. `dkify sync` in a project registers it again.

`gh` is only an optional credential helper for remote GitHub installs; local-checkout installs never consult it. Re-running this line keeps the existing noninteractive `setup --sync-all` behavior. For a reviewed update, use the guided path below.

| Variable | Effect |
|---|---|
| `DKIFY_REF=<branch or tag>` | install a version tag (e.g. `v3.8.0`) or another branch (`release/3.0`, the frozen 3.x line) |
| `DKIFY_SOURCE=~/Code/dkify` | clone a local Git checkout instead of GitHub; the selected branch/tag must exist there |

The default installer clones the canonical remote and records HTTPS provenance. To use a local Git checkout instead, run `DKIFY_SOURCE="$PWD" bash install.sh` there. A `DKIFY_SOURCE` installation records a `file://` build stamp. That local stamp is intentionally not trusted upstream provenance for reviewed automatic activation. Re-running the installer does not confer reviewed upgrade/recovery guarantees. Ordinary setup/init/sync needs no private integration or agent executable.

`init` and `sync` normally exclude projects under the temp directory (`$TMPDIR`) or a `pytest-of-*` directory from registration, and say so: they are throwaways. Set `DKIFY_REGISTER_TEMP=1` in the environment to register one anyway. Worktrees under `.dk/runs/` are always excluded, including with that override.

Check it: `dkify --version` and `dkify doctor`. Doctor flags a missing hook shim, or a different `dkify` earlier on your PATH.

A `sync` that fails on a dkify bug restores the tree and records an incident with its traceback and the step it was on: `dkify feedback show <fp>` (it names the fingerprint).

**A second dkify beside the default one.** `DKIFY_HOME` moves dkify's home (share, shim, project registry) away from `~/.dk`. A hooks file that git may track (`.codex/hooks.json`, and `.claude/settings.json` when `commit_renders = true`) then still holds no path of your machine. Its commands read `PATH="${DKIFY_HOME:-$HOME/.dk}/bin:$PATH" dkify hook …`, so the file works for everyone who has it: the shim of the session's `DKIFY_HOME` answers, else the one in `~/.dk`, else the `dkify` on `PATH`. Start your agent with the same `DKIFY_HOME`, or keep a `dkify` on `PATH` that reaches that install; if neither is true, a hook reaches another dkify or none. `.claude/settings.local.json` is yours alone and keeps the shim's full path. With dkify in `~/.dk` nothing changes: the hooks stay `"$HOME/.dk/bin/dkify" hook …`.

## Reviewed upgrade

`dkify upgrade --check` compares the installed and trusted upstream identities, including a new commit with the same version. The default target is `main`; `--ref` accepts a branch, tag or full commit. Discovery requires trusted source evidence; cached staging is not a general offline discovery guarantee. Unknown provenance or missing source evidence is a precondition failure, never “up to date.”

```bash
dkify upgrade --check
dkify upgrade --plan /private/path/upgrade.json --all
# Review the private plan, findings, excluded roots and action_digest first.
dkify upgrade --apply /private/path/upgrade.json --yes
```

Use repeated `--project /absolute/registered/root` instead of `--all` to select roots. Omitting both selects no project migrations. Selection does not isolate the shared runtime: excluded, unreachable and unregistered consumers still use the changed installation, with compatibility unverified. Known active tasks, swarms and worktrees block activation; stop external agent sessions before the fresh check. No registry entry is silently pruned by this workflow.

On a terminal, `dkify upgrade` offers project selection, review, back/cancel and explicit consent; curses has a numbered-prompt fallback. With redirected input/output or global `--json`, it defaults to check and never waits for a decision. Mutations require `--yes` in automation. That flag records consent to the exact immutable target, actions and shared impact; it bypasses no ownership, activity, stale-input or recovery check. Do not edit the original plan: changed inputs need a fresh plan and review.

### Auto-forward

A machine moves to the newest build on its channel by itself, at most once a day, through exactly the path above —
there is no second updater. `dkify upgrade --auto` is the check. The session start every agent fires first,
`dkify hook brief`, starts it detached — its own session, its output in `$DKIFY_HOME/auto-forward.log`, under the
lock `$DKIFY_HOME/auto-forward.lock` that the child keeps, so two sessions on one machine never race — and a
scheduled job may run it too. It never prompts:

```bash
dkify upgrade --auto      # the once-a-day check: one line, and at most one build a day
dkify upgrade --status    # the policy's one line, touching nothing
```

The check applies nothing, and says why, when:

- a check already ran in the last 24 hours — the stamp `$DKIFY_HOME/auto-forward.json` is the gate, written before
  the attempt, so a check that failed is not retried until tomorrow;
- a row is open in any project this machine knows — a `task begin` no verify closed, a `task verify` running, or a
  swarm run not merged;
- the machine opted out: `[upgrade] auto = false` in `~/.dk/config.toml`;
- the repo opted out: `[dkify] hold = "<reason>"` in its `.dk/config.toml` (a reason, printed and never parsed).

`dkify upgrade --status` prints `auto-forward: on; next check at …; last applied …; rolled back … (reason)`, and names
the layer that set an opt-out. `dkify config explain upgrade.auto` and `dkify config explain dkify.hold` document the
two keys. After applying, the new build proves itself: `dkify --version` must run and `dkify doctor` at machine scope
must report no **error** — a warning is not a reason to roll back, and a repo that was already red cannot roll back a
good build. When either fails, the run's own run-root `recovery-command.txt` rolls the build back, the stamp records
`rolled_back` with the reason, and the private run folder stays for inspection. The hook that starts the check says
nothing and returns what it always returned: a child that cannot start, a config nobody can read and a rollback
in the child are all the log's business.

### Support matrix

| Surface | Reviewed automatic support | Preserved/manual route |
|---|---|---|
| Shared activation | Verified noneditable `uv-tool` source install with complete artifact/ownership evidence; exact measured environment below | Editable, unknown-provenance, foreign/modified environments or unmeasured platforms: preview and manual installation after backup/review |
| Modern `.dk/config.toml` project | Target-supported, ownership-proven generated files and managed AGENTS block; reversible `sync.preview.v1` actions | Edited/foreign files, dirty overlapping paths and malformed ownership stay unchanged for review |
| TOML settings | Classify all layers/origins, inherited default changes, explicit choices and server locks; preserved known values can be verified | No automatic TOML key/value conversion in v1. Unknown/deprecated/unsupported choices require a reviewed `config set`/`unset` or manual patch and fresh plan |
| Machine share and shim | Owned publication with additive build/share receipts; same-version commit changes are recognized; caches retained | Modified share/shim and unknown global folders remain for manual review; upgrade does not run setup’s legacy purge |
| Agents, hooks, CI and policy | Render selected configured supported adapters; retain explicit agent/model choices | Missing binaries, exact hook trust, CI pins/workflows and memory repairs need separate action; no provider/credential installation |
| Historical 3.x/YAML | No automatic conversion | Use the 3.8.x adoption bridge or manual route below; unrelated application manifests are ordinary files |

Automatic activation is deliberately restricted to **macOS 26.5.1 arm64**, **uv 0.12.6 (`7938ca5d5`, aarch64-apple-darwin)**, **Python 3.12.14 or 3.14.7**, and **PyYAML 6.0.3**. Preparation must also prove the actual old installation reconstructs offline and matches its reviewed bytes/modes. A successful reconstruction on another combination does not expand this measured activation allowlist. Retained private reconstruction wheels are recovery artifacts, not published distribution wheels.

### Recovery and completion

Plans and run material are private: `$DKIFY_HOME/upgrades/<run-id>/` (default `~/.dk/upgrades/`), directories 0700 and sensitive files 0600. Keep the original plan, `run.json`, backups, recovery evidence/artifacts and controller until recovery is no longer needed. Preparation verifies offline reconstruction before activation and retains an external base-Python controller outside the replaced tool environment.

If the CLI still runs, inspect the run’s findings, then use `dkify upgrade --resume RUN_ID --yes` to continue the pinned remaining scope, or `dkify upgrade --rollback RUN_ID --yes` to review/restore compatible surfaces in reverse order. Both require fresh operation-specific consent/checks. Reapplying a completed plan verifies postimages and reports no further changes; a restored run rejects forward apply/resume and needs a fresh plan.

If `dkify` is unavailable, read the **run-root `recovery-command.txt`** and execute its exact retained command from a trusted shell after reviewing the paths. It includes the quoted `DKIFY_HOME` assignment and absolute base-Python invocation for the retained rollback controller; it does not require importing the failed tool environment. Keep its quoting intact. The nested `recovery/recovery-command.txt` is a lower-level runtime helper; prefer the run-root controller so project/share restoration precedes old-runtime restoration. Do not invent a recovery CLI command on a missing binary.

Recovery automatically handles measured, image-compatible installer interruptions. It refuses an unrecognized existing zero-byte/partial file, a subsequent edit, a missing/corrupt artifact or incompatible restoration rather than overwriting it. This is not universal power-loss recovery. For a refusal: stop work, preserve/copy the private run and affected environment, compare the named path and recorded images/modes with recovery evidence, and resolve only the identified conflict after review. If ownership cannot be established, manually reinstall the reviewed prior source/runtime into a separately backed-up installation, restore only reviewed project/share backups in compatible order, then run doctor/sync checks. Never delete the environment or force a helper merely to bypass image checks; report recovery as unverified until fresh proof passes.

Completion lists every selected root and retains exclusions, warnings, validation and next actions:

| Outcome | Meaning / next action |
|---|---|
| `verified` | Required target postimages and doctor/sync proof passed; advisory CI/model warnings can remain visible |
| `deferred` | A manual action remains; review it with `$dk-upgrade` and create a fresh plan for new repairs |
| `blocked` | Prerequisite or proof is unavailable; repair the named issue, then resume after review |
| `awaiting-trust` | Approve the current hooks in the agent UI (Codex `/hooks`), then revalidate |
| `failed` | Required validation failed; inspect evidence, repair/review or roll back |

Exit 0 means current/successful plan/verified selected scope or restoration; exit 1 means update available, actionable findings, partial completion or recovery conflict; exit 2 means usage/precondition/missing consent/stale or unsupported evidence. A plan with findings is still useful. Excluded-root uncertainty and advisory warnings can coexist with completion of the selected scope. Global `--json` emits NDJSON. Signals follow the process-group contract and leave durable evidence; inspect the journal before retrying.

Use `$dk-upgrade <plan-or-run-path>` in the current agent session for scoped alignment repairs. Optionally use `$dk-memory-audit <scope and report destination>` for evidence-linked recommendations. The audit leaves source memories and policy unchanged; applying its recommendations needs separate authorization. In Claude use `/dk-upgrade` and `/dk-memory-audit`.

## A new project

```bash
cd your-repo
dkify init                              # agents from ~/.dk/config.toml (default claude, codex)
dkify init --agents claude,codex,omp    # or choose; add --ci for .github/workflows/dk.yml
```

Follow [the beta getting-started guide](GETTING_STARTED.md) to configure gates and tags, approve agent hooks and build a first feature. In Codex use `$dk-constitution` and `$dk-auto <brief>` then `$dk-build`; in Claude use `/dk-constitution` and `/dk-auto <brief>` then `/dk-build`.

### CI

`--ci` (or a repo that already has `.github/`) writes `.github/workflows/dk.yml` and `.github/dkify.pin`. Both are
yours from then on; `sync` never rewrites them. The workflow never passes without having checked:

- It builds the `data-kinetic/dkify` commit that `init` wrote, the build commit of the dkify that ran it. A branch would
  change what checks your project without a change to it. To upgrade CI's dkify, change that commit in three places:
  `DKIFY_COMMIT` in `dk.yml`, the `ref:` of the dkify checkout in `dk.yml`, and `.github/dkify.pin`. A value that is
  not a 40-hex commit, or places that disagree, fail the job. A dkify with no build commit (a source checkout) writes
  the packaged template's commit and says so.
- Every download is hash-checked (uv by checksum; dkify's build and runtime dependencies against that commit's
  `containers/dkify/build-constraints.txt` and `uv.lock`) and every action is pinned to a commit. A commit older than
  75c944f1 has no build constraints and cannot be installed this way; the job says to pin a newer one.
- While `data-kinetic/dkify` is private, a repository outside data-kinetic needs the secret `DKIFY_TOKEN`: a
  fine-grained token with Contents: read on it. Without it the checkout fails and the job names the token used.
  Each client gets its own read-only token, so one can be revoked without touching the others. To create one: GitHub,
  Settings, Developer settings, Fine-grained personal access tokens; resource owner `data-kinetic`; repository access
  only `data-kinetic/dkify`; permission Contents read-only and nothing else; the longest expiry the organisation allows.
  Store it as the `DKIFY_TOKEN` secret of the client's repository or organisation, and renew it before it expires.
- `dkify check` fails by default when no error-severity tag is active. Add or activate an appropriate tag. Setting
  `check.require_tags = false` permits an intentional tagless local check, but the seeded workflow still requires
  a `PASS` for the tags leg; a tagless project must also deliberately review its CI policy. A pinned dkify older
  than this rule (3.7.2 and before reported no tag as `SKIP` and passed) cannot pass the seeded workflow either.

A `dk.yml` seeded before the pin installs `main`'s tip and passes with no tag. To take the new one, delete it and
`.github/dkify.pin`, then run `dkify init --force --ci` with a dkify that has the hash-checked install.

## A project already on dkify 3.x (`.dk/config.yaml`, `.dk/manifest.json`)

`dkify adopt` is retired in 3.9: the command, its `.dk/adopt-review/` output and `share/data/legacy-renders.json` are gone from the package. A project is a dkify 3.x install only when its `.dk/manifest.json` is JSON carrying 3.x's install record (`dkify_version` and an `entries` map); an app's own `.dk/manifest.json` is an ordinary file that `init`, `sync`, `doctor` and `check` never refuse or warn about (#733). Beside a real 3.x install, `init` refuses (exit 2), `sync` writes nothing, and `doctor` and the sync row of `dkify check` point here.

Migrate each 3.x project once, in one of two ways:

1. Install dkify 3.8.x (`DKIFY_REF=v3.8.1 bash install.sh`), run `dkify adopt --dry-run` and then `dkify adopt` in the project, commit the result, then upgrade to 3.9 and run `dkify sync`. 3.8's adopt keeps your files, converts `config.yaml` and `tags.yaml` to `.dk/config.toml`, removes 3.x machinery you never changed and sets edited copies aside in `.dk/adopt-review/`.
2. From a dkify checkout, read or run the archived `python3 scripts/archive/adopt_3x.py`. It is not packaged or tested, was written as a dkify module and may not run cleanly against 3.9; it is kept for reference.

**After migrating:**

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

A project you have already migrated stays on 3.5's layout. Revert its migration commit to go back.

## The release image

From the first release after this change, every release `vX.Y.Z` also publishes `ghcr.io/data-kinetic/dkify`, a private container image of that exact commit (`linux/amd64` and `linux/arm64`). Image visibility remains separate from any future repository publication. Nothing about installing with `install.sh` changes.

- **Pin by digest.** The release-image run summary and its 90-day `release-image-record` artifact carry the digest to pin (`reference`), each platform digest and attestation links in `image.json`. Keep that record with your pin. The GitHub Release and wheel-asset freeze remains. Tags `vX.Y.Z` and the full commit point at the same digest and never move; there is no `latest`.
- **It is reproducible.** Rebuilding the tag with `python3 scripts/release_image.py reproduce --tag vX.Y.Z` gives the same digest. The release workflow checks this before it pushes anything.
- **It carries proof.** Build provenance on the index and an SBOM per platform: `gh attestation verify oci://ghcr.io/data-kinetic/dkify@sha256:<digest> -R data-kinetic/dkify --source-ref refs/tags/vX.Y.Z`.
- **Every pull request builds it.** The `image / build` check builds and smoke-tests both platforms and pushes nothing.
- **Container availability and owner steps** are described in [the container guide](containers/dkify/README.md).

## Upgrading to 3.8.0

Re-run the installer, then do this once in each project:

1. **`dkify doctor`.** 3.8.0 refuses config values that 3.7 read silently: a misspelt choice (`plan_gate = "brnch"`), the wrong type (`commit_renders = "false"`, `max_workers = "4"`) or a file that won't parse. Each refusal names the file and the `dkify config set`/`unset` that fixes it. Until it is fixed, the plan and tag gates block every edit except one to the config file itself.
2. **`dkify check` fails when no error-severity tag is active.** Run `/dk-constitution` to add tags, or set `check.require_tags = false` if the project has none on purpose. A seeded `dk.yml` now installs the dkify commit written in it and in `.github/dkify.pin`, not `main`'s tip, and checks every download against a hash (see [CI](#ci)).
3. **Plugin gates time out.** A `[gates] plugins` judge that runs past `plugin_timeout_s` (300 s) fails the task. Raise the value if a judge needs longer.
4. **Children have no controlling terminal.** A plugin or hook that opens `/dev/tty` now gets an error.
5. **3.x trees:** `dkify init` refuses a tree holding a 3.x install and (3.9 retired `dkify adopt`; see the 3.x section above).

### 3.9: decision ids and merges of the default branch

- **Decisions and lessons take date-slug ids** (#706). `/dk-plan`, `/dk-constitution`, `/dk-stage`, `/dk-build` and `/lessons-learned` now write `## D-YYYYMMDD-<slug> — <title>` and `## L-YYYYMMDD-<slug> — <title>` instead of the next number, so two branches never take the same id. Your existing `D###` and `L###` entries keep their ids: never renumber them, and cite either shape by id. `dkify sync` adds `merge=union` lines for `.dk/memory/decisions.md` and `lessons.md` to `.gitattributes` (only the missing lines, the rest is yours): commit it, and parallel appends merge without a conflict.
- **Merging the default branch is NOT VERIFIED until the full gates pass** (#708, the #666 record). After you merge `main` into a feature branch, `dkify tasks` says NOT VERIFIED and `dkify stage close` refuses, until `dkify gates run` (every gate, no `--only`) is green on that head; a red run names the failing gate. Each full run writes `.dk/runs/full-gates.json` (verdict, failed gate, head), as a swarm merge's full gates do.

### Next release: `dkify feature rename` carries its records

- **Headers follow in the template's form.** The backticked `**Feature**:` value (the form `templates/spec.md` writes) and a first-line title that names the feature are rewritten; the `**Branch**:` value on the same line is left, because that branch still exists.
- **A number alone renumbers.** `dkify feature rename 003 004` makes `004-<slug>`, and refuses a number another branch, another clone's specs or another worktree already uses, naming the next free one.
- **The records follow, append-only.** `.dk/runs/tasks.jsonl` keeps every line it had, under the old name. For each task, its latest attempt is appended under the new name with `renamed_from`, so a held task stays held, a task awaiting a merge stays awaiting it, and the next attempt keeps counting. `tasks.jsonl` grows by the number of tasks; `report` and `usage` do not count a carried line as an attempt. When the active feature, or the branch, had the old name, the new name becomes the active feature.
- **Other checkouts run it once.** After a clone or worktree takes the rename commit, `dkify feature rename <old> <new>` there finds the folder moved and carries only that checkout's records.
- **It lists what it left.** Every other match of the old name or of `feature <NNN>` is printed as `path:line: text` under `fixtures`, `tests`, `docs` or `code` (and as `matches` in `--json`), with the commit for the staged move and the commands for a new branch. Plugins keep their own records under the old name.

### 3.9: the product model

- **`dkify model show` names the spec that last changed each node.** Each node gains `spec`: the feature folder its last commit touched, or `null` (`spec: not recorded` in the human line) when that commit touched none.
- **A `**Tests**:` entry that names no real test fails the `model` leg** of `dkify check`: `<area>/<name>: **Tests** names <entry>, which is not there`. The entry is `path` or `path::name`; the file must exist and hold `name`. Fix the entry or write the test.
- **A citation needs a slash.** `[model: <area>/<name>]` cites a node; `[model:mid]`, a task's lane marker quoted in a spec, no longer counts, so two specs that quote lanes do not warn about each other.
- **Overlaps are found from CI's detached checkout too.** The warning that two open features cite one node now covers the active feature and every feature whose spec the change touches.
- **Generated lines come from the project's own renderer.** A node may cite a script that writes a table from a config file between its own markers, with a check mode that a `command` tag runs in `dkify check`; a hand edit or an unrendered config change then fails. `tests/fixtures/model-example/` is the pattern.
- **`/dk-model init` seeds a project's model** from its grounding notes and code, and **`update <area>/<name>`** brings the nodes a change touched up to date. `/dk-specify`, `/dk-plan`, `/dk-tasks`, `/dk-stage` and `/dk-analyze` each gain one step for a project with `.dk/model/`, and Codex may run `dkify model show` without a prompt.

### Next release: due lines in verification notes

- **Write a due line in a verification note.** `- [ ] Due <time> — <what>` in `verification/<TID>.md` (anywhere in the note) is listed by `dkify stage status` until it is ticked (`[x]`). `<time>` is ISO 8601 UTC (`2026-10-26T09:00Z`), with an offset, a naive date-time (read as UTC) or a bare date (due at the end of that day). A time dkify cannot read is listed as `UNREADABLE TIME`, so check it. Tasks the build plan or no stage names are reported under the same status command.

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
- **A signal to dkify ends what it started.** Gates, `[gates] teardown`, `worktree_setup`, tag commands, `plugin exec` (uv and the plugin), the harness CLI probe, nudge generators and dkify's own git calls (with their hooks) each lead their own session. SIGINT, SIGTERM or SIGHUP sent to dkify alone reaches all of it: the same signal, 5 s, then SIGKILL, and the command exits 128 + the signal. `gates run` and `task verify` report the gate as `interrupted`; nothing is committed or rolled back. Such a child has no controlling terminal, so a plugin or hook that opens `/dev/tty` gets an error.
- **Plugin gates (`[gates] plugins`) are bounded and never silent.** Each may run `[gates] plugin_timeout_s` (300 s); then it and all it started are stopped, and the gate is a `timeout` that fails the task. One that exits 0 without judging (a `skipped`, `error` or no verdict) is named in `task verify`'s result, under "Did not judge" in `dkify report review`, in `dkify report log` and on the dashboard. A Ctrl-C during `plugin add`, `update` or `remove` restores the tree, as before, and now exits 130 instead of 1.
- **A git worktree belongs to its main checkout's DK-OS connection.** dkify reads the connection (`.dk/runs/ops/`: server config, locks, egress, the session brief) in the main checkout, the parent of `git rev-parse --git-common-dir`, and copies nothing of it into the worktree. A plugin gets the worktree as `DK_PROJECT_ROOT` and the main checkout as the new `DK_CONNECTION_ROOT`; a connector reads its connection there. While connected, no plugin gets `OPENROUTER_API_KEY` (D034).
- **Attempt refs are counted and can go once landed.** `dkify doctor` reports how many `refs/dkify/attempts/*` there are, their size (what `git rev-list --disk-usage` says only they reach) and the oldest's age, and warns past `retention.attempt_refs_warn` (200). `dkify report prune --landed` also deletes the refs of tasks that have landed as `dkify tasks` sees it: the row ticked, or the done commit in HEAD (a lane whose merge conflicted keeps its refs). A ref no attempt record names is kept, and a ref git refuses to delete is reported as a failure (exit 1).
- **A JS lockfile without `[execution] worktree_setup` is named.** `dkify doctor` names `pnpm-lock.yaml`, `package-lock.json`, `yarn.lock` or `bun.lock(b)` when nothing sets up a swarm or lane worktree, with the frozen install to set (`pnpm install --frozen-lockfile --prefer-offline`, `npm ci --prefer-offline`, `yarn install --immutable` for Yarn 2+ or `--frozen-lockfile` for classic, `bun install --frozen-lockfile`). It is a warning once a swarm has run here or `[build] mode` is `swarm` or `lane`, and an info line before that. A gate whose tool is missing in a worktree, with no `worktree_setup`, says the worktree may be missing its dependencies.
- **The Stop hook's nudge is paced and bounded, and never strands a session.** A stop that ends the agent's own turn always gets its nudge; `max_per_hour` is a ceiling on every stop, and `nudge.min_interval_s` (120 s, doubled for each nudge in a row without progress) holds only continuations (`stop_hook_active`). A gate counts as progress only when it failed in the task's previous attempt and passes now. Because a hold ends the turn and nothing re-runs the hook, every hold in the hook tells a human once per stall ("dkify paused nudges: last one 30 s ago; next allowed in 90 s"), and so does a stop hook with no allowed generator. When the state packet is the last nudge's and nothing progressed, no model call is made: a continuation is held (`no change`, counted toward `max_consecutive`), the agent's own stop hands off. Progress is a commit run that is not only `docs(...)` checkpoints, a row's status, a blocker's status, the stage pointer or pipeline state, `memory/build.json` without its timestamps, a passing gate, or a judge verdict that passes or changes. The packet leaves out failures of tasks that have landed since and the hook's own `hook.block` events, reads only the tail of `events.jsonl`, and during a swarm wave reads the worker worktrees' runs (their gate logs in their worktree). In the hook the generator gets at most the hook's 30 s timeout less 5 s and its time is not charged to the 80 ms hook budget (`hook_slow` records it as `generator_ms`, beside `tag_commands_ms`); `nudges.jsonl` records `generator_ms`, and `dkify doctor` says what the hook allows. Every string of the packet is redacted before it leaves: secrets, then every `must = "absent"` grep of an active error-severity tag (line-anchored). `nudge.allowed_via` (default: the configured agents, plus an explicit `via`) bounds where it goes: a set `OPENROUTER_API_KEY` or a DK-OS connection alone sends nothing; no call (claude, codex, OpenRouter, or `nudge --send`) goes through the DK-OS gateway unless the list has `"dkos"`, so a connected project adds it, and a `via` not in the list is refused when the config is read. On Claude Code, `/dk-build` claims `.dk/runs/nudge.auto` for its session (a new UserPromptSubmit hook, rendered with `|| true` so an older dkify never blocks a prompt: run `dkify sync`; an unknown `dkify hook` name now exits 1, not 2); a marker another session claimed, or one idle past `nudge.auto_ttl_hours` (12), is ignored, and `dkify doctor` names a stale one, or one claimed by a session that is no longer the latest. `dkify report review` and the dashboard show nudges held (by rail), handed off, followed by progress, whether a nudge's named task or command was acted on, model calls avoided and the median generator time.
- **Swarm verify waits are deterministic** (3.8.1). `dkify swarm prepare` writes into each brief the shell-tool timeout for `task verify`, from `[gates]` (every gate's `timeout_s`, the budget wait, plugin gates, the teardown and a minute, at most 600000 ms; `dkify --json gates list` reports it as `verify_timeout_ms` for `/dk-implement`). Workers run verify in the foreground and never write their own wait loop. If it is backgrounded anyway, `dkify task wait <T> [--timeout S]` blocks until the attempt is recorded and prints it: exit 0 done, 1 not done, 2 no verify running or recorded, 4 timed out (run it again). A worker sends its final line once; verify leaves `.dk/runs/current/<T>.reported`. `[gates] lane` (e.g. `["typecheck", "test:changed"]`) is the cheaper set a swarm lane's verify runs; `dkify swarm merge` then runs every configured gate on the merged head (run it with the prepare result's `merge_timeout_ms`). Anything but a pass is exit 1 naming the gate and leaves the run `unverified` (`NOT VERIFIED` in `swarm status`, `full_gates` in `swarm.json`; the lanes stay merged and ticked); the next `swarm prepare` and `stage close` refuse, `dkify tasks` and the dashboard flag it, until `swarm merge --run <run>`, re-run on a clean, committed lead branch, passes. Attempts carry `verify_ms`; `dkify doctor` warns when the median outlasts Claude Code's 120 s tool timeout, or when the gates' timeouts add up past 600 s.
- **`swarm prepare` refuses an uncommitted `tasks.md`** (3.8.1, #669). The lanes start from HEAD, and prepare used to stash every uncommitted change, so a row you had just added was missing from the lanes and from your tree until merge or abort. Now, when the feature's `tasks.md` or a file the wave's tasks declare has uncommitted changes, it exits 2 naming them and the commit that fixes it (`git add -- <files> && git commit …`), and stashes and creates nothing. Other uncommitted work is stashed and restored as before.
- **Removed:** the distributor/dkd, the mesh and fleet, the sqlite store, packs, releases and pins, per-project venvs, and goose. DK-OS connection moves to `dkify-ops` (`dkify connect`).
