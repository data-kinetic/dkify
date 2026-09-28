# dkify scaffold / install / upgrade audit (2026-09-28, main @ 278cdc29)

Scratch projects: pyA, pyB (pyproject), nodeA (package.json + pnpm-lock), node/node2/node3, empty2.
Binaries: /Users/nick/Code/dkify/.dk/.venv/bin/dkify (repo venv), and a clean main build installed
with install.sh into scratch UV_TOOL_DIR (`uvtools/bin/dkify`).

## 1. Non-Python init crash

Path: init_steps.core_plan (src/dkify/scaffold/init_steps.py:502-507) runs only when
`ctx.stack.name != "python"` -> sparse_migrate.convert("gates", ...) -> render_yaml under
redirect_stderr (sparse_migrate.py:97-100). ANY stderr output is treated as refusal.
render_yaml (config/yaml_write.py) falls back to a plain dump and warns on stderr when ruamel fails.
Warning observed: `ModuleNotFoundError: No module named 'ruamel'`.

Root cause: the repo's `.dk/.venv` is stale. It carries `dkify-2.5.1.dist-info` (editable .pth to src),
whose Requires-Dist predates `ruamel.yaml` (pyproject.toml:19, added for #242). Editable install means
code is current but deps are 2.5.1's. `/Users/nick/Code/dkify/.venv` has the same problem.
Proof: same command with PYTHONPATH=<scratch ruamel> -> node2 and empty2 init rc=0 (0.45 s). A clean
install.sh build of main also inits a package.json repo fine.

Python stacks never call convert(), which is why py init "works" in the stale venv.

Design fragility (still real): convert() turns a degradable warning into a hard ValueError, and init
has no transaction. Ordering: write_config (config.yaml + dkify.sqlite, init_steps.py:480-486) precedes
core_plan; run_init (scaffold/init.py:765-777) only catches IncompleteSetupError; no rollback. Rerun ->
".dk/ already exists. Use --force" (init_steps.py:152-155). Not atomic, not rollback-safe.

Tests: tests/test_init_stack.py covers pnpm/yarn/go/unknown init. In the stale .dk/.venv:
11 failed, 14 passed. CI installs `uv pip install -e ".[dev]"` fresh (ci.yml:93 at HEAD), so ruamel is
present and they pass. The gap is the local env, which CLAUDE.md tells agents to use
(`.dk/.venv/bin/pytest`, "dogfood with .dk/.venv/bin/dkify"). Nothing checks that the venv's deps
match pyproject (DK048 in doctor_checks/runtime.py:50 would, but nobody runs it on this repo).
Note: .github/workflows/* are deleted in the working tree (uncommitted).

## 2. What init writes (claude,codex,goose; 147 files; manifest 143 entries)

Manifest classes: generated 114 files / 655 KB; seeded 19 / 45 KB; merge 10 / 22 KB.
Byte comparison across pyA, pyB, nodeA:

| category | files | identical across projects? | nature |
|---|---|---|---|
| .claude/skills/*/SKILL.md | 20 | yes | generated from wheel command bodies |
| .codex/skills/*/SKILL.md | 20 | yes | generated |
| .goose/recipes/*.yaml | 21 | yes | generated |
| .goose/slash-commands.yaml | 1 | NO (absolute recipe_path) | generated, gitignored |
| .goose/env.sh, extensions.yaml | 2 | yes | generated / merge |
| .claude/hooks/*.sh | 5 | yes | generated |
| .claude/settings.json, .mcp.json, .codex/config.toml | 3 | yes | merge |
| .dk/scripts/bash (11) + typesafe (3) | 14 | yes (133 KB) | generated |
| .dk/templates/*.md | 14 | yes | generated |
| .dk/commands/reference/** | 12 | yes | generated |
| .dk/make/common.mk, suites.mk, Makefile | 3 | yes (Makefile identical even in node repo) | generated |
| .dk/store/schema.sql | 1 | yes | generated |
| .dk/memory/attribution.md, issue-label-system.md | 2 | yes | generated |
| .dk/memory/principles, lessons, decisions, stack, tags, distributor.md | 6 | yes at seed | seeded (project-owned after) |
| .dk/models.yaml, prices.yaml | 2 | yes (114 B sparse `_dk` stubs) | seeded, already layered |
| .dk/gates.yaml | 1 | differs by stack | seeded (python: sparse stub; others: full render) |
| .dk/distributor.yaml, tags.yaml, plane-bindings.yaml, pipelines/auto.yaml, debug-sweep-config.json, conductor-status.md, bugs/plans READMEs | 8 | yes | seeded |
| .dk/config.yaml | 1 | yes (`name: .` in all) | project, but carries no project data |
| .github/workflows/ci.yml | 1 | differs by stack | seeded |
| AGENTS.md, CLAUDE.md, .goosehints, .gitignore, .gitattributes, .env.example | 6 | yes | merge |
| .dk/manifest.json, dkify.sqlite | 2 | differ | state |

Bugs in config: `name: .` because `init .` uses the positional as the name while root is cwd
(init.py:699, init_steps.py:129,446). distributor defaults to on (init.py:715). The plane block is
~45 lines while plane is off.

Result: every generated file is byte-identical across projects. Only config.yaml, gates.yaml,
ci.yml, manifest, sqlite and the goose absolute-path file are project-specific.

## 3. Central/override mechanisms that exist

- Command bodies: command_bodies.select (command_bodies.py:59-91) resolves
  `.dk/overrides/commands/<name>.md` (override) -> legacy `.dk/commands` -> wheel templates.
  Verified: `dkify commands show dk-plan --source` prints `wheel: .../site-packages/dkify/templates/...`,
  and after an override it prints `override: ...`. `upgrade` re-renders .claude/.codex/.goose with the
  override body. So local-override-wins already works for bodies, but the result is still copied into 3
  agent dirs.
- template_paths.find_templates_dir (template_paths.py:7): DK_TEMPLATES_DIR > repo tree > wheel.
  Central templates already exist in the installed wheel.
- Config layering (config/layered.py:46-86): packaged < cache < ~/.dk/<name>.yaml (machine) <
  project file, only for models, prices and gates, and only when the file has a `_dk` sparse marker.
  Nothing covers scripts, templates, memory, hooks or make.
- Skills hardcode repo paths: `.dk/scripts/bash/*.sh`, `.dk/templates/*.md` and `.dk/commands/reference/*`
  appear throughout SKILL.md bodies. gates.yaml calls `bash .dk/scripts/bash/gate-changed.sh`. settings.json
  calls `bash .claude/hooks/*.sh` and `.dk/scripts/bash/distributor-status-brief.sh`. This path coupling is
  the main thing that forces copies.

Agent discovery (checked on this machine):
- Claude Code: `.claude/skills` in the project; `~/.claude/skills` for the user (exists here); plugins
  (`~/.claude/plugins`, marketplaces exist here) ship skills, hooks and MCP together. The project enables
  them via `enabledPlugins` / `extraKnownMarketplaces` in `.claude/settings.json`. CLAUDE.md is per-repo.
  The `@import` can point at an absolute path.
- Codex: `~/.codex/skills` exists here (holds `.system` skills). The repo-level location is `.codex/skills`
  (newer builds use `.agents/skills`). AGENTS.md must be in the repo. The MCP server can go in
  `~/.codex/config.toml`.
- Goose 1.47: the binary strings include `GOOSE_RECIPE_PATH`, `.goose/recipes`, `.agents/recipes`,
  `.agents/skills`, and global/project skill scope. `slash_commands` in `~/.config/goose/config.yaml`
  needs absolute paths, so it is central already. `.goosehints` is per directory; `CONTEXT_FILE_NAMES`
  can make goose read AGENTS.md.

## 4. install.sh and the release machinery

install.sh (266 lines):
- dev (default): shallow clone of `DKIFY_REF` (default main) or `DKIFY_SOURCE`, then
  `scripts/stamp-build.py` writes `_build.json`, then `uv tool install --force --python 3.12`.
- certified: set `DKIFY_MANIFEST`. It verifies a dk.release-baseline.v1 manifest, the wheel sha256 and
  the `_build.json` provenance, bootstraps a venv, and runs `dkify.updater.update`.
- Needs: uv (hard), git (hard), gh (optional for auth; needed for private repo).
- Time: 1.63 s wall, local clone, warm uv cache. A network clone adds a few seconds.

Release/pin code: pin.py 179, launcher_ownership.py 44, release_baseline.py 167, updater.py 310,
update_schedule.py 144 (launchd/systemd), upgrades_cli.py 181, stamp-build.py 146, build-release.py,
verify-installed-*.py. Tests: 7 files, ~2.7k lines together with the scripts. release.yml is 260 lines.
pin.enforce wraps the whole CLI (cli.py:6, PinGroup), and 17 modules import these.
retired_hashes, retired_scaffold_hashes and command_release_hashes exist only to recognise old
generated bytes during upgrade.

If the model is "install from main": the certified channel, updater, update_schedule, release_baseline
compare, the config `version:` pin and pin.py, and launcher_ownership can all go. That is about 1k LOC
plus about 1.5k of tests. Keep stamp-build's sha (cheap, and useful for `--version`). The version pin is
already meaningless on main: every commit reports 3.0.0rc4.

## 5. upgrade

On pyA with the clean build: `upgrade --check` 1.04 s, `upgrade` 0.98 s, no-op (140 unchanged).
Changing one template body (DK_TEMPLATES_DIR copy) rewrote 3 files plus the manifest: `.claude`, `.codex`
and `.goose` renders of dk-plan, one change fanning out into three files. A locally edited SKILL.md
survives while its template is unchanged. Once both change, upgrade reports a CONFLICT, writes nothing,
and exits 1 with "Version pin retained".

Churn:
- `.dk/manifest.json` is reported as "+ added" on a normal upgrade.
- #503 reproduced: after `pack add ops`, `upgrade --check` lists `+ AGENTS.md` and `+ .goosehints`.
  Cause: pack add does not refresh the context block, and upgrade_steps.py:1477 prints Status.MERGED
  under "added". Two defects: a missing refresh in pack add, and a mislabel.

## 6. rc4 known problems

1. Stack detection only at init: CONFIRMED. upgrade calls detect_stack only for the gates-update pointer
   (upgrade_steps.py:497-500) and preset_hint (stack.py:258-278). preset_hint returns None unless the
   stack is ts/go with the python preset. An unknown-stack or ts repo that later becomes Python is never
   offered the Python gates; its seeded gates.yaml is its own forever (refresh.classify seeded branch).
2. .dk/.venv reads only the root pyproject: CONFIRMED. setup-runtime.sh:244-270 installs only
   `$REPO_ROOT/pyproject.toml`, and only if `[project]` or `[build-system]` is present. A uv workspace root
   without them prints "-" and nothing is installed. It uses pip, not `uv sync`, and never reads
   `[tool.uv.workspace].members`. "runtime ready" is printed at lines 222/230 BEFORE the project install
   is attempted, so a project that is not installed still reads as ready.
3. Missing-dep check: CONFIRMED. DK048 (doctor_checks/runtime.py:67-70) probes only the root
   pyproject's declared distributions.

## Proposed layout: central install + thin repo + local override wins

Central (written by install.sh, refreshed by reinstalling from main; never in a repo):
  ~/.dk/share/            = the wheel's templates tree (or just resolve it from the installed package)
    commands/*.md, commands/reference/**, templates/*.md, scripts/bash/*, scripts/typesafe/*,
    make/*.mk, store/schema.sql, memory-defaults/{attribution,issue-label-system}.md, hooks/*.sh
  ~/.dk/{models,prices,gates}.yaml  machine layer (already supported by layered.py)
  Claude:  dkify plugin at ~/.claude/plugins (skills + hooks + MCP), or ~/.claude/skills/dk-*
  Codex:   ~/.codex/skills/dk-*/SKILL.md, plus [mcp_servers.dkify] in ~/.codex/config.toml
  Goose:   ~/.config/goose/recipes/dk-*.yaml plus slash_commands (absolute paths are fine centrally)

Resolution rule for every shared file: repo `.dk/overrides/<same relative path>` > ~/.dk/share > wheel.
Extend command_bodies.select to scripts, templates and reference. Replace hardcoded `.dk/scripts/...`
in bodies with `dkify` subcommands, or with `$(dkify path scripts)/x.sh`.

Must stay in the repo:
- all agents: `.dk/config.yaml` (the "this is a dkify project" marker, plus its settings), `.dk/specs/`,
  `.dk/memory/{principles,lessons,decisions,stack,tags}.md` (project knowledge), `.dk/gates.yaml` if it
  differs from its stack preset, `.dk/overrides/**` (optional), `.gitignore` lines, and AGENTS.md
  (Codex and goose read it from the repo).
- claude: CLAUDE.md (`@AGENTS.md`) and `.claude/settings.json` with `enabledPlugins` for the dkify plugin,
  so the project opts in while the skills and hooks live centrally. If per-project skills are required
  without a plugin, `.claude/skills` has to be in the repo.
- codex: AGENTS.md only. Skills come from ~/.codex/skills. Repo `.codex/skills` only for overrides.
- goose: `.goosehints` (or set CONTEXT_FILE_NAMES=AGENTS.md centrally). Recipes live centrally.
- CI: ci.yml and the Makefile include lines must be in the repo, because a runner has no ~/.dk. CI
  installs dkify from main and calls `dkify gate`.
