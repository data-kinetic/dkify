# Changelog

## Session 2026-09-28T02:40:24Z
- Feature created: marketplace-plugins

## 2026-09-27 — /dk-specify

- Wrote `spec.md`: 9 user stories, FR-001 to FR-035, SC-001 to SC-011, decisions D-016-01 to D-016-17
- Wrote `checklists/requirements.md` and filled `memory/context.md`
- Recorded that `dk_runtime.connectors` (runtime base) is not part of the `connectors` pack (D-016-11)

<!-- dkify:auto:2026-09-28T02-40-08Z-dk-specify-c857d0314856:begin -->
## dk-specify: done

Attempt: 2026-09-28T02-40-08Z-dk-specify-c857d0314856

Wrote the 016-marketplace-plugins spec for dkify 3.2 (9 user stories, 35 FRs, 11 SCs, 17 logged decisions, 5 explicit dependencies on spec 015, and a Carbon handoff) on the current branch.
B001 — Brief attributed gtm's dk_runtime.connectors import to the connectors pack; it comes from templates/scaffold-runtime-base. Resolved as decision D-016-11 (the runtime-base module is out of 3.2 scope). (Resolved)
<!-- dkify:auto:2026-09-28T02-40-08Z-dk-specify-c857d0314856:end -->

## 2026-09-27 — /dk-clarify (run 2026-09-28T02-44-32Z-dk-clarify-c857d06809e5)

- Resolved 5 questions as autonomous assumptions (dkify_mode: auto), recorded under `## Clarifications`
- Updated FR-021 (content hash), FR-023 (rendered-from record in the manifest), FR-026 (per-user plugin cache), FR-027 (send-time provenance, fail closed, withheld record counts as handled), FR-028 (`--customer-names` file format and matching)
- Plan note: Q2 needs a `.dk/manifest.json` schema bump

<!-- dkify:auto:2026-09-28T02-44-32Z-dk-clarify-c857d06809e5:begin -->
## dk-clarify: done

Attempt: 2026-09-28T02-44-32Z-dk-clarify-c857d06809e5

Resolved 5 ambiguities in the 016-marketplace-plugins spec as autonomous assumptions (content-hash definition, rendered-from SHA record, per-user plugin cache, leak-rule provenance and withheld-record handling, customer-name list format) and updated FR-021, FR-023, FR-026, FR-027 and FR-028.
<!-- dkify:auto:2026-09-28T02-44-32Z-dk-clarify-c857d06809e5:end -->

## 2026-09-27 — /dk-plan (run 2026-09-28T02-46-11Z-dk-plan-c857d03c8f45)

- Wrote `plan.md`, `research.md`, `data-model.md`, `quickstart.md` and `contracts/` (5 files)
- Inventoried every outbound network path from the code (`contracts/leak-rule.md`): 8 IN, 11 N/A
- Found that Q1's hash layout is ambiguous; added a length field (D034) and updated FR-021
- Found that frozen `^dk-` wire patterns cannot carry plugin command IDs (D035)
- Recorded D034 to D038 in `.dk/memory/decisions.md`, updated `stack.md`, and added the `[NOLEAK]` tag (inactive until S6)

<!-- dkify:auto:2026-09-28T02-46-11Z-dk-plan-c857d03c8f45:begin -->
## dk-plan: done

Attempt: 2026-09-28T02-46-11Z-dk-plan-c857d03c8f45

Planned 016-marketplace-plugins. Wrote plan.md, research.md, data-model.md, quickstart.md and five contracts, including a code-derived outbound-path inventory for the leak rule. Recorded decisions D034-D038 and added the [NOLEAK] tag, inactive until stage S6.
B002 — Frozen ^dk- wire contracts cannot carry <plugin>-<verb> run records; resolved by D035 (named refusal for public plugin command records in 3.2; core records touching public plugin files are sent) (Resolved)
B003 — Clarified Q1 content-hash layout lets two different trees collide; resolved by D034 (8-byte length per file) and FR-021 updated (Resolved)
<!-- dkify:auto:2026-09-28T02-46-11Z-dk-plan-c857d03c8f45:end -->

<!-- dkify:auto:2026-09-28T02-59-46Z-dk-tasks-c857d08a99fc:begin -->
## dk-tasks: done

Attempt: 2026-09-28T02-59-46Z-dk-tasks-c857d08a99fc

Generated tasks.md for 016-marketplace-plugins: 50 dependency-ordered tasks in 11 phases mapped to plan stages S0-S8, with full file declarations; dkify graph declarations passes and the graph has no cycles.
B004 — Shared marketplace/__init__.py barrel serialised 10 rows across lanes; resolved by keeping the barrel thin (created only in T002, submodules imported directly) (Resolved)
B005 — Implementation gated on spec 015 DEP-1..DEP-5 (not in tree); encoded as T001 hard gate, not a tasks blocker (Resolved)
<!-- dkify:auto:2026-09-28T02-59-46Z-dk-tasks-c857d08a99fc:end -->

<!-- dkify:auto:2026-09-28T03-04-03Z-dk-graph-c857d00f1d28:begin -->
## dk-graph: done

Attempt: 2026-09-28T03-04-03Z-dk-graph-c857d00f1d28

Rebuilt .dk/graph/graph.json over 9 features including the new 016-marketplace-plugins tasks: 280 tasks, 1337 declared dependencies, 130 inferred conflicts, no diagnostics, no cycles.
B001 — worktree has no .dk/.venv; ran this worktree's src via the main checkout's venv interpreter (PYTHONPATH=src) (Resolved)
<!-- dkify:auto:2026-09-28T03-04-03Z-dk-graph-c857d00f1d28:end -->

<!-- dkify:auto:2026-09-28T03-05-02Z-dk-analyze-c857d09d69f7:begin -->
## dk-analyze: done

Attempt: 2026-09-28T03-05-02Z-dk-analyze-c857d09d69f7

Audited 016-marketplace-plugins spec/plan/tasks: graph clean (no cycles, no orphans, declarations complete), all 35 FRs mapped to tasks; 1 high (spec US3/US7 promise public plugin records are sent, plan/contract D035 withholds them), 3 medium, 5 low, 1 info. No files changed (no --fix).
B001 — Jev coverage pre-pass skipped: OPENROUTER_API_KEY not set; full manual coverage pass done instead (resolved)
B002 — Worktree has no .dk/.venv; ran graph checks with the main checkout's .dk/.venv/bin/dkify against this tree (resolved)
<!-- dkify:auto:2026-09-28T03-05-02Z-dk-analyze-c857d09d69f7:end -->

## 2026-09-27 — owner rulings applied; analyze re-run

- Rebased on `docs/plugin-harness-split` (0d46683). The plugin/harness decision is D027, and
  this kit's project decisions are renumbered D034–D038 (015 takes D028–D033).
- Ruling: plugin command IDs are dashed (`<plugin>-<verb>`, e.g. `hubspot-setup`) everywhere.
  Namespaces resolve through 015's owner registry (DEP-2, DEP-3); 016 registers the `plugin:`
  owner kind. Recorded as D-016-18.
- Ruling: DK-OS v3 supersedes Carbon. The registration handoff is now "DK-OS handoff,
  deferred until after 016". Plugin run records stay withheld (D035), and the frozen
  contracts are unchanged. Recorded as D-016-19.
- Findings A1–A9 fixed: US3/US7 match D035; T035/T037 moved to S4; `requires_env` and
  `requires_mcp_servers` recorded in `manifest.sources[owner]`; stage order corrected; T046
  gated on X1; T023 covers mcp_servers; T016 pins `@1.0.0` against a 1.1.0 index; FR-017
  states the LOCAL refusal; FR-018 wording. A10 (FR-032 lands cross-repo as X1) stays by design.
- dk-analyze re-run: 0 critical, 0 high, 0 medium, 0 low, 1 info (A10). Graph: no cycles,
  declarations complete. Jev pre-pass not run (it resolved the main checkout, not this
  worktree); full manual coverage pass done instead.

## 2026-09-27 — rebased on spec 015 (514af48); DEPs aligned with its kit

- Rebased onto 015's committed kit. Project decisions renumbered D034–D038 (015 holds
  D028–D033); next ID D039. The task graph was rebuilt over both kits (314 tasks, no cycles).
- DEP-1 to DEP-5 and T001 now name 015's specified interfaces: `reconcile_dropped(reconcile_owners=)`,
  `command_names.command_id`, `command_registry` (`Owner`, `Registry.build`, `register`,
  `resolve` with order core, exact, alias, unknown; writers refuse unknown, readers keep it),
  `render_command` with goose `escape_body_braces=True` (015 D032), and the `requires.dkify`
  check in `app_harness/validate.py`.
- D-016-20: plugin runs get a sibling refusal, `PLUGIN_COMMAND_LOCAL_ONLY =
  "plugin-command-local-only"`, beside 015's `APP_COMMAND_LOCAL_ONLY` in `command_registry.py`,
  at the same edges (run sync, telemetry export, hosted dispatch, `execution/contract._admit`).
  It replaces the earlier "no wire contract admits non-dk command IDs" wording.
- `Registry.build` gains installed plugins as a source; removal needs no unregister call.
  T015, T024 and T031 declare `command_registry.py` / `execution/contract.py`.
- dk-analyze re-run: 0 critical, 0 high, 0 medium, 0 low, 1 info (A10, FR-032 is X1 by
  design). No doctor-code collision with 015.
