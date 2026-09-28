"""materialize.py — project the pinned harness snapshot into Postgres (B023).

Reads the file artifacts (the canonical provenance) and upserts the read model the
dashboard/BI/CRM consume. Idempotent ([IDMPT]): re-running yields the same rows.
Requires DATABASE_URL; a no-op (with a clear message) if psycopg/DB are absent.

  python3 .ci/bin/materialize.py        # after `run.py all`
"""
from __future__ import annotations
import hashlib
import json
import os
import sys

from . import ci_lib as L
from . import stages

# A run with fewer than this many targets is a fixture / selftest run — stored as its OWN snapshot
# (is_live=false) so it can NEVER become the snapshot the API serves. This is what guarantees a
# selftest can't overwrite the live dashboard (the regression that motivated this).
LIVE_MIN_TARGETS = 20


def _freshness(cfg, as_of):
    """Snapshot PROVENANCE: the as_of the cliff countdown is measured from, the wall-clock at materialize,
    and each enrichment pin's retrieved_at (file mtime) + age. Projected as an artifact so the API/dashboard
    can SHOW how fresh a snapshot's inputs are — a 3-month-old pin or a stale as_of can't masquerade as live.
    Pure filesystem read; never fails the run (provenance, not a correctness gate)."""
    import datetime
    today = datetime.date.today()
    enr = L.ROOT / "run" / "enrichment"
    pins = {}
    if enr.exists():
        for p in sorted(enr.glob("*.json")):
            try:
                mt = datetime.date.fromtimestamp(p.stat().st_mtime)
                pins[p.name] = {"retrieved_at": mt.isoformat(), "age_days": (today - mt).days}
            except Exception:
                pass
    try:
        as_of_age = (today - datetime.date.fromisoformat(as_of + "-01")).days
    except Exception:
        as_of_age = None
    stale = sorted([k for k, v in pins.items() if v["age_days"] > 90])
    return {"as_of": as_of, "materialized_at": today.isoformat(),
            "as_of_age_days": as_of_age, "stale_threshold_days": 90,
            "stale_pins": stale, "pins": pins,
            "note": ("as_of is the date 'months to LOE' is measured from; re-run discovery + enrichment to "
                     "refresh pins older than the threshold before relying on a months countdown")}


def _artifact_rows(ao):
    """Every analysis artifact as (name, parsed-body) — *.json, *.jsonl (→ array), kb-chunks/*.json."""
    rows = {}
    for p in sorted(ao.glob("*.json")):
        try:
            rows[p.name] = json.loads(p.read_text())
        except Exception:
            pass
    for p in sorted(ao.glob("*.jsonl")):
        try:
            rows[p.name] = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
        except Exception:
            pass
    kb = ao / "kb-chunks"
    if kb.exists():
        for p in sorted(kb.glob("*.json")):
            try:
                rows[f"kb-chunks/{p.name}"] = json.loads(p.read_text())
            except Exception:
                pass
    return rows


def materialize_artifacts(conn, ao, cfg, draft: bool = False) -> tuple[str, bool, int]:
    """Project the WHOLE analysis dir into the append-only artifact store. Idempotent per run_id
    (same data → same snapshot, refreshed); a different universe → a NEW snapshot. Live and fixture
    runs get DIFFERENT run_ids, so they live in separate immutable snapshots and never clobber.

    `draft=True` (the add-target path) writes the snapshot with is_live=false even though it has a live-size
    universe, so it lands as a DRAFT awaiting `promote()` after the target gate passes — the human/auto review
    gate. The default (draft=False) keeps the existing run.py/ci-materialize behaviour."""
    targets = L.read_json(ao / "targets.json") if (ao / "targets.json").exists() else []
    n = len(targets)
    snap = cfg.get("project", {}).get("snapshot", "v1")
    h = hashlib.sha1(json.dumps(targets, sort_keys=True).encode()).hexdigest()[:10]
    is_live = (n >= LIVE_MIN_TARGETS) and not draft
    # Stamp the run's as_of (the date the cliff countdown is measured from) INTO the snapshot identity, so a
    # June snapshot is distinguishable from a September one and you can answer "what did we believe on date X".
    # The content hash already varies with as_of (loe_months depend on it); the explicit date makes it legible.
    as_of = L.as_of(cfg)
    run_id = f"{snap}-{as_of}-{'live' if is_live else 'fixture'}-{n}-{h}"
    label = f"{snap} · as_of {as_of}"
    rows = _artifact_rows(ao)
    rows["_freshness.json"] = _freshness(cfg, as_of)         # provenance: as_of + per-pin retrieved_at + staleness
    # also project the platform CONFIG so the API is 100% DB-served (capabilities manifest + weights)
    try:
        caps = L.load_capabilities()
        rows["capabilities.json"] = caps
        doms = (cfg.get("scoring") or {}).get("domains")
        rows["weights.json"] = ({d["id"]: (d.get("max", 250) if d.get("enabled", True) else 0) for d in doms}
                                if doms else cfg.get("weights", {}))
    except Exception:
        pass
    with conn.cursor() as cur:
        cur.execute(
            "insert into ci.snapshot (run_id, universe_size, is_live, label) values (%s,%s,%s,%s) "
            "on conflict (run_id) do update set created_at=now() returning id",
            (run_id, n, is_live, label))
        sid = cur.fetchone()[0]
        cur.execute("delete from ci.artifact where snapshot_id=%s", (sid,))   # refresh THIS snapshot only
        for name, body in rows.items():
            cur.execute("insert into ci.artifact (snapshot_id, name, body) values (%s,%s,%s)",
                        (sid, name, json.dumps(body)))
    conn.commit()
    return run_id, is_live, len(rows)


def _dsn():
    """Resolve THIS project's database DSN. The shared secret store's DATABASE_URL may point at an
    unrelated database (e.g. dk_data on :5433), which silently mis-targets/aborts host-side materialize.
    Order: explicit CI_DATABASE_URL → a DATABASE_URL that actually names the `ci` database (the
    in-container @db:5432/ci) → the shared provisioned DB (dk_runtime resolution via ci.db.dsn) →
    the compose project DB on the published host port, password from .env."""
    if os.environ.get("CI_DATABASE_URL"):
        return os.environ["CI_DATABASE_URL"]
    env = os.environ.get("DATABASE_URL")
    if env and env.rstrip("/").rsplit("/", 1)[-1].split("?")[0] == "ci":
        return env                                           # correct project DB (e.g. in-container @db:5432/ci)
    try:                                                     # shared provisioned DB (services.yaml / CI_DB_* / config)
        from . import db as _db
        d = _db.dsn()
        if d:
            return d
    except Exception:
        pass
    envf = L.PROJECT / ".env"                                # host run: build the compose DB DSN from .env
    if envf.exists():
        for line in envf.read_text().splitlines():
            if line.startswith("POSTGRES_PASSWORD="):
                return f"postgresql://ci:{line.split('=', 1)[1].strip()}@127.0.0.1:5432/ci"
    return env                                               # last resort (may be None)


# ── snapshot live-pointer lifecycle (feature 011: draft → promote) ───────────
def promote(dsn: str, run_id: str) -> bool:
    """Make `run_id` the ONE live snapshot transactionally: set is_live for the match and clear all others in a
    single UPDATE (so the 'exactly one is_live' invariant can never be transiently violated). Returns True iff
    the run_id exists. [IDMPT]: promoting the already-live snapshot is a no-op net change."""
    import psycopg
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("update ci.snapshot set is_live = (run_id = %s)", (run_id,))
        cur.execute("select count(*) from ci.snapshot where run_id=%s", (run_id,))
        ok = cur.fetchone()[0] == 1
        conn.commit()
    return ok


def live_run_id(dsn: str) -> str | None:
    """The current live snapshot's run_id (None if none)."""
    import psycopg
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("select run_id from ci.snapshot where is_live order by created_at desc limit 1")
        row = cur.fetchone()
    return row[0] if row else None


def count_live(dsn: str) -> int:
    """How many snapshots are flagged live — the invariant the target gate asserts (must be exactly 1)."""
    import psycopg
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from ci.snapshot where is_live")
        return cur.fetchone()[0]


def _materialize(draft: bool = False) -> tuple[int, str | None]:
    """Project the analysis dir into Postgres. Returns (rc, run_id). `draft=True` lands the snapshot as a
    non-live DRAFT (add-target path) so the orchestrator can gate it then `promote()`. run_id is None when
    there is no DB/DSN (a clean no-op)."""
    dsn = _dsn()
    if not dsn:
        print("materialize: no project DSN (CI_DATABASE_URL / DATABASE_URL=…/ci / .env) — skipping.")
        return 0, None
    try:
        import psycopg
    except Exception:
        print("materialize: psycopg not installed — run inside the harness container.")
        return 0, None

    cfg = L.load_config()
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    targets = L.read_json(ao / "targets.json")
    details = L.read_json(ao / "scoring_details.json")          # keyed by target_id (NOT ticker)
    comps = {r["target_id"]: r["competitors"] for r in L.read_jsonl(ao / "competitors.jsonl")}
    uni = {stages._tid(m): m for m in stages.load_universe(cfg)}  # keyed by target_id — avoid multi-molecule collision

    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        for t in targets:
            m = uni[t["target_id"]]
            cur.execute(
                "insert into ci.company (ticker, name, hq_country) values (%s,%s,%s) "
                "on conflict (ticker) do update set name=excluded.name, hq_country=excluded.hq_country "
                "returning id", (t["ticker"], t["company"], t["hq_country"]))
            cid = cur.fetchone()[0]
            cur.execute(
                "insert into ci.molecule (company_id, inn, brand, therapeutic_area) values (%s,%s,%s,%s) "
                "on conflict (company_id, inn) do update set brand=excluded.brand returning id",
                (cid, t["molecule"], t["brand"], t["therapeutic_area"]))
            mid = cur.fetchone()[0]
            cur.execute("delete from ci.loe_event where molecule_id=%s", (mid,))
            cur.execute("insert into ci.loe_event (molecule_id, months_to_loe, basis, source, label) "
                        "values (%s,%s,'patent',%s,'CONFIRMED')",
                        (mid, t["loe_months"], m["loe_source"]))
            cur.execute("delete from ci.market where molecule_id=%s and kind='revenue_at_risk'", (mid,))
            if t.get("market_usd_m"):                              # GAP-safe: only a cited revenue gets a row
                acc = (m.get("filing") or {}).get("accession", "GAP")
                cur.execute("insert into ci.market (molecule_id, kind, value_usd_m, basis, source, confidence, label) "
                            "values (%s,'revenue_at_risk',%s,'net;ww;USD',%s,%s,'CONFIRMED')",
                            (mid, t["market_usd_m"], acc, t["confidence"]["headline"]))
            cur.execute("delete from ci.competitor where molecule_id=%s", (mid,))
            for c in comps.get(t["target_id"], []):
                cur.execute("insert into ci.competitor (molecule_id, comp_molecule, sponsor, phase, threat, source) "
                            "values (%s,%s,%s,%s,%s,%s)",
                            (mid, c.get("comp_molecule") or c.get("molecule"), c.get("sponsor"),
                             c.get("phase"), c.get("threat"), c.get("source")))
            s = t["subscores"]
            cur.execute(
                "insert into ci.target_score (molecule_id, snapshot, composite, tier, timing, market, competition, propensity, confidence) "
                "values (%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (molecule_id, snapshot) do update set "
                "composite=excluded.composite, tier=excluded.tier, timing=excluded.timing, market=excluded.market, "
                "competition=excluded.competition, propensity=excluded.propensity, confidence=excluded.confidence returning id",
                (mid, t["snapshot"], t["composite"], t["tier"], s["timing"], s["market"],
                 s["competition"], s["propensity"], t["confidence"]["headline"]))
            tsid = cur.fetchone()[0]
            cur.execute("delete from ci.score_factor where target_score_id=%s", (tsid,))
            for fct in details.get(t["target_id"], []):           # FIX: details keyed by target_id, not ticker
                cur.execute(
                    "insert into ci.score_factor (target_score_id, domain, raw_value, points, max_points, confidence, source, metric_id) "
                    "values (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (tsid, fct["domain"], fct["raw"], fct["points"], fct["max"],
                     fct["confidence"], fct["source"], fct["metric_id"]))
        conn.commit()
        cur.execute("select count(*) from ci.target_score")
        n = cur.fetchone()[0]
    # the DURABLE store the API serves: the whole analysis dir as an append-only, versioned snapshot
    with psycopg.connect(dsn) as conn:
        run_id, is_live, n_art = materialize_artifacts(conn, ao, cfg, draft=draft)
    print(f"materialize: upserted {len(targets)} targets ({n} target_score rows) + "
          f"{n_art} artifacts into snapshot '{run_id}' (is_live={is_live}{', DRAFT' if draft else ''}).")
    return 0, run_id


def main() -> int:
    """CLI: default materialize (live, existing behaviour) · --draft materialize as a non-live draft (prints the
    run_id to promote) · --promote <run_id> flip a draft live · --live print the current live run_id."""
    argv = sys.argv[1:]
    if argv and argv[0] == "--promote":
        if len(argv) < 2:
            print("usage: materialize.py --promote <run_id>")
            return 2
        dsn = _dsn()
        if not dsn:
            print("materialize --promote: no project DSN.")
            return 1
        ok = promote(dsn, argv[1])
        print(f"materialize --promote: {argv[1]} → live ({'ok' if ok else 'NOT FOUND'}); live snapshots now = {count_live(dsn)}.")
        return 0 if ok else 1
    if argv and argv[0] == "--live":
        dsn = _dsn()
        print(live_run_id(dsn) if dsn else "(no DSN)")
        return 0
    draft = bool(argv and argv[0] == "--draft")
    rc, run_id = _materialize(draft=draft)
    if draft and run_id:
        print(f"materialize --draft: built DRAFT snapshot '{run_id}' (not live). Promote with "
              f"`materialize.py --promote {run_id}` after the target gate passes.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
