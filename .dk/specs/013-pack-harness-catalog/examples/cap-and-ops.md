# Example: `cap` and `ops` — the lightweight poles

The catalog is wrong if it only works for `ci`. These two packs have
no Postgres and almost no network. They are the cheap conformance
pair.

---

## `cap` — pure arithmetic

| Trait | Value |
|---|---|
| Services | none |
| Env | none |
| Consumes | `cf` (soft) |
| Runtime | `python -m cap` |
| State | `scenarios/*.json` |

Commands:

| Command | kind | schedule | consumes_required |
|---|---|---|---|
| `cap.setup` | setup | manual | no |
| `cap.scenarios` | deterministic | manual | no |
| `cap.run` | deterministic | manual | **no** |
| `cap.reconcile` | deterministic | manual | no in v1 (degrades) |

**Conformance use:** `POST /v1/runs` `cap.run baseline` must finish
`done` on a laptop with no Docker. If the catalog server requires
Postgres to exist, the pattern failed.

`cap.reconcile` without `cf` still runs and says what it cannot
verify — same as bootstrap. The API must not 412 that command unless
the command addendum later sets `consumes_required: true`.

No `read_model` until something consumes cap. Do not invent a fake
one.

---

## `ops` — curated CSV → facts

| Trait | Value |
|---|---|
| Services | none |
| Env | none |
| Consumes | none |
| Runtime | `python -m ops` |
| State | committed `ledgers/*.csv` |

`ops.facts` is the export job other packs will eventually read.

```yaml
read_model:
  kind: facts
  readiness: ops.facts
  snapshot: any
  paths:
    - .dk/packs/ops/facts.json
```

**Conformance use:** schedule `ops.facts` and a manual
`POST /v1/runs` `ops.facts` must be the same executor (SC-006).

Scope discipline from bootstrap: not board, not equity (`cap`), not
money (`cf`). The catalog `domain: records` is a label, not a
permission system — authors still keep the boundary in principles.

---

## Why these two plus `ci`

| Pack | Proves |
|---|---|
| `cap` | runnable with zero shared services |
| `ops` | export / facts / schedule identity |
| `ci` | shared DB, resume, agentic vs deterministic, HTTP read model |

If those three pass SC-001…SC-006, `gtm` / `pitch` / `cf` are
addendum-filling, not platform work.
