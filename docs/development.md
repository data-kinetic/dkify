# Developing dkify

dkify is a portable scaffolding and verification tool. Agents do the work in their own sessions; the CLI renders their tools, reports state and verifies results. Core does not run a nested agent loop. Hosted and application-specific integrations remain optional.

Read [CONTRIBUTING.md](../CONTRIBUTING.md) for submission rights and review expectations, [LICENSING.md](../LICENSING.md) for Apache-2.0/MIT-0 scope, and [the licensing review](licensing-review.md) for outstanding publication evidence. Keep exact MIT-0 paths, distribution metadata and notices aligned when adding scaffold assets; imported material retains its own terms.

## Source layout

| Path | Purpose |
|---|---|
| `src/dkify/` | Python CLI, configuration, scaffolding, task verification and reporting |
| `src/dkify/share/commands/` | Canonical skill instructions rendered for supported agents |
| `src/dkify/share/agents/` | Worker and reviewer templates shipped by the tool |
| `src/dkify/share/templates/`, `contracts/`, `data/` | Installed scaffold templates, contracts, tag catalog and runtime self-test fixtures |
| `tests/` | Unit/acceptance tests and synthetic fixtures |
| `schemas/` | Public data contracts |
| `scripts/` | Maintainer build, release and verification helpers |
| `containers/dkify/` | Optional container build and documentation |
| `.dk/memory/` | Maintainer principles, lessons and owner decisions |
| `.dk/intents/` | Numbered work briefs; dates/version/status belong inside |
| `.dk/specs/` | Feature specs, implementation plans and scoped tasks |

Runtime code, packaged templates and synthetic tests are product source. Root `briefs/` and `_research/` were working inputs and have been removed from the current tree. Generated `.agents/`, `.claude/`, `.codex/`, `.omp/`, `.cursor/` and `.archify/` folders are local outputs and are ignored in this repo. They are not needed in a clone to install dkify; `sync` recreates supported agent surfaces for maintainers who use them. Do not move required packaged agent templates into these ignored folders.

## Local setup and checks

Use the runtime and dependency versions declared in `pyproject.toml`, `uv.lock` and `.python-version`:

```bash
uv sync --locked
uv run dkify --version
uv run dkify sync
uv run dkify sync --check
uv run pytest -n auto -m "not timing" -q
uv run pytest -m timing
```

Timing checks run serially; parallel load can distort latency results. Tests use temporary projects and isolated `DKIFY_HOME` directories. Never run their setup against the real machine home. See AGENTS.md for the dependency, subprocess, atomic-write, exit-code and attribution conventions.

Before multi-step changes, read `.dk/memory/principles.md` and `lessons.md`. Capture the work in a [numbered intent](intents.md) or a feature spec, put implementation plans inside the feature, then use `dkify task begin` and `dkify task verify`. Verification owns task commits and ticks. Run the configured gate; preserve failed-attempt evidence and report missing proof honestly.

## Architecture boundaries

- Commands register through the CLI and return explicit exit codes. `emit` supplies human output, NDJSON and state-change evidence; failures retain logs.
- `paths.resolve` selects shared sources through supported override/machine/central/packaged layers. Render from those sources, preserve user-edited files and keep normal scaffolding offline and repeatable.
- `config.load` and `features.resolve` select configuration and feature context. Tasks are parsed only by `tasks.py`; attempts are recorded through `runlog.record_attempt`.
- `scaffold.Transaction` or temp-then-replace protects writes. `proc.run` owns child process groups and teardown. Keep startup, hook and size budgets enforced by existing tests.
- Task ownership and delta checks do not replace the full integration run. Integration contracts and consumer fixtures are public interfaces; optional connections must not become installation prerequisites.

Maintainer principles belong in this repo's memory. The generic principles/constitution/templates shipped to consumer projects remain separate. Change shared defaults deliberately because they affect other repositories.

## Retired planning drafts

The four root design drafts were privately preserved and removed from the current tree. Use [maintainer onboarding](agent-onboarding.md) for current work and [planning draft disposition](planning-drafts.md) for replacement guidance. Retain project memory, numbered intents and active or held feature plans. This cleanup leaves historical Git content intact and does not establish publication clearance.

## Historical inputs

The retired briefs and research remain retrievable at commit `e8fa348e79eab9cd6c6adf31071e58a026b08289`. For example:

```bash
git show e8fa348e79eab9cd6c6adf31071e58a026b08289:_research/plan-lazarus.md
git show e8fa348e79eab9cd6c6adf31071e58a026b08289:briefs/00-dkv3-port-to-3.5.md
```

Historical specs/checkpoints may name those original paths; they record the inputs used at the time. Use the pinned history for archaeology and current code/tests/owner decisions for changes. Removing files from the current tree does not scrub history or approve making it public. [Intent 017](../.dk/intents/017-public-readiness-and-repository-cleanup.md) covers the remaining publication review, packaging, branch retirement and cutover work.

## Upgrade implementation and verification

`upgrade.py` owns discovery, pure target assessment, canonical plans, inventory, journal coordination and per-root validation. `upgrade_bootstrap.py` retains artifact closure and runs installation/recovery from an external interpreter; `upgrade_ui.py` presents the same plan engine. `doctor.collect(..., include_sync=False)` supplies typed findings without sync hydration; normal doctor sync may hydrate caches. Runtime schemas resolve through `paths.resolve`, including packaged copies of the three `dk.upgrade.*.v1` contracts.

Use [UPGRADING.md](../UPGRADING.md#reviewed-upgrade) for the actual activation allowlist, manual legacy routes, direct recovery-command file and outcome meanings. Automatic migration v1 updates proven modern generated images; settings are reviewed/classified and preserved, with no automatic TOML rewrite or blanket legacy-folder purge. The existing installer still invokes noninteractive `setup --sync-all`; it does not inherit the reviewed workflow’s recovery claims.

Run focused upgrade CLI, migrations, settings, fleet, TUI, bootstrap and recovery tests in isolated temporary homes/tool/bin/cache directories, followed by the configured full gate. Live recovery fixtures exercise measured installer boundaries and explicitly prove refusal of unrecognized partial files; synthetic schema acceptance alone is not recovery evidence. Never run these experiments against the real CLI, registry, fleet or home. Canonical skills render through normal source precedence for Claude/Codex/OMP; do not hand-edit generated skill copies.

## Distribution verification

Local verification builds unpublished wheels and source archives with the existing
Hatchling backend. The source payload selects `src/dkify/`, project metadata,
`uv.lock`, `README.md` and the seven license/notice inputs. Its build-only
`hatch_build.py` hook prevents root or ancestor VCS ignore files from entering
source archives; the hook is retained for source rebuilds and excluded from wheels.
Intentional nested `.dk` and `.gitignore` runtime self-test fixtures remain shipped.
Root project memory, runners, editor output and optional Context Mode dependencies
are outside both payloads. This payload boundary does not clear repository history
or settle outstanding publication rights.

`tests/acceptance/test_distribution_payload.py` builds direct wheels and wheels
from extracted source archives without Git metadata. It checks exact runtime and
license bytes, synthetic excluded-content controls, both canonical stamp shapes,
and honest missing/malformed identity. Valid stamps retain their full commit;
unstamped installs do not invent one. Malformed stamps are detected and setup
does not publish them. The current CLI classifies this as a software error
(exit 70); graceful usage-error handling is not implemented. Isolated setup,
init and agent regeneration prove that
user memory and overrides survive. Build dependencies and the declared PyYAML
runtime dependency may be fetched from public PyPI into temporary caches; no
artifacts are published. These tests do not change the owner’s release restrictions.
