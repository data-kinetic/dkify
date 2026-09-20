# Contracts — Pack Harness Catalog

Normative wire and validation rules for the dkify adaptation.

| File | Normative for |
|---|---|
| [vocabulary.md](vocabulary.md) | Words and identifiers |
| [dk.pack.v1-addendum.md](dk.pack.v1-addendum.md) | Manifest fields |
| [catalog-api.md](catalog-api.md) | `GET /v1/catalog` |
| [runs-api.md](runs-api.md) | `POST/GET /v1/runs` |
| [plugin-export.md](plugin-export.md) | Agent Plugins 1.0.0 export |
| [plugin-registry.md](plugin-registry.md) | shared / private / community; dkify + API stores |
| [read-model.md](read-model.md) | `consumes` + readiness |
| [schedule.md](schedule.md) | Triggers, not an executor |
| [security.md](security.md) | Authority, secrets, cancel |

Machine-readable sketches: `../schemas/dk.catalog.v1.json`,
`../schemas/dk.pack.run.v1.json`. Runtime validation in dkify stays
hand-rolled; these JSON Schema files are the drift check target once
ported.
