# 3.0.x Hygiene Batch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before 3.1 (#439), cut what every consumer repo carries and what every upgrade churns. The batch does six things:
- prune the scaffold (design C);
- enforce the `config.yaml: version` pin;
- run dkd and the command bodies from the installed wheel;
- make prices/models/gates sparse overrides on packaged defaults, refreshed from OpenRouter;
- split init/upgrade/doctor into step and check tables;
- retire the duplicate code paths that 3.1 and 3.2 would otherwise have to edit twice.

**Final local status (2026-09-27):** All 20 tasks are complete under the approved amendments, with six accepted local groups and accepted final review fixes. Final CI at `3bb435d`: 5,982 passed, 59 skipped, six baseline warnings, only the permitted local DK048 failure. Exact wheel/image gates passed at runtime-equivalent `4574217`; final dogfood `e93046e` is up to date. See [verification](2026-09-27-hygiene-verification.md) and [root release assessment](../../notes.md). No external publication or issue edits were performed. Older step examples and intermediate status paragraphs below are historical; approved amendments and final evidence govern.

> **Checklist reconciliation (2026-09-27):** every step box below is ticked because each task's status paragraph records its accepted commit and review. Ticks mean the task was delivered under the approved amendments, not that the illustrative code in the step ran verbatim; two steps carry an explicit *Superseded example* label. See [the close-out plan](2026-09-27-hygiene-closeout-and-3.1-entry.md).

## Approved code-review amendments (2026-09-26)

These amendments take precedence over conflicting examples below. Approved by the
owner after review against `a040bfd`; implementation branch: `feat/hygiene-batch`.

**Owner scope update during implementation:** only **claude, codex, goose** are
supported going forward. This supersedes the Cursor-experimental decision and
every future all-seven-agent matrix below. Historical fixtures keep their original
agent lists. After behavior characterization (Tasks 1–4), PR 2 contracts the active
agent catalog, CLI/help, docs and test matrix to these three before scaffold pruning.
Upgrade migrates unsupported configured project targets and retires pristine
generated surfaces with the same hash guards; locally edited surfaces are preserved
and reported. Direct API/dkd execution is an engine, not a retired agent target.
Task 16 applies the same product scope to remote MCP setup: Claude Code/Desktop,
Codex and Goose retain their authentication and transport contracts.
The owner's live-checkout `.gemini/` and `.opencode/` deletions are separate user work
and must not be restored or swept into implementation commits.

1. **Tasks 1–4:** use unique cache-copy destinations; regenerate volatile Goose
   output after copying and normalize only documented volatile fields in goldens.
   Preserve all init output when introducing the shared plan: retain compatibility
   writers until their artifact coverage exists. Explicitly test `init --force`.
   Golden capture is characterization, so it passes before refactoring.
   Task 3 keeps currently unmanifested compatibility files outside the shared plan
   until Task 5 adds their manifest coverage. Unused `plane`/`mesh` plan parameters
   move to Task 5 with that behavior; manifest parity remains literal in PR 1.
2. **Tasks 5–6:** update dkd package metadata with the README move, rewrite moved
   tests' source roots and verify packaging in the same group. Generate retirement
   hashes from pinned release history, never arbitrary local refs; ordinary tests
   must work in a shallow clone. Hash guards and preservation of user work remain
   mandatory.
3. **Tasks 7–9:** migrate `runtime/direct.py` together with distributor callers.
   Central runtime installation needs locking, atomic publication and invalidation
   for package/dependency metadata as well as source and interpreter identity.
   Advance a project's version pin only after required migrations succeed.
4. **Tasks 10–12:** use `command_bodies.py` rather than collide with the existing
   `commands.py:resolve`. Represent legacy provenance explicitly; preserve edited
   bodies before rendering, including unmanifested bodies and existing override
   collisions. Prove the resolved body reaches Goose even with a stale recipe.
   Update `scaffold/context.py` and command prose, not just context templates.
   Bake the trusted digest into the runner image, carry it through the sanitized
   server-to-worker environment, and exercise that boundary. Request-controlled
   credentials must not override image trust.
5. **Tasks 13–14:** preserve the real schemas: `models:` wraps model rows; prices
   use `prompt_per_mtok`/`completion_per_mtok`; gates use `command`. Extend typed
   resolution/provenance and include all readers, configured prices paths, reviewer
   settings, and empty/missing gate semantics. Capture migration baselines with
   legacy loaders; distinguish legacy full files from sparse files explicitly and
   derive deleted-gate tombstones before applying inheritance.
6. **Task 15:** preserve provider probes in `sync-models`. Refresh OpenRouter
   catalogue metadata/prices for configured models, not silently choose new model
   IDs. Explicit offline gates make zero calls; network failures may attempt one
   bounded fetch and preserve the last valid cache. Checks, hooks and MCP startup
   must remain side-effect-free; diagnostics go to stderr, never protocol stdout.
7. **Tasks 16–17:** preserve remote `auth mcp` target/credential/print contracts;
   consolidate shared rendering primitives only where equivalent, deferring module
   retirement if needed. Consolidate helpers through compatibility tests and
   adapters, preserving rollback safeguards and the strongest required durability.
   Definition-name scans alone are not acceptance evidence.
8. **Delivery:** retain six locally verified groups on the feature branch. Do not
   merge or publish releases as part of local implementation. Issue closures,
   comments and re-scoping in Task 20 are a separate approval operation; prepare
   the concrete proposed changes for review instead. Every group must leave the
   branch releasable and pass installed-wheel acceptance before advancing.


**Architecture:**
- The installed wheel becomes the single source for everything identical across projects:
  - the dkd source, with its venv under `~/.dk/runtimes/dkd-<ver>/`;
  - the 31 canonical command bodies;
  - the default prices, models and gates.
- A project keeps only what it owns or what agents and CI must find in the repo:
  - config, specs and memory;
  - the per-agent renders and `.dk/commands/reference/`;
  - hooks, the make/CI wiring and the Jev gate;
  - sparse overrides under `.dk/overrides/commands/` and in `.dk/{prices,models,gates}.yaml`.
- The pin in `config.yaml` makes this safe:
  - A wheel install refuses to run against a project pinned to another version. The remedy is `uvx dkify@<pin>` or `dkify upgrade`.
  - An editable install warns and continues.
- `upgrade` is the only thing that moves the pin. Every retirement it performs has three properties:
  - it is hash-guarded: an untouched copy is deleted, an edited copy is backed up or turned into an override;
  - it has `--check` parity;
  - YAML changes are comment-preserving (`config/yaml_write.py`, ruamel round-trip).

**Tech Stack:** Python 3.11+, typer, Rich, PyYAML for reads, ruamel.yaml for writes, the SQLite store, pytest (CI-form suite plus xdist), `uv`, `gh`.

**Spec:**
- `.dk/briefs/v3-optimization-plugs-flows/00-recomendation.md`: §1, §3, §5, and §7, decisions 1–6 and 11.
- `01-backlog.md`: the code-health scan items 1–11 and the close/merge list.
- `02-scaffold.md`: the inventory, classes 3a/3b and designs B and C.
- Issues: #465, #437, #460, #464.

## Global Constraints

- **Consumers are live.** DK-OS-v3 and dk-alchemy run 3.0.0rc1. Every change to what `upgrade` writes, deletes or migrates needs all of the following:
  - it is exercised against `tests/fixtures/scaffold-3.0.0rc1.tar.gz` (Task 1) and the existing 2.5.1 and 2.6.0 fixtures;
  - `upgrade --check` exits 1 and names each pending change, and writes nothing (the tree hash is identical before and after);
  - a real `upgrade` followed by `upgrade --check` exits 0;
  - YAML edits go through `config/yaml_write.py`, so comments and layout survive, and a test asserts that a comment survives.
- **Never silently replace user work.** An edited file that dkify retires is backed up under `.dk/.upgrade-backup/<UTC-stamp>/<rel>` (a vendored tree) or moved to `.dk/overrides/` (a command body), and it is reported by name. Only bytes dkify is known to have shipped are deleted: a manifest sha, a `RETIRED_VENDORED_FILES` hash, or a `KNOWN_PRISTINE_UNTRACKED` hash.
- **`scripts/verify-installed-standalone.py` must pass after every PR.** Task 8 adds a from-wheel distributor variant. There is no network under the socket ban, and the startup refresh must be a no-op there (Task 15).
- **The CI-form suite must pass.** Only `test_doctor::test_a_venv_behind_the_declared_dependencies_is_reported` may fail locally.
- **The execution contracts are frozen:** `dk.execution.v2`, `dk.run.sync.v2` and `dk.routing.v1` stay byte-identical. The wheel-digest trust (Task 12) adds no request field.
- **dkd stays standalone.** Standalone means importable with the stdlib plus PyYAML and no dkify. Shared logic lives in dkd, and dkify loads it through `pipeline/retry_policy.py:packaged_dkd_module`; dkd never imports dkify.
- **Attribution on every commit:**
  - author `Dkify by Data Kinetic <dkify@datakinetic.com>`;
  - the message ends with `Buy the ticket. Take the ride.`, a blank line, then `Co-Authored-By: Dkify <dkify@datakinetic.com>`;
  - no Claude, GPT or other agent co-author line and no "Generated with" line;
  - never write the CI-skip token.
- **Fail first.** Each task's new tests fail on the previous task's HEAD and pass after it.
- **One PR per group.** PRs land in order, and main is releasable after each (the ordering table explains why).
- **Scaffold commits are clean (principles §7).** The dogfood `.dk/config.yaml` bump in Task 7 is its own commit with only that file.

## Review Focus

1. **Task 9, `.dk/distributor/` retirement on an rc1 project where one dkd file was edited.** The edit must land in `.dk/.upgrade-backup/`, the rest of the tree must be gone, and `.dk/make/distributor.mk` must no longer register a missing directory (`make test` parses). `dkify distributor run --dry-run` must work before any bootstrap.
2. **Task 14, full → sparse migration.** For every fixture:
   - the effective prices, models and gates (`config.layered.effective`) before migration must equal those after it;
   - a hand comment on a kept key must survive;
   - a packaged gate that the project had deleted must come back as `enabled: false`, not silently re-enabled.
3. **Task 7, the pin.**
   - A wheel install with a mismatched pin exits non-zero with the `uvx dkify@<pin>` remedy.
   - `dkify mcp serve` still starts and answers every tool call with the remedy, rather than dying silently in the agent.
   - The session-start hooks print one line and exit 0.
   - An editable install warns and continues.
4. **Task 12, hosted worker.**
   - A request for a command with no override runs only when the installed commands digest equals the trusted digest from the image.
   - An override must be tracked in the pinned checkout.
   - A missing trusted digest refuses rather than trusting.
5. **Task 15, `--no-refresh`, `DK_NO_REFRESH=1`, no key, or no network.** None of these makes a network call or prints more than one info line. A project override always beats the refreshed snapshot.

---

## PR 1 — test harness and step tables (no behaviour change)

### Task 1: Cached pristine scaffold and the rc1 consumer fixture

**Files:**
- Modify: `tests/conftest.py`. Add the session-scoped `_scaffold_cache` and the function-scoped `scaffold_factory` and `rc1_project`.
- Create: `scripts/make-scaffold-fixture.sh`. It checks out a tag in a temporary `git worktree` and runs `uv run dkify init demo --ai claude,codex,cursor,gemini,goose,opencode,qwen --profile dev --distributor on --no-git --no-interactive`. The archive leaves out `.dk/.venv`, `*.sqlite` and `.goose/slash-commands.yaml`.
- Create: `tests/fixtures/scaffold-3.0.0rc1.tar.gz` (≈400 KB), produced by the script from `v3.0.0rc1`.
- Modify: the 10 slowest init-using modules by `tests/.test-durations.json`: `test_doctor.py:32-36`, `test_upgrade_refresh.py`, `test_configure.py:61-77`, `test_distributor.py:44-75`, `test_context.py:43`, `test_agent_parity.py:33`, `test_auto_pipeline.py:33`, `test_implement_engine.py:39`, `test_config_file_qualified.py:49`, `test_claude_md_pointer.py:30`.
- Test: `tests/test_scaffold_cache.py`.

**Interfaces:**
- `scaffold_factory(profile="dev", agents=("claude",), distributor="off", extra=()) -> Path`:
  - initialises a pristine project once per session per key;
  - the key is `(profile, agents, distributor, extra, dkify.__version__, manifest.tree_hash(templates_dir))`;
  - each call returns `shutil.copytree(cached, tmp_path / "proj", symlinks=True)`, then runs `git init` and `monkeypatch.chdir`.
- `rc1_project -> Path` extracts the rc1 archive into `tmp_path` and runs `git init` plus an initial commit.
- The cache lives in `tmp_path_factory.getbasetemp()`, so it is per xdist worker. No cross-worker locking.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_scaffold_cache.py
import hashlib
from pathlib import Path

from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(root).parts
        and p.name != "dkify.sqlite" and "__pycache__" not in p.parts
    }


def test_factory_copy_matches_a_fresh_init(scaffold_factory, tmp_path, monkeypatch):
    cached = scaffold_factory(profile="full", agents=("claude", "goose"), distributor="on")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    monkeypatch.chdir(fresh)
    r = runner.invoke(app, ["init", "demo", "--ai", "claude,goose", "--profile", "full",
                            "--distributor", "on", "--no-git", "--no-interactive"])
    assert r.exit_code == 0, r.output
    assert _tree(cached) == _tree(fresh)


def test_factory_copies_are_independent(scaffold_factory):
    a = scaffold_factory()
    (a / ".dk" / "memory" / "lessons.md").write_text("mutated\n")
    b = scaffold_factory()
    assert a != b
    assert (b / ".dk" / "memory" / "lessons.md").read_text() != "mutated\n"


def test_rc1_fixture_is_an_rc1_consumer(rc1_project):
    import yaml
    cfg = yaml.safe_load((rc1_project / ".dk" / "config.yaml").read_text())
    assert cfg["version"] == "3.0.0rc1"
    assert (rc1_project / ".dk" / "distributor" / "src" / "dkd" / "cli.py").is_file()
    assert (rc1_project / ".dk" / "commands" / "dk-plan.md").is_file()
```

- [x] **Step 2: Run to verify they fail.** Run `uv run pytest tests/test_scaffold_cache.py -q`. Expect "fixture 'scaffold_factory' not found".
- [x] **Step 3: Implement** the fixtures and the fixture script, generate the archive, and convert the 10 modules, keeping their assertions unchanged.
- [x] **Step 4: Run to verify they pass.** Record the serial time of the 10 modules before and after in the PR body. The target is at least 40% lower.
- [x] **Step 5: Commit** `test: session-cached pristine scaffold and a 3.0.0rc1 consumer fixture`.

**Size:** M

**Measured result:** 821 tests passed in both paired runs; 552.75s before and 531.05s after (3.9% faster). The 40% target was not met. Fixture profiling showed setup is too small a share of these tests to reach that target without changing their scope. Cache equivalence and isolated-copy tests passed; all four scoped PTY tests passed.

### Task 2: `run_upgrade` becomes a step table

**Files:**
- Create: `src/dkify/scaffold/upgrade_steps.py`.
- Modify: `src/dkify/scaffold/upgrade.py`. `run_upgrade` at `:603` shrinks from about 950 lines to about 60. The helpers at `:165-577` move beside the steps that use them.
- Create: `tests/golden/upgrade/*.json`, captured at `a040bfd` by `scripts/capture-golden.py upgrade`.
- Test: `tests/test_upgrade_steps.py`.

**Interfaces:**
- `UpgradeCtx` (dataclass):
  - `project_root, templates_dir, config, agents, manifest, dry: bool, force, adopt, show_diff, refresh_packs, no_rehome, flags`;
  - accumulators `added, blocked, skipped, kept, config_changed`;
  - `UpgradeCtx.from_flags(root, **flags)`.
- `Step(name: str, run: Callable[[UpgradeCtx], None])`.
- `UPGRADE_STEPS: tuple[Step, ...]`, in today's order:
  - `preflight` (the flag conflicts and the adopt seed, `:629-690`)
  - `core_plan` (`:835-1016`)
  - `reconcile_dropped` (`:1005-1026`)
  - `distributor` (`:1028-1052`)
  - `plane` (`:1054-1090`)
  - `claude_assets` (`:1089-1135`)
  - `packs` (`:1137-1172`)
  - `config_blocks` (`:1174-1225`)
  - `pin` (`:1227`)
  - `principles`
  - `env_example`
  - `untrack_machine_local`
  - `gitignore`
  - `rehome`
  - `summary`
- `run_upgrade(**flags)` builds the context and runs `for step in UPGRADE_STEPS: step.run(ctx)`. The signature is unchanged; `migrate.py` still calls it.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_upgrade_steps.py
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()
GOLDEN = Path(__file__).parent / "golden" / "upgrade"


def _tree_hash(root: Path) -> str:
    return mf.tree_hash(root, ignore=mf.TREE_IGNORE + (".git",))


def test_every_step_writes_nothing_when_dry(rc1_project, monkeypatch):
    from dkify.scaffold.upgrade_steps import UPGRADE_STEPS, UpgradeCtx

    monkeypatch.chdir(rc1_project)
    ctx = UpgradeCtx.from_flags(rc1_project, check_only=True)
    for step in UPGRADE_STEPS:
        before = _tree_hash(rc1_project)
        step.run(ctx)
        assert _tree_hash(rc1_project) == before, f"step {step.name} wrote under --check"


@pytest.mark.parametrize("fixture", ["rc1_project", "scaffold_251", "scaffold_260"])
def test_check_then_apply_matches_golden(fixture, request, monkeypatch):
    root = request.getfixturevalue(fixture)
    monkeypatch.chdir(root)
    check = runner.invoke(app, ["upgrade", "--check"])
    applied = runner.invoke(app, ["upgrade"])
    got = {"check_exit": check.exit_code, "apply_exit": applied.exit_code,
           "tree": mf.load(root).entries_digest()}
    assert got == json.loads((GOLDEN / f"{fixture}.json").read_text())
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
```

`scaffold_251` and `scaffold_260` are thin fixtures over `tests/fixtures/scaffold-2.5.1/` and `scaffold-2.6.0/`. They are added to conftest in this task. `Manifest.entries_digest()` is added in this task as a sorted `{rel: sha256}`.

- [x] **Step 2: Verify fail.** Expect an ImportError on `upgrade_steps`. The golden test passes on old code (it is a characterisation guard, captured first).
- [x] **Step 3: Implement.** Move the code verbatim into steps. Only the variable plumbing changes; no logic edits.
- [x] **Step 4: Verify pass.** Also run the whole `tests/test_upgrade*.py` set.
- [x] **Step 5: Commit** `refactor(upgrade): run_upgrade as an ordered step table with a per-step dry guard`.

**Size:** L

### Task 3: `init_command` becomes a step table, and its core writes go through the plan

**Files:**
- Create: `src/dkify/scaffold/init_steps.py`.
- Modify: `src/dkify/scaffold/init.py`. `init_command` at `:737` becomes a typer wrapper plus `run_init(**flags)`. Remove the imperative copies of scripts, memory, templates, root seeds, debug, asset, commands and models (`:1122-1300`); instead run `refresh.apply(build_core_plan(...), mode=Mode.INIT)`. `Mode.INIT` already exists at `refresh.py:78`.
- Modify: `src/dkify/scaffold/artifacts.py:286`. `build_core_plan` gains `plane: bool` and `mesh: bool` so it describes exactly what init writes.
- Create: `tests/golden/init/*.json`, captured at `a040bfd`.

**Interfaces:**
- `InitCtx` and `INIT_STEPS`:
  - `parse_flags`
  - `existing_dk`
  - `resolve_packs`
  - `resolve_mesh`
  - `detect_stack`
  - `interactive_walk`
  - `write_config`
  - `core_plan`
  - `vendored_trees`
  - `stack_answers`
  - `agent_surfaces`
  - `mcp`
  - `packs`
  - `context_files`
  - `env_example`
  - `git_init`
  - `build_system`
  - `github_ci`
  - `record_manifest`
  - `gitignore`
  - `runtime`
  - `summary`
- One writer means Tasks 5, 8, 11 and 14 edit the plan once and both init and upgrade follow.

**Tests (write first):**
- `test_init_matches_golden[dev|full × claude|all7 × distributor on|off]`: the tree `{rel: sha}` and the manifest entries equal the golden capture.
- `test_init_steps_are_named_and_ordered`: `[s.name for s in INIT_STEPS]` equals the list above. It fails before with an ImportError.
- `test_init_and_upgrade_plan_agree`: a fresh init followed by `upgrade --check` exits 0 with "Up to date".

**Commit:** `refactor(init): init as a step table; core files written through build_core_plan`

**Size:** M–L

**Verified:** 202 focused tests passed, plus 14 init-step tests after the reviewed summary fix. Eight pre-refactor goldens match. Independent review and scoped re-review passed.

### Task 4: `doctor.collect` becomes a check table

**Files:**
- Create: `src/dkify/doctor_checks/__init__.py` and the modules `manifest.py`, `packs.py`, `agents.py`, `runtime.py`, `distributor.py`, `mesh.py`, `sessions.py` and `store.py`. There is one function per `# ---- DKxxx` section of `doctor.py:384-1818`, 28 sections in all.
- Modify: `src/dkify/doctor.py`. `collect` at `:338` becomes a loop over `CHECKS`. `session_findings` at `:1717` moves to `sessions.py`.

**Interfaces:**
- `DoctorCtx(project_root, config, manifest, templates_dir, plan)`, built once.
- `Check(codes: tuple[str, ...], run: Callable[[DoctorCtx], list[Finding]])`.
- `CHECKS: tuple[Check, ...]` in today's order. `collect(root) -> list[Finding]` keeps its signature.

**Tests (write first):**
- `test_every_documented_code_has_exactly_one_check`: parses the "CODE RANGES" docstring and asserts that each code appears in exactly one `Check.codes`. It fails before, because `CHECKS` is absent.
- `test_doctor_findings_match_golden[rc1|fresh-full|scaffold_251]`: the `(code, level, title)` list is identical to the capture.
- `test_a_check_that_raises_becomes_one_finding`: a monkeypatched check raising `RuntimeError` yields one `error` finding naming the check, and the others still run. This is new behaviour but justified: today one crash kills the whole report.

**Commit:** `refactor(doctor): collect() as a table of per-code checks`

**Size:** M

**Verified Task 4:** historical/fresh finding snapshots match; focused doctor and namespace checks pass apart from the documented local DK048 baseline exception. The reviewed DK028 ownership fix passed 31 focused tests. Independent review and scoped re-review passed.

**PR 1 exit gate:**
- the CI-form suite is green;
- all golden captures match;
- the suite's serial time is reported in the PR body;
- `verify-installed-standalone.py` is green.

**Verified PR 1 gate:** candidate `ab7eeff` passed installed-wheel standalone acceptance (clean packaged build, exact SHA, zero network attempts). The isolated CI-form run passed 4,860 tests, skipped 53, and reported six existing dotted-command deprecation warnings in 414.12 seconds; its sole failure was the explicitly allowed local DK048 test. Frozen execution schemas remain byte-identical. Task 1 serial measurement was 552.75 → 531.05 seconds (3.9% improvement); the 40% target remains unmet and is disclosed above.

---

## PR 2 — scaffold prune (design C)

### Task 5: Stop writing the no-regret files, retire them from existing projects, and manifest the rest

Implementation is split into three sequential reviewed parts within PR 2: **5A** contracts supported project targets and safely retires old agent surfaces; **5B** prunes redundant and disabled-feature scaffold files; **5C** completes manifest ownership and consolidates merge writers. All three parts are reviewed complete; group acceptance remains after Task 6.

**Task 5A verified:** the active catalog and adapters now support Claude, Codex and Goose. Historical target migration, explicit repair paths and guarded retirement are implemented in `bb201a4`/`f1003f3`/`00ceea6`. The broad scoped suite passed 527 tests; the reviewed context-preservation fix passed 26 focused tests, and the follow-up legacy shared-settings fix passed 13 preservation tests. Independent review and scoped re-review passed. Historical archives and frozen schemas are unchanged.

**Task 5B verified:** redundant and disabled-feature scaffold files are pruned in `a23f7a6`, with reviewed hook-preservation and status-mode fixes in `be678d8`. The scoped implementation run passed 328 tests; corrected historical-fixture regressions passed 46. The fix passed 78 tests (two skips) and 11 golden checks. Independent review and scoped re-review passed. One minor debug-template instruction issue remains recorded for final review. PR 2 acceptance follows Task 6.


**Task 5C verified:** complete inventory and shared provenance are implemented in `4037f0e`, with reviewed refusal-reporting fixes in `51bfe46`. Unknown seeds retain null origin, shared files record contribution hashes, and CHECK previews the planned writers. Final scoped checks passed 103 context/upgrade/pruning, 78 pack/build/MCP, and 15 seed tests; fixes passed 25 refusal tests and 26 ordinary golden comparisons. Independent review and scoped re-review passed. Deferred minor lifecycle coverage and interactive-configure error handling remain recorded for final review. Historical input archives and the three frozen execution contracts are unchanged.

**Files:**
- Modify `src/dkify/scaffold/artifacts.py`:
  - `:258` `script_files`: the `typesafe/` bundle ships only `jev_gate.py`, `jev_run.py` and `dk_jev.py`;
  - `:359-367`: drop the debug templates and `.dk/dk-blk.png`;
  - `:286`: mesh and plane memory plus `mesh-git-sync.sh`, `mesh-status-brief.sh` and `plane-bootstrap.sh` only when those features are on;
  - add `RETIRED_GENERATED` (exact rels) and `RETIRED_UNTRACKED` (every shipped hash of `.dk/github-ci.yml` and `.claude/dk-blk.png`, beside `KNOWN_PRISTINE_UNTRACKED` at `:201`);
  - add artifacts for the 22 unmanifested dkify-owned files: `.dk/memory/distributor.md`, `.dk/store/schema.sql`, `.dk/bugs/README.md`, `.dk/plans/README.md`, `.dk/packs/.gitkeep` and `.dk/conductor-status.md` as generated/seeded; `.gitignore`, `.gitattributes`, `.env.example`, `.mcp.json`, `.codex/config.toml`, `.gemini/settings.json`, `.qwen/settings.json`, `opencode.json` and `.goose/{env.sh,extensions.yaml}` as `merge`; `.github/workflows/ci.yml` as `seeded`.
- Modify `src/dkify/scaffold/init_steps.py`: the generic scaffold copy skips `github-ci.yml`, which stays in `templates/scaffold/` as the source for `configure_steps.py:479`.
- Modify `src/dkify/agents/claude.py:604-610` to stop writing `.claude/dk-blk.png`, and the `claude_assets` upgrade step (was `upgrade.py:1089,1135`).
- Modify `src/dkify/scaffold/refresh.py:383` `reconcile_dropped`: `retired=RETIRED_SEEDED + RETIRED_GENERATED`, plus a pass over `RETIRED_UNTRACKED` that removes only known-pristine bytes.
- Modify `src/dkify/check.py:205`. `dkify check --debug-config` seeds `.dk/debug-e2e-config.json` from the wheel's template, and `templates/commands/dk-debug.md:22` and `reference/dk-debug/config.md` say so instead of pointing at a repo path.
- Modify `src/dkify/doctor_checks/manifest.py`: add **DK008** (warn), "a dkify-owned file is not in the manifest", with the remedy `dkify upgrade`.
- Test: `tests/test_scaffold_prune.py`.

**Interfaces:**
- `RETIRED_GENERATED: tuple[str, ...]` covers the typesafe `README.md`, `test_*.py` and `cases/*.json`, the debug templates, `.dk/dk-blk.png`, and the mesh/plane files while those features are off.
- `RETIRED_UNTRACKED: dict[str, frozenset[str]]`.
- `PROJECT_OWNED_UNMANIFESTED = {".dk/config.yaml", ".dk/manifest.json"}` is the only allowed gap. The 125 `.dk/distributor/` files are handled by retirement (Tasks 6 and 9), not by manifest entries.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_scaffold_prune.py
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf
from dkify.scaffold.artifacts import PROJECT_OWNED_UNMANIFESTED

runner = CliRunner()
ALL = ("claude", "codex", "cursor", "gemini", "goose", "opencode", "qwen")
PRUNED = (
    ".dk/github-ci.yml", ".dk/dk-blk.png", ".claude/dk-blk.png",
    ".dk/debug-e2e-config.template.json", ".dk/debug-sweep-config.template.json",
    ".dk/scripts/typesafe/README.md", ".dk/scripts/typesafe/test_jev_gate.py",
    ".dk/memory/mesh.md", ".dk/memory/plane.md",
    ".dk/scripts/bash/mesh-git-sync.sh", ".dk/scripts/bash/mesh-status-brief.sh",
    ".dk/scripts/bash/plane-bootstrap.sh",
)


def test_fresh_init_writes_none_of_the_pruned_files(scaffold_factory):
    root = scaffold_factory(agents=("claude",), distributor="on")
    for rel in PRUNED:
        assert not (root / rel).exists(), rel
    assert not (root / ".dk/scripts/typesafe/cases").exists()
    assert (root / ".dk/scripts/typesafe/jev_gate.py").is_file()
    assert (root / ".github/workflows/ci.yml").is_file()


def test_every_dkify_written_file_is_manifested(scaffold_factory):
    root = scaffold_factory(agents=ALL, distributor="off")
    on_disk = {p.relative_to(root).as_posix() for p in root.rglob("*")
               if p.is_file() and ".git" not in p.relative_to(root).parts
               and p.name not in ("dkify.sqlite", "slash-commands.yaml")}
    assert on_disk - set(mf.load(root).entries) - PROJECT_OWNED_UNMANIFESTED == set()


def test_upgrade_retires_pristine_copies_and_keeps_edited(rc1_project, monkeypatch):
    monkeypatch.chdir(rc1_project)
    (rc1_project / ".dk/github-ci.yml").write_text("# my copy\n")
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1
    assert ".dk/dk-blk.png" in check.output and ".claude/dk-blk.png" in check.output
    assert (rc1_project / ".dk/dk-blk.png").exists()            # --check wrote nothing
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    for rel in (".dk/dk-blk.png", ".claude/dk-blk.png", ".dk/scripts/typesafe/README.md"):
        assert not (rc1_project / rel).exists(), rel
    assert (rc1_project / ".dk/github-ci.yml").read_text() == "# my copy\n"
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
```

- [x] **Step 2: Verify fail.** The files exist today, and the manifest gap is 22 files.
- [x] **Step 3: Implement.** Both init and upgrade change, through the one plan built in Task 3.
- [x] **Step 4: Verify pass.** Update the golden captures from PR 1 in the same commit. Show the diff; it must list only pruned or added-to-manifest rels.
- [x] **Step 5: Commit** `feat(scaffold): prune logos, debug templates, CI duplicate, typesafe tests and off-feature files; manifest the rest`.

**Size:** M–L

### Task 6: dkd's tests, README and uv.lock leave consumer projects, and consumer `make test` stops running dkd

**Status:** Implemented and independently reviewed through `c1832bd`. Moved-suite coverage and 62 retirement tests pass; all three historical fixtures pass CHECK purity and upgrade convergence. Wheel/sdist and isolated dkd core imports pass. Preliminary file reductions: default fresh scaffold 101 files; rc1 upgrade 184 files. The first Group 2 full suite exposed 34 unexpected integration failures alongside the allowed local DK048 failure. Fixes through `96945ea` are independently reviewed: dynamic template lookup, supported-target coverage, explicit CI restoration, safe environment diagnostics, and audited golden updates. Group 2 accepted at `7f5a392`: 5,623 passed, 58 skipped, six baseline compatibility warnings, and only the allowed local DK048 failure (456.45s). Clean installed-wheel scaffold/execution acceptance passed with zero network attempts; all three frozen schemas are unchanged. Final default fresh scaffold: 273→172 files (101 fewer); rc1 upgrade: 402→218 files (184 fewer); explicit distributor-off: 142→116. Historical input archives stay unchanged.

**Files:**
- Move: `templates/scaffold-distributor/tests/` to `tests/dkd/`, with a `conftest.py` that prepends `templates/scaffold-distributor/src` to `sys.path`. Move `templates/scaffold-distributor/README.md` to `docs/dkd/README.md`. Delete `templates/scaffold-distributor/uv.lock`; the runtime is built from dkify's pinned dependencies in Task 8.
- Create: `scripts/gen-retired-vendored.py`. For every path ever committed under `templates/<template>/`, it collects every blob sha256 (`git log --all --format=%H -- <path>` plus `git show`). It writes `src/dkify/packs/retired_vendored.json` for the paths the current template no longer carries.
- Modify: `src/dkify/packs/__init__.py:334`. `RETIRED_VENDORED_FILES` merges the inline dict with the generated JSON. `vendor_tree` backs up an edited retired file to `.dk/.upgrade-backup/<stamp>/` and proceeds, instead of blocking. The orphan rule for non-retired user files is unchanged.
- Modify: `src/dkify/scaffold/makefiles.py:184-225`. Remove `"distributor"` from `VENDORED_SUITES`. `retire_vendored_suite(root, "distributor", dry)`:
  - deletes `.dk/make/distributor.mk` when it is byte-identical to `pack_mk(...)` for either `has_tests` value;
  - otherwise strips only the `dk-pack` registration line and reports "kept your targets".
- Modify: dkify's own `.github/workflows/ci.yml` so it runs `tests/dkd` in the main suite.
- Test: `tests/test_dkd_tests_out.py`.

**Interfaces:** `retired_vendored.json` is `{tree: {rel: [sha256, ...]}}`. `tests/test_retired_register.py` regenerates it and asserts equality, so the register cannot go stale.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_dkd_tests_out.py
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import makefiles

runner = CliRunner()


def test_vendored_distributor_carries_no_tests_readme_or_lock(scaffold_factory):
    root = scaffold_factory(distributor="on")
    d = root / ".dk" / "distributor"
    assert (d / "src" / "dkd" / "cli.py").is_file()
    for rel in ("tests", "README.md", "uv.lock"):
        assert not (d / rel).exists(), rel
    assert "distributor" not in makefiles.registered_suites(root)
    assert not (root / ".dk" / "make" / "distributor.mk").exists()


def test_upgrade_removes_shipped_dkd_tests_and_backs_up_an_edited_one(rc1_project, monkeypatch):
    monkeypatch.chdir(rc1_project)
    edited = rc1_project / ".dk/distributor/tests/test_commit.py"
    edited.write_text(edited.read_text() + "\n# local\n")
    mk = rc1_project / ".dk/make/distributor.mk"
    mk.write_text(mk.read_text() + "\ndistributor-smoke:\n\t@echo ok\n")

    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 1
    assert edited.exists()
    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    assert not (rc1_project / ".dk/distributor/tests").exists()
    backups = list((rc1_project / ".dk/.upgrade-backup").rglob("test_commit.py"))
    assert len(backups) == 1 and backups[0].read_text().endswith("# local\n")
    text = mk.read_text()
    assert "distributor-smoke:" in text and "dk-pack" not in text
    assert "distributor" not in makefiles.registered_suites(rc1_project)
```

- [x] **Step 2: Verify fail.**
- [x] **Step 3: Implement.** Run the generator and commit the JSON.
- [x] **Step 4: Verify pass.** Run `uv run pytest tests/dkd -q`; it is green. Also run `make test` in an upgraded rc1 copy; it parses and runs.
- [x] **Step 5: Commit** `feat(distributor): dkd tests, README and lock stay in dkify; consumer make test no longer runs them`.

**Size:** M

**PR 2 exit gate:**
- the rc1 fixture upgrade removes at least 90 files and `--check` is clean afterwards;
- `verify-installed-standalone.py` is green;
- a fresh dev/claude init writes at least 90 fewer files than at `a040bfd`.

---

## PR 3 — enforced pin and dkd run from the wheel

### Task 7: Enforce `config.yaml: version` (DK054) and bump the dogfood pin

**Status:** Implemented in `a0d3568` and independently approved. Pin boundary tests: 56 passed; affected coverage: 194 passed. Exact installed wheel verified refusal, MCP framing, pure upgrade checks, downgrade refusal, and convergence; standalone acceptance passed with zero network attempts. Dogfood migrated in `f4610e9`, then version-only pin commit `79e3e5f`; explicit dogfood test passed and upgrade CHECK reports Up to date. Doctor has no DK054 finding; a separate pre-existing mesh check failure (DK055) remains. Task 8 resolved the project-vendored loader lifetime defect; final Group 3 acceptance is recorded under Task 9.

**Files:**
- Create: `src/dkify/pin.py`.
- Modify: `src/dkify/cli.py:17-28`. The `main` callback calls `pin.enforce(ctx)` after `--version`.
- Modify: `src/dkify/scaffold/upgrade_steps.py`, the `pin` step (was `upgrade.py:1227`). It refuses a downgrade and is the only writer of `version`.
- Modify: `src/dkify/doctor_checks/manifest.py`: **DK054** (error for a wheel install, warn for an editable one).
- Modify: `src/dkify/mcp/`. Under refusal, `serve` starts and every tool returns the refusal text.
- Modify: `templates/scripts/distributor-status-brief.sh` and `mesh-status-brief.sh`. A non-zero dkify exit becomes one printed line and exit 0.
- Modify: `.dk/config.yaml` (this repo), `version: 2.5.1` → `3.0.0rc1`. **This is its own commit, with only that file.**
- Test: `tests/test_version_pin.py`.

**Interfaces:**
- `pin.Verdict(kind: Literal["none", "ok", "warn", "refuse"], pinned: str | None, installed: str, provenance: str, sha: str | None, message: str)`.
- `pin.evaluate(project_root: Path, identity: dict | None = None) -> Verdict`:
  - `none` when there is no `.dk/config.yaml` above the working directory;
  - `ok` on equality;
  - `warn` when `provenance == "editable-source"`, with the message `running dkify <sha> from source; project pins <ver>`;
  - otherwise `refuse`.
  - The identity comes from `release_baseline.installed_identity()` (`:128-150`).
- `pin.EXEMPT = {("--version",), ("init",), ("upgrade",), ("migrate",), ("doctor",), ("fleet",), ("upgrades",), ("auth",), ("namespace",)}`. It matches on the leading argv words.
- A refusal exits with **3** and prints `This project pins dkify <pin>; installed is <ver>.` followed by `  run: uvx dkify@<pin> <same argv>` or `  or:  dkify upgrade   (moves the pin to <ver>)`.
- Upgrade refuses when `Version(pin) > Version(installed)` with "project pins a newer dkify; install it", and exits 1.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_version_pin.py
from pathlib import Path

import pytest
from typer.testing import CliRunner

import dkify
from dkify import pin
from dkify.cli import app
from dkify.config import read_config, write_config

runner = CliRunner()
REPO_ROOT = Path(__file__).resolve().parents[1]
WHEEL = {"version": "3.0.1", "provenance": "packaged-build", "sha": "abc1234", "dirty": False}
EDITABLE = {"version": "3.0.1", "provenance": "editable-source", "sha": "deadbee", "dirty": True}


def _pin(root, version):
    cfg = read_config(root)
    cfg["version"] = version
    write_config(root, cfg)


def test_wheel_install_refuses_a_project_pinned_elsewhere(scaffold_factory, monkeypatch):
    root = scaffold_factory()
    _pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    r = runner.invoke(app, ["graph", "build"])
    assert r.exit_code == 3
    assert "pins dkify 3.0.0" in r.output
    assert "uvx dkify@3.0.0 graph build" in r.output and "dkify upgrade" in r.output


def test_editable_install_warns_and_continues(scaffold_factory, monkeypatch):
    root = scaffold_factory()
    _pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: EDITABLE)
    r = runner.invoke(app, ["graph", "build"])
    assert r.exit_code == 0, r.output
    assert "running dkify deadbee from source; project pins 3.0.0" in r.output


@pytest.mark.parametrize("argv", [["--version"], ["upgrade", "--check"], ["doctor"],
                                  ["init", "--help"], ["migrate", "--help"]])
def test_exempt_commands_run_under_a_mismatch(scaffold_factory, monkeypatch, argv):
    root = scaffold_factory()
    _pin(root, "3.0.0")
    monkeypatch.setattr(pin, "installed_identity", lambda: WHEEL)
    assert runner.invoke(app, argv).exit_code != 3


def test_dogfood_repo_is_pinned_to_the_source_version():
    assert read_config(REPO_ROOT)["version"] == dkify.__version__
    assert pin.evaluate(REPO_ROOT).kind in ("ok", "warn")
```

- [x] **Step 2: Verify fail.** `pin` does not exist, and the dogfood repo is at 2.5.1.
- [x] **Step 3: Implement.** Also write these tests:
  - `test_upgrade_moves_the_pin` (3.0.0 → 3.0.1 under the wheel identity; `--check` names `version: 3.0.0 → 3.0.1` and writes nothing);
  - `test_upgrade_refuses_a_downgrade`;
  - `test_doctor_reports_dk054_error_for_wheel_and_warn_for_editable`;
  - `test_no_project_means_no_pin`;
  - `test_mcp_serve_under_refusal_answers_with_the_remedy`;
  - `test_status_brief_hook_prints_one_line_and_exits_zero`.
- [x] **Step 4: Verify pass.** Also run `.dk/.venv/bin/dkify doctor` in this repo; there is no DK054 error.
- [x] **Step 5: Commit** two commits:
  - `chore(dogfood): pin this repo's scaffold to 3.0.0rc1`, containing only `.dk/config.yaml`;
  - `feat(pin): refuse a wheel install that differs from config.yaml's pin; upgrade moves it (DK054)`.

**Size:** M

### Task 8: dkd runs from the installed wheel, with its runtime under `~/.dk/runtimes/dkd-<ver>/`

**Status:** Implemented and independently reviewed through `1df3aa6`. Central runtimes use locked immutable generations and packaged dkd; preview paths need no install, and old-project loader leakage is resolved. Focused caller coverage: 394 passed, plus real PTY and package tests. Independent review found copied-venv interpreter identity mismatch; actual wheel acceptance also caught a symlinked-home path mismatch. Both have real-process RED/GREEN regressions; final focused check: 179 passed. Exact clean-wheel standalone and central runtime acceptance passed with zero network attempts, including an actual direct child budget halt. Task 9 completed legacy tree retirement; its status below records final Group 3 acceptance.

**Files:**
- Create: `src/dkify/dkd_runtime.py`.
- Modify `src/dkify/distributor.py`:
  - `:82-89` drop `venv_path` from `DEFAULT_DISTRIBUTOR_BLOCK` and add it to `VESTIGIAL_DISTRIBUTOR_KEYS` at `:94`;
  - `:336-350` `prices_path` loses the `.dk/distributor/prices.yaml` fallback;
  - `:804-825` `_vendored_dkd` and `dkd_config_modules` (`:~880-920`) import only the packaged tree;
  - `:1367` `vendored_dkd_is_stale` is replaced by `legacy_vendored_tree(root) -> bool`;
  - `:1522` becomes a warning pointing at `dkify upgrade`;
  - `_passthrough` runs `dkd_runtime.ensure(...)/bin/dkd`.
- Modify: `templates/scripts/distributor-bootstrap.sh`. Its body becomes `exec dkify distributor bootstrap "$@"`.
- Modify: `src/dkify/scaffold/init_steps.py`, the `vendored_trees` step. With the distributor on, init no longer vendors `.dk/distributor/`.
- Modify: `src/dkify/doctor_checks/distributor.py`. DK033 and DK034 read the central runtime. Add **DK036** (warn): a legacy `.dk/distributor/` is present; the remedy is `dkify upgrade`.
- Modify: `scripts/verify-installed-standalone.py:95-105`. Add a second scaffold with `--distributor on` under the socket ban and assert:
  - no `.dk/distributor/`;
  - `dkify distributor run --estimate --tasks <fixture>` exits 0 from the wheel's stdlib dkd modules;
  - no runtime was built;
  - the report gains `'distributor': 'passed-from-wheel'`.
- Test: `tests/test_dkd_runtime.py`.

**Interfaces:**
- `dkd_runtime.runtime_dir(version) -> Path`, which is `~/.dk/runtimes/dkd-<version>`.
- `dkd_runtime.python_abi() -> str`.
- `dkd_runtime.ensure(*, bootstrap: bool | None, force=False) -> Path`:
  - builds the venv with `DKIFY_PYTHON` or `sys.executable`;
  - runs `pip install <packaged templates/scaffold-distributor>`, non-editable;
  - reuses the engine paths as the bootstrap script does today;
  - writes `.dkify-runtime.json` `{version, source_digest: manifest.tree_hash(src), python}`;
  - rebuilds on a digest or ABI mismatch;
  - has the same TTY/`--bootstrap` consent rules as today's bootstrap.
- `dkify distributor bootstrap [--force]` is the command form.
- Old runtime dirs are never deleted automatically. `doctor` lists them as info.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_dkd_runtime.py
import json
import stat
from pathlib import Path

from typer.testing import CliRunner

from dkify import __version__, dkd_runtime
from dkify.cli import app

runner = CliRunner()


def _fake_runtime(home: Path) -> Path:
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.init import SCAFFOLD_DISTRIBUTOR_DIR, _find_templates_dir

    rt = home / ".dk" / "runtimes" / f"dkd-{__version__}"
    (rt / "bin").mkdir(parents=True)
    log = rt / "calls.log"
    dkd = rt / "bin" / "dkd"
    dkd.write_text(f'#!/usr/bin/env bash\necho "$0 $*" >> "{log}"\n')
    dkd.chmod(dkd.stat().st_mode | stat.S_IEXEC)
    src = _find_templates_dir() / SCAFFOLD_DISTRIBUTOR_DIR / "src"
    (rt / ".dkify-runtime.json").write_text(json.dumps(
        {"version": __version__, "source_digest": mf.tree_hash(src),
         "python": dkd_runtime.python_abi()}))
    return log


def test_runtime_dir_is_per_version(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert dkd_runtime.runtime_dir("3.0.1") == tmp_path / ".dk" / "runtimes" / "dkd-3.0.1"


def test_init_vendors_nothing_and_passthrough_uses_the_central_runtime(
        scaffold_factory, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = scaffold_factory(distributor="on")
    assert not (root / ".dk" / "distributor").exists()
    assert (root / ".dk" / "distributor.yaml").is_file()
    log = _fake_runtime(tmp_path / "home")
    r = runner.invoke(app, ["distributor", "report"])
    assert r.exit_code == 0, r.output
    assert f"dkd-{__version__}/bin/dkd report" in log.read_text()
```

- [x] **Step 2: Verify fail.**
- [x] **Step 3: Implement.** Also write these tests:
  - `test_estimate_needs_no_runtime_and_no_vendored_tree`;
  - `test_runtime_rebuilt_on_source_digest_mismatch`;
  - `test_bootstrap_script_delegates_to_the_cli`;
  - `test_dkd_config_modules_ignores_a_legacy_vendored_tree`;
  - `test_doctor_dk036_on_legacy_tree`.
- [x] **Step 4: Verify pass.** Also run the standalone script against a locally built wheel in a clean venv.
- [x] **Step 5: Commit** `feat(distributor): dkd runs from the installed wheel; runtime under ~/.dk/runtimes/dkd-<ver>`.

**Size:** L

### Task 9: Retire `.dk/distributor/` from existing projects (closes #437)

**Status:** Implemented and independently reviewed through `930f722`. The review reproduced a parent-directory swap that could delete an unrelated file; descriptor-bound validation/removal and parent identity checks fix it, with actual filesystem regressions. Failed retirement now labels unpublished backups accurately. Final scoped safety/historical checks: 48 passed. Exact clean wheel passes standalone execution and all three historical upgrades with pure CHECK, convergence, no legacy tree, and estimates before bootstrap. Group 3 accepted at `831c009`: 5,748 passed, 58 skipped, six baseline compatibility warnings, and only the permitted local DK048 failure (463.82s). All four exact-wheel gates passed: standalone, central runtime, pin refusal, and historical upgrades. Default fresh scaffold: 273→119 files; rc1 upgrade: 402→165. Dogfood scaffold commit `c086b45` converges; the three frozen contracts are unchanged. No issue closure has been performed.

**Files:**
- Modify: `src/dkify/scaffold/upgrade_steps.py`, the `distributor` step (was `upgrade.py:1028-1052`). With `distributor.enabled` on or off, a legacy `.dk/distributor/` tree is retired: every file whose sha is in `RETIRED_VENDORED_FILES` (Task 6's generated register now covers the whole tree, since the template no longer ships it) is deleted; any other file under the tree is backed up to `.dk/.upgrade-backup/<stamp>/.dk/distributor/<rel>` and then deleted; the directory is removed when empty. `--check` lists "would retire .dk/distributor/ (N files, M backed up)".
- Modify: `src/dkify/packs/__init__.py:334-420` `vendor_tree`: the "orphan blocks the refresh" rule no longer applies to a tree the template has stopped shipping; an edited file is backed up, never overwritten silently (#437).
- Modify: `src/dkify/scaffold/makefiles.py`: `retire_vendored_suite` (Task 6) is invoked from the same step so `.dk/make/distributor.mk` goes with the tree.
- Modify: `.gitignore` handling (`scaffold/init.py:250-257` block): drop the `.dk/distributor/.venv` rule on upgrade when the tree is gone; add `.dk/.upgrade-backup/`.
- Modify: `docs/user-guide/upgrading-to-3.0.md`: a "3.0.x: the distributor now runs from the installed dkify" section with the backup path.
- Test: `tests/test_retire_distributor_tree.py`.

**Interfaces:** `retire_tree(root, rel, register, dry) -> RetireReport(deleted, backed_up, kept)`; shared by Task 6 (tests only) and this task (whole tree).

**Tests (write first; fail on Task 8's HEAD):**
- `test_rc1_upgrade_retires_the_whole_tree`: after `upgrade`, `.dk/distributor/` is absent, `.dk/make/distributor.mk` is absent, `make -n test` parses, `upgrade --check` exits 0.
- `test_an_edited_vendored_file_is_backed_up_not_lost`: edit `.dk/distributor/src/dkd/cli.py`, upgrade; the edit is under `.dk/.upgrade-backup/<stamp>/.dk/distributor/src/dkd/cli.py`, the tree is gone, and the output names the backup path.
- `test_check_reports_the_retirement_and_writes_nothing`: tree hash identical before and after `--check`; output contains "would retire .dk/distributor/".
- `test_distributor_run_dry_works_before_any_bootstrap`: on the upgraded project, `dkify distributor run --estimate --tasks <fixture>` exits 0 with no runtime built.
- `test_a_user_file_placed_under_the_tree_is_backed_up`: `.dk/distributor/notes.md` (never shipped) lands in the backup and is named.

**Commit:** `feat(upgrade): retire the vendored .dk/distributor/ tree with hash-guarded deletes and backups (#437)`

**Size:** M

**PR 3 exit gate:**
- rc1 fixture: `upgrade` removes `.dk/distributor/` (125 files), `--check` is clean afterwards, `distributor run --estimate` works;
- a wheel install refuses a mismatched pin with the remedy; this repo's doctor shows no DK054;
- `verify-installed-standalone.py` reports `distributor: passed-from-wheel`.

---

## PR 4 — central `.dk/commands/` with project overrides

### Task 10: One command-body resolver: wheel first, then `.dk/overrides/commands/`

**Status:** Implemented and independently reviewed through `c9c901a`. One resolver feeds rendering, routing, clarification, execution and command display; fresh projects use wheel bodies and an explicit completion marker. Existing bodies await Task 11 preservation. Review caught and fixed hosted reads before path validation and missing Goose launch-agent flags. Final focused checks: 121 passed, three skipped; scoped independent verification: 14 passed. Task 11 owns migration and projected CHECK; Task 12 owns hosted wheel trust.

**Files:**
- Create: `src/dkify/commands/resolve.py`.
- Modify the readers that open `.dk/commands/<name>.md` today: `src/dkify/runtime/invoke.py:125`, `src/dkify/pipeline/implement.py` (the body read for the implement prompt), `src/dkify/clarification.py`, `src/dkify/execution/worker.py:250` (Task 12 changes its trust rule; here it only switches to the resolver), and `src/dkify/agents/base.py` (the renderers read bodies through the resolver, so renders come from the same source as runtime).
- Test: `tests/test_command_resolve.py`.

**Interfaces:**
- `resolve.body(project_root, name) -> Resolved(text: str, source: Literal["override", "wheel"], path: Path, sha256: str)`.
- Lookup order: `.dk/overrides/commands/<name>.md` → `<wheel templates>/commands/<name>.md`. A legacy `.dk/commands/<name>.md` is read ONLY while Task 11's migration has not run (so a half-upgraded project keeps working), and `doctor` reports it.
- `resolve.digest(templates_dir) -> str`: sha256 over the sorted `(rel, sha256)` of every wheel command body; used by Task 12.
- `dkify commands show <name> [--source]` prints the resolved body and where it came from.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_command_resolve.py
from pathlib import Path

from typer.testing import CliRunner

from dkify.cli import app
from dkify.commands import resolve
from dkify.scaffold.init import _find_templates_dir

runner = CliRunner()


def test_wheel_body_is_the_default(scaffold_factory):
    root = scaffold_factory()
    r = resolve.body(root, "dk-plan")
    assert r.source == "wheel"
    assert r.text == (_find_templates_dir() / "commands" / "dk-plan.md").read_text()


def test_an_override_wins_and_is_reported(scaffold_factory):
    root = scaffold_factory()
    ov = root / ".dk" / "overrides" / "commands" / "dk-plan.md"
    ov.parent.mkdir(parents=True)
    ov.write_text("# mine\n")
    r = resolve.body(root, "dk-plan")
    assert (r.source, r.text) == ("override", "# mine\n")
    out = runner.invoke(app, ["commands", "show", "dk-plan", "--source"])
    assert out.exit_code == 0 and ".dk/overrides/commands/dk-plan.md" in out.output


def test_renders_come_from_the_resolver(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    ov = root / ".dk" / "overrides" / "commands" / "dk-plan.md"
    ov.parent.mkdir(parents=True)
    ov.write_text("---\ndescription: mine\n---\n# mine\n")
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert "# mine" in (root / ".claude" / "skills" / "dk-plan" / "SKILL.md").read_text()


def test_digest_changes_when_a_body_changes(tmp_path):
    (tmp_path / "commands").mkdir()
    (tmp_path / "commands" / "dk-x.md").write_text("a")
    d1 = resolve.digest(tmp_path)
    (tmp_path / "commands" / "dk-x.md").write_text("b")
    assert resolve.digest(tmp_path) != d1
```

- [x] **Step 2: Verify fail** (ImportError on `dkify.commands.resolve`).
- [x] **Step 3: Implement.** Grep for every `"commands"` path join under `src/dkify` and route it through the resolver; the list must be in the PR body.
- [x] **Step 4: Verify pass.**
- [x] **Step 5: Commit** `feat(commands): one resolver: wheel body, then .dk/overrides/commands/`.

**Size:** M

### Task 11: Stop writing `.dk/commands/*.md`; migrate existing copies to overrides or delete them

**Status:** Implemented and independently reviewed in `ee8282d`. Historical bodies are safely retired or preserved as overrides before rendering; CHECK uses projected sources and completion waits for required work. Final focused gate: 41 passed plus the strengthened parent-swap check. Pristine-proof reporting is a deferred minor; Group 4 acceptance follows Task 12.

**Files:**
- Modify: `src/dkify/scaffold/artifacts.py` (the `.dk/commands/<name>.md` artifacts, ~`:400-460`): removed from the core plan. `.dk/commands/reference/` stays (decision: agents read it by path).
- Modify: `src/dkify/scaffold/upgrade_steps.py`, a new `commands` step after `core_plan`: for each `.dk/commands/<name>.md` in the manifest, if its sha matches the manifest entry (pristine) delete it; else move it to `.dk/overrides/commands/<name>.md` and report "kept your edit as an override". Never touches `reference/`.
- Modify: `src/dkify/doctor_checks/manifest.py`: **DK009** (info) "legacy .dk/commands/ bodies present; run `dkify upgrade`".
- Modify: context block text in `templates/context/*.md` (the "Layout" section's `.dk/commands/<name>.md` line becomes: bodies live in the installed dkify; override one in `.dk/overrides/commands/`), and `docs/user-guide/upgrading-to-3.0.md`.
- Test: `tests/test_commands_central.py`.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_commands_central.py
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()


def test_fresh_init_writes_no_command_bodies_but_keeps_reference(scaffold_factory):
    root = scaffold_factory(profile="full", agents=("claude", "goose"))
    assert not list((root / ".dk" / "commands").glob("*.md"))
    assert (root / ".dk" / "commands" / "reference").is_dir()
    assert (root / ".claude" / "skills" / "dk-plan" / "SKILL.md").is_file()
    assert (root / ".goose" / "recipes" / "dk-plan.yaml").is_file()


def test_upgrade_deletes_pristine_bodies_and_keeps_edits_as_overrides(rc1_project, monkeypatch):
    monkeypatch.chdir(rc1_project)
    edited = rc1_project / ".dk" / "commands" / "dk-tasks.md"
    edited.write_text(edited.read_text() + "\nlocal rule\n")
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1 and "dk-tasks.md" in check.output
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert not (rc1_project / ".dk" / "commands" / "dk-plan.md").exists()
    ov = rc1_project / ".dk" / "overrides" / "commands" / "dk-tasks.md"
    assert ov.read_text().endswith("local rule\n")
    assert not edited.exists()
    assert "dk-tasks.md" not in mf.load(rc1_project).entries_digest()
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_layout_text_no_longer_says_edit_the_canonical_copy(scaffold_factory):
    root = scaffold_factory()
    text = (root / "AGENTS.md").read_text()
    assert "Edit the canonical copy" not in text
    assert ".dk/overrides/commands/" in text
```

- [x] **Step 2: Verify fail.**
- [x] **Step 3: Implement.** Update the golden captures; the diff must list only `.dk/commands/*.md` removals.
- [x] **Step 4: Verify pass.** The rc1 fixture upgrade removes 31 more files.
- [x] **Step 5: Commit** `feat(scaffold): command bodies live in the wheel; edited copies become .dk/overrides/commands/`.

**Size:** M

### Task 12: Hosted worker trusts the installed commands digest

**Status:** Implemented and independently reviewed through `f36ce71`. Image-owned trust reaches real worker children; request credentials cannot override it. Release digest derives from built-wheel bytes. Review caught an excluded Docker build helper; the allowlist and sealed provenance inventory are fixed with filtered-context execution and tamper regressions. Focused checks: 53 passed, three Linux-only skips, then eight new/expanded cases; build correction: 16 plus two focused passes. Actual Docker image build remains unverified. Exact-wheel standalone/trust, central-runtime, and all three historical migration gates pass with zero network attempts. Group 4 accepted at `94e08db`: 5,809 passed, 59 skipped, six baseline warnings, and only the permitted DK048 exception (495.92s). All 33 unexpected initial failures were resolved and independently reviewed. Exact-wheel and real offline release-builder inventories/digests pass; frozen schemas remain unchanged. Dogfood scaffold commit `1c5d418` converges. Fresh scaffold: 273→100 files; rc1: 402→146.

**Files:**
- Modify: `src/dkify/execution/worker.py:230-270`: the "body must be tracked in the pinned checkout" rule becomes: resolve the body; if `source == "wheel"`, require `resolve.digest(templates_dir) == os.environ["DK_TRUSTED_COMMANDS_DIGEST"]` (baked into the runner image at build time, next to `runner-pin`); if `source == "override"`, keep today's rule (the override file must be tracked at the pinned checkout SHA). A missing `DK_TRUSTED_COMMANDS_DIGEST` refuses with a named error; it never falls back to trust.
- Modify: `scripts/build-release.py`: writes `commands-digest.txt` beside the wheel and includes it in `SHA256SUMS`, so an image can bake it in.
- Modify: `docs/user-guide/execution.md` (or the worker doc): the two trust paths.
- Test: `tests/test_execution_worker.py` (extend).

**Tests (names and assertions):**
- `test_wheel_body_runs_only_with_matching_digest`: with the env digest equal to `resolve.digest(...)`, the request runs; with a different digest, refused with `commands digest mismatch`.
- `test_override_body_must_be_tracked`: an untracked override is refused; a tracked one runs regardless of the digest env.
- `test_missing_trusted_digest_refuses`: no env var → refusal naming `DK_TRUSTED_COMMANDS_DIGEST`.
- `test_release_build_emits_commands_digest`: the build output contains `commands-digest.txt` matching `resolve.digest` of the built wheel's templates.

**Commit:** `feat(execution): worker trusts the installed commands digest; overrides stay checkout-tracked`

**Size:** M

**PR 4 exit gate:** rc1 fixture upgrade removes the 31 bodies; every runtime reader uses the resolver (grep proves no direct `.dk/commands/<x>.md` reads remain outside `reference/`); the worker tests cover both trust paths; DK-OS-v3 is told the image needs `DK_TRUSTED_COMMANDS_DIGEST`.

---

## PR 5 — sparse config and the OpenRouter refresh (#465)

### Task 13: Layered loading for prices, models and gates

**Status:** Implemented and independently reviewed through `e63f2b0`. Explicit markers, shared standalone merge, typed origins and sparse edits preserve unmarked behavior. Actual pre-layering baseline and an independent supplement replay identically. Final affected checks: 98 passed; real PTY: four passed. Review caught malformed legacy price freshness escaping as ConfigError; five RED cases and 48 GREEN checks cover the fix, with unsupported markers still refused. Sparse migration and cache refresh remain Tasks 14 and 15.

**Files:**
- Create: `src/dkify/config/layered.py`.
- Modify: `src/dkify/config/registry.py` (the `packaged < ~/.dk/<file> < .dk/<file> < DK_<PATH> < --flag` chain documented at the module top): register `prices.yaml`, `models.yaml` and `gates.yaml` as layered files with merge rules.
- Modify readers: `src/dkify/distributor.py:336-350` (`prices_path` → `layered.effective("prices")`), `templates/scaffold-distributor/src/dkd/lanes.py` `merge_rosters` (models; dkd reads the same layered result via its own stdlib copy of the merge, `dkd/layered.py`, loaded by dkify through `packaged_dkd_module` so there is one implementation), `src/dkify/pipeline/gates.py` (gates).
- Test: `tests/test_layered_config.py`, plus a dkd parity test.

**Interfaces:**
- `layered.effective(name, project_root) -> dict` merges `packaged → ~/.dk/<name>.yaml → .dk/<name>.yaml`.
- Merge rules: prices and models merge by key (a project key replaces the packaged entry field-by-field); gates merge by gate `name`, `enabled: false` removes a packaged gate, unknown names are project-only gates.
- `layered.diff_from_packaged(name, project_root) -> dict`: the sparse form of the current effective config (what Task 14 writes).

- [x] **Step 1: Write the failing tests**

```python
# tests/test_layered_config.py
import yaml

from dkify.config import layered


def test_project_override_wins_field_by_field(scaffold_factory):
    root = scaffold_factory()
    (root / ".dk" / "prices.yaml").write_text("mid:\n  input_per_m: 9.99\n")
    eff = layered.effective("prices", root)
    assert eff["mid"]["input_per_m"] == 9.99
    packaged = layered.effective("prices", None)
    assert eff["mid"]["output_per_m"] == packaged["mid"]["output_per_m"]
    assert set(eff) == set(packaged)


def test_gates_merge_by_name_and_enabled_false_removes(scaffold_factory):
    root = scaffold_factory()
    (root / ".dk" / "gates.yaml").write_text(
        "gates:\n  - name: test\n    enabled: false\n  - name: mine\n    run: make mine\n")
    names = [g["name"] for g in layered.effective("gates", root)["gates"]]
    assert "test" not in names and "mine" in names


def test_diff_from_packaged_is_minimal(scaffold_factory):
    root = scaffold_factory()
    packaged = layered.effective("models", None)
    full = dict(packaged)
    full["mid"] = dict(packaged["mid"], claude="my-model")
    (root / ".dk" / "models.yaml").write_text(yaml.safe_dump(full))
    assert layered.diff_from_packaged("models", root) == {"mid": {"claude": "my-model"}}
```

- [x] **Step 2: Verify fail.**
- [x] **Step 3: Implement.** The dkd copy is stdlib-only; `tests/dkd/test_layered_parity.py` runs the same fixtures through both.
- [x] **Step 4: Verify pass.**
- [x] **Step 5: Commit** `feat(config): layered prices/models/gates over packaged defaults`.

**Size:** M

### Task 14: Migrate full copies to sparse overrides

**Status:** Implemented and independently reviewed through `289390a`. Original ownership and values are captured before transformations; fresh seeds use explicit sparse markers, while existing choices use conservative replacement where necessary. Final initial verification: 170 passed, plus immutable historical behavior audits. Review found native lanes introduced from partial maps; the fix preserves distributor entries and references instead, with genuine two-failure RED, 39 scoped passes, four direct checks, and four error-detail checks. Scoped re-review passed. CHECK remains pure, custom price sources are preserved, and required failures retain the pin. Full Group 5 CI and installed-wheel acceptance follow Task 15.

**Files:**
- Modify: `src/dkify/scaffold/upgrade_steps.py`, a `sparse_config` step: for each of the three files, if the file is a full copy (every packaged key present), rewrite it to `diff_from_packaged` through `config/yaml_write.py` (comment-preserving: keep comments attached to surviving keys; drop comments on removed keys but mention the count). An empty diff leaves a two-line file (`# overrides on dkify's packaged <name>; see docs`). `--check` reports "would reduce <name>.yaml: N keys → M overrides".
- Modify: `src/dkify/scaffold/artifacts.py`: the seeded artifacts for the three files seed the two-line form on init.
- Modify: `#431`'s lane migration (`scaffold/lane_migrate.py`) runs BEFORE this step so it sees full files.
- Test: `tests/test_sparse_migration.py`.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_sparse_migration.py
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.config import layered

runner = CliRunner()


def test_effective_config_is_unchanged_by_the_migration(rc1_project, monkeypatch):
    monkeypatch.chdir(rc1_project)
    before = {n: layered.effective(n, rc1_project) for n in ("prices", "models", "gates")}
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 1
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    after = {n: layered.effective(n, rc1_project) for n in ("prices", "models", "gates")}
    assert before == after
    assert len(yaml.safe_load((rc1_project / ".dk" / "prices.yaml").read_text()) or {}) < 3


def test_a_comment_on_a_kept_key_survives(rc1_project, monkeypatch):
    monkeypatch.chdir(rc1_project)
    p = rc1_project / ".dk" / "models.yaml"
    p.write_text(p.read_text().replace("mid:", "mid:  # negotiated\n", 1) if "mid:" in p.read_text() else p.read_text())
    doc = yaml.safe_load(p.read_text()); doc["mid"]["claude"] = "custom-model"
    p.write_text(p.read_text().replace('claude: ', 'claude: custom-model # was: ', 1))
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert "# negotiated" in p.read_text() or "# was:" in p.read_text()


def test_a_deleted_packaged_gate_becomes_enabled_false(rc1_project, monkeypatch):
    monkeypatch.chdir(rc1_project)
    g = rc1_project / ".dk" / "gates.yaml"
    doc = yaml.safe_load(g.read_text())
    doc["gates"] = [x for x in doc["gates"] if x["name"] != "lint"]
    g.write_text(yaml.safe_dump(doc))
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    names = {x["name"]: x for x in yaml.safe_load(g.read_text())["gates"]}
    assert names["lint"] == {"name": "lint", "enabled": False}
    assert "lint" not in [x["name"] for x in layered.effective("gates", rc1_project)["gates"]]
```

- [x] **Step 2: Verify fail.**
- [x] **Step 3: Implement.**
- [x] **Step 4: Verify pass** on rc1, 2.5.1 and 2.6.0 fixtures; a second `upgrade --check` exits 0.
- [x] **Step 5: Commit** `feat(upgrade): migrate full prices/models/gates copies to sparse overrides`.

**Size:** M–L

### Task 15: OpenRouter startup refresh (#465)

**Status:** Implemented and independently reviewed through `3e5dfd1`. One bounded catalog client feeds a coherent identity-bound cache; explicit offline gates, provider probes and standalone behavior are preserved. Review found environment/flag identity overrides applied too late; six failing regressions now pass with typed cache-disabled dependency reads, and final focused verification passed 116 tests. Earlier combined verification passed 401 tests with two confirmed sandbox socket-bind failures; Group 5 accepted at `d024b9a`: 5,931 passed, 59 skipped, six baseline warnings, and only the permitted DK048 exception (511.53s). All 27 unexpected initial failures were resolved and independently reviewed. Four exact-wheel gates passed with zero network attempts, including historical upgrades and 16 legacy behavior cases; offline release inventories, checksums, command digest and frozen schemas passed. Dogfood scaffold commit `e48b85e` preserves all ten behavior fingerprints and converges. File counts remain 100 default-on, 97 off, 146 upgraded rc1. Actual Docker image build remains unverified. Cache layout and explicit-network command semantics are documented in `docs/config/openrouter-refresh.md`.

**Files:**
- Create: `src/dkify/config/refresh.py`.
- Modify: `src/dkify/cli.py` main callback (after `pin.enforce`): `refresh.maybe(ctx)`.
- Modify: `src/dkify/distributor.py` (`sync-models`, `drift`): they become thin wrappers over `refresh.fetch()` so there is one OpenRouter client.
- Modify: `src/dkify/config/layered.py`: the chain becomes `packaged < ~/.dk/cache/openrouter/<name>.yaml (refreshed) < ~/.dk/<name>.yaml < .dk/<name>.yaml`.
- Modify: `src/dkify/config/registry.py`: `refresh.enabled` (default true), `refresh.ttl_hours` (default 24), env `DK_NO_REFRESH`, flag `--no-refresh`.
- Modify: `src/dkify/doctor_checks/distributor.py`: **DK037** (info) snapshot age; (warn) when older than 7× TTL.
- Modify: `scripts/verify-installed-standalone.py`: under the socket ban, any dkify command must not attempt a connection (already enforced by the ban; add an assertion that the cache dir stays absent).
- Test: `tests/test_openrouter_refresh.py`.

**Interfaces:**
- `refresh.maybe(ctx)`: no-op when `--no-refresh`, `DK_NO_REFRESH=1`, `refresh.enabled: false`, no `OPENROUTER_API_KEY`, the cache is younger than the TTL, or the command is `--version`/`init --help`/`doctor` (doctor reports instead). Otherwise `fetch()` with a 5 s timeout; on any failure print one info line and continue on the packaged snapshot.
- `refresh.fetch() -> {prices, models}` from OpenRouter `/api/v1/models`, mapped to dkify's price and lane keys by the same mapping `sync-models` uses today; writes atomically to `~/.dk/cache/openrouter/` with a `.meta.json` `{fetched_at, etag}`.

**Tests (names and assertions):**
- `test_refresh_with_recorded_fixture_updates_cache_and_effective_prices` (an `httpx`/`urllib` monkeypatch returning a recorded response; `layered.effective("prices")` reflects it; a project override still wins).
- `test_no_key_no_network_no_flag_make_no_call` (a socket-ban fixture; each of the four gates produces no connection attempt and at most one info line).
- `test_ttl_skips_a_fresh_cache`.
- `test_failure_falls_back_to_packaged_with_one_line`.
- `test_doctor_dk037_reports_snapshot_age`.

**Commit:** `feat(config): refresh prices and models from OpenRouter at startup, cached under ~/.dk (#465)`

**Size:** M

**PR 5 exit gate:** effective config identical before/after migration on all three fixtures; standalone acceptance still makes zero network attempts; `dkify distributor status --brief` shows the snapshot age.

---

## PR 6 — clean-up, small fixes and the backlog checklist

### Task 16: Retire `harnesses.py`

**Status:** Complete and independently reviewed in `e19fe5c`. Remote MCP supports Claude Code, Claude Desktop, Codex and Goose; 34 focused tests pass. Under approved amendment 7, `harnesses.py` remains because project adapters have different transport, credential, path and output contracts. Unsupported renderers are removed; both CLI printing and secure-write behaviors are preserved. Group 6 full CI and installed-wheel gates follow Tasks 17–20.

**Files:**
- Delete: `src/dkify/harnesses.py` (256 lines; `class Harness` at `:37`).
- Modify: `src/dkify/auth_cli.py:391` (the only caller): use the per-agent adapters' `scaffold_mcp` (`agents/claude.py:618`, `agents/codex.py:121-163`, `agents/goose.py:548`, and the equivalents) through `agents.INTEGRATIONS`.
- Modify: `templates/context/*.md` and docs where "harness" meant the agent adapter: replace with "agent target".
- Test: `tests/test_auth_mcp_render.py`.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_auth_mcp_render.py
import importlib

import pytest
from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()


def test_harnesses_module_is_gone():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("dkify.harnesses")


def test_auth_connect_renders_mcp_through_the_agent_adapters(scaffold_factory, monkeypatch):
    root = scaffold_factory(agents=("claude", "codex", "goose"))
    monkeypatch.setenv("DK_API_TOKEN", "x")
    r = runner.invoke(app, ["auth", "connect", "mcp", "--yes"])
    assert r.exit_code == 0, r.output
    for rel in (".mcp.json", ".codex/config.toml", ".goose/extensions.yaml"):
        assert "dkify mcp serve" in (root / rel).read_text()
```

- [x] **Step 2–5.** Commit `refactor(agents): retire harnesses.py; auth renders MCP through the agent adapters`. **Superseded example:** amendment 7 and ruling 35 retained `harnesses.py`; the accepted commit is `e19fe5c`, which limits remote MCP targets to the supported families.

**Size:** S–M

### Task 17: One tasks.md parser, one dkd loader, and the dkify↔dkd duplicates

**Status:** Complete and independently reviewed through `a1525bf`. Shared standalone primitives and one host private loader replace duplicate policy; thin adapters preserve differing contracts, and isolated runtime children retain normal installed-package imports. Deprecated unscoped rollback now refuses non-None requests. Final focused checks passed 243 tests plus 11 local mesh cases; engine checks passed 486, and all 11 sandbox-limited HTTP cases passed outside the sandbox. Review caught a raw exception cause leaking a synthetic secret; two failing regressions now pass with 115 focused checks. Full Group 6 CI and wheel gates remain after Task 20.

**Files:**
- Modify: `src/dkify/graph/fingerprint.py:126` (`continues_row`), `:282` (`held_back`) and `src/dkify/pipeline/implement.py:823` (`unmet_dependencies`): delete the dkify copies and import dkd's (`dkd/tasks.py:213, :516, :588`) through `packaged_dkd_module`. `_STDLIB_ONLY` at `pipeline/retry_policy.py:30` already admits `tasks`.
- Create: `src/dkify/dkd_loader.py`: the ONE way to load a packaged dkd module, replacing the private-name loader (`retry_policy.py:40-70`), the `sys.modules`/`sys.path` swap (`distributor.py:845-911`) and the direct `from dkd…` imports (`runtime/direct.py:55-60`).
- Modify: redaction `ledger/store.py:67-98` ↔ `dkd/telemetry/recorder.py:56-88`; `make_run_id` `ledger/schema.py:168` ↔ `dkd/telemetry/schema.py:141`; `validate_verdict` `pipeline/reviewer.py:143` ↔ `dkd/verify/reviewer.py:127`; `head_sha`/`rollback_to` `pipeline/gitops.py:58,448` ↔ `dkd/git/rollback.py:22,50`; `plan_waves` `pipeline/swarm.py:69` ↔ `dkd/agent/scheduler.py:45`; `_print_untouched_declared` `implement_cli.py:260` ↔ `dkd/cli.py:57`; four `_atomic_write`s (`mesh/backends/local.py:69`, `ledger/store.py:133`, `telemetry/outbox.py:140`, dkd recorder) → one in dkd `fsutil.py`. In each pair dkd keeps the implementation; dkify imports it.
- Test: `tests/test_single_implementations.py`.

- [x] **Step 1: Write the failing tests**

```python
# tests/test_single_implementations.py
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "dkify"
DUPLICATED = {
    "continues_row", "held_back", "unmet_dependencies", "redact", "make_run_id",
    "validate_verdict", "rollback_to", "plan_waves", "_atomic_write",
}


def _defs(path: Path) -> set[str]:
    return {n.name for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.FunctionDef)}


def test_dkify_no_longer_defines_the_dkd_duplicates():
    found = {(p.relative_to(SRC).as_posix(), n) for p in SRC.rglob("*.py")
             for n in _defs(p) & DUPLICATED}
    assert found == set(), found


def test_only_one_dkd_loader_exists():
    hits = [p for p in SRC.rglob("*.py")
            if "sys.modules" in p.read_text() and "dkd" in p.read_text()
            and p.name != "dkd_loader.py"]
    assert hits == [], hits
```

- [x] **Step 2–5.** The existing parity tests (27-case folding table, `plan_waves`, redaction) must pass unchanged, which proves the dkd copy was already the same. Commit `refactor: one tasks.md parser, one dkd loader, dkd owns the shared helpers`. **Superseded example:** thin adapters remain per amendment 7 and rulings 18–20; accepted commits are `a068174` and `a1525bf`.

**Size:** M

### Task 18: `output.error()` helper and the deprecation register

**Status:** Complete and independently reviewed through `830c4af`. Shared escaped prose preserves plain JSON, MCP stderr and module console seams. Seven compatibility entries have formal registration at 3.0.0rc1 and removal at 4.0; doctor lists them without project inspection. Nearby doctor import-cycle, DK055 remedy/continuation and retired-target help issues are fixed. Initial verification passed 143 tests. Review identified remaining dynamic diagnostics, including unknown config filenames: five plus one genuine regressions now pass, with focused runs of 127, 19 and 39 tests. Three Git fixture cases and three sandbox-limited PTY cases passed in corrected environments. Full Group 6 gates remain after Task 20.

**Files:**
- Modify: `src/dkify/output.py`: add `error(exc_or_text)`, `warn(text)`, `info(text)` that escape Rich markup and write to the one shared console; replace the 54 `console.print(f"[red]{exc}[/red]")` sites (e.g. `implement_cli.py:983,989`, `feature_cli.py:41`, `graph_cli.py:376`) and collapse the 35 module-level `Console()` objects to `output.console`. Fixes #360's whole class.
- Create: `src/dkify/deprecations.py`: `REGISTER: tuple[Deprecation(name, since, remove_in, where, note), ...]` for the mesh local bold-key reader (`mesh/backends/local.py:62-66,243-358`), the `linear:` block and `plane.spawn_cmd` migrations (`scaffold/upgrade.py:431-447,686`), the refinement legacy digest (`pipeline/refinement.py:21-316`), the pre-3.0 lane aliases (`upgrade.py:881`, `RETIRED_DKD_ALIASES` in `pipeline/model_choice.py:112`), `.dk-<slug>/` pack layout, and `pack add` itself (remove_in 4.0). `dkify doctor --deprecations` lists them; a test fails when `dkify.__version__ >= remove_in` for any entry still present.
- Tests: `tests/test_output_escaping.py` (a message containing `[bold]` and `[/red]` prints verbatim), `tests/test_deprecation_register.py`.

**Commit:** `refactor(output): one escaped error/warn/info helper; deprecation register with removal versions`

**Size:** S–M

### Task 19: Small consumer-reported fixes (#460, #464)

**Status:** Complete and independently reviewed in `6a02f91`. Worktree imports project canonical SQLite records into physical JSONL without replaying telemetry; conflict, repeat and repair behavior are covered. Graph adoption reuses feature inference and preserves explicit overrides. Twenty focused tests pass. Cursor remains retired. Final worker/child-loop integration coverage is a deferred minor for final branch review; full Group 6 gates follow Task 20.

**Files:**
- `src/dkify/ledger/store.py:209-247` and `pipeline/implement.py:1680-1691`: when worktree task runs are imported into SQLite, also append them to `index.jsonl` (#460); `store repair` remains the recovery path.
- `src/dkify/graph_cli.py`: `graph adopt` infers the feature the way implement's `_feature()` does; `--feature` stays as an override (#464).
- Agent support is already narrowed in Task 5A; the owner superseded the earlier Cursor-experimental proposal.
- Tests: `test_worktree_runs_reach_index_jsonl`, `test_graph_adopt_infers_the_feature`.

**Commit:** `fix: worktree runs reach index.jsonl (#460); graph adopt infers the feature (#464)`

**Size:** S

### Task 20: Backlog hygiene (issue operations only)

**Status:** Complete as a proposal and independently reviewed in `dba8596`. The durable [backlog proposal](2026-09-27-backlog-hygiene-proposal.md) covers all 31 selected issues: three edits and 28 explicit no-ops, with zero proposed closures or external mutations. Distinct acceptance requirements are retained. Group 6 accepted at that commit: 5,971 passed, 59 skipped, six baseline warnings and only the permitted DK048 exception (477.47s); all four installed-wheel gates, release checksums/digest, historical migrations and an actual runner-image build pass. Python 3.11.14 installed-wheel standalone acceptance also passes with zero network attempts. Dogfood is already up to date. Final whole-branch review and scoped fixes are now accepted; final CI/dogfood evidence is recorded at the top of this plan and in the verification record.

From `01-backlog.md`, executed with `gh` and recorded in the PR body:
- Close: #245 (fixed by #339), #319 (tuning, fold a note into routing docs), #386 (grep confirms no `pnpm -s <bin>` remains).
- Merge (close with "merged into"): #272, #281, #283 → #406; #280 → #282; #274 → #279; #296 → #333; #361 → #231; #390 → #311; #224 → #225; #183, #67 → #370/#372.
- Re-scope: #246 → `dk-auto --interactive` or close; #263 → the per-feature `graph.json` write only; #443 gains the legacy `.dk-<slug>/` layout removal; #421 relabelled as a bug.
- Every closed or merged issue gets a one-line comment naming the reason and the surviving issue.

**Size:** S

**PR 6 exit gate:** CI green; `harnesses` import fails; the duplicate-definition test passes; the backlog count drops by ≥ 14.

---

## Ordering and sizing

| PR | Tasks | Depends on | Size | Why this order |
|---|---|---|---|---|
| 1 | 1–4 | — | L | Golden captures and the step tables come first so every later change is a diff against a known output; the cached scaffold makes the rest of the batch cheap to test. |
| 2 | 5–6 | 1 | M–L | Pure removal of identical files; smallest consumer risk, largest footprint win. |
| 3 | 7–9 | 2 | L | The pin must exist before dkd leaves the repo, or a newer CLI could run a project with no dkd at all. |
| 4 | 10–12 | 3 | M | Needs the pin (a wheel body is only trustworthy if the version is pinned) and the resolver before bodies are removed. |
| 5 | 13–15 | 3 | M–L | Needs the pin so a refreshed snapshot is applied by a known dkify version; needs #431's lane migration to have run (it has). |
| 6 | 16–20 | 1 | M | Independent of 2–5; last so its refactors don't collide with them. |

Task sizes: 1 M · 2 L · 3 M–L · 4 M · 5 M–L · 6 M · 7 M · 8 L · 9 M · 10 M · 11 M · 12 M · 13 M · 14 M–L · 15 M · 16 S–M · 17 M · 18 S–M · 19 S · 20 S.

## What DK-OS-v3 (and dk-alchemy) must do on upgrade

1. **After PR 3:** `dkify upgrade` removes `.dk/distributor/` (backing up any edit under `.dk/.upgrade-backup/`); commit the deletion. Their runner images must bake `~/.dk/runtimes/dkd-<ver>/` or allow `dkify distributor bootstrap` to build it once; `distributor run --estimate` needs neither.
2. **After PR 3:** `config.yaml: version` is enforced. Their `install.sh` flow already installs the pinned wheel; a mismatch now refuses with the remedy instead of silently running.
3. **After PR 4:** the E2B images must set `DK_TRUSTED_COMMANDS_DIGEST` from the release's `commands-digest.txt`; until they do, hosted runs of wheel bodies are refused (overrides still work). `.dk/commands/*.md` disappears from their tree; any local edit becomes `.dk/overrides/commands/`.
4. **After PR 5:** their `prices.yaml`/`models.yaml`/`gates.yaml` shrink to overrides; `--check` shows the reduction first. Air-gapped runners set `DK_NO_REFRESH=1`.
5. Each PR's upgrade is one commit on their side (`upgrade` prints the list to commit, #457).

## Follow-ons (not in this batch)

- `.dk/commands/reference/` reader (`dkify commands show reference/<x>`) so the reference docs can move central too.
- `implement_task` (625 lines) split; the swarm/dkd parity work in the dev-watcher plan touches it.
- ARC execution server retirement (#368) needs the owner's go.
- Test-suite runtime: after Task 1, re-measure and decide whether `test_implement_engine.py`'s 20 s save-attempt test needs a smaller fixture.

## Questions

None remaining; decisions 1–6 and 11 plus the three rulings recorded in this plan (editable installs warn; `reference/` stays; gates merge by name) settle every choice above.
