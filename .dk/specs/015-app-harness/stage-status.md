# Feature 015-app-harness — Stage Status (as of 2026-09-28)

**Branch**: per-stage worktree branches off `main` (`feat/015-sN-<slug>`), one PR each
**Feature dir**: .dk/specs/015-app-harness/
**Pipeline state**: ready for release (not released)
**Current stage pointer**: Stage 6 (Stages 1-5 closed: PR #486 as 8060639, PR #488 as 37ed441, PR #496 as 2262d29, PR #493 as 5937dd3, PR #499 as c3b31208; all 6 Stage 6 tasks done on `feat/015-s6-final`, PR #502 open with review fixes). Every task of the feature is done.
**Last updated by**: /dk-implement T023-T028 (Stage 6) at 2026-09-28

## Dashboard

Stage 1 ✅  Stage 2 ✅  Stage 3 ✅  Stage 4 ✅  Stage 5 ✅  Stage 6 ✅

Legend: ✅ closed · ⏳ in progress or next up · ⏸ deferred · ⛔ blocked

Parallelism: after Stage 1, Stages 2→3 and Stage 4 run in parallel (disjoint files per tasks.md's shared-file list). Stage 5 waits for 2 and 4. Stage 6 closes the feature.

---

## Stage 1 — Foundation: registry, harness model, render plumbing ✅

**Entry gate**: feature branch created and tasks.md generated (PR #471 merged to main)
**Exit gate type**: code-only-safe
**Exit gate**: code + unit tests pass, no user-visible change, full suite editable and wheel mode green + PR merged
**Task range**: T001, T002, T003, T004, T005, T006, T007, T008, T029
**Delegated via**: /dk-implement
**PR**: #486, merged to main as 8060639 (closed 2026-09-28)
**Evidence** (rebased on main 45e1476, dkify 3.0.0rc3): editable suite 6278 passed, 0 failed, 59 skipped. Wheel-mode suite (fresh venv, non-editable wheel) 6277 passed, 0 failed, 60 skipped; the 8 install-mode failures on the old base are gone with the rc3 fixes. `check-frozen-schemas.py` passes; `dkify tag check` passes [NOLOG] and [FROZN]; `upgrade --check` output is byte-identical to main's (its only drift is the gitignored `.env.example`, absent in a fresh worktree). Review amendment: A003.

- ✅ T001 — Add the make_harness(root, name, skills=..., cli=..., rules=..., extra=...) fixture helper
- ✅ T002 — Pin the four frozen wire contracts (dk.execution.v2, dk.run.sync.v2, dk.run.v2, dk.routing.v1) by sha256, taki…
- ✅ T003 — Add the command registry (research R11)
- ✅ T004 — Refresh plumbing
- ✅ T005 — Create the read-only app_harness package with model.py and validate.py
- ✅ T006 — Export app_harness_schema() and app_harness_cli_schema(), built from validate.py's constants, and register the…
- ✅ T007 — Add command_bodies.app_body(project_root, skill) -> Resolved with source="app", and widen Resolved.source to i…
- ✅ T008 — Add app_harness.discover and app_harness.plan
- ✅ T029 — Add the keyword escape_body_braces

**Deferred from Stage 1** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 2 — Rendering live in init and upgrade (US-1, US-2) ✅

**Entry gate**: Stage 1 merged + post-merge validation passed (met: PR #486 on main 8060639)
**Exit gate type**: runtime-green
**Exit gate**: all tests pass in editable and wheel mode, upgrade --check pure on the rc1/2.5.1/2.6.0 fixtures + PR merged
**Task range**: T009, T010, T011, T012, T013
**Delegated via**: /dk-implement (gate discipline by hand, feature set explicitly)
**PR**: #488, merged to main as 37ed441 (closed 2026-09-28)
**Evidence** (on main 8060639, dkify 3.0.0rc3): editable suite 6307 passed, 0 failed, 59 skipped. Wheel-mode suite (fresh venv, non-editable wheel): 6306 passed, 0 failed, 60 skipped (the one extra skip is editable-only, as in Stage 1). `check-frozen-schemas.py` passes; `dkify tag check` passes [NOLOG] and [FROZN]. SC-006: on the rc1, 2.5.1 and 2.6.0 fixtures `upgrade --check` gives the same exit code, output and tree with and without the new step, and `--check` exits 0 after the apply; `git diff --quiet 8060639 -- tests/golden` holds (no golden changed).

- ✅ T009 — Add the upgrade step app_harnesses, directly after preflight
- ✅ T010 — Add the init step app_harnesses, directly after resolve_packs and before interactive_walk and write_config
- ✅ T011 — Black-box US-1 through CliRunner on scaffold_factory(agents=("claude","codex","goose")) with the 4-skill pilot…
- ✅ T012 — SC-006 regression gate
- ✅ T013 — Stale detection

**Notes for review**:
- T013 needed one source change its row did not list: the refresh table classifies a hand-edited render `local`, which core output never names, so the upgrade summary now lists `locally modified` renders of `app:` owners only (core and pack output unchanged).
- An empty `harness/<name>/` (for example an un-checked-out git submodule) has no `harness.yaml`, so it counts as a **removed** harness: `upgrade` prunes its pristine renders and keeps its edited ones (FR-019). The authoring guide (T026) must say so.
- Review of PR #488, fixed on this branch: init writes app renders through the refresh table, not `Mode.INIT`, so a hand-made or edited file at a render path is kept and reported, and only `--force` replaces it, after a backup under `.dk/.upgrade-backup/`. A removed harness's pristine rows at a path a successor renders are handed over rather than counted as a collision; an edited one refuses with the fix named. A003's rule prints only for namespace refusals. The `--packs` plan's paths are checked in the pre-write step. Override warnings print once when the interactive walk re-checks.
- The validator requires a non-empty `skills` list, so a zero-skill harness is invalid and the "owners of zero-skill harnesses" half of `ctx.vanished` is unreachable today; T016's "a zero-skill harness prunes its renders" case needs a ruling in Stage 3.

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 3 — Verify, removal, namespaces, requires (US-3..US-6) ✅

**Entry gate**: Stage 2 merged + post-merge validation passed (met: PR #488 on main 37ed441)
**Exit gate type**: runtime-green
**Exit gate**: all tests pass in editable and wheel mode + PR merged
**Task range**: T014, T015, T016, T017, T018
**Delegated via**: /dk-implement (gate discipline by hand, feature set explicitly 015-app-harness)
**PR**: #496, merged to main as 2262d29 (closed 2026-09-28)
**Evidence** (on main 37ed441, dkify 3.0.0rc4, with the review fixes, at 1b5eb53): editable suite 6411 passed, 0 failed, 59 skipped. Wheel-mode suite (fresh py3.12 venv, the non-editable wheel from `scripts/build-release.py` at 1b5eb53, `env -u PYTHONPATH … -n auto --dist worksteal`): 6410 passed, 0 failed, 60 skipped (the one extra skip is editable-only, as in Stages 1 and 2). `check-frozen-schemas.py` passes; `dkify tag check` passes [NOLOG] and [FROZN]. `upgrade --check` on this repo (no `harness/`) is byte-identical to main's output and exit code (its only drift is the gitignored `.env.example`). `git diff --quiet 37ed441 -- tests/golden` holds (no golden changed).

- ✅ T014 — Add app_harness.verify with checks a–e
- ✅ T015 — Add the dkify harness verify  typer group and register it in cli.py
- ✅ T016 — Removal and blocking through upgrade
- ✅ T017 — SC-005, one test per case, each run through both init and upgrade, asserting that the command refuses before w…
- ✅ T018 — Monkeypatch dkify.__version__ to 3.0.2 with requires.dkify

**Notes for review**:
- Verify and the init/upgrade pre-write step read one assessment: `app_harness.assess` was extracted from `app_harness_gate` (no behaviour change), and `core_command_paths` moved to `app_harness.plan`. A collision fails check (a) for both owners it names, whichever one the registry refused.
- Check (c) classifies every expected render and every `app:<name>` row with `refresh.classify` against a fresh render; only `UPTODATE`, recorded under the harness's own owner, passes. A test sets the row's `source_sha256` to the edited source's hash, and verify still reports the render stale.
- Check (d) runs on an invalid harness too (its cli block and every readable skill), so a failing (a) does not hide (d). (c) is n/a when (a) fails; (b) is n/a when the range does not parse. For a vanished owner only (c) applies.
- Check (e) also scans the decoded strings of a goose recipe, where a `skip-checks: true` line sits after an escaped newline.
- `harness` is exempt from the automatic catalogue refresh (`config/refresh.maybe`), so verify makes no network call. It opens no store and writes nothing (tree-hash tests).
- Owner ruling, amendment A004: a zero-skill harness is invalid and blocks the run, and its renders are kept. The unreachable zero-skill branch of `app_harness_gate` is removed.
- T016 says `upgrade --packs <slug>`, but `--packs` is a boolean flag ("refresh installed packs"). The test installs `cap` in config and runs `upgrade --packs`.
- On upgrade, a hand-made file at a render path is kept and reported as untracked, and `upgrade` exits 1 ("Upgrade incomplete; version pin retained"), as for any untracked file; `init` exits 0 (Stage 2).
- Against the installed wheel, the version pin refuses a pin/version mismatch (exit 3) before `harness verify` runs; the T018 verify test pins the project to the running version. The verify contract now documents exit 3 as the global pin guard's refusal.
- **Intentional strictness**: verify always checks app render paths against the installed packs' planned paths; `upgrade` does so only with `--packs` (a bare upgrade checks manifest rows only).
- Review of PR #496, fixed on this branch:
  - The describe call writes stdout and stderr to anonymous temp files, not pipes, and waits for the CLI's own process only. A grandchild in its own session cannot stretch the timeout, and an exit-0 CLI that leaves a background child is not reported as a timeout.
  - [NOLOG] stderr, and the CLI's echoed `contract` value, are redacted first and cut after, so a token straddling the cut is never printed in part.
  - An untracked file at an app render path gets its own hint ("a file dkify did not write sits where app:<name> renders: …"), not the pre-manifest `--adopt` advice, and `upgrade --adopt` never records it: it stays untracked, `upgrade --check` still exits 1 and verify still reports it.
  - Verify exits 2 when `.dk/config.yaml:ai` names no supported agent, as upgrade refuses.
  - A test with `OPENROUTER_API_KEY` set and the fetch stubbed pins the `harness` refresh exemption; "writes nothing" tests also compare directory listings.

**For T026 (authoring guide)**:
- Authors pin `requires.dkify: ">=3.1.0rc1,<4"` for the pre-release pilot: `>=3.1` rejects `3.1.0rc1`.
- CI runs the pinned dkify (`uvx dkify@<pin> harness verify`); a mismatch exits 3 from the pin guard, before verify runs.
- To remove every render of a harness, delete its `harness.yaml` (FR-019, A004); an empty `harness/<name>/` counts as removed.

**Deferred from Stage 3** (with explicit reason + natural reschedule):
- (none)

---

## Stage 4 — Ledger and invocation with dashed IDs (US-7) ✅

**Entry gate**: Stage 1 merged (runs in parallel with Stages 2-3: needs only T003/T007/T008)
**Exit gate type**: runtime-green
**Exit gate**: all tests pass in editable and wheel mode, frozen schemas byte-identical + PR merged
**Task range**: T019, T020, T021, T022, T030
**Delegated via**: /dk-implement
**PR**: #493, merged to main as 5937dd3 (closed 2026-09-28)
**Evidence** (dkify 3.0.0rc3, Python 3.14, private venvs): editable suite 6317 passed, 0 failed, 59 skipped. Wheel-mode suite (release wheel from `scripts/build-release.py`, non-editable, fresh venv, `env -u PYTHONPATH`) 6316 passed, 0 failed, 60 skipped. `check-frozen-schemas.py` passes and `schemas/` is unchanged against main; `dkify tag check` passes [NOLOG] and [FROZN]; `upgrade --check` output is byte-identical to main's. The contract test (T022) was sabotage-checked: reintroducing `normalize_command` in `index_rows` fails it.

- ✅ T019 — Replace canonical_name and normalize_command with command_id(value, registry) at every ledger and pipeline sit…
- ✅ T020 — Withhold app runs from the wire
- ✅ T021 — Complete the hosted surface
- ✅ T022 — Test the contract invariant from ledger-app-command-ids.md
- ✅ T030 — How an app run enters the ledger (FR-035, research R5)

**Notes for review**:
- The ledger store is a reader, not a refusing writer: it keeps any non-core ID verbatim, and `runtime.invoke` is the writer that refuses an unknown ID (the contract's writer list). Core and other `dk-*`/`dk.*` spellings keep `normalize_command`'s legacy rewrite (`dk.review` -> `dk-review`), through `command_names.recorded_command_id`.
- `sync()` adds `withheld` and `withheld_by` only when N > 0, so an all-core report keeps the bytes the pinned DK-OS run-sync fixture records.
- `LOCAL_ONLY` in `command_registry.py` is keyed by owner kind; spec 016's `PLUGIN_COMMAND_LOCAL_ONLY` is one entry, with no change at any refusal site.

**Review of #493 (fixed on this branch, after rebasing onto Stage 2)**:
- Withholding fails closed. `runtime.invoke.build` stamps the resolved owner on `Run.result.command_owner`, and `command_registry.wire_refusal` honours an `app:` stamp whatever the registry says later. With no stamp, only core, pack and unowned `dk-*`/`dk.*` spellings may be sent; anything else is withheld as `unowned-command-local-only` (a second named refusal), including after a failed registry build. Sync, telemetry export, `runs submit` and the `withheld` count all use this one rule. Tests cover a deleted, corrupt or pack-refused harness, stamped and unstamped, and the empty-registry fallback.
- `runs list` and `runs submit` resolve the project from the nearest `.dk/config.yaml`; `runs list` never creates the store, and exits 1 outside a project or without a ledger.
- `profile_overrides` skips only names the project's registry owns as `app:`, reported once per process on stderr. Any other unknown name still raises `CatalogError`.
- `upsert_payload` with no command writes `dk-dkd` again, as before this stage.
- Intended: an unknown BARE verb (`review`) is no longer rewritten to `dk-review`. The contract promises the bare-alias rewrite for core verbs only (`plan` -> `dk-plan`), and rewriting any other bare word to `dk-<word>` is the shape guess FR-009 forbids. Every caller of the `dk.review` pseudo-command spells it `dk.review`, which still normalizes, so routing's `complex_work` is unchanged for it.

**Deferred from Stage 4** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 5 — Pack command IDs migrate to dashes (US-10) ✅

**Entry gate**: Stages 2 and 4 merged (needs T009 and T019)
**Exit gate type**: runtime-green
**Exit gate**: all tests pass in editable and wheel mode, rc1 fixture migration pure under --check and convergent + PR merged; ships in the same release as Stage 2
**Task range**: T031, T032, T033, T034
**Delegated via**: /dk-implement (gate discipline by hand, feature set explicitly 015-app-harness)
**PR**: #499, merged to main as c3b31208 (closed 2026-09-28)
**Evidence** (on main 2262d29, dkify 3.0.0rc4, Python 3.12, private venvs, with the review fixes at 25fafe4): editable suite 6511 passed, 0 failed, 59 skipped. Wheel-mode suite (the non-editable wheel from `scripts/build-release.py`, fresh venv, `-n auto --dist worksteal`): 6510 passed, 0 failed, 60 skipped (the one extra skip is editable-only, as in Stages 1-3). `check-frozen-schemas.py` passes; `python -m dkify.schemas --check` passes (only `dk.pack.v1`'s `name` description changed); `dkify tag check` passes [NOLOG] and [FROZN]. `upgrade --check` on this repo (no packs, no `harness/`) prints only the known gitignored `.env.example` drift, as on main. US-10 is sabotage-checked: removing the step, the context block's alias mapping or the adopt guard each fails `tests/test_pack_command_migration.py`.

- ✅ T031 — Capture the pre-rename pack fixture
- ✅ T032 — Rename every pack command in the wheel to <slug>-<cmd>
- ✅ T033 — Add the upgrade step pack_command_ids, after app_harnesses and before core_plan (research R12)
- ✅ T034 — Black-box US-10 and SC-010 on rc1_project_with_cap

**Notes for review**:
- T031: 3.0.0rc2's `pack add` crashes on the rc1 fixture's retired agents (`KeyError: 'cursor'`) and its non-editable pin guard refuses the rc1 pin, so the capture ran an editable rc2 (the pin only warns) with `--ai claude,codex,goose`. The archive holds exactly what that wrote (55 files: 12 dotted renders, the pack tree, `.dk/runtime-base/`, `.dk/config.yaml`, the manifest); it is deterministic (sorted, mtime 0).
- T032: in pack Python only invocations are renamed (`/gtm-validate`, `ci-target add`); dotted module paths (`python -m cf.sync`, `gtm.validate.canonical_tables()`, `ops.facts`) are left. Undeclared skills the prose invokes (`/gtm-dataroom`, `/gtm-allocate`, `/gtm-sensitivity`, `/gtm-compset`, `ci-serve`) are dashed too. `pack new` scaffolds `<name>-setup`. A dotted name fails with `rename to <slug>-<cmd>`.
- T033 design: the step decides per row and writes nothing. Without `--packs` it plans the renaming pack's command surface, plus its installed `pack.yaml` while a removal is pending (so bare and `--packs` rename identically), and `reconcile_dropped`'s generated-render rule executes the removal; the summary reports "renamed"/"kept dotted" instead of profile orphans, and after a bare rename says to run `dkify upgrade --packs` for the pack's own docs and runtime. A pack this wheel does not ship is left alone. The context block lists a shipped pack's commands through the registry's aliases, so it never shows a dotted ID whatever the installed `pack.yaml` says.
- T033: `normalize_command_ids` already resolved pack aliases through the registry (T019), so no code change was needed there; it line-edits the YAML (keeping comments), not `config/yaml_write.py` as the task row says. Tests pin the `auto.yaml` rewrite. `profile_overrides` is not exercised with a pack ID: a pack command there raises `CatalogError` today (Stage 4 note), so no project can hold one.
- `--adopt` never records an untracked file at the dashed target of a pending rename (`refresh.apply(never_adopt=...)`); once no dotted row is left, pack renders adopt as core does (DK004). App renders are never adopted, as before.
- A rename whose dashed render cannot be written (a hand-made file with no `--force`, or a link) is reported blocked, and its pristine dotted render is kept that run (`reconcile_dropped(keep=...)`).
- Review of `feat/015-s5-pack-ids` @ a04c6f4 (approve after fixes), fixed on this branch: context-block dotted IDs after an edited pack.yaml conflict, the pack.yaml conflict loop, the blocked-target summary, the narrowed adopt guard, the `--packs` hint, and the validator grammar `^<slug>-[a-z0-9]+(-[a-z0-9]+)*$`. Owner ruling: renaming undeclared skills in pack prose is in scope.

**Deferred from Stage 5** (with explicit reason + natural reschedule):
- (none)

---

## Stage 6 — Context, pack deprecation, docs, final gate (US-8, US-9) ✅

**Entry gate**: Stages 2-5 merged (met: main b367531, with #486, #488, #493, #496, #497, #499, #500)
**Exit gate type**: runtime-green
**Exit gate**: T028 final gate evidence recorded + PR merged
**Task range**: T023, T024, T025, T026, T027, T028
**Delegated via**: /dk-implement (gate discipline by hand, feature set explicitly 015-app-harness)
**PR**: #502 (branch `feat/015-s6-final`, off main b367531), not merged
**Evidence (T028 final gate)** (dkify 3.0.0rc4, Python 3.12, private venvs, at 6196118, after the #502 review fixes and the pre-release ruling):
- Editable suite (`pytest -q -p no:cacheprovider -n auto --dist worksteal`): 6841 passed, 0 failed, 59 skipped.
- Wheel-mode suite (the non-editable wheel from `scripts/build-release.py` at 6196118, fresh venv, `env -u PYTHONPATH … -n auto --dist worksteal`): 6840 passed, 0 failed, 60 skipped (the one extra skip is editable-only, as in Stages 1-5).
- `dkify tag check --severity error` in a clean tree (`git archive` of 6196118, no `.dk/.venv`, the venv activated on `PATH` as CI's `setup-uv` does) passes [NOLOG], [FROZN] and [NOHRN] (exit 0). **The first pass recorded at 580b745 relied on a local `.dk/.venv/bin` symlink to a private venv**, which hid that NOHRN's `.dk/.venv/bin/pytest` does not exist in CI; PR #502's tag step failed with exit 127 until af0ecba made it `python3 -m pytest`.
- `python3 .dk/scripts/check-frozen-schemas.py` exit 0 (sha256 pins); `python -m dkify.schemas --check`: 25 schemas match the source.
- `dkify upgrade --check` on this repo (no `harness/`) reads "Up to date." once the gitignored `.env.example` exists; before it, that file was the only drift, as on main. The NOHRN activation needed manifest bookkeeping for AGENTS.md and .goosehints, committed with it.
- No dotted command ID in `templates/packs/` (T032's test), the app renders (T034) or this repo's context block; the goldens under `tests/golden` are unchanged against main.
- `dkify graph declarations --feature 015-app-harness` is clean.

- ✅ T023 — Add ## App commands to render_generated_block, between ## Domain packs and ## This project and the tool, and o…
- ✅ T024 — add_pack prints to stderr packs are deprecated and will be removed in dkify 4.0; move app tooling to harness/<…
- ✅ T025 — FR-014 read-only gate
- ✅ T026 — Write the harness authoring guide
- ✅ T027 — Write the 3.1 release notes
- ✅ T028 — Final gate, with evidence recorded in the run result

**Notes for review**:
- T023: a harness is listed only when it validates, the registry accepts it (A003) and its `requires.dkify` admits the running dkify, which is what `upgrade` would render. A registry that fails to build omits the section. Byte-identity without a harness is proven three ways: unchanged goldens, tests against the renderer with the section removed (no `harness/`, an empty one, an invalid-only one), and this repo's `upgrade --check`.
- T024: the notice prints on every `pack add` invocation, failures included. Observed, not changed: after `pack add` on a 3-agent scaffold, `upgrade --check` reports AGENTS.md and .goosehints as drift (pre-existing; not introduced here).
- T025: there is no `dkify tag activate`; NOHRN was flipped in `.dk/tags.yaml`, then `dkify tag render` and `dkify context refresh`. Its enforcement is `python3 -m pytest -q -p no:cacheprovider tests/test_app_harness_readonly.py`, the active interpreter as for `[FROZN]`: the task row's `.dk/.venv/bin/pytest` does not exist in CI, which runs from an activated `.venv` (PR #502 failed exit 127 on it), nor for a user who installed dkify another way. The render drops the hand-added "(sha256 pins)" note from the FROZN row in tags.md, which was never in tags.yaml. The tree hash includes mtimes, so a rewrite of identical bytes fails; sabotage (rewriting harness.yaml in `build_app_plan`) fails 26 cases.
- T026 documents A004 as written: a zero-skill harness is invalid, blocks and prunes nothing.
- Review of PR #502 (approve after fixes), fixed on this branch:
  - The App commands section mirrors `app_harness_gate`: it is empty while any harness is invalid, excluded by `requires.dkify` or refused by the registry, so `context refresh`, `pack add` and `tag render` never list unrendered commands.
  - A SKILL.md description carrying a `dk:generated` marker is refused by validation, and `<!--`/`-->` in app text is written as entities; AGENTS.md no longer grows per refresh.
  - The NOHRN gate also runs `context refresh`, `upgrade --adopt` and `upgrade --packs` (40 cases).
  - Docs: the rollback floor is 3.1.0rc1 (3.1.0 once released), and an older `pack add` over schema 2 loses every manifest row; verify's stdin is `/dev/null` and its environment drops the project's `.dk/.venv`.
  - Pre-release handling (owner ruling): packaging's default changed between releases (`>=3.0,<4` rejected `3.1.0rc1` under 24 and 25 and admitted it under 26; `pyproject.toml` allows `>=24`). `requires_error` now applies the documented rule itself: a pre-release satisfies a range only when some specifier names a pre-release. Proven identical under packaging 24.2, 25.0 and 26.0 in throwaway environments; research R7 and the guide are updated. The `packaging` floor is unchanged.

**Deferred from Stage 6** (with explicit reason + natural reschedule):
- (none)

---

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|
| Stage 1: no runtime state changed | — | — |

(Populated as each stage closes. Empty until Stage 1 closes.)

---

## New decisions by stage

- (Populated as each stage closes with any new D-numbered entries from .dk/memory/decisions.md)

---

## Recommended pre-merge actions

1. Riskiest rows get the strongest independent reviewer: T009 (step order and `reconcile_owners` must not weaken the pack rule), T019/T030 (ledger hot path, invocation), T033 (per-row deletion must never remove an edited file or an omitted pack's rows).
2. Every stage PR runs the wheel-mode PR job (PR #478) before merge; the frozen schemas `dk.execution.v2`, `dk.run.sync.v2`, `dk.run.v2`, `dk.routing.v1` stay byte-identical ([FROZN]).

---

## Next action

Re-run PR #502's CI on the review fixes and merge; then release 3.1.0rc1 via test-then-tag (version bump plus `uv lock`, the release workflow on the merged SHA, then the tag). The feature is ready for release, not released.
