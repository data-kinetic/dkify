# Build execution plan: 823-public-readiness

Updated 2026-10-22 by dk-analyze --for-build. Graph check is clean; gates.plugins is empty, so all 21 FR/12 SC mappings and owner boundaries were reviewed directly. Existing analysis.json has no critical/high findings. Use the actual 15-stage checkpoint, not the earlier seven workstream proposals.

## Execution settings and risks

Nick requested end-to-end implementation, local auto-close, commits and a PR. Nick's latest instruction overrides per-stage PR creation: build.autoclose=local and build.pr=none during execution, with one explicitly authorized final PR. Local closure records green gates/check, not a merge. Actual operator-sign-off stages remain blocked; no cleanup, rights/security choice or conversion is approved by auto-close. The current session has full filesystem access; commit operations are available here.

The helper and its tests are shared hotspots (T001/T002/T016); read the evidence contract, data model, existing emit/proc and preservation patterns first. Source consolidation touches broad provisional directories: T007 must enumerate exact paths and reanalyze before any cleanup. Container/packaging/licensing/install/CI consumers need cross-workstream proof. Private evidence is external, restricted, and never put in public reports or worker messages. Stage 1 needs paginated GitHub read access and sufficient private backup storage. Missing coverage remains explicit.

## Stage strategies

### Stage 1 — Preservation foundation and decision packet

Tasks: T001-T005,T033. Entry/exit: stage-status.md Stage 1.
Waves: T001 serial → T002 serial → T033 serial review hardening → T003 serial real proof → T004 serial hosted evidence → T005 serial packet. T003 reads all worktrees/shared refs, so T004 must not write/commit concurrently with it.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T001 | mid → premium | required: critical path / hotspot |
| T002 | premium → premium | required: critical path / hotspot |
| T033 | premium → premium | required: independent manifest/link/count review fixes |
| T003 | mid → premium | required: critical path / hotspot |
| T004 | mid → premium | stage evidence review |
| T005 | mid → premium | required: critical path / hotspot |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 2 — Preparation scope authorization

Tasks: T006. Entry/exit: stage-status.md Stage 2.
Strategy: record actual scoped authority when present; never synthesize missing factual evidence or content clearance. T006 uses Nick's explicit continuation instruction for preparation only, with unavailable contacts and unresolved rights/exposure excluded.

### Stage 3 — Exact source scope and coherent consolidation

Tasks: T007-T011. Entry/exit: stage-status.md Stage 3.
Waves: T007 serial exact-scope replan → T008/T009/T010/T011 in graph order; shared directories/consumers serialize them.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T007 | premium → premium | required: critical path / hotspot |
| T008 | mid → premium | required: critical path / hotspot |
| T009 | mid → premium | stage evidence review |
| T010 | premium → premium | required: critical path / hotspot |
| T011 | mid → premium | stage evidence review |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 4 — Bounded distribution and honest identity

Tasks: T012. Entry/exit: stage-status.md Stage 4.
Waves: T012; serial unless the refreshed graph proves an independent wave.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T012 | mid → premium | stage evidence review |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 5 — Public guidance and cross-workstream proof

Tasks: T013-T015. Entry/exit: stage-status.md Stage 5.
Waves: T013/T014 in graph order where ownership permits → T015 integrated proof.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T013 | mid → premium | stage evidence review |
| T014 | mid → premium | stage evidence review |
| T015 | mid → premium | required: critical path / hotspot |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 6 — History, hosted and rights review

Tasks: T016-T019. Entry/exit: stage-status.md Stage 6.
Waves: T016 serial → T017/T018 serial on shared coverage.json; T019 parallel only if refreshed graph confirms independence.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T016 | premium → premium | required: critical path / hotspot |
| T017 | premium → premium | required: critical path / hotspot |
| T018 | premium → premium | required: critical path / hotspot |
| T019 | premium → premium | required: critical path / hotspot |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 7 — History and publication-clearance decision

Tasks: T020. Entry/exit: stage-status.md Stage 7.
Strategy: held owner decision; do not dispatch or synthesize approval. Reschedule only after the concrete predecessor packet and actual scoped decision. Review authority and evidence manually; local autoclose does not override this gate.

### Stage 8 — Exact selective-retirement proposal

Tasks: T021. Entry/exit: stage-status.md Stage 8.
Waves: T021; serial unless the refreshed graph proves an independent wave.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T021 | mid → premium | required: critical path / hotspot |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 9 — Individual retirement authorization

Tasks: T022. Entry/exit: stage-status.md Stage 9.
Strategy: held owner decision; do not dispatch or synthesize approval. Reschedule only after the concrete predecessor packet and actual scoped decision. Review authority and evidence manually; local autoclose does not override this gate.

### Stage 10 — Approved retirement evidence and isolation proposal

Tasks: T023-T024. Entry/exit: stage-status.md Stage 10.
Waves: T023 → T024; serial unless the refreshed graph proves an independent wave.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T023 | premium → premium | required: critical path / hotspot |
| T024 | premium → premium | required: critical path / hotspot |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 11 — Repository and workflow-policy authorization

Tasks: T025. Entry/exit: stage-status.md Stage 11.
Strategy: held owner decision; do not dispatch or synthesize approval. Reschedule only after the concrete predecessor packet and actual scoped decision. Review authority and evidence manually; local autoclose does not override this gate.

### Stage 12 — Effective isolation and final preparation head

Tasks: T026-T028. Entry/exit: stage-status.md Stage 12.
Waves: T026 → T027 → T028; serial unless the refreshed graph proves an independent wave.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T026 | premium → premium | required: critical path / hotspot |
| T027 | premium → premium | required: critical path / hotspot |
| T028 | mid → premium | required: critical path / hotspot |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 13 — Post-merge delta clearance and frozen packet

Tasks: T029-T030. Entry/exit: stage-status.md Stage 13.
Waves: T029 → T030; serial unless the refreshed graph proves an independent wave.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T029 | premium → premium | required: critical path / hotspot |
| T030 | premium → premium | required: critical path / hotspot |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

### Stage 14 — Separately authorized public cutover

Tasks: T031. Entry/exit: stage-status.md Stage 14.
Strategy: held owner decision; do not dispatch or synthesize approval. Reschedule only after the concrete predecessor packet and actual scoped decision. Review authority and evidence manually; local autoclose does not override this gate.

### Stage 15 — Final acceptance and package boundary

Tasks: T032. Entry/exit: stage-status.md Stage 15.
Waves: T032; serial unless the refreshed graph proves an independent wave.
Strategy: lane for serial work, swarm for independent waves; at most four workers. Recompute after each landed wave.

| Task | Start → fallback | Judge review |
|---|---|---|
| T032 | mid → premium | required: critical path / hotspot |

Risk/order: satisfy the entry gate and actual task dependencies; stop on unavailable tools/authority or task-owned proof failure. Preserve failed attempt evidence and never lower gates.

## Current next action

T001 and T002 landed; Stage 1 now runs T033 before T003/T004. Independent judges must confirm the T001/T002 findings resolved before real proof. T006 is the first authentic owner sign-off after the complete T005 packet. PR creation is authorized; merging and publication are separate. Lane worktrees receive the main checkout's existing local gate resource policy (budget14, six workers per full pytest gate); commands, timeout600 and assertions remain unchanged.

## Stage 1 completion refresh — 2026-10-22

All six serial waves T001,T002,T033,T003,T004,T005 landed with full configured gates and independent approvals. Revalidated full requirement/criterion/story coverage and graph ordering after task ticks; no lane/dependency/ownership change is needed. The private proposal hash is public-bound, and its known holds stay explicit. Run the full stage-head gates plus dkify check, close locally on green, push/open the authorized draft PR, then stop at T006's actual scope/contact decision. Future stage strategies above remain advice under their unchanged entry/owner gates; local closure is not a main merge or an operator approval.

## Continuation instruction and analysis refresh — 2026-10-22

PR830 is squash-merged at438ef128ed35e5cb63fde078ee1bff789b9cd838; all six head checks succeeded and updated main passes dkify check. Nick requested automatic commits, all local stage closes and a PR at the end, with no routine questions. Continue on823-public-readiness-implementation, resolving feature823 explicitly. T006 records preparation authority with conservative exclusions; T007 locks exact source paths before mutation. Human contact/ownership facts, unknown content rights and final publication proofs cannot be fabricated. Retain every ref/worktree by default. Open-stage predecessor gates use local verification until the final PR; post-merge and live cutover tasks retain their real proof requirements. No gate/resource/dependency/release policy is relaxed.
