# Contract: Read model and `consumes`

Cross-pack data has one legal path. Everything else is a defect.

---

## Rules

1. Pack A may read pack B only if `A.requires.consumes` contains `B`.
2. Pack B must declare `read_model`.
3. The consumer reads only `read_model.paths` or `read_model.http`.
4. The consumer must not `SELECT` from B’s database, import B’s
   private modules, or parse B’s `data/run/state.json`.
5. `POST /v1/runs` for A checks B is installed and `read_model`
   readiness (last successful run of `read_model.readiness`, or the
   readiness artifact exists and is current per pack rules).
6. `snapshot: live` means draft/fixture snapshots are not consumable.

---

## Declared graph (target, after FR-016)

```
connectors  (transport; not a data consume)

cf ──────► cap          (reconcile; cap still runs without cf)
ci ──────► gtm          (universe via HTTP/artifacts)
gtm ─────► pitch        (facts.json)
ops ──facts──► (future consumers)
```

Today `gtm→ci` is an undeclared connector. That is the first
improvement the catalog must not freeze.

---

## Readiness

| Pack | `readiness` command | Ready when |
|---|---|---|
| `ci` | `ci.materialize` | a live snapshot exists (not fixture-clobber) |
| `gtm` | `gtm.validate` | `.dk-gtm/facts.json` present and validate passed |
| `ops` | `ops.facts` | `facts.json` present |
| `cf` | `cf.validate` | local store has a completed sync (cap degrades if missing) |

`cap` consuming `cf` is **soft**: `cap.run` works without `cf`;
`cap.reconcile` reports what it cannot verify. The run API does **not**
412 `cap.run` when `cf` is missing. It **does** 412 `cap.reconcile`
if the command addendum later marks consume as required; v1 keeps
today’s degrade-in-command behavior and documents it on the catalog
command as `consumes_required: false`.

Add optional command field if needed:

```yaml
consumes_required: true | false   # default true when pack-level consumes is set
```

Only `cap.reconcile` / `cap.run` need the false default. Put it on
the command addendum when implementing FR-008 so we do not special-case
slug strings in the server.

---

## HTTP read model (`ci`)

The existing connector expects:

| Path | Body |
|---|---|
| `GET /companies?limit=` | list |
| `GET /targets?limit=` | list |
| `GET /buyers` | object |

Provenance: the connector already returns `source: "api …" | "artifacts …"`.
Consumers must keep that honesty (see `gtm.targets`).

v1 of the **catalog** does not require dkify to serve those HTTP
paths. It requires them to be **named**. Serving can remain the pack
runtime (`ci serve` is mentioned in `__main__.py` but not implemented
as a first-class command). Improvement: add `ci.serve` as `kind: serve`
or document the artifact fallback as sufficient for consume readiness.

Readiness for `gtm.targets` in v1: artifacts exist **or** HTTP
answers. Do not require a long-running `ci` server.

---

## Facts files (`gtm`, `ops`)

JSON object, pack-defined schema. The catalog does not validate the
domain schema. It validates presence after `readiness`.

`pitch` already documents `.dk-gtm/facts.json`. Do not rename it in
this feature.

---

## Enforcement points

| Layer | What it does |
|---|---|
| `validate.py` | shipped template: consumee must have `read_model` |
| `doctor` | installed history: warning |
| `POST /v1/runs` | 412 `consumes_missing` / `read_model_unready` |
| pack runtime | domain checks (cited-or-GAP, reconcile) |

The API does not re-implement cited-or-GAP. It only checks the
contract envelope.
