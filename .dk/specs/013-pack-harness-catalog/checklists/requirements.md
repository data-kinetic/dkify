# Requirements Checklist — 001-pack-harness-catalog

Traceability for the **dkify** adaptation. Tick when the named gate
exists in dkify, not in this research repo.

| ID | Requirement | Story | Verify | Done |
|---|---|---|---|---|
| FR-001 | Catalog is a projection of packs + addendum | US-1, US-8 | SC-001 | [ ] |
| FR-002 | `dk.pack.v1` additive, fail closed | US-1, US-8 | unknown key test | [ ] |
| FR-003 | `POST /v1/runs` executes pack verb + ledger | US-2 | SC-002 | [ ] |
| FR-004 | Resume, cancel, artifacts | US-3 | SC-003 | [ ] |
| FR-005 | Agent Plugins export, no secrets | US-4 | SC-004 | [ ] |
| FR-006 | Skills from `commands/*.md`, names match | US-4 | export vs pack.yaml | [ ] |
| FR-007 | Shared services, isolated DB | US-5 | provision key test | [ ] |
| FR-008 | consumes + read_model before start | US-6 | SC-005 | [ ] |
| FR-009 | Schedules use same run path | US-7 | SC-006 | [ ] |
| FR-010 | Extra mcp/env ignored and named | US-9 | ignored_fields test | [ ] |
| FR-011 | Carbon ingest unchanged | US-10 | SC-007 | [ ] |
| FR-012 | Pack verbs allowed without opening `dk.*` | US-2 | execution contract tests still pass | [ ] |
| FR-013 | No runtime.package → listed, not runnable | US-8 | `kw` | [ ] |
| FR-014 | `missing_secrets` names only | US-4 | SC-004 | [ ] |
| FR-015 | ci/cap/ops addendum filled | US-8 | pack.yaml review | [ ] |
| FR-016 | gtm consumes ci | US-6 | pack.yaml + 412 | [ ] |
| NFR-001 | No new runtime dep | — | pyproject | [ ] |
| NFR-002 | No second venv / pack compose | — | review | [ ] |
| NFR-003 | Loopback first | — | bind test | [ ] |
| NFR-004 | Cancellable hung process | — | cancel test | [ ] |
| NFR-005 | Catalog network-free | — | offline test | [ ] |

## Success criteria

| ID | Criterion | Done |
|---|---|---|
| SC-001 | Catalog matches ci+cap command lists | [ ] |
| SC-002 | `cap.run baseline` done, no Postgres | [ ] |
| SC-003 | `ci.run` fixtures resumable after cancel | [ ] |
| SC-004 | ci plugin zip secret-scan clean | [ ] |
| SC-005 | missing consume → 412, no success row | [ ] |
| SC-006 | scheduled vs manual `ops.facts` same executor | [ ] |
| SC-007 | Carbon ingest tests unchanged | [ ] |
