# Decisions — 001-pack-harness-catalog

Decisions made in research. Implementation must not reopen these without
updating this file.

| ID | Decision | Status |
|---|---|---|
| D001 | A **pack** is the domain harness. An **agent runtime** is who executes. Carbon `/harness/runs` stays telemetry. | locked |
| D002 | Steal UHP’s job shape; do not implement UHP conformance or fork HarnessRouter. | locked |
| D003 | Extend `dk.pack.v1` additively. Do not create `dk.harness.v1`. | locked |
| D004 | One run API over the existing ledger. Widen execution `COMMANDS` to namespaced pack verbs. | locked |
| D005 | Plugin format is Agent Plugins `1.0.0`, generated from `pack.yaml` + `commands/`. | locked |
| D006 | Shared process, isolated database. `dkify services` remains the service plane. | locked |
| D007 | Prove the path on `ci`, `cap`, `ops` before wrapping all eight packs. | locked |
| D008 | Cross-pack data goes through `requires.consumes` + a declared `read_model`. No ad-hoc SQL. | locked |
| D009 | Schedule is metadata + a wrapper around `POST /v1/runs`. Not a second executor. | locked |
| D010 | A run request may pass arguments and a resume token. It must not attach extra MCP/env. | locked |
| D011 | New HTTP execution lives at `/v1/catalog` and `/v1/runs`, never on Carbon ingest. | locked |
| D012 | Standalone repos (e.g. `dk-customer-intelligence`) export a pack; they are not the install unit. | locked |
| D013 | Packs migrate in waves (1: cap/ops/ci → 2: gtm/pitch/cf → 3: connectors/kw). One pack per PR. Installed manifests warn; shipped templates error. | locked |
| D014 | Every migrated pack uses the same pack-ready rubric and the same principles (P1–P13). Domain rewrites are a different PR. | locked |
| D015 | Plugins register with visibility `shared` \| `private` \| `community` and store `dkify` \| `api` (dual-home, same schema). | locked |
| D016 | Community defaults to `runtime_policy: skills_only` and publisher-qualified slugs. Bare slugs are reserved for first-party shared/overlays. Carbon stores registrations at `/orgs/:orgId/plugins`, never on harness ingest. | locked |

> **Amended.** D011 is superseded in part by A001 in [amendments.md](../amendments.md)
> — `/v1/catalog` survives, `/v1/runs` does not. See also A002 on sequencing.
>
> **Amended.** D001, D003, D005, D013, D015, D016 and NFR-002 are amended by A003
> (plugins are integrations, harnesses are tooling, marketplaces by visibility).

