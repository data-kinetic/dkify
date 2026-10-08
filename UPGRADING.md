# Installing and upgrading dkify

dkify has no releases and no pins: **`main` is the release.** Installing and updating are the same command.

## Install, or update

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
```

The repo is internal, so the one-liner goes through `gh`'s auth; run `gh auth login` first if it asks. The installer:

1. clones `main` (or `DKIFY_REF`) and stamps the build with its commit, so `dkify --version` shows `3.5.0 (<sha>)`;
2. `uv tool install`s it, with Python 3.14 from uv, and fails without touching an existing install;
3. runs `dkify setup --sync-all`, which:
   - writes the central share (`~/.dk/share`) and the hook shim (`~/.dk/bin/dkify`);
   - re-renders every project registered on this machine. A project with a task open is skipped, and says so.

Needs `uv` and `git`; `gh` for the private repo. Re-run the same line to update.

| Variable | Effect |
|---|---|
| `DKIFY_REF=<branch or tag>` | install a version tag (e.g. `v3.6.0`) or another branch (`release/3.0`, the frozen 3.x line) |
| `DKIFY_SOURCE=~/Code/dkify` | install from a local checkout instead of GitHub |

Check it: `dkify --version` and `dkify doctor`. Doctor flags a missing hook shim, or a different `dkify` earlier on your PATH.

## A new project

```bash
cd your-repo
dkify init                              # agents from ~/.dk/config.toml (default claude, codex)
dkify init --agents claude,codex,omp    # or choose; add --ci for .github/workflows/dk.yml
```

Then, in your agent: `/dk-constitution`, and `/dk-specify <brief>`, or `/dk-auto <brief>` then `/dk-build`.

## A project already on dkify 3.x (`.dk/config.yaml`, `.dk/manifest.json`)

After installing 3.5, 3.x projects still carry the old skills and hooks. The hooks fail harmlessly and never block edits, but the old `/dk-*` skills call commands 3.5 removed (`dkify implement run`, `conductor`, `distributor`, `mesh`, `namespace`). Migrate each project once:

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
- `.env.example`.

**`adopt` converts:**

- `config.yaml` + `tags.yaml` → one `.dk/config.toml`. Tags keep their checks; manual legs keep their notes.
- Jev → the jev gate plugin (`[gates] plugins = ["jev"]`), only if 3.x ran it. Jev ran as a row of `.dk/gates.yaml`; `jev.mode: shadow` in `config.yaml` is 3.x's default and does not mean it ran. With the row switched off or missing, `adopt` carries nothing and says so: a listed plugin that is not installed fails every `dkify task verify`.
- Tag commands that ran tools from `.dk/.venv` → your project's `.venv`. Run `uv sync`.

**`adopt` tells you** when a tag leaves the edit hook. 3.x ran a tag's `command` check on every edit. 3.5's edit hook runs one only for a tag with `scope.include`, to keep an edit fast; a command with no scope runs in `dkify tag check` and `dkify check` (CI) instead. `adopt` converts such a tag unchanged and prints a note for each one. To keep it on every edit, add `scope = { include = ["**"] }` to the tag; the edit then waits for the command.

**If you already wrote a `.dk/config.toml`** while the 3.x install was still live, `adopt` runs the same sweep and keeps your file byte for byte. It prints one note for each tag or setting that `config.yaml` and `tags.yaml` carry and your `config.toml` lacks or states differently, with the TOML to add. Until then `dkify sync` writes nothing in that project, and `dkify doctor` and the sync row of `dkify check` name the 3.x install and `dkify adopt`: 3.5 rendered beside 3.x's hooks and skills is a half-migration.

**`adopt` removes** 3.x machinery that dkify wrote and you never changed: the manifest, rendered skills, scripts, templates, make files, the sqlite ledger, `.dk/.venv`, goose files and the `dkify mcp` server entries. A file counts as unchanged when its hash is the manifest's, or one an earlier `.dk/manifest.json` in your git history recorded: an older dkify wrote it and a later one never rewrote it. A directory that this empties is removed with its last file. The `kept` lines name only what is still there afterwards.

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

## What changed in 3.5, in one screen

- **The agent does the work; dkify reports and verifies.** There is no headless implement, swarm or auto runner: `/dk-implement`, `/dk-swarm` and `/dk-build` run in your agent's own session, and spawn its own subagents.
- **One config file**, `.dk/config.toml`, layered over `~/.dk/config.toml`. `dkify config explain <key>` documents every key.
- **Installed once, overridable per repo.** Shared commands and templates live in `~/.dk/share`; a file at the same path under `.dk/overrides/` wins.
- **Hooks block** (exit 2) edits without a plan, and feed tag violations back, on Claude Code, Codex (after trust) and OMP.
- **Every task attempt is logged** to `.dk/runs/tasks.jsonl`: `dkify report review`, `dkify dashboard --serve`, `dkify watch`, and nudges to keep work moving.
- **Removed:** the distributor/dkd, the mesh and fleet, the sqlite store, packs, releases and pins, per-project venvs, and goose. DK-OS connection moves to `dkify-ops` (`dkify connect`).
