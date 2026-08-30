"""Provision Metabase from the published GTM tables — investor + ops dashboards.

Idempotent, re-runnable after every `gtm publish`. Stdlib-only (urllib).

Flow: session (first run creates the admin + saves a generated password to .env.local; later runs log in)
→ ensure the GTM Postgres connection → ensure native-SQL cards → ensure the two dashboards + layout.
Every card pins to the newest run via `WHERE run_date = (SELECT max(run_date) FROM <table>)`, so the
dashboards always reflect the latest publish.

Metabase + Postgres are now machine-global services (managed by `dkify services`), not a per-harness
docker-compose. This module talks to whatever Metabase URL + DB connection the config/services resolve to.
Identity (admin email, site name, dashboard titles) is config/env-driven so the pack carries no
company-specific values; see `dashboard:` and `db:` in config.yaml.
"""
from __future__ import annotations

import json
import secrets
import string
import urllib.error
import urllib.request

from ._ctx import config, env, repo_root


def _gen_password() -> str:
    """Metabase requires complexity (upper/lower/digit/special) + not-too-common."""
    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits, "!@#$%^&*-_+"]
    chars = [secrets.choice(p) for p in pools]
    chars += [secrets.choice(string.ascii_letters + string.digits) for _ in range(12)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _site_name() -> str:
    return config().get("dashboard", {}).get("site_name", "GTM")


def _admin_email() -> str:
    # Process env / .env.local wins; else config; else a neutral placeholder.
    return env("METABASE_ADMIN_EMAIL") or config().get("dashboard", {}).get("admin_email", "admin@example.com")


# ── HTTP ─────────────────────────────────────────────────────────────────────
def _base() -> str:
    return config().get("dashboard", {}).get("url", "http://localhost:3000").rstrip("/")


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


# ── session (setup or login) ─────────────────────────────────────────────────
def _save_admin(email: str, password: str) -> None:
    f = repo_root() / ".env.local"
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
    site = _site_name()
    if not props.get("has-user-setup"):
        token = props.get("setup-token")
        password = env("METABASE_ADMIN_PASSWORD") or _gen_password()
        resp = _req("POST", "/api/setup", body={
            "token": token,
            "user": {"first_name": "GTM", "last_name": "Admin", "email": email,
                     "password": password, "site_name": site},
            "prefs": {"site_name": site, "allow_tracking": False},
            "database": None,
        })
        _save_admin(email, password)
        return resp["id"], password
    # already set up — log in with saved creds
    password = env("METABASE_ADMIN_PASSWORD")
    if not password:
        raise RuntimeError("Metabase is already set up but METABASE_ADMIN_PASSWORD is missing in .env.local. "
                           "Add it (or reset Metabase) and re-run.")
    return _req("POST", "/api/session", body={"username": email, "password": password})["id"], None


# ── database connection ──────────────────────────────────────────────────────
def ensure_database(sess: str) -> int:
    db = config().get("db", {})
    # Metabase reaches the central Postgres. Host/port default to the machine-global service; override
    # via `db.metabase_host`/`db.metabase_port` (and creds via the password env) in config.
    existing = _find(_items(_req("GET", "/api/database", sess)), "name", "GTM")
    details = {
        "host": db.get("metabase_host", "host.docker.internal"),
        "port": int(db.get("metabase_port", 5432)),
        "dbname": db.get("name", "gtm"), "user": db.get("user", "gtm"),
        "password": env(db.get("password_env", "GTM_DB_PASSWORD"), ""),
        "ssl": False,
    }
    if existing:
        _req("PUT", f"/api/database/{existing}", sess, {"engine": "postgres", "name": "GTM", "details": details})
        return existing
    return _req("POST", "/api/database", sess,
                {"engine": "postgres", "name": "GTM", "details": details, "is_full_sync": True})["id"]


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
def _latest(table: str) -> str:
    return f"(SELECT max(run_date) FROM {table})"


def _specs() -> dict:
    f, ue, tu, ro, fr, sc, am, uf, ps = (
        "forecast", "unit_economics", "target_universe", "round_options",
        "forecast_ramp", "scenarios", "arr_model", "use_of_funds", "pipeline_snapshot")
    scal = {"w": 4, "h": 3, "display": "scalar"}
    investor = [
        {"name": "Confirmed ARR (today)", **scal,
         "sql": f"SELECT confirmed_base_usd FROM {f} WHERE run_date={_latest(f)}"},
        {"name": "Base M24 ARR", **scal,
         "sql": f"SELECT m24_realistic_arr FROM {f} WHERE run_date={_latest(f)}"},
        {"name": "Win rate %", **scal,
         "sql": f"SELECT round((win_rate*100)::numeric,1) FROM {f} WHERE run_date={_latest(f)}"},
        {"name": "Blended gross margin %", **scal,
         "sql": f"SELECT round((gross_margin_blended*100)::numeric,1) FROM {ue} WHERE run_date={_latest(ue)}"},
        {"name": "LTV : CAC", **scal,
         "sql": f"SELECT ltv_cac_ratio FROM {ue} WHERE run_date={_latest(ue)}"},
        {"name": "Addressable accounts", **scal,
         "sql": f"SELECT count(*) FROM {tu} WHERE run_date={_latest(tu)} AND best_tier IN ('A','B')"},
        {"name": "Addressable revenue ($M)", "w": 4, "h": 3, "display": "scalar",
         "sql": f"SELECT sum(revenue_est_musd) FROM {tu} WHERE run_date={_latest(tu)} AND best_tier IN ('A','B')"},
        {"name": "ARR ramp — Base case ($)", "w": 12, "h": 6, "display": "line",
         "viz": {"graph.dimensions": ["quarter"], "graph.metrics": ["base", "partner", "fde", "total"]},
         "sql": f"SELECT quarter, base, partner, fde, total FROM {fr} WHERE run_date={_latest(fr)} ORDER BY quarter"},
        {"name": "Scenario ladder — M24 ARR", "w": 12, "h": 6, "display": "bar",
         "viz": {"graph.dimensions": ["label"], "graph.metrics": ["total_arr"]},
         "sql": f"SELECT label, total_arr FROM {sc} WHERE run_date={_latest(sc)} ORDER BY total_arr"},
        {"name": "Motion mix at M24", "w": 8, "h": 6, "display": "bar",
         "viz": {"graph.dimensions": ["motion"], "graph.metrics": ["arr"]},
         "sql": (f"WITH r AS (SELECT * FROM {fr} WHERE run_date={_latest(fr)} ORDER BY quarter DESC LIMIT 1) "
                 "SELECT 'Base' AS motion, base AS arr FROM r "
                 "UNION ALL SELECT 'Partner', partner FROM r UNION ALL SELECT 'Key accounts', fde FROM r")},
        {"name": "Round options", "w": 16, "h": 6, "display": "table",
         "sql": (f"SELECT label, raise_usd, post_money_usd, dilution_pct, founder_pct_after, "
                 f"ntm_multiple, m24_multiple, funds_scenario FROM {ro} WHERE run_date={_latest(ro)} ORDER BY raise_usd")},
        {"name": "Unit economics", "w": 24, "h": 4, "display": "table",
         "sql": f"SELECT * FROM {ue} WHERE run_date={_latest(ue)}"},
    ]
    ops = [
        {"name": "Target-account worklist", "w": 14, "h": 8, "display": "table",
         "sql": (f"SELECT company, ticker, best_tier, exposure, at_risk_molecules, archetype "
                 f"FROM {tu} WHERE run_date={_latest(tu)} ORDER BY exposure DESC")},
        {"name": "Accounts by tier", "w": 10, "h": 4, "display": "bar",
         "viz": {"graph.dimensions": ["best_tier"], "graph.metrics": ["accounts"]},
         "sql": (f"SELECT best_tier, count(*) AS accounts FROM {tu} WHERE run_date={_latest(tu)} "
                 "GROUP BY best_tier ORDER BY best_tier")},
        {"name": "Accounts by archetype", "w": 10, "h": 4, "display": "row",
         "viz": {"graph.dimensions": ["archetype"], "graph.metrics": ["accounts"]},
         "sql": (f"SELECT archetype, count(*) AS accounts FROM {tu} WHERE run_date={_latest(tu)} "
                 "GROUP BY archetype ORDER BY accounts DESC")},
        {"name": "ARR ramp by scenario", "w": 12, "h": 6, "display": "line",
         "viz": {"graph.dimensions": ["quarter", "scenario"], "graph.metrics": ["arr"]},
         "sql": f"SELECT quarter, scenario, arr FROM {am} WHERE run_date={_latest(am)} ORDER BY quarter"},
        {"name": "Scenario headcount plan", "w": 12, "h": 5, "display": "table",
         "sql": (f"SELECT label, fde_headcount, key_accounts, molecules_per_account, partners, total_arr "
                 f"FROM {sc} WHERE run_date={_latest(sc)} ORDER BY total_arr")},
        {"name": "Use of funds", "w": 12, "h": 5, "display": "row",
         "viz": {"graph.dimensions": ["category"], "graph.metrics": ["amount_usd"]},
         "sql": f"SELECT category, amount_usd FROM {uf} WHERE run_date={_latest(uf)} ORDER BY amount_usd DESC"},
        {"name": "Pipeline snapshot", "w": 24, "h": 4, "display": "table",
         "sql": f"SELECT * FROM {ps} WHERE run_date={_latest(ps)}"},
    ]
    return {f"{_site_name()} — Investor": investor, "GTM Ops": ops}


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
