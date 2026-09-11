# dkify issue reconciliation — source review, 2026-09-11

This is the dkify evidence contribution to Carbon's canonical 85-issue audit. It
covers all 37 dkify issue rows. Tracker states are the reviewed snapshot; no issue
was closed by this work. **Implemented** below means source exists, not that the
change is merged, deployed or live-certified. Carbon's completion record owns those
separate gates.

Transport review evidence: 231 focused tests passed across the transport, credential,
mesh, task publication, fleet, baseline and telemetry cohorts. Follow-up coverage
for broker grants, decision repair and the remaining mesh regressions passed 44
tests. A broader mesh follow-up passed 98 tests with one incorrectly quoted YAML
fixture; that fixture and its new hosted-tag test passed in the 44-test rerun.
The root integration run remains responsible for the full combined suite.

| Issue | Tracker | Requirement | Source evidence and remaining closure condition |
|---|---|---|---|
| #97 | OPEN | FR010, FR018 | `release_baseline.py` validates a certified manifest with exact source versions/SHAs, both image digests, contract hashes and all 15 acceptance IDs; `fleet baseline` and `fleet upgrade` compare the installed build provenance. `tests/test_release_baseline.py` rejects candidate manifests and a matching version with the wrong SHA. Closure requires an accepted certified manifest and fleet readback; GitHub main alone is insufficient. |
| #96 | OPEN | FR016, FR018 | `fleet.probe_hosted_mesh` now probes `digest?tag=dk` and validates its count-bearing JSON body; HTML, empty or array responses with HTTP 200 cannot pass. `tests/test_mesh_diagnostics.py::test_fleet_probe_includes_digest_and_checks_json_body`. Close after source integration; live endpoint evidence remains separate. |
| #95 | OPEN | FR016 | HTTP errors retain status, classification and a sanitized request ID. Digest cache fallback reports the observed HTTP 500 or network failure rather than calling every failure unreachable. `tests/test_mesh_diagnostics.py` covers 401/403/500/412 and cached 500s. Close after integration. |
| #94 | OPEN | FR016 | Handoff state/role input is normalized and validated; state/project/role/tag postconditions are checked before caching. A server ignoring state cannot silently populate the filtered cache. `tests/test_mesh_diagnostics.py::test_filter_mismatch_does_not_enter_cache`. Close after integration with Carbon's normalized server filters. |
| #93 | OPEN | FR016 | Blank new decision titles are rejected in the CLI and HTTP/local/SQLite backends; historical malformed rows remain readable for reconciliation. `tests/test_mesh_diagnostics.py::test_blank_decision_refused_before_request_and_recent_decisions_displayed`. Close after integration; repairing historical records is separately audited. |
| #92 | OPEN | FR016 | `mesh status --brief`, `mesh check`, and `dkify check` render recent decision slugs and titles without interpreting their text as Rich markup. `tests/test_mesh_diagnostics.py` covers brief/check rendering. Close after integration. |
| #90 | OPEN | FR014 | `contracts/cli-migration.md` and `compat.py` preserve the platform-capability inventory and explicit unsupported-command guidance. Core auth, doctor, mesh, fleet and telemetry commands have the `dk` compatibility surface. Remaining platform provisioning/promotion/data verbs and service retirement remain deferred; do not close the umbrella. |
| #84 | OPEN | FR017 | `mesh/migration.py` imports handoff source IDs, closed state, responses, attribution, timestamps, revision and closure reason. `tests/test_unified_mesh.py` migrates 121 handoffs plus project/status/decision records twice and verifies exact original-record readback. Close after combined migration rehearsal; never infer success from queueing. |
| #81 | OPEN | FR018 | A new hosted `mesh init` requires `--tag` unless an explicit existing tag is already configured; validation occurs before config changes or network requests. `tests/test_mesh_diagnostics.py::test_new_hosted_init_requires_explicit_tag_before_config_or_network` covers both explicit and reused membership. Existing offline local defaults are retained. Close after integration. |
| #80 | OPEN | FR017 | Migration reports landed, already-present, queued, conflicted and failed separately, retains a destination-bound checkpoint and source archives, and switches backends only after complete matching readback. `tests/test_unified_mesh.py::test_migration_cannot_claim_cutover_when_queued_or_readback_differs`. Close after combined rehearsal. |
| #78 | CLOSED | T025–T027 | Retain `fleet stability` and detector regressions in `tests/test_fleet.py`; it now includes digest response validation and accepted-baseline comparison. Existing closed history remains a regression obligation; source tests are not a deployed stability claim. |
| #77 | OPEN | FR014–015 | `credential_store.py`, `auth.py`, `credential_broker.py` and `auth github issue/status/token/revoke` provide one profile-bound store with optional OS keyring, explicit secure-file fallback and Carbon short-lived GitHub grants. OAuth PKCE/refresh/expiry/revocation remain intact. `tests/test_unified_credentials.py`, `tests/test_credential_broker.py`, OAuth suites. Source scope is implemented; live broker issuance/revocation and final compatibility gates still require evidence. |
| #74 | OPEN | FR014 | `auth_migration.py` preserves the entire TypeScript dk-cli source including Doppler material and both legacy tokens, binds them to their original API, and refuses profile collision. `compat.py` gives supported `dk` aliases and explicit deferred-command guidance. `tests/test_unified_credentials.py`. Core parity is implemented; remaining legacy platform commands stay deferred under #90. |
| #73 | CLOSED | T025–T027 | `tests/test_telemetry_consent.py` and unified credential tests isolate credential paths and environment; explicit sink opt-outs remain effective. Keep closed regression coverage; root full suite must run with isolated HOME/temporary state. |
| #67 | OPEN | FR014 | Queued run/task/mesh writes and broker grants bind organization, profile and destination before first delivery; profile reassignment cannot redirect them. Tests: `test_unified_transport.py`, `test_task_sync.py`, `test_credential_broker.py`. Full multi-org user experience remains deferred; do not close this umbrella as implemented UX. |
| #64 | OPEN | FR002–004 | `pipeline/refinement.py` and graph/conductor triage retain non-executable intents, issue dependencies and batches; accepted artifacts precede executable tasks. `tests/test_refinement_triage.py` covers repeated provenance, ordering and refusal to execute issue identities. Complete only after runtime integration checks. |
| #63 | CLOSED | FR012 | Gate preflight distinguishes unavailable infrastructure from failed checks and preserves work. Existing `tests/test_doctor.py`, `tests/test_gate_changed.py`, runtime/swarm tests retain the missing-venv/exit-127 regressions. Keep closed; root full runtime suite is the integration gate. |
| #62 | OPEN | FR012 | `pipeline/reviewer.py` and implement/swarm integration require explicit reviewer opt-in; previously inert enabled=true configuration does not silently activate it. Rejection and unavailability remain distinct; post-review changes invalidate approval. `tests/test_reviewer.py`. Close after combined runtime parity checks; hosted provider certification remains separate. |
| #58 | CLOSED | FR012 | `tests/test_agent_runtime.py` explicitly retains resolved-blocker success, active-blocker refusal, mixed states and structured attribution. Keep closed; do not coerce resolved or active blockers into the same outcome. |
| #57 | CLOSED | FR012 | Gate configuration/preflight and diff-scoped tools are covered by `tests/test_gate_changed.py`, `tests/test_doctor.py` and runtime tests. Preserve the existing bootstrapping fixes and isolated full-suite validation. |
| #55 | CLOSED | FR009, FR012 | Scoped rollback preserves pre-existing and pipeline artifacts; `tests/test_implement_engine.py` retains the git-clean regression. SQLite authority and recovery checks in `tests/test_ledger_authority.py` provide additional evidence. Keep closed; no blanket cleanup is reintroduced. |
| #48 | OPEN | T003, FR018 | Installed interpreter/build provenance and accepted-baseline comparison are implemented and tested in `tests/test_release_baseline.py`. The broader updates command and remote scan remain deferred; do not close the full issue based on fleet comparison alone. |
| #44 | CLOSED | FR006, FR009 | Dry-run remains explicit in authoritative run records, wire serialization and projection. `tests/test_auto_pipeline.py`, `tests/test_unified_transport.py::test_projection_keeps_outcomes_lineage_dry_run_and_unknown_metrics`. Keep closed; a dry run cannot become measured execution completion. |
| #43 | CLOSED | T025–T027 | Canonical/rendered command drift checks remain in `tests/test_check.py`, `tests/test_doctor.py`, `tests/test_commands_catalog.py` and `tests/test_context_refresh.py`. Keep closed and run these during final integration. |
| #42 | OPEN | FR019 | Carbon run-sync and OTLP queues are independent, consent remains opt-in, endpoint/profile binding is captured, OTLP emits standard typed attributes/nanoseconds, and only matching sink acknowledgements drain their entries. `tests/test_unified_transport.py`, telemetry exporter/schema/consent suites. External consent flip, tenancy evidence and live OTLP activation remain pending; keep open. |
| #38 | CLOSED | FR012 | Shared implement/swarm outcome gates preserve unavailable work and reject empty completion; diff-scoped gate regressions remain in `tests/test_gate_changed.py`. Keep closed after combined runtime suite; do not substitute a fake provider success for hosted parity. |
| #37 | CLOSED | FR012 | `tests/test_implement_engine.py::test_a_task_commit_carries_its_own_checkbox` and the swarm merge tick tests retain correct completion/commit sequencing. Run these in the root full suite; source review does not reclassify previous completion evidence. |
| #33 | CLOSED | FR001 | `tests/test_graph.py::test_a_suffixed_task_id_is_called_out_not_misattributed` retains explicit invalid-ID diagnostics. Shared published task IDs follow the canonical T-digits contract rather than silently accepting/misattributing suffixed IDs. Keep closed. |
| #32 | CLOSED | T025–T027 | Scaffold/upgrade tests retain intentionally deleted seed-file behavior and protect user-owned content (`tests/test_upgrade_refresh.py`, `tests/test_manifest.py`, `tests/test_pack_scaffold_is_not_destructive.py`). Keep closed and verify during full integration. |
| #28 | OPEN | FR011–012 | Local/E2B/ARC use a common execution request and real provider lifecycle source work is handled by the runtime cohort. Existing agent/refinement tests are necessary but insufficient. Keep open until the same controlled task runs on all three targets with artifacts, gates, events and persisted terminal evidence. |
| #27 | CLOSED | FR011–012 | `tests/test_goose.py::test_a_recipe_instructs_the_agent_to_report_a_result` and `tests/test_agent_runtime.py` retain structured-result requirements and silent-success rejection. Keep closed; real hosted task acceptance is separate. |
| #26 | CLOSED | T025–T027 | `tests/test_upgrade.py` covers config-less adoption, check mode without writes and explicit next-command guidance. Existing source preserved; keep closed after the final suite. |
| #16 | CLOSED | T025–T027 | The old API boot concern is now covered in Carbon's Nest module graph and HTTP boot tests; dkify CLI boot/import tests remain part of the full Python suite. Keep closed and require the server boot gate to pass. |
| #15 | CLOSED | FR014 | Existing Python tumeke-tools migration remains in `tests/test_migrate.py`; the new `auth migrate --from typescript-dk-cli` path is explicitly separate and lossless. Keep closed; do not confuse the two legacy products or claim TypeScript platform parity beyond #74/#90 scope. |
| #14 | CLOSED | T025–T027 | Progressive command/profile layout, canonical AGENTS context and agent surfaces remain covered by `tests/test_command_layout.py`, `tests/test_commands_catalog.py`, `tests/test_context.py`. Keep closed after the full suite. |
| #13 | OPEN | FR019 | Exporter source is implemented and the fresh verification path creates a new correlated SQLite record, flushes it and checks authenticated Run readback. `tests/test_unified_transport.py::test_live_verification_creates_new_correlated_run_and_requires_readback`; historical files cannot certify a new run. External OTLP opt-in and tenancy proof remain outstanding; keep open. |
| #12 | CLOSED | FR016 | `check`/`doctor` use the selected backend and content timestamps; recent decisions are now rendered too. Preserve `tests/test_check.py`, `tests/test_doctor.py`, `tests/test_mesh_backends.py`; keep closed. |

## Carbon-facing cohort contribution

- Carbon #69: actual Python run envelopes, durable receipt checks, profile-bound retries
  and fresh authenticated readback support the new sync endpoint and legacy adapter.
  Carbon owns database atomicity, lineage/terminal evidence and scorecard deduplication.
- Carbon #87/#65: client credentials preserve OAuth and support narrowed broker grants;
  Carbon owns verified organization, human-role/machine-scope enforcement and audit.
- Carbon #99/#106: decisions retain caller slugs, blank creates fail, and explicit
  `decision-repair-preview`/`decision-repair` uses the archived-source reconciliation
  contract. Original bytes, before/after, stable mutation and compare-and-set base are
  retained; missing readback cannot be reported as verified repair.
- Carbon #104/#107/#109/#110: the client verifies filters, reads all listing pages,
  displays freshness and carries request IDs. Exact aggregate/RLS correctness is
  independently tested by the Carbon cohort; client pagination cannot certify it.
- Carbon #108/#102: installed provenance and managed session heartbeats are implemented.
  No heartbeat is stale/unknown, never proof of a network failure. Autonomous recovery
  remains outside this baseline.
- Carbon #78 and dkify #42/#13: no external telemetry sink was enabled during this work.
  Both sink acknowledgement paths are source-tested; live tenancy requires its own evidence.
