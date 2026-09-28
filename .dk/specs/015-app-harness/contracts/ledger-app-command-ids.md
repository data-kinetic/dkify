# Schema Contract: command IDs in local records

## Purpose

This contract states where an app command ID (`<name>-<verb>`, for example `dataset-onboard`) may appear, how every surface decides who owns it, and how each surface treats it (FR-009, FR-028, FR-029, FR-031 to FR-035).

## Resolution

Every surface resolves a command ID with `command_names.command_id(value, registry)` over the one command registry (`command_registry.Registry`, research R11). Ownership comes from the registry, never from the shape of the string.

| Input | Resolves to | Owner |
|---|---|---|
| `dk-plan`, `dk.plan`, `plan` | `dk-plan` (through `normalize_command`, unchanged) | `core` |
| `dataset-onboard`, with harness `dataset` registered and verb `onboard` declared | `dataset-onboard`, verbatim | `app:dataset` |
| `cap-setup`, with pack `cap` installed | `cap-setup`, verbatim | `pack:cap` |
| `cap.setup` (legacy dotted), with pack `cap` installed | `cap-setup` | `pack:cap` |
| `dataset-onboard` after `harness/dataset/` was deleted | unknown | none |
| `cap.setup` stored in a pre-3.1 ledger row, pack since removed | unknown | none |

- **Writers** (invocation through `runtime.invoke`, hosted dispatch, config writes) refuse an unknown ID before any side effect.
- **Readers** (ledger reads, listing, reports, pipeline lookups, routing, tags, config migration) keep an unknown stored ID verbatim and never raise.
- The registry's owner kinds are open. Spec 016 registers `plugin:<name>` owners through `Registry.register`, and resolution does not change.

## Fields

| Surface | Contract | Command ID behaviour |
|---|---|---|
| SQLite `runs.command`, `run.json`, `index.jsonl` | `dk.run.v1` (`command` is a free string) | Written as the resolved ID. Historical rows keep the ID they were stored with and are never rewritten. |
| `result.json` | `dk.result.v1` | `command` is the resolved ID. |
| `dkify runs list [--command ID]` | local output | Lists stored IDs verbatim. `--command` matches the resolved ID and every legacy alias the registry maps to it, so `cap.setup` and `cap-setup` both find a pre-migration `cap.setup` run. |
| `Ledger.latest(command=)` | local API | The same alias-aware match as `runs list`. |
| `.dk/manifest.json` | the manifest, schema 1 | `owner: app:<name>` and `source: harness/...`. Render paths use the ID (`.claude/skills/dataset-onboard/SKILL.md`). |
| context block | generated Markdown | The ID (which is also the invocation) and its description. |
| routing | `dk.routing.v1`, **frozen** | `routing._canonical` resolves through the registry; an app or unknown ID is kept as written and falls through to the default route. It is never rewritten to `dk-<id>`. |
| tags `applies_to` | `dk.tags.v1` | `tags/model._command_matches` resolves both sides through the registry, so an app ID is matched as written, never as `dk-<id>`. A legacy dotted pack ID in `applies_to` is not rewritten (the field is a free string); it matches the dashed ID through the registry alias. |
| config `CommandId` (`auto.yaml`, `profile_overrides`) | config | A registered app ID is accepted verbatim. `profile_overrides` ignores app IDs with a warning. `config/migrate.normalize_command_ids` rewrites only IDs the registry resolves as core or as a pack alias, so an app ID is never rewritten to `dk-<id>`. Legacy dotted pack IDs are rewritten by the FR-034 migration and reported. |
| run sync | `dk.run.sync.v1` / `v2`, **frozen** | App runs are **withheld** under the named refusal `app-command-local-only`, and reported as `withheld: N (app-command-local-only)`. |
| telemetry export | its `dk.run.sync` projection | Withheld and counted under the same named refusal. |
| hosted dispatch (`dkify runs submit`) | `dk.execution.v2`, **frozen** | Refused locally before any network call, exit code 2, named refusal `app-command-local-only`. |
| inbound execution (`execution/contract._admit`) | `dk.execution.v1` / `v2` | Rejected with the named refusal `app-command-local-only`. |

## Invariants

- `normalize_command` never receives an app ID. A unit test drives every surface above with `dataset-onboard` under a patched `normalize_command` that raises on any input the registry does not own as core.
- `normalize_command` keeps its legacy dot-to-dash and bare-verb rewrites, for the `dk` namespace only. Its fixtures (`schemas/command-normalization.fixtures.json`) are unchanged.
- No harness or pack name is `dk`, starts with `dk-`, or equals a core verb, and no registered ID equals a core bare alias (FR-032). So `plan` always means `dk-plan`.
- `schemas/dk.execution.v2.json`, `dk.run.sync.v2.json`, `dk.run.v2.json` and `dk.routing.v1.json` stay byte-identical to `v3.0.0rc2` (SC-007 and `[FROZN]`).

## Migration Notes

- Dotted pack IDs migrate to dashes through `dkify upgrade` (FR-034). Ledger rows are not migrated; queries accept both forms.
- App runs stay local. Carrying them off the machine is the DK-OS handoff, deferred until after spec 016 (A002). No wire schema version is proposed here.

## Tags

`[FROZN]` `[VERSN]` `[NOLOG]`
