# Amendments: 015-app-harness

Each amendment states exactly what it changes. Where an owner ruling changed the spec, the spec text itself was updated in the same change, and the amendment records the history and the reason.

## A001: Command IDs are `<name>-<verb>` everywhere (2026-09-27, owner ruling)

**History**: `/dk-plan` first proposed, autonomously, keeping a dotted command ID (`dataset.onboard`) and rendering a dashed slug (`dataset-onboard`), because research R1 showed the dotted form fails in Codex (`$` mentions stop at the dot), fails goose's bare-name recipe lookup, and is invalid under the Agent Skills standard. The owner reviewed that proposal on 2026-09-27 and ruled that the ID and the invocation must be the same dashed string, with no dotted ID anywhere.

**Change** (applied to spec.md):

1. The **command ID** is `<name>-<verb>`, for example `dataset-onboard`. It is stored in the manifest and the ledger, carried in `result.json`, shown in the context block and in verify output, used for the claude and codex skill directory and frontmatter `name`, and for the goose recipe file name. It is also what the user types: `/dataset-onboard` in claude and goose, `$dataset-onboard` in codex. There is no separate "render slug".
2. The name and verb grammar is `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`, with no trailing hyphen and no `--`. A command ID is at most 64 characters (FR-006).
3. **Resolution is by registry, not by string shape** (FR-009, FR-031). `dk-*` is core only. `<name>-<verb>` is an app command only when `<name>` is a registered `app:<name>` owner. The registry's owner kinds are open, so spec 016 registers `plugin:<name>` without changing resolution. `normalize_command` keeps its legacy dot-to-dash and bare-verb rewrites for the `dk` namespace only.
4. Harness names may not be `dk`, start with `dk-`, or equal any core verb, and no app ID may equal a core bare alias, so the legacy alias `plan` → `dk-plan` stays unambiguous (FR-007, FR-008, FR-032). Two harnesses whose IDs coincide (`data` + `set-onboard` against `data-set` + `onboard`) collide and are refused.
5. **Migration**: pack command IDs are dashed too (`cap.setup` → `cap-setup`). `dkify upgrade` migrates installed dotted renders per manifest row: pristine ones are replaced, edited ones are kept and reported, `--check` stays pure, and the path is exercised on the 3.0.0rc1 fixture (US-10, FR-033, FR-034, SC-010). Historical ledger records keep their stored IDs, and queries accept both forms (FR-028).

**Unchanged**: SC-001 still expects 12 renders and 12 rows, and SC-003 still expects 3 named renders.

**Decision log**: D028 (rewritten from the autonomous proposal to the owner ruling).

## A002: DK-OS v3 supersedes Carbon; the control-plane handoff is deferred (2026-09-27, owner ruling)

**Change** (applied to spec.md, research.md and the ledger contract):

1. Every control-plane handoff in this kit reads "DK-OS handoff, deferred until after 016". No Carbon or DK-OS integration is designed here.
2. App runs stay local. They are withheld from `dk.run.sync.v1`/`v2` sync and from telemetry export, and hosted dispatch refuses them before any network call, all under one named refusal, `app-command-local-only` (FR-029).
3. The frozen contracts `dk.execution.v2`, `dk.run.sync.v2`, `dk.run.v2` and `dk.routing.v1` are unchanged, and no new wire schema version is proposed.

**Decision log**: recorded in D028's context; no separate project decision, because the ruling is the owner's, not this feature's.
