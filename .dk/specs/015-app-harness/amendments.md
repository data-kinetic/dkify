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

## A003: Namespaces may not overlap on a dash prefix (2026-09-28, Stage 1 review)

**History**: FR-008 refuses an exact command-ID coincidence between owners (`data` + `set-onboard` against `data-set` + `onboard`). While implementing FR-032 ("namespaces MUST be disjoint by construction"), the Stage 1 review found that the registry's refusal depended on registration order: pack `data` owning `data-set` let a later app `data-set` register, while the reverse order was refused. The fix, which the review accepted, makes the rule order-independent. It is stricter than FR-008's exact-ID rule, so it is recorded here.

**Change** (not applied to spec.md; this amendment is the statement of the rule):

1. Two owners' namespaces are disjoint only if neither namespace, nor any ID registered under it, lies under the other's `<namespace>-` prefix. The registry refuses a new owner when:
   - its namespace equals an ID another owner registered, or an ID another owner registered starts with `<namespace>-`; or
   - one of its IDs starts with `<other namespace>-` for another non-core owner.
2. Refusal does not depend on the order owners register in. Every refusal names both owners.
3. **Consequence**: any dash-prefix overlap is refused, not only an exact-ID coincidence. An app harness `ci-tools` is refused whenever pack `ci` is installed, and harnesses `data` and `data-set` cannot coexist even when their IDs differ (`data-set-x` against `data-set-y`). A name that only shares a string prefix without the dash (`data` and `dataset`) is not an overlap.
4. The registry is the single source of truth for these refusals. `app_harness.collisions()` trial-registers each harness on a copy of the registry and reports every refusal as an FR-008 collision before any write. `Registry.build()` keeps a refused harness unregistered and exposes its refusals as `Registry.refusals` instead of discarding them.

**Applies to**: FR-008, FR-032. Stage 2 (`init`/`upgrade` refusals) and the authoring guide (T026) state this rule.

**Decision log**: none; this is a rule tightening found in review, not a new design decision.

## A004: A zero-skill harness is invalid and blocks; it never prunes (2026-09-28, owner ruling)

**History**: T009 asked the `app_harnesses` step to hand `reconcile_dropped` "the vanished owners plus the owners of zero-skill harnesses", and T016 listed the case "a zero-skill harness prunes its renders". The validator (T005, FR-005) already requires a non-empty `skills` list, so a zero-skill harness never reached the plan, and the zero-skill half of `ctx.vanished` was unreachable code. The Stage 2 agent flagged the contradiction, and the owner ruled on it before Stage 3.

**Change** (not applied to spec.md; this amendment is the statement of the rule):

1. A harness whose `skills` list is empty is **invalid**. Like any invalid harness (FR-020), it makes `init`, `upgrade` and `upgrade --check` exit 1 with its error before any write, and `dkify harness verify` fails its check (a).
2. It **never prunes**. Its existing renders and manifest rows are kept byte-identical, because no file of any owner is written, pruned or re-recorded in a blocked run.
3. The only `app:` owner reconciled with no planned files remains one whose `harness.yaml` is gone (FR-019). The unreachable zero-skill branch was removed from `app_harness_gate`, so `reconcile_owners` receives vanished owners only.
4. T016's case reads: "a zero-skill harness blocks the run, and its existing renders are kept".

**Applies to**: FR-005, FR-019, FR-020, T009, T016. To remove every render of a harness, delete its `harness.yaml` (FR-019); the authoring guide (T026) says so.

**Decision log**: none; this is the owner's ruling on a contradiction inside the kit, not a new design decision.
