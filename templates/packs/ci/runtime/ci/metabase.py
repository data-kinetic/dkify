"""Provision Metabase from the materialized CI snapshot — the sales-facing boards.

Idempotent, re-runnable after every `/ci-materialize`. Stdlib-only (urllib).

Flow: session (first run creates the admin + saves a generated password to `.env.local`; later
runs log in) → ensure the `CI` Postgres connection → ensure native-SQL cards → ensure the three
dashboards (Cliff Map, Call List, Company Rollups) + their layout.

Every card reads the *current LIVE snapshot* via `api.artifact_current` — the same DB-only view the
backend serves (`api/main.py`). That view joins `ci.current_snapshot` (the `is_live` pointer), so the
cards are automatically pinned to the live run and can NEVER show a fixture/selftest snapshot, exactly
like the API. The relational `ci.*` tables that materialize.py upserts (company / molecule / loe_event
/ market / target_score) only carry the spine; the rich dashboard fields (archetype, best_tier,
exposure, revenue-at-risk, BL service fit, buyer tier, propensity) live in the JSON artifacts, so the
cards source them from `api.artifact_current` with Postgres jsonb functions — identical to the API's
data source, hence parity.

Metabase + Postgres are machine-global shared services (managed by `dkify services`), not a per-pack
docker-compose. This module discovers the Metabase URL from the published services state
(`~/.dk/services/services.yaml`: `metabase_port` default 3300, host 127.0.0.1) and points Metabase's
`CI` connection at the SAME provisioned `<project>_ci` Postgres that `ci.db` resolves — rewriting the
host to the container's view (`host.docker.internal`) so the Metabase container can reach the host DB.
Admin identity is env/config-driven so the pack carries no hard-coded secrets.
"""
from __future__ import annotations

import json
import secrets
import string
import sys
import urllib.error
import urllib.request

from . import context, db

# ── identity ─────────────────────────────────────────────────────────────────
_SITE = "CI"
_CONN = "CI"


def _gen_password() -> str:
    """Metabase requires complexity (upper/lower/digit/special) + not-too-common."""
    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits, "!@#$%^&*-_+"]
    chars = [secrets.choice(p) for p in pools]
    chars += [secrets.choice(string.ascii_letters + string.digits) for _ in range(12)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _dash_cfg() -> dict:
    return context.config().get("dashboard", {}) or {}


def _admin_email() -> str:
    # Process env / .env.local wins; else config; else a neutral placeholder.
    return context.env("METABASE_ADMIN_EMAIL") or _dash_cfg().get("admin_email", "admin@example.com")


# ── HTTP ─────────────────────────────────────────────────────────────────────
def _base() -> str:
    """The machine-global Metabase URL from the published services state (NOT hard-coded). Falls back
    to the documented default (127.0.0.1:3300). `dashboard.url` in config overrides if set."""
    from dk_runtime.services import read_services_state

    url = _dash_cfg().get("url")
    if url:
        return url.rstrip("/")
    svc = read_services_state()
    host = svc.get("host", "127.0.0.1")
    port = int(svc.get("metabase_port", 3300))
    return f"http://{host}:{port}"


def _req(method: str, path: str, session: str | None = None, body=None, timeout: float = 30.0):
    url = _base() + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if session:
        req.add_header("X-Metabase-Session", session)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (localhost)
            raw = r.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode()[:400]
        raise RuntimeError(f"Metabase {method} {path} → {e.code}: {detail}") from e


def _items(resp):
    """GET list endpoints return either a list or {'data': [...]} depending on version/endpoint."""
    return resp.get("data", resp) if isinstance(resp, dict) else resp


def _find(items, key: str, val) -> int | None:
    for it in items or []:
        if it.get(key) == val:
            return it.get("id")
    return None


def reachable() -> bool:
    try:
        _req("GET", "/api/session/properties", timeout=4.0)
        return True
    except Exception:
        return False


# ── session (setup or login) ─────────────────────────────────────────────────
def _save_admin(email: str, password: str) -> None:
    # repo-root .env.local — the canonical secrets file the rest of the pack reads
    # (matches the dk-cli .env.local secrets convention; template is .env.example).
    f = context.ctx().repo_root / ".env.local"
    existing = f.read_text() if f.exists() else ""
    add = ""
    if "METABASE_ADMIN_EMAIL=" not in existing:
        add += f"\nMETABASE_ADMIN_EMAIL={email}"
    if "METABASE_ADMIN_PASSWORD=" not in existing:
        add += f"\nMETABASE_ADMIN_PASSWORD={password}"
    if add:
        with open(f, "a") as fh:
            fh.write(("" if existing.endswith("\n") or not existing else "\n") + add.lstrip("\n") + "\n")


def session() -> tuple[str, str | None]:
    """Return (session_token, generated_password_or_None)."""
    props = _req("GET", "/api/session/properties")
    email = _admin_email()
    if not props.get("has-user-setup"):
        token = props.get("setup-token")
        password = context.env("METABASE_ADMIN_PASSWORD") or _gen_password()
        resp = _req("POST", "/api/setup", body={
            "token": token,
            "user": {"first_name": "CI", "last_name": "Admin", "email": email,
                     "password": password, "site_name": _SITE},
            "prefs": {"site_name": _SITE, "allow_tracking": False},
            "database": None,
        })
        _save_admin(email, password)
        return resp["id"], password
    # already set up — log in with saved creds
    password = context.env("METABASE_ADMIN_PASSWORD")
    if not password:
        raise RuntimeError("Metabase is already set up but METABASE_ADMIN_PASSWORD is missing in .env.local. "
                           "Add it (or reset Metabase) and re-run.")
    return _req("POST", "/api/session", body={"username": email, "password": password})["id"], None


# ── database connection ──────────────────────────────────────────────────────
def ensure_database(sess: str) -> int:
    """Find-or-create the `CI` Postgres connection, pointed at the SAME provisioned `<project>_ci`
    Postgres `ci.db` resolves (services.yaml provisioned entry / CI_DB_* / DK_PG_* / config db:).
    The host is rewritten to `host.docker.internal` so the Metabase CONTAINER reaches the host DB;
    override with `dashboard.metabase_host`."""
    p = db.database()._pg_params()
    if not p:
        raise RuntimeError("No Postgres params resolved (CI_DB_* / DK_PG_* / services.yaml provisioned "
                           "`<project>/ci` / config db:). Provision the shared DB: `dkify services up && "
                           "dkify services provision`, then re-run after `/ci-materialize`.")
    dash = _dash_cfg()
    details = {
        "host": dash.get("metabase_host", "host.docker.internal"),
        "port": int(dash.get("metabase_port", p["port"])),
        "dbname": p["name"], "user": p["user"], "password": p.get("password") or "",
        "ssl": False,
    }
    existing = _find(_items(_req("GET", "/api/database", sess)), "name", _CONN)
    if existing:
        _req("PUT", f"/api/database/{existing}", sess, {"engine": "postgres", "name": _CONN, "details": details})
        return existing
    return _req("POST", "/api/database", sess,
                {"engine": "postgres", "name": _CONN, "details": details, "is_full_sync": True})["id"]


# ── cards ────────────────────────────────────────────────────────────────────
def ensure_card(sess: str, db_id: int, spec: dict, existing_cards) -> int:
    body = {
        "name": spec["name"],
        "dataset_query": {"type": "native", "native": {"query": spec["sql"]}, "database": db_id},
        "display": spec.get("display", "table"),
        "visualization_settings": spec.get("viz", {}),
    }
    cid = _find(existing_cards, "name", spec["name"])
    if cid:
        _req("PUT", f"/api/card/{cid}", sess, body)
        return cid
    return _req("POST", "/api/card", sess, body)["id"]


# ── dashboards ───────────────────────────────────────────────────────────────
def _layout(card_ids: list[int], specs: list[dict]):
    """Place cards left→right wrapping at the 24-col grid; stack rows by tallest in a row."""
    dashcards, col, row, row_h, neg = [], 0, 0, 0, -1
    for cid, spec in zip(card_ids, specs):
        w, h = spec.get("w", 8), spec.get("h", 5)
        if col + w > 24:
            col, row, row_h = 0, row + row_h, 0
        dashcards.append({"id": neg, "card_id": cid, "row": row, "col": col, "size_x": w, "size_y": h})
        col += w
        row_h = max(row_h, h)
        neg -= 1
    return dashcards


def ensure_dashboard(sess: str, name: str, card_ids: list[int], specs: list[dict]) -> int:
    did = _find(_items(_req("GET", "/api/dashboard", sess)), "name", name)
    if not did:
        did = _req("POST", "/api/dashboard", sess, {"name": name})["id"]
    _req("PUT", f"/api/dashboard/{did}", sess, {"dashcards": _layout(card_ids, specs)})
    return did


# ── card/dashboard definitions ───────────────────────────────────────────────
#
# Source = `api.artifact_current` (live-pinned, DB-only — same as api/main.py). The artifacts:
#   • targets.json  — a JSONB ARRAY of target rows. Per-row keys used:
#       target_id, company, ticker, molecule, brand, therapeutic_area, segment, archetype,
#       tier, composite, loe_months, market_usd_m, confidence{headline}, subscores{propensity}, rank
#   • companies.json — a JSONB ARRAY of company rows. Keys used:
#       company, ticker, archetype, best_tier, at_risk_molecules, revenue_at_risk_musd,
#       exposure, soonest_loe_months, rank
#   • bl_fit.json   — a JSONB OBJECT keyed by ticker → {ticker, tier, total, max, label}
#   • capability_match.json — a JSONB OBJECT keyed by target_id → {ticker, molecule, target_id,
#       matches:[{name, capability, buyer_tier, fit_score, status, use_case, ...}]}
#
# jsonb_array_elements unrolls the array artifacts; jsonb_each unrolls the object-keyed ones.

# Targets unrolled to a row-set (reused by Cliff Map + Call List).
_TARGETS = (
    "WITH t AS (SELECT jsonb_array_elements(body) AS r FROM api.artifact_current "
    "WHERE name = 'targets.json')"
)
# Companies unrolled to a row-set (Company Rollups).
_COMPANIES = (
    "WITH c AS (SELECT jsonb_array_elements(body) AS r FROM api.artifact_current "
    "WHERE name = 'companies.json')"
)


def _specs() -> dict:
    cliff = [
        # Scatter: months-to-LOE (x) × revenue-at-risk $M (y), grouped by therapeutic area.
        {"name": "Cliff map — months-to-LOE × revenue-at-risk", "w": 16, "h": 8, "display": "scatter",
         "viz": {"graph.dimensions": ["months_to_loe", "therapeutic_area"],
                 "graph.metrics": ["revenue_at_risk_musd"]},
         "sql": (f"{_TARGETS} "
                 "SELECT (r->>'loe_months')::int AS months_to_loe, "
                 "(r->>'market_usd_m')::numeric AS revenue_at_risk_musd, "
                 "COALESCE(r->>'therapeutic_area', r->>'segment') AS therapeutic_area, "
                 "r->>'molecule' AS molecule, r->>'company' AS company, r->>'archetype' AS archetype "
                 "FROM t WHERE r->>'loe_months' IS NOT NULL AND r->>'market_usd_m' IS NOT NULL")},
        # Cliff exposure by archetype (where the at-risk revenue concentrates).
        {"name": "Revenue-at-risk by archetype", "w": 8, "h": 8, "display": "row",
         "viz": {"graph.dimensions": ["archetype"], "graph.metrics": ["revenue_at_risk_musd"]},
         "sql": (f"{_TARGETS} "
                 "SELECT COALESCE(r->>'archetype','—') AS archetype, "
                 "round(sum((r->>'market_usd_m')::numeric), 1) AS revenue_at_risk_musd "
                 "FROM t WHERE r->>'market_usd_m' IS NOT NULL "
                 "GROUP BY 1 ORDER BY 2 DESC")},
        # The nearest cliffs — the soonest LOE events, biggest first.
        {"name": "Nearest cliffs", "w": 24, "h": 7, "display": "table",
         "sql": (f"{_TARGETS} "
                 "SELECT r->>'molecule' AS molecule, r->>'company' AS company, r->>'ticker' AS ticker, "
                 "COALESCE(r->>'therapeutic_area', r->>'segment') AS therapeutic_area, "
                 "r->>'archetype' AS archetype, (r->>'loe_months')::int AS months_to_loe, "
                 "round((r->>'market_usd_m')::numeric, 1) AS revenue_at_risk_musd, r->>'tier' AS tier "
                 "FROM t WHERE r->>'loe_months' IS NOT NULL "
                 "ORDER BY (r->>'loe_months')::int ASC, (r->>'market_usd_m')::numeric DESC NULLS LAST "
                 "LIMIT 50")},
    ]
    call_list = [
        # The ranked target worklist: target, company, headline score, propensity, months-to-LOE,
        # top-3 BL services (from capability_match.json), recommended buyer tier (top match's tier).
        {"name": "Call list — ranked target universe", "w": 24, "h": 12, "display": "table",
         "sql": (f"{_TARGETS}, "
                 "cm AS (SELECT key AS target_id, value AS m FROM api.artifact_current, "
                 "jsonb_each(body) WHERE name = 'capability_match.json'), "
                 "svc AS (SELECT cm.target_id, "
                 "string_agg(mt->>'name', ', ' ORDER BY (mt->>'fit_score')::numeric DESC) "
                 "FILTER (WHERE mt_rn <= 3) AS top_services, "
                 "(array_agg(mt->>'buyer_tier' ORDER BY (mt->>'fit_score')::numeric DESC))[1] AS buyer_tier "
                 "FROM cm, LATERAL ("
                 "SELECT mt, row_number() OVER (ORDER BY (mt->>'fit_score')::numeric DESC) AS mt_rn "
                 "FROM jsonb_array_elements(cm.m->'matches') AS mt) s "
                 "GROUP BY cm.target_id) "
                 "SELECT (t.r->>'rank')::int AS rank, t.r->>'molecule' AS target, t.r->>'company' AS company, "
                 "t.r->>'ticker' AS ticker, (t.r->'confidence'->>'headline')::int AS headline_score, "
                 "(t.r->'subscores'->>'propensity')::int AS propensity, "
                 "(t.r->>'loe_months')::int AS months_to_loe, t.r->>'tier' AS tier, "
                 "svc.top_services AS top_3_bl_services, svc.buyer_tier AS recommended_buyer_tier "
                 "FROM t LEFT JOIN svc ON svc.target_id = t.r->>'target_id' "
                 "ORDER BY (t.r->>'rank')::int ASC NULLS LAST")},
        # Pipeline shape: count of targets per tier (worklist sizing).
        {"name": "Targets by tier", "w": 12, "h": 5, "display": "bar",
         "viz": {"graph.dimensions": ["tier"], "graph.metrics": ["targets"]},
         "sql": (f"{_TARGETS} "
                 "SELECT r->>'tier' AS tier, count(*) AS targets FROM t "
                 "GROUP BY 1 ORDER BY 1")},
        # Worklist urgency: how many at-risk targets fall in each LOE window.
        {"name": "Targets by LOE window", "w": 12, "h": 5, "display": "bar",
         "viz": {"graph.dimensions": ["loe_window"], "graph.metrics": ["targets"]},
         "sql": (f"{_TARGETS} "
                 "SELECT CASE WHEN (r->>'loe_months')::int <= 12 THEN '0-12 mo' "
                 "WHEN (r->>'loe_months')::int <= 24 THEN '12-24 mo' "
                 "WHEN (r->>'loe_months')::int <= 36 THEN '24-36 mo' ELSE '36+ mo' END AS loe_window, "
                 "count(*) AS targets FROM t WHERE r->>'loe_months' IS NOT NULL "
                 "GROUP BY 1 ORDER BY 1")},
    ]
    rollups = [
        # Per-company aggregates: archetype, cliff exposure, total revenue-at-risk, BL fit score.
        {"name": "Company rollups", "w": 24, "h": 11, "display": "table",
         "sql": (f"{_COMPANIES}, "
                 "bl AS (SELECT key AS ticker, value AS b FROM api.artifact_current, "
                 "jsonb_each(body) WHERE name = 'bl_fit.json') "
                 "SELECT (c.r->>'rank')::int AS rank, c.r->>'company' AS company, c.r->>'ticker' AS ticker, "
                 "c.r->>'archetype' AS archetype, c.r->>'best_tier' AS best_tier, "
                 "(c.r->>'at_risk_molecules')::int AS at_risk_molecules, "
                 "round((c.r->>'revenue_at_risk_musd')::numeric, 1) AS revenue_at_risk_musd, "
                 "(c.r->>'exposure')::int AS exposure, "
                 "(c.r->>'soonest_loe_months')::int AS soonest_loe_months, "
                 "(bl.b->>'total')::int AS bl_fit_score, bl.b->>'tier' AS bl_fit_tier "
                 "FROM c LEFT JOIN bl ON bl.ticker = c.r->>'ticker' "
                 "ORDER BY (c.r->>'exposure')::int DESC NULLS LAST")},
        # Where the portfolio cliff exposure concentrates by archetype.
        {"name": "Revenue-at-risk by company archetype", "w": 12, "h": 6, "display": "row",
         "viz": {"graph.dimensions": ["archetype"], "graph.metrics": ["revenue_at_risk_musd"]},
         "sql": (f"{_COMPANIES} "
                 "SELECT COALESCE(r->>'archetype','—') AS archetype, "
                 "round(sum((r->>'revenue_at_risk_musd')::numeric), 1) AS revenue_at_risk_musd "
                 "FROM c GROUP BY 1 ORDER BY 2 DESC")},
        # Companies ranked by raw cliff exposure (# at-risk molecules).
        {"name": "Cliff exposure — top companies", "w": 12, "h": 6, "display": "bar",
         "viz": {"graph.dimensions": ["company"], "graph.metrics": ["at_risk_molecules"]},
         "sql": (f"{_COMPANIES} "
                 "SELECT r->>'company' AS company, (r->>'at_risk_molecules')::int AS at_risk_molecules "
                 "FROM c ORDER BY (r->>'at_risk_molecules')::int DESC NULLS LAST LIMIT 20")},
    ]
    return {"CI — Cliff Map": cliff, "CI — Call List": call_list, "CI — Company Rollups": rollups}


# ── orchestration ────────────────────────────────────────────────────────────
def provision() -> dict:
    sess, generated_pw = session()
    db_id = ensure_database(sess)
    existing_cards = _items(_req("GET", "/api/card", sess))
    out = {"base": _base(), "generated_password": generated_pw, "dashboards": []}
    for name, specs in _specs().items():
        card_ids = []
        for spec in specs:
            try:
                card_ids.append(ensure_card(sess, db_id, spec, existing_cards))
            except RuntimeError as e:
                card_ids.append(None)
                out.setdefault("errors", []).append(f"{name} / {spec['name']}: {e}")
        pairs = [(c, s) for c, s in zip(card_ids, specs) if c]
        did = ensure_dashboard(sess, name, [c for c, _ in pairs], [s for _, s in pairs])
        out["dashboards"].append({"name": name, "id": did, "cards": len(pairs),
                                  "url": f"{_base()}/dashboard/{did}"})
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help", "help"):
        print("ci dashboard — provision Metabase boards (Cliff Map, Call List, Company Rollups) from "
              "the live snapshot. Re-runnable after `/ci-materialize`.")
        return 0

    if not reachable():
        print(f"ci dashboard: Metabase is not reachable at {_base()}.")
        print("  Bring up the machine-global Metabase:  dkify services metabase")
        print("  (its URL/port come from ~/.dk/services/services.yaml). Then re-run `ci dashboard`.")
        return 1

    if not db.dsn():
        print("ci dashboard: no Postgres resolved (CI_DB_* / DK_PG_* / services.yaml provisioned "
              "`<project>/ci` / config db:).")
        print("  Provision the shared DB:  dkify services up && dkify services provision")
        print("  Then materialize a live snapshot (`/ci-materialize`) and re-run.")
        return 1

    try:
        res = provision()
    except RuntimeError as e:
        print(f"ci dashboard: {e}")
        return 1

    if res.get("generated_password"):
        print("  Metabase admin created — password saved to .env.local")
        print(f"  (METABASE_ADMIN_PASSWORD={res['generated_password']})")
    for d in res["dashboards"]:
        print(f"  Dashboard '{d['name']}': {d['cards']} cards → {d['url']}")
    for e in res.get("errors", []):
        print(f"  ⚠ {e}")
    print(f"  Open {res['base']}")
    return 0 if not res.get("errors") else 1


if __name__ == "__main__":
    raise SystemExit(main())
