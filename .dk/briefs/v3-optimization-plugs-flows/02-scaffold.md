# dkify scaffold: what is in the repo, and what could live in the central install

Source: `data-kinetic/dkify` main @ `4ed5db2` (= `v3.0.0rc1`). Samples:

- **dev**: fresh `dkify init demo --ai claude,codex,gemini,goose,opencode,qwen --no-interactive --distributor on --profile dev`
- **full**: the same with `--profile full`
- **zephyr**: a second dev project with a different name, used to test "identical across projects"
- **DK-OS-v3**: read only, git history and tracked files; manifest `dkify_version: 2.5.1`, upgraded to main SHAs

(`cursor` is accepted by `--ai` and renders 20 files to `.cursor/commands/`, but `init --help` does not list it. It was not included in the samples above; adding it is +20 renders / ~100 KB.)

Scratch work, including `inv.py`, the runs and the churn repos, is in `plugin-research/2-work/`.

## 1. Headline numbers

| | dev | full |
|---|---|---|
| Files dkify writes (excluding `.git`, excluding `.dk/.venv`) | **382 files / 2.7 MB** | **420 files / 2.9 MB** |
| `.dk/.venv` (gitignored, built by `--runtime`) | 137 MB | 137 MB |
| Entries in `.dk/manifest.json` | 235 (217 generated, 12 seeded, 6 merge) | 273 |
| **Files NOT in the manifest** | **147**: all 125 of `.dk/distributor/`, plus 22 others | same |
| Byte-identical to a second project (zephyr) | **371 of 382** | |

Only 11 files differ between two projects. Nine are the project name or path: config.yaml, manifest.json, the four context files, `.goosehints`, the Makefile, `.dk/make/distributor.mk`. The other two are local state: `dkify.sqlite` and `slash-commands.yaml`.

**The class 3 candidates** (section 4):

- **3a, no-regret:** **162 files / 1.47 MB per project**, which is 42% of files and 53% of bytes.
- **3b, needs a decision:** 45 more files / 178 KB (`.dk/commands`, `.dk/scripts/bash`).
- **Together:** 207 files / 1.65 MB (54% of files, 60% of bytes).
- **Per-agent renders:** 121 files / 670 KB in dev, 151 / 827 KB in full. These are class 2 today and could move only under Design A.

**DK-OS-v3, long-lived:**

- dkify-derived reusable files are **270 of 842 tracked files (32%), 1.65 MB**.
- `.dk/distributor/` alone is 121 files / 847 KB, in a TypeScript monorepo.
- **0** generated files have been edited locally, checked by manifest sha against disk.

**Churn on upgrade:**

- DK-OS-v3 had **12 `dkify upgrade` commits in 3 days** (2026-09-23..25), touching **264 files**:
  - **125 (47%) in `.dk/distributor/`**
  - 67 in agent surfaces or `.dk/commands`
  - 22 in `.dk/scripts`
- Largest single upgrade: 83 files, 65 of them dkd.
- One of the 12 commits (`f81dc98`) also carried feature work.

Simulated release upgrades (init with the old tag, then `dkify upgrade` with the new one):

| upgrade | files changed | dkd | command surfaces (×7 per command) | scripts |
|---|---|---|---|---|
| 2.5.0 → 2.5.1 | 2 | 0 | 0 | 0 |
| 2.5.1 → 2.6.0 | 28 (+359/−85) | 9 | 14 | 1 |
| 2.6.0 → 3.0.0rc1 | 206 (+22,916/−1,645) | 99 | 61 | 21 |

One changed command template costs **7 file changes**: `.dk/commands`, plus 6 agent renders.

## 2. Inventory (dev profile; full adds 5 commands × 7 surfaces + 3 reference files = +38)

In the table, "id/diff" is the count of files byte-identical to zephyr / differing from it. CI-need is today's state.

| path | files | KB | manifest class | id/diff | Agent must find it in repo? | CI needs it in repo? | Class |
|---|---|---|---|---|---|---|---|
| `.dk/config.yaml` | 1 | 2.2 | unmanifested (project) | 0/1 | no | yes | 1 |
| `.dk/manifest.json` | 1 | 64.7 | unmanifested | 0/1 | no | no (upgrade/doctor) | 1 (dkify bookkeeping) |
| `.dk/memory/{principles,decisions,lessons,stack,tags}.md` | 5 | ~35 | seeded | 5/0 | yes (context imports) | no | 1 |
| `.dk/memory/attribution.md` | 1 | – | generated | same | yes (read at commit) | no | 2 |
| `.dk/memory/{issue-label-system,mesh,plane}.md` | 3 | – | generated | same | only when feature on | no | 3a when mesh/plane off; else 2 |
| `.dk/memory/distributor.md` | 1 | – | **unmanifested** | same | when distributor on | no | 2 (should be manifested) |
| `.dk/{gates,distributor,models,prices,tags,plane-bindings}.yaml`, `.dk/pipelines/auto.yaml` | 7 | ~23 | seeded | 7/0 | no | gates.yaml yes | 1, but see Q8 (sparse overrides) |
| `.dk/bugs/README.md`, `.dk/plans/README.md`, `.dk/packs/.gitkeep`, `.dk/conductor-status.md` | 4 | 2 | unmanifested | same | no | no | 1 (placeholders) |
| `.dk/store/schema.sql` | 1 | 5.6 | **unmanifested** | same | no | no | 3a (dkify reads its own copy) |
| `.dk/dkify.sqlite` | 1 | 136 | gitignored | diff | no | no | local state (fine) |
| `.dk/debug-sweep-config.json` | 1 | 0.9 | gitignored | same | no | no | local state |
| `.dk/debug-{e2e,sweep}-config.template.json` | 2 | 2.1 | generated | same | no | no | 3a |
| `.dk/dk-blk.png`, `.claude/dk-blk.png` | 2 | 30 | generated / **unmanifested** | same | no | no | 3a (logo) |
| `.dk/github-ci.yml` | 1 | 5.1 | unmanifested | same | no | no: **byte-identical duplicate of `.github/workflows/ci.yml`** | 3a |
| `.dk/commands/*.md` (+`reference/`) | 31 | 132 | generated | 31/0 | no (agents read renders) | **yes for the hosted worker**: `execution/worker.py:250` requires a tracked copy; `runtime/invoke.py:125`, `pipeline/implement.py`, `clarification.py` read it | 3b / 4 |
| `.dk/templates/*.md` (spec/plan/tasks/...) | 14 | 45 | generated | 14/0 | read by commands via path | no | 3a (wheel + optional project override) |
| `.dk/scripts/bash/*.sh` | 14 | 46 | generated | 14/0 | yes: 16 skill refs to `check-prerequisites.sh`, etc.; hooks call `distributor-status-brief.sh` | **yes: `ci.yml` runs `setup-runtime.sh`, and `gates.yaml` runs `gate-changed.sh`** | 3b (CI ones: 2) |
| `.dk/scripts/typesafe/{jev_gate,jev_run,dk_jev}.py` | 3 | 90 | generated | same | via gates | **yes: `gates.yaml` runs `python3 .dk/scripts/typesafe/jev_gate.py`** | 2 |
| `.dk/scripts/typesafe/{cases/,test_*,README}` | 16 | 103 | generated | same | no | no | 3a |
| `.dk/distributor/src/dkd/` | 49 | 463 | **unmanifested** | 49/0 | no | only if dkd runs in CI | 3a (see trade-off) |
| `.dk/distributor/tests/` | 71 | 438 | **unmanifested** | 71/0 | no | **`.dk/make/distributor.mk` registers it as a suite, so every consumer's `make test`/CI runs dkify's own dkd tests** | 3a |
| `.dk/distributor/{uv.lock,pyproject,README,prices.yaml,scripts/}` | 5 | 375 (uv.lock 368) | unmanifested | same | no | venv bootstrap | 3a |
| `.claude/skills/dk-*/SKILL.md` | 20 | 100 | generated | 20/0 | **yes** (project scope) | no | 2 (Design A: plugin / `~/.claude/skills`) |
| `.codex/skills/*` | 20 | 100 | generated | 20/0 | **yes** | no | 2 (A: `~/.codex/skills`) |
| `.gemini/commands/*.toml` | 20 | 102 | generated | 20/0 | **yes** | no | 2 (A: `~/.gemini/commands` or an extension) |
| `.qwen/commands/*` | 20 | 102 | generated | 20/0 | **yes** | no | 2 (A: `~/.qwen/commands` or an extension) |
| `.opencode/commands/*` | 20 | 100 | generated | 20/0 | **yes** | no | 2 (A: `~/.config/opencode/command`) |
| `.goose/recipes/*.yaml` | 21 | 165 | generated | 21/0 | yes (or `GOOSE_RECIPE_PATH`) | no | 2 |
| `.goose/slash-commands.yaml` | 1 | 4.3 | generated, gitignored | diff | yes | no | local |
| `.claude/hooks/*.sh` | 5 | 12 | generated | 5/0 | yes: `settings.json` calls `bash .claude/hooks/...` | no | 2 (A: plugin `hooks.json`) |
| `.claude/settings.json`, `.mcp.json`, `.codex/config.toml`, `.gemini/settings.json`, `.qwen/settings.json`, `opencode.json`, `.goose/{env.sh,extensions.yaml}` | 9 | ~3 | merge / generated / unmanifested | same | **yes** | no | 2 |
| `AGENTS.md`, `CLAUDE.md` (216-byte `@AGENTS.md` pointer), `GEMINI.md`, `QWEN.md`, `.goosehints` | 5 | 36 | merge | 1/4 (name only) | **yes** | no | 2 |
| `Makefile`, `.dk/make/{common,suites,distributor}.mk` | 4 | 20 | generated (distributor.mk unmanifested) | 2/2 | no | **yes** (`include` paths) | 2 |
| `.github/workflows/ci.yml`, `.gitignore`, `.gitattributes`, `.env.example` | 4 | 7 | unmanifested | same | no | yes | 2 / 1 |

## 3. What already exists centrally (build on this, don't invent)

- **`~/.dk/` is the machine tier.** It holds:
  - `credentials.json` (0600, `auth.py`)
  - `namespace.yaml` (`namespace.py`: "USER-LEVEL, NOT PER-REPO")
  - `sessions.jsonl`
  - `services/services.yaml`
  - `~/.dk-mesh/`
  - on this machine, also `config.yaml` and `update-check.json`
- **`config/registry.py` already defines layered precedence:** `packaged default < ~/.dk/<file> < .dk/<file> < DK_<PATH> < --flag`, with a `scope` of `project` or `machine`. Its docstring says zero keys overlap today, and that the machine tier must not grow its own CLI or registry.
- **Templates resolve from the installed wheel.** `_find_templates_dir()` checks `DK_TEMPLATES_DIR` first, and the wheel ships `templates/scaffold-distributor` (dkd). **dkd is already in every installed dkify.**
- **dkify already treats the vendored dkd as a cache of the wheel's copy.** `distributor.vendored_dkd_is_stale()` warns when `.dk/distributor/src` differs from the installed wheel's copy.
- **`config.yaml: version:` is recorded but not enforced.** `upgrade.py:1186` stamps it. `migrate.py` only compares majors. There is no "installed dkify ≠ project pin" guard.
- **The rendered surfaces already require dkify on PATH.** All MCP configs run `dkify mcp serve`. Skills call `dkify graph` (25×), `dkify implement` (22×), `dkify distributor` (17×), `auto`, `tag`, `swarm` and `namespace`. **"An agent that can only read repo files" does not get a working dkify today.** What such an agent loses under a move is the prompt text, not the ability to execute.
- **`scripts/verify-installed-standalone.py`** scaffolds with `--distributor off` under a socket ban, then asserts `.goose/recipes/dk-specify.yaml` exists. So the standalone guarantee today is "the wheel alone can scaffold and execute offline". It does **not** depend on a vendored dkd being in the repo.

## 4. Classification

**(1) Stay in repo, project-owned:**

- `.dk/config.yaml`, `.dk/manifest.json`
- seeded `.dk/memory/*` and seeded `*.yaml`
- `.dk/specs/`, `.dk/plans/`, `.dk/bugs/`, pipelines, ledger/telemetry
- the context files' non-generated regions

That is 22 files / 142 KB at init.

**(2) Stay in repo, dkify-owned, discoverable by an agent or CI:**

- per-agent renders: 121 files / 670 KB
- hooks and agent settings/MCP: 13
- context files: 5
- Makefile and `.dk/make`: 4
- `ci.yml`, `.gitignore`, `.gitattributes`
- `attribution.md`, `memory/distributor.md`
- Jev gate runtime: 3
- the CI-invoked scripts: `setup-runtime.sh`, `gate-changed.sh`

**(3a) Move to the central install, no-regret: 162 files / 1.47 MB**

| what | files | KB |
|---|---|---|
| **`.dk/distributor/`** (dkd src, tests, uv.lock) | **125** | **1,276** |
| typesafe tests/cases/README | 16 | 103 |
| `.dk/templates/` | 14 | 45 |
| logos ×2, debug templates ×2, the `github-ci.yml` duplicate, `mesh.md`/`plane.md` when those features are off | 7 | 47 |

Also `.dk/store/schema.sql` (1 file, 6 KB). It sits in the class 1 bucket in the numbers above.

**(3b) Could move, needs a decision: 45 files / 178 KB**

- `.dk/commands/` (31 files / 132 KB): runtime-read, and the hosted worker requires it to be tracked
- the non-CI half of `.dk/scripts/bash/` (12 of 14 files)

**(4) Unclear:** whether `.dk/commands` is a customisation point (Q4), and whether per-agent renders may go user-level (Q3, Q7).

### Trade-offs for class 3

| concern | dkd tree | `.dk/templates`, typesafe tests, logos, dup | `.dk/commands` | `.dk/scripts/bash` |
|---|---|---|---|---|
| **Offline / CI reproducibility** | Vendoring does **not** give offline today: `distributor-bootstrap.sh` still builds `.dk/distributor/.venv` with pip from PyPI. Only the source is local. Run from the wheel, it is exactly as offline as now. | none | Hosted worker (`execution/worker.py`) trusts only bodies tracked in the pinned checkout. Moving means pinning by wheel digest instead. | CI runs `setup-runtime.sh`, and gates run `gate-changed.sh`, without dkify installed (`ci.yml` treats dkify as optional). Those two must stay or CI must install dkify. |
| **Version pinning** | Today the pin is "whatever was vendored at last upgrade", silently mixed with a newer CLI (the stale warning exists for this). A wheel-sourced dkd is pinned to the installed dkify, so enforcing `config.yaml: version` fixes both. | same | same | same |
| **Multi-version machines** | Needs per-version runtime dirs (`~/.dk/runtimes/dkd-<ver>/`) or `uvx dkify@<ver>`. | wheel-local, so free | wheel-local | wheel-local |
| **Air-gapped DK-OS runners** | Bake the pinned dkify wheel (and a wheelhouse for dkd deps) into the runner image. Today those runners already need the deps from PyPI. | none | Replace the tracked-file check with a wheel-digest check. | CI needs dkify baked in, or keep the 2 CI scripts. |
| **Vendored-dkd standalone test** | Unaffected: it runs `--distributor off`. Add a variant that runs dkd from the wheel under the socket ban. | none | none | none |
| **Agents that only read the repo** | unaffected | Skills reference template paths. Change to `dkify template show <name>`, or keep an override dir. | Agents read renders, not these files. | 16 skill references need `dkify prereqs` or equivalent. |

## 5. Designs

**A. Full move to user-level installs and plugins.**

- Agent surfaces are installed once per machine:
  - Claude Code plugin (skills + hooks + MCP)
  - `~/.codex/skills`
  - Gemini/Qwen extensions
  - opencode global commands
  - goose `GOOSE_RECIPE_PATH`
- `.dk/` keeps only class 1.
- Repo drops from ~382 to ~40 files.
- Costs:
  - loses the per-project version pin, since one machine version serves all repos unless a project-scoped plugin pin is used
  - cloud agents that see only the repo lose the commands
  - Claude plugin commands become namespaced (`/dkify:dk-plan`)
  - the hosted worker trust model changes
  - 6 different install mechanisms to maintain

**B. Thin repo with a lockfile-pinned central cache.**

- Make `config.yaml: version` (or a new `.dk/dkify.lock` with version plus a template-tree digest) **enforced**.
- Class 3a/3b content is read from the pinned wheel (`~/.dk/runtimes/<ver>/` for the dkd venv), with `.dk/overrides/` for any project customisation. This uses the registry's existing `packaged < ~/.dk < .dk` chain.
- Agent renders and CI wiring (class 2) stay committed and are regenerated by `upgrade`.
- CI and air-gapped runners install the pinned wheel (`uv tool install dkify==<pin>`, or it is baked into the image).
- Removes 162–207 files per project, and about 47% of upgrade churn from dkd alone.

**C. Status quo plus pruning.**

- Stop vendoring dkd `tests/` and `README`, and stop registering the dkd suite in consumer `make test`.
- Drop the `github-ci.yml` duplicate, the logos, the debug templates, the typesafe tests/cases, and `mesh.md`/`plane.md` when off.
- Manifest the 147 unmanifested files so `upgrade`/`doctor` can see them.
- Render only for agents actually in use (already per `--ai`).
- About 100 files / 630 KB per project, near-zero risk, and no change to the pin model.

## 6. Recommendation

**Do C now, then B in two steps. Do not do A.**

1. **C (one PR):** prune about 100 files and manifest `.dk/distributor/` plus the other 22 unmanifested files. Remove dkd tests from consumer `make test`.
2. **B, step 1: dkd runs from the installed wheel.**
   - Enforce `config.yaml: version` against the installed dkify, with a clear "run `uvx dkify@X` or upgrade" message.
   - Build the dkd venv under `~/.dk/runtimes/dkd-<ver>/`.
   - `.dk/distributor/` goes away.
   - This is the single biggest win: 125 files / 1.28 MB, and about half of upgrade churn. It also fixes the silent "vendored dkd older than CLI" skew that `vendored_dkd_is_stale` only warns about.
3. **B, step 2:** move `.dk/templates` and the non-CI bash scripts behind `dkify` subcommands or wheel reads, with a project override dir.
   - Keep `.dk/commands`, the per-agent renders, the CI scripts and the Jev gate in the repo, because the agent CLIs, CI and the hosted worker discover them there.
   - Revisit `.dk/commands` only after Q4.

Why not A: every per-agent global mechanism breaks the per-project pin and repo-only cloud agents. The renders are only 670 KB, all identical, and regenerated mechanically. The real weight is dkd.

## 7. Questions only the owner can answer

1. **Must a project work from a clone with no dkify installed?** It already doesn't: surfaces call `dkify graph/implement/mcp serve`. If "dkify must be installed" is accepted, most of class 3 can go.
2. **Per-project pin or one dkify per machine?** If pinned, may dkify refuse to run when the installed version ≠ `config.yaml: version`, and may `uvx dkify@<pin>` be the escape hatch?
3. **Do cloud or hosted agents need the commands in the repo?** This covers Claude Code web, Codex cloud, and the DK-OS hosted worker, which today requires a tracked `.dk/commands/<cmd>.md` in the pinned checkout. Is a wheel-digest pin an acceptable replacement?
4. **Is `.dk/commands` a per-project customisation point, or a pure copy?** CLAUDE.md says "edit the canonical copy, then upgrade", but DK-OS-v3 has 0 edited generated files.
5. **Air-gapped DK-OS runners:** is baking the pinned dkify wheel (plus a dkd dependency wheelhouse) into the runner image acceptable in place of an in-repo dkd? Note that the in-repo dkd is not offline-installable today either.
6. **Should dkify's own dkd test suite (71 files) keep running in every consumer's CI?**
7. **Would you accept a Claude plugin or other user-level distribution as an opt-in** (`agents.install: repo|user|plugin`), including namespaced commands like `/dkify:dk-plan`? Or must renders always be committed?
8. **Seeded data files** (`prices.yaml`, duplicated in `.dk/distributor/prices.yaml`; `models.yaml`; `gates.yaml`): should projects hold only sparse overrides on top of packaged defaults via the existing registry chain, so price and model updates stop being per-repo edits?
9. **Is `cursor` a supported `--ai` target?** It works (20 renders), DK-OS-v3 uses it, but `init --help` does not list it.
