# Research: 015-app-harness

Evidence gathered on 2026-09-27 against `d79bc46` (3.0.0rc2 plus spec commits). Every "today" statement below cites the file it came from. Each topic ends with a decision, its rationale and the alternatives considered.

---

## R1: Is a dotted command name invocable in every agent?

The spec's Assumptions require this check per agent, with an amendment if any agent rejects the dot.

### Evidence

- **Agent Skills open standard** (agentskills.io/specification): `name` "May only contain unicode lowercase alphanumeric characters (`a-z`, `0-9`) and hyphens (`-`) · Must not start or end with a hyphen · Must not contain consecutive hyphens (`--`) · Must match the parent directory name". Under the standard, `dataset.onboard` is invalid both as a `name` and as a directory.
- **Claude Code**: its docs set no character rule, and the directory name invokes the skill. dkify shipped `.claude/skills/dk.specify/SKILL.md`, with no `name` key, until the 2.5.1 rename (`git show 27380a3^`), and `/dk.specify` worked. So the dotted form works today, but only by relying on Claude Code not enforcing the standard.
- **Codex CLI**:
  - The skill loads, because `codex-rs/skills/src/parser.rs` checks only that the name is at most 64 characters.
  - Explicit invocation fails. The `$skill` mention parser accepts only `[A-Za-z0-9_:-]` (`skills/src/mentions.rs`), and the TUI's `mention_codec.rs` accepts only `[A-Za-z0-9_-]`. `$dataset.onboard` stops at the dot and resolves to `$dataset`.
  - dkify renders codex commands to `.codex/skills/<name>/SKILL.md` (`agents/codex.py:23-27`).
- **goose**:
  - The slash command works. `/dataset.onboard` is split on the first space and looked up by its `recipe_path`, and dkify's headless run passes the full path (`.goose/recipes/<cmd>.yaml`).
  - Bare-name lookup through `GOOSE_RECIPE_PATH`, which dkify's `.goose/env.sh` sets up, fails. `local_recipes.rs` treats `.onboard` as a file extension and raises "Recipe file dataset.onboard is not a json or yaml file".
- **Packs** render dotted today (`artifacts.build_pack_plan`, `artifacts.py:932-960`, which writes `command_path(project_root, "<slug>.<cmd>")`, and `packs/validate.py:169` requires every pack command name to start `<slug>.`). They therefore have the same Codex and goose defects. Under the owner ruling they migrate to dashes (R12).
- The 2.5.1 rename from `dk.*` to `dk-*` records no rejection by any agent. The lasting rationale is spec 010 D204: "`dk-` is the canonical command form on the wire; dotted is v1 legacy only".

### Decision: amendment A001 (owner ruling, 2026-09-27)

The command ID is `<name>-<verb>`, and it is the only form: the manifest, the ledger, `result.json`, the context block, verify reports, the skill directory and frontmatter `name`, the goose recipe file name, and what the user types (`/dataset-onboard`, `$dataset-onboard`). The name and verb grammar is `[a-z][a-z0-9]*(-[a-z0-9]+)*`, so every ID is a valid Agent Skills name, and an ID is at most 64 characters. Two harnesses whose IDs coincide, such as `data`/`set-onboard` and `data-set`/`onboard`, are an FR-008 collision: refused, both owners named.

- **History**: planning first proposed, autonomously, a dotted ID with a dashed render slug. The owner ruled on 2026-09-27 that the ID and the invocation must be one dashed string, with no dotted ID anywhere. That removes the slug function and the ID-versus-invocation table from the context block.
- **Consequence**: a dashed ID has no shape that distinguishes it from a core bare alias (`normalize_command("dataset-onboard")` returns `dk-dataset-onboard` without raising). Ownership therefore has to come from a registry, not from the string (R11).
- **Alternatives rejected**: a dotted ID with any rendering (Codex cannot invoke it explicitly, goose bare-name lookup rejects it, and the standard forbids it); a dotted ID with a dashed slug (the planning proposal, overruled because one command would have two names).

---

## R2: Where does the resolver gain an app source (FR-012)?

### Evidence

`command_bodies.select()` (`command_bodies.py:37-62`) works in this order:

1. It rejects path separators.
2. It calls `canonical_name(name)`, which is `normalize_command`, at L46. For `dataset-onboard` it would produce `dk-dataset-onboard` and then raise "Unknown core command", but only because that ID is not in the catalog. Nothing in `select()` knows the ID belongs to an app.
3. It raises "Unknown core command" when the name is not in the catalog.
4. It tries the candidates override, then legacy, then wheel.

`Resolved.source` is `Literal['override','wheel','legacy']`. `body()` reads the selected file and returns the text plus its sha256.

### Decision

- Add `command_bodies.app_body(project_root, skill) -> Resolved` with `source='app'`, and widen the `Literal` to include `'app'`.
- `body()` and `select()` gain one guard at their top: when the registry (R11) owns the ID as `app:<name>`, they raise `ValueError("app command: resolve with app_body")` rather than reaching `canonical_name`, so no app ID can pass `normalize_command` by accident (FR-009).
- There is no override candidate. When `.dk/overrides/commands/<name>-<verb>.md` exists for an app command, the app plan builder emits a warning naming the file and ignores it.
- **Rationale**: one module still owns "where a command body comes from", and `Resolved.sha256` becomes `source_sha256` for free. The resolved text keeps its frontmatter. The renderer strips it through `command_body()`, as it does for core commands, after reading `description` from it.
- **Alternatives considered**: teaching `select()` to take harness lookups would put harness discovery inside the resolver, which is used on hot paths (runtime invoke, execution worker). A separate `app_harness.body()` would split body resolution into two modules, which FR-012 forbids.

---

## R3: Where does validation block before any write (FR-020)?

### Evidence

- **Upgrade**: `UPGRADE_STEPS` (`scaffold/upgrade_steps.py:2019`) runs `preflight` and then `commands`. `commands` is the first step that writes, because it migrates `.dk/commands` to overrides. It already refuses a blocked batch before any mutation (L946-950). The manifest is saved only in `commit_state` (L1701).
- **Init**: `INIT_STEPS` (`scaffold/init_steps.py:784`) writes first in `write_config` (L324). `parse_flags`, `existing_dk`, `resolve_packs`, `resolve_mesh`, `detect_stack` and `interactive_walk` write nothing.

### Decision

- Add a step named `app_harnesses` in two places:
  - in upgrade, directly after `preflight`;
  - in init, directly after `resolve_packs`, which is still before `interactive_walk` and `write_config`.
- The step does four things:
  1. discovers every harness;
  2. validates each one (schema, paths, description, grammar, reserved names, `requires.dkify`);
  3. computes the app plan;
  4. checks collisions against `ctx.manifest.entries` and the core and pack plan paths that will be planned.
- On any error, the step prints every error and raises `typer.Exit(1)`, under `--check` as well.
- **Collision against planned core and pack paths**: core render paths are a pure function of the catalog and the agents, because `command_path(root, name)`, so the step can compute them without building the full core plan. Pack paths come from manifest rows with owner `pack:*` and from the pack plan built in the same run. That pack plan is checked again in `core_plan` before `apply_plan`, which is still before any render write.
- The existing step-list tests must be updated: `tests/test_init_steps.py:75` (exact order) and `tests/test_upgrade_steps.py:60` (dry run writes nothing).
- **Alternatives considered**:
  - Validating inside `core_plan` is too late, because `commands` has already migrated bodies.
  - Validating in `apply_plan` is later still.

---

## R4: Pruning a vanished harness (FR-018 and FR-019)

### Evidence

`refresh.reconcile_dropped` (`refresh.py:489`) skips any row whose owner is not in `planned_owners = {a.owner for a in plan}` (L516-532). This is the "omitted pack plan is not a removal plan" rule (lessons, 2026-09-12). A pristine row, where the file on disk equals `entry.sha256`, is unlinked and its row dropped. An edited row is kept (`Orphan.action == "kept"`). Only `generated` rows inside the command-directory `prefixes` are candidates.

### Decision

- **FR-018, a removed skill**: needs no change. The harness still plans other skills, so `app:<name>` is in `planned_owners` and the dropped skill's rows are reconciled.
- **FR-019, a deleted `harness.yaml`**: add a keyword-only parameter `reconcile_owners: frozenset[str] = frozenset()` to `reconcile_dropped`, merged into `planned_owners`. The upgrade step passes `{o for o in manifest owners if o.startswith("app:") and not (root/"harness"/o[4:]/"harness.yaml").is_file()}`.
  - Pack owners can never enter this set, because it is built only from `app:` owners.
  - An invalid harness never reaches this step, because the FR-020 block happens first.
  - A harness with zero skills plans no artifacts, so its owner is added to `reconcile_owners` explicitly and its renders are pruned.
- **Rationale**: this is the smallest change that keeps the 2026-09-12 rule intact for packs. It is the single, named exception that FR-019 sanctions.

---

## R5: Where app command IDs break the ledger today (FR-028)

### Evidence

`normalize_command` does not raise on `dataset-onboard`: it returns `dk-dataset-onboard`, a core-shaped ID that no catalog entry has. Every caller below therefore either raises later (on the unknown core ID) or, worse, silently stores the rewritten `dk-` form. The call sites:

| Area | Callers |
|---|---|
| Ledger write and read | `store/runs.py:64` (`_normalized`, on read), `:103` (`upsert_run`, the SQLite write, re-raised as `LedgerError`), `:188` (`index_rows`, which breaks `Ledger.index()` for every consumer), `:229` (`upsert_payload`) |
| Ledger lookup | `ledger/store.py:286` (`latest(command=)`) |
| Pipeline | `pipeline/auto.py` (259, 310, 467, 567, 723, 872); `pipeline/clarification.py:39` |
| Runtime | `runtime/invoke.py:132`, only when there is no body |
| Catalog | `commands.py:247` (profile overrides) |
| Config | `config/types.py:402-431` (`CommandId.coerce` raises `FieldError`) |
| Sync | `run_sync.py:192` |
| Hosted CLI | `runs_cli.py:33` (`submit`) |

Four more callers catch `ValueError` and were tolerant of a dotted ID, but a dashed app ID never raises there: `normalize_command("dataset-onboard")` returns `dk-dataset-onboard`. So they would silently rewrite it:

| Caller | What happens to `dataset-onboard` today |
|---|---|
| `routing._canonical` (`routing.py:24`) | classified as `dk-dataset-onboard` |
| `tags/model._command_matches` (`tags/model.py:116`) | both sides rewritten to `dk-dataset-onboard` before comparing |
| `config/migrate.normalize_command_ids` (`config/migrate.py:82`) | rewritten in project config to `dk-dataset-onboard` whenever `known_commands()` is empty |
| `execution/contract._admit` (L98-112) | rewritten, then rejected by the enum with a generic message |

So one app run would make `Ledger.index()` raise for every later reader, and four other sites would rewrite the ID into a `dk-` form (FR-009).

### Decision

- Resolve every command ID through the registry (R11): `command_id(value, registry)`. It returns a registered app or pack ID verbatim, sends `dk-*`, `dk.*` and bare core verbs through `normalize_command`, maps a registered pack's legacy dotted ID to its dashed ID, and reports anything else as unknown.
- Replace `canonical_name` and `normalize_command` with `command_id` at every ledger, pipeline and runtime read or write site listed above, and at the four rewriting sites: `routing._canonical` and `tags/model._command_matches` resolve through the registry and leave a non-core ID as written; `config/migrate.normalize_command_ids` rewrites only IDs the registry resolves as core or as a pack alias; `execution/contract._admit` refuses an app ID by name (R6). **Readers** keep an unknown stored ID verbatim, so a historical run of a deleted harness, or a pre-migration `cap.setup` run, never raises. **Writers** refuse an unknown ID. `normalize_command` itself is unchanged, and so are its fixtures (`schemas/command-normalization.fixtures.json`, frozen with the wire contracts).
- `CommandId.coerce` accepts a registered app ID verbatim.
- `commands.resolve` skips app IDs in `profile_overrides` with a warning. App commands are always rendered from `harness.yaml` and are never profile-controlled.
- **Why a bare alias stays unambiguous**: no harness name may equal a core verb and no app ID may equal a core bare alias (FR-007, FR-008), so `plan` can only mean `dk-plan`.
- **How an app run enters the ledger**: through `runtime.invoke.build()`, the one local invocation path every dkify orchestrator uses. `build()` resolves the ID with `command_id`, reads an app body through `command_bodies.app_body`, skips profile admission, and records `command=<name>-<verb>` (FR-035). An agent session where the user types `/dataset-onboard` interactively is recorded exactly as an interactive `/dk-plan` is today: this feature changes neither.
- **Queries across the migration**: `Ledger.latest(command=)` and `runs list --command` match a stored ID equal to the resolved ID or to any legacy alias the registry maps to it, so `cap.setup` and `cap-setup` both find a pre-migration `cap.setup` run (FR-028).
- **Local listing**: there is no local `dkify runs` listing today. `runs_cli.py` is hosted-only: `submit`, `status`, `cancel` and `sync`. SC-009 names `dkify runs` listing and filtering, so the plan adds `dkify runs list [--command ID] [--json]` over `Ledger.index()`. This is the smallest surface SC-009 can be measured on. Recorded as decision D029.

---

## R6: Withholding app runs from sync and refusing hosted dispatch (FR-029)

### Evidence

- `operational_sync.enqueue` (L23-62) projects the run through `run_sync.project_sync_run` (L30), which raises on an app ID at L192. `Ledger.save` catches the raise and prints a misleading "Operational export is pending". `sync(root)` (L74-102) returns `{accepted, pending, conflicted}`.
- The telemetry exporter projects the same record (`telemetry/exporter.py:156-178`) and reports "rejected invalid contract".
- `runs_cli.submit` normalizes at L33 and POSTs `runs/dispatch` at L86.

### Decision

- **Named refusal**: one constant, `APP_COMMAND_LOCAL_ONLY = "app-command-local-only"`, with the message "app commands run locally; the DK-OS handoff is deferred until after spec 016". Every withhold and refusal below uses it (A002).
- **Sync**: `enqueue` returns before projecting when the registry owns `run.command` as `app:<name>`. It records the run as withheld under `app-command-local-only`. `sync()` gains a `withheld` count computed from the ledger, and `dkify runs sync` prints `withheld: N (app-command-local-only)` whenever N is greater than 0.
- **Telemetry**: the exporter skips app runs the same way and counts them.
- **Hosted dispatch**: `runs_cli.submit` refuses an app ID before `normalize_command` and before any network call. It exits 2 with the named refusal `app-command-local-only`.
- **Inbound execution**: `execution/contract._admit` gives an app ID the same named refusal instead of a generic enum miss. The frozen v2 schema is unchanged.
- **Frozen contracts**: the four files stay byte-identical. The check `git diff --quiet v3.0.0rc2 -- <4 files>` passes today. A new tag, `[FROZN]`, holds this in CI, and a sha256-pinned test is added for clones without tags.

---

## R7: Version ranges (FR-021)

### Evidence

- `packaging>=24` is a runtime dependency (`pyproject.toml`), and `pin.py`, `deprecations.py` and `updater.py` already use it.
- Pack manifest ranges are checked by regex only (`packs/validate.py:52,142-144`).
- The running version is `dkify.__version__`, which is `3.0.0rc2` today.

### Decision

- Use `SpecifierSet(requires).contains(Version(__version__), prereleases=...)`, where `prereleases` is true only when some specifier in the range names a pre-release. So `3.1.0rc1` fails `>=3.1` and `>=3.0,<4`, and satisfies `>=3.1.0rc1`.
- **Amended during Stage 6 (PR #502 review)**: the first implementation used packaging's default pre-release handling. That default changed between releases: `>=3.0,<4` rejects `3.1.0rc1` under packaging 24 and 25 and admits it under 26, and `pyproject.toml` allows `packaging>=24`. The rule is now explicit in `app_harness.validate.requires_error`, so the answer never depends on the installed packaging.
- An unparseable range makes the harness invalid.
- **Pilot note**: during the 3.1 release candidates, dk-data must declare `>=3.1.0rc1,<4`. `quickstart.md` states this.

---

## R8: Schema, validation and packaging

### Evidence

- `dkify.schemas.EXPORTS` builds each exported schema from Python, and `tests/test_schemas.py` gates drift against the committed files. `pack_schema()` is built from the constants in `packs/validate.py`, "so the two cannot disagree".
- `jsonschema` is dev-only (D004).
- The wheel force-includes `schemas/` as `dkify/schemas/exported`.

### Decision

- A hand-rolled validator, `app_harness/validate.py`, owns the constants: the key sets, the grammar, the reserved names and the contract IDs. It collects every error instead of stopping at the first.
- `app_harness_schema()` and `app_harness_cli_schema()` in `dkify/schemas/__init__.py` are built from those constants and registered in `EXPORTS` as `dk.app-harness.v1` and `dk.app-harness-cli.v1`. `python -m dkify.schemas` writes the two files, and the drift test covers them.
- Tests run the same fixtures through both the validator and `jsonschema`, as the pack precedent does.
- The CI-skip token set is defined once, as `CI_SKIP_TOKENS`, in `app_harness/validate.py`.

---

## R9: Running the harness CLI (FR-027)

### Decision

- Verify runs the CLI with `subprocess.run(cli.command + ["--describe", "--json"], cwd=repo_root, stdin=DEVNULL, capture_output=True, timeout=60, env=<os.environ minus dkify venv markers>)`.
  - Before the call, `VIRTUAL_ENV` is removed if it points at `.dk/.venv`, and that venv's `bin` is removed from `PATH`. That way dkify's own environment cannot leak into the app's (FR-027).
  - A `FileNotFoundError` or `PermissionError` is reported as "could not start".
  - A timeout kills the process group and reports the timeout.
  - For a non-zero exit, output that is not JSON, or output that fails the contract, the report includes the exit code and the first 20 lines (at most 2,000 characters) of stderr, redacted by the ledger's `redact()` before printing `[NOLOG]`.
- Following the lesson "A probe's silence is not a pass" (2026-09-27), the return code is checked before stdout is trusted.

---

## R10: Context block (FR-022)

### Evidence

`scaffold/context.render_generated_block(..., project_root=None)` (`context.py:450`) is the one function behind AGENTS.md, CLAUDE.md and `.goosehints`. `## Domain packs` ends at L554, and `## This project and the tool` starts at L561.

### Decision

- Insert `## App commands` between those two sections, and only when at least one valid harness exists. The block is byte-identical when there is no `harness/` directory (SC-006).
- The section contains:
  - one row per command, sorted by harness then verb: ID, description, and how to invoke it (`/dataset-onboard` in claude and goose, `$dataset-onboard` in codex);
  - one `Rules: harness/<name>/RULES.md` line for each harness that declares `rules`.
- Discovery here only reads. A harness that is invalid while the context is being refreshed is omitted rather than raised on. An upgrade blocks earlier anyway (FR-020), and `dkify context refresh` is not a render-producing command.

---

## R11: The command registry (FR-009, FR-031, FR-032)

### Evidence

- Today the only ownership signal for a command ID is its string: `normalize_command` assumes everything is `dk`, `commands.load_catalog` lists core, and pack commands are known only through `pack.yaml` (`packs/__init__.available_packs`, installed copies under `.dk/packs/<slug>/pack.yaml`).
- The manifest records owners (`core`, `pack:<slug>`) per rendered path, not per command ID.

### Decision

- New module `src/dkify/command_registry.py`, read-only:
  - `Owner(kind, name)` with `kind` in an open set. 3.1 defines `core`, `pack` and `app`; spec 016 adds `plugin` (and 3.4 `harness`) by registering entries.
  - `Registry.build(project_root)` registers the core catalog (namespace `dk`), every installed pack's commands (namespace `<slug>`, IDs dashed, each with its legacy dotted alias), and every valid discovered harness (namespace `<name>`). An invalid harness is not registered. `Registry.register(owner, ids, aliases=())` is the extension point, and it refuses a namespace or ID another owner already holds.
  - `Registry.resolve(value) -> Resolution(id, owner | None, via)`, in the FR-031 order. `owner is None` means unknown.
- `command_names.command_id(value, registry)` is the thin wrapper every call site uses. It never guesses from the string's shape.
- Building the registry reads files only. The app plan builder and the collision check (FR-008) use the same registry, so a collision refused at upgrade can never resolve ambiguously at run time.
- **Alternatives rejected**: a regex (`^(?!dk-)NAME-NAME$`) cannot tell `dataset-onboard` from a bare core alias, and cannot tell harness `data` + `set-onboard` from `data-set` + `onboard`; a manifest-only registry misses the owners of a freshly cloned repo whose renders are not yet written.

---

## R12: Migrating dotted pack command IDs (FR-033, FR-034, US-10)

### Evidence

- Pack templates name commands `cap.setup` and so on (`templates/packs/*/pack.yaml`, `templates/packs/*/commands/<slug>.<cmd>.md`), and `packs/validate.py:169` requires the `<slug>.` prefix.
- Pack renders are recorded with owner `pack:<slug>`. `refresh.reconcile_dropped` reconciles only owners in the plan, and a bare `upgrade` includes installed packs' plans (lessons, 2026-09-12: "an omitted pack plan is not a removal plan").
- `tests/fixtures/scaffold-3.0.0rc1.tar.gz` (`conftest.rc1_project`) has no pack installed.
- `config/migrate.normalize_command_ids` already rewrites legacy command IDs in config through `config/yaml_write.py` and reports each rewrite.

### Decision

- Rename every pack command in the wheel to `<slug>-<cmd>` (templates, command file names, cross-references inside bodies and `requires.commands`). The validator requires `<slug>-` and rejects a dotted name with a hint naming the dashed form. `dk.pack.v1` keeps its version; only the `name` description text changes.
- New upgrade step `pack_command_ids`, after `app_harnesses` and before `core_plan`. For each manifest row whose owner is `pack:<slug>` and whose path holds a dotted command directory or recipe name, it compares disk with the recorded hash: a pristine render is scheduled for removal with its row; an edited one is reported and kept with its row. The dashed renders come from the ordinary pack plan. The step runs on every `upgrade` whatever `--packs` says, because it decides per row, not from the plan, so the pack rule is not weakened. Under `--check` it reports every pending rename and makes the exit non-zero, and it writes nothing.
- `normalize_command_ids` gains the registry's pack aliases, so `cap.setup` in a typed `CommandId` field (`auto.yaml` phases, `profile_overrides`) becomes `cap-setup`, written through `yaml_write.py` and reported. Tag `applies_to` is typed `Sequence(Str())` (`config/registry.py:315`), not `CommandId`, so it is not rewritten; `_command_matches` resolves both sides through the registry, and the `cap.setup` alias matches `cap-setup`. Ledger records are never rewritten.
- **Fixture**: the rc1 fixture has no pack, so the migration test extracts it, overlays the renders and manifest rows of `pack add cap` captured once with 3.0.0rc2 (a new fixture, `tests/fixtures/pack-cap-3.0.0rc2.tar.gz`, captured before the rename lands), commits the result, and then runs `upgrade --check`, `upgrade`, and `upgrade --check` again.

---

## R13: How app skills render in each agent (FR-010, FR-011; analyze A2)

### Evidence

- Every integration already has `render_command(command_name, description, body)` (`agents/base.py:211`; `claude.py:571`, `codex.py:108`, `goose.py:431`), and `build_pack_plan` renders pack commands through `INTEGRATIONS[agent]().render_command(...)` (`artifacts.py`).
- goose's non-literal path maps `$ARGUMENTS` to the `arguments` parameter and appends the dk result-reporting block, but leaves every other `{{ }}` and `{% %}` in the body for goose's MiniJinja pass. Its `literal_body=True` path escapes every brace, including the ones `$ARGUMENTS` needs, and drops the reporting block.

### Decision

- App renders call `INTEGRATIONS[agent]().render_command(command_id, description, body)`, the same call the pack plan makes. No new renderer.
- goose gains one keyword, `escape_body_braces: bool = False`. When true, the body's own `{` and `}` are escaped (as `literal_body` does) before `$ARGUMENTS` is substituted, and the reporting block is appended unchanged. The app plan always passes `True`; core and pack renders pass nothing, so their bytes are unchanged (SC-006).
- claude and codex need no change: they do not template the body.
- **Alternatives rejected**: `literal_body=True` loses argument passing and result reporting; the default path lets a SKILL.md containing `{{ table }}` fail or change meaning at load time.
