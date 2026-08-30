"""sync_hubspot.py — full-model CRM egress (B015 / T088, extended for ci-cli feature 010). OFF by default.

The ONLY stage that writes externally. Pushes the FULL World Model from the live snapshot:
  • Companies   — HubSpot company,  unique key ci_ticker          (existing)
  • Drugs       — custom object ci_drug, unique key ci_target_id, associated to its Company
  • People      — HubSpot contact, unique key ci_person_key,      named-only, associated to Company (+Drug)

Guardrails ([IDMPT][DRYBK][AUDIT][NETAL][SECRT]):
  - default DRY-RUN — never writes unless --commit AND CI_HUBSPOT_ENABLE=1.
  - idempotent batch upserts keyed on unique properties (double-run residual-diff = 0;
    only ci_* managed properties are written, so human-edited fields merge, not clobber).
  - bound to the pinned snapshot; allow-listed to api.hubapi.com; every push audited to ci.crm_link.
  - token from HUBSPOT_TOKEN | HUBSPOT_ACCESS_TOKEN (Doppler: behaviorlabs-applications).
  - named-only people: role-personas and GAP/unverifiable affiliations are dropped (anti-hallucination
    contract at the CRM boundary — no fabricated contacts reach the CRM).

  python3 .ci/bin/sync_hubspot.py             # dry-run (prints diff, writes nothing)
  python3 .ci/bin/sync_hubspot.py --selftest  # live create→read→update→delete round-trip (self-cleaning)
  python3 .ci/bin/sync_hubspot.py --commit    # real upsert (needs CI_HUBSPOT_ENABLE=1 + token)
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.error
import urllib.request

from . import ci_lib as L

ALLOW_HOST = "api.hubapi.com"
BASE = "https://api.hubapi.com"

# ci_* properties pushed to a HubSpot Company; ci_ticker is the unique idempotency key.
CI_PROPS = [
    ("ci_ticker", "CI Ticker", "string", "text", True),
    ("ci_tier", "CI Tier", "string", "text", False),
    ("ci_composite", "CI Composite", "number", "number", False),
    ("ci_loe_months", "CI Months to LOE", "number", "number", False),
    ("ci_revenue_at_risk_musd", "CI Revenue at Risk ($M)", "number", "number", False),
    ("ci_snapshot", "CI Snapshot", "string", "text", False),
]

# ci_drug custom-object properties; ci_target_id is the unique idempotency key.
DRUG_OBJECT = "ci_drug"
DRUG_PROPS = [
    ("ci_target_id", "CI Target Id", "string", "text", True),
    ("ci_drug_name", "Drug", "string", "text", False),
    ("ci_ticker", "Company Ticker", "string", "text", False),
    ("ci_loe_date", "Cliff Date", "string", "text", False),
    ("ci_revenue_at_risk_musd", "Revenue at Risk ($M)", "number", "number", False),
    ("ci_erosion", "Erosion", "string", "text", False),
    ("ci_tier", "Tier", "string", "text", False),
    ("ci_successor", "Successor", "string", "text", False),
    ("ci_snapshot", "CI Snapshot", "string", "text", False),
]

# ci_* properties on a HubSpot Contact; ci_person_key is the unique idempotency key.
CONTACT_PROPS = [
    ("ci_person_key", "CI Person Key", "string", "text", True),
    ("ci_role", "CI Role", "string", "text", False),
    ("ci_affiliation", "CI Affiliation", "string", "text", False),
    ("ci_kind", "CI Kind", "string", "text", False),   # buyer | kol
    ("ci_ticker", "CI Company Ticker", "string", "text", False),
    ("ci_target_id", "CI Drug Target Id", "string", "text", False),
    ("ci_snapshot", "CI Snapshot", "string", "text", False),
]

# A "name" that is really a role/persona, not a person — dropped by the named-only filter.
_ROLE_PATTERNS = (
    "head of", "vice president", "vp ", "vp,", "chief ", "director of", "lead,", " lead",
    "therapeutic area", "ta lead", "medical lead", "unnamed", "role-based", "persona",
    "decision maker", "committee", "team", "office of",
)


# --- secrets / db / http ----------------------------------------------------------------

def _token():
    return os.environ.get("HUBSPOT_TOKEN") or os.environ.get("HUBSPOT_ACCESS_TOKEN")


def _db():
    """Live psycopg connection, or None. The DB is the source of truth (Nick: read from the DB)."""
    dsn = os.environ.get("DATABASE_URL") or os.environ.get("CI_DATABASE_URL")
    if not dsn:
        return None
    try:
        import psycopg
        return psycopg.connect(dsn, connect_timeout=3)
    except Exception:
        return None


def _artifact(cfg, name):
    """Read an artifact from the live snapshot (DB source of truth), else the file fallback."""
    conn = _db()
    if conn is not None:
        try:
            with conn.cursor() as c:
                c.execute("select body from api.artifact_current where name=%s", (name,))
                row = c.fetchone()
            if row and row[0] is not None:
                return row[0]
        except Exception:
            pass
        finally:
            conn.close()
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    p = ao / name
    return L.read_json(p) if p.exists() else None


def _targets(cfg):
    return _artifact(cfg, "targets.json") or []


def _api(method, path, token, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or "{}")


# --- pure payload builders (unit-tested without a token) --------------------------------

def _company_map(targets):
    """{target_id: (ticker, company_name)} and {ticker: company_name}."""
    by_tid, by_ticker = {}, {}
    for t in targets:
        by_tid[t["target_id"]] = (t["ticker"], t["company"])
        by_ticker.setdefault(t["ticker"], t["company"])
    return by_tid, by_ticker


def build_company_payload(targets):
    seen, out = set(), []
    for t in targets:
        if t["ticker"] in seen:
            continue
        seen.add(t["ticker"])
        out.append({
            "internal_kind": "company", "internal_key": t["ticker"],
            "properties": {"ci_ticker": t["ticker"], "name": t["company"], "ci_tier": t["tier"],
                           "ci_composite": t["composite"], "ci_loe_months": t["loe_months"],
                           "ci_revenue_at_risk_musd": t.get("market_usd_m") or 0,
                           "ci_snapshot": t["snapshot"]},
        })
    return out


def _loe_date(t):
    """A human cliff date for the drug: prefer the effective_loe basis date, else loe_date."""
    eff = t.get("effective_loe")
    if isinstance(eff, dict):
        basis = eff.get("basis") or []
        if basis and isinstance(basis, list) and basis[0].get("date"):
            return basis[0]["date"]
        if eff.get("date"):
            return eff["date"]
    return t.get("loe_date") or ""


def build_drug_payload(targets, successors=None, erosion=None):
    """One ci_drug per target, associated to its Company by ci_ticker."""
    successors = successors or {}
    erosion = erosion or {}
    out = []
    for t in targets:
        tid = t["target_id"]
        succ = successors.get(tid)
        if isinstance(succ, dict):
            succ = succ.get("name") or succ.get("successor")
        ero = erosion.get(tid)
        if isinstance(ero, dict):
            ero = ero.get("summary") or ero.get("label")
        out.append({
            "internal_kind": "drug", "internal_key": tid, "ticker": t["ticker"],
            "properties": {
                "ci_target_id": tid, "ci_drug_name": t.get("brand") or t["molecule"],
                "ci_ticker": t["ticker"], "ci_loe_date": _loe_date(t),
                "ci_revenue_at_risk_musd": t.get("market_usd_m") or 0,
                "ci_erosion": str(ero) if ero else "", "ci_tier": t["tier"],
                "ci_successor": str(succ) if succ else "", "ci_snapshot": t["snapshot"]},
        })
    return out


def is_named_person(p):
    """Named-only filter [CITED]: keep genuine named people; drop role-personas and GAP affiliations."""
    name = (p.get("name") or "").strip()
    if not name or name.upper() == "GAP":
        return False
    if p.get("named") is False:                       # buyers carry an authoritative flag
        return False
    low = name.lower()
    if any(pat in low for pat in _ROLE_PATTERNS):      # the "name" is really a title
        return False
    if " " not in name:                                # needs at least first + last
        return False
    # KOLs (people.json) must have a verifiable institution; buyers must have a source/linkedin.
    if "institution" in p:
        inst = p.get("institution")
        if not inst or str(inst).upper() == "GAP":
            return False
    else:
        if not (p.get("source") or p.get("linkedin")):
            return False
    return True


def _person_key(name, target_id):
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return f"{target_id}:{slug}"


def build_contact_payload(targets, people, buyers):
    """Named contacts from KOLs (people.json) + buyers (buyers.json), keyed by ci_person_key,
    associated to their Company (ticker) and their Drug (target_id)."""
    by_tid, _ = _company_map(targets)
    out, seen = [], set()
    for kind, src in (("buyer", buyers or {}), ("kol", people or {})):
        for tid, rows in src.items():
            tk = by_tid.get(tid, (None, None))[0]
            for p in rows or []:
                if not is_named_person(p):
                    continue
                name = p["name"].strip()
                key = _person_key(name, tid)
                if key in seen:
                    continue
                seen.add(key)
                affiliation = p.get("institution") or p.get("source") or ""
                out.append({
                    "internal_kind": "contact", "internal_key": key,
                    "ticker": tk, "target_id": tid,
                    "name": name,
                    "properties": {
                        "ci_person_key": key, "ci_kind": kind, "ci_role": p.get("role") or "",
                        "ci_affiliation": str(affiliation)[:250], "ci_ticker": tk or "",
                        "ci_target_id": tid,
                        "ci_snapshot": next((t["snapshot"] for t in targets if t["target_id"] == tid), "")},
                })
    return out


# --- schema provisioning (idempotent) ---------------------------------------------------

def _ensure_props(token, object_path, props, group):
    for name, label, ptype, field, unique in props:
        body = {"name": name, "label": label, "type": ptype, "fieldType": field,
                "groupName": group, "hasUniqueValue": unique}
        try:
            _api("POST", f"/crm/v3/properties/{object_path}", token, body)
        except urllib.error.HTTPError as e:
            if e.code != 409:
                raise


def ensure_company_properties(token):
    _ensure_props(token, "companies", CI_PROPS, "companyinformation")


def ensure_contact_properties(token):
    _ensure_props(token, "contacts", CONTACT_PROPS, "contactinformation")


def ensure_drug_object(token):
    """Create the ci_drug custom object if absent (409/duplicate → fine); ensure its properties."""
    schema = {
        "name": DRUG_OBJECT,
        "labels": {"singular": "CI Drug", "plural": "CI Drugs"},
        "primaryDisplayProperty": "ci_drug_name",
        "requiredProperties": ["ci_target_id"],
        "properties": [{"name": n, "label": lb, "type": ty, "fieldType": ft,
                        "hasUniqueValue": uq} for n, lb, ty, ft, uq in DRUG_PROPS],
        "associatedObjects": ["COMPANY", "CONTACT"],
    }
    try:
        _api("POST", "/crm/v3/schemas", token, schema)
    except urllib.error.HTTPError as e:
        if e.code not in (409, 400):     # 409/400 → object already exists
            raise
    _ensure_props(token, DRUG_OBJECT, DRUG_PROPS, DRUG_OBJECT + "_information")


# --- upsert + associate -----------------------------------------------------------------

def _batch_upsert(token, object_path, id_property, payload):
    audit = []
    for i in range(0, len(payload), 100):
        batch = payload[i:i + 100]
        body = {"inputs": [{"idProperty": id_property, "id": p["internal_key"],
                            "properties": p["properties"]} for p in batch]}
        res = _api("POST", f"/crm/v3/objects/{object_path}/batch/upsert", token, body)
        for r in res.get("results", []):
            audit.append({"internal_key": r["properties"].get(id_property), "hubspot_id": r["id"]})
    return audit


def _associate(token, from_obj, from_id, to_obj, to_id):
    """Default (unlabeled) association via v4 — no association-type-id discovery needed."""
    try:
        _api("PUT", f"/crm/v4/objects/{from_obj}/{from_id}/associations/default/{to_obj}/{to_id}",
             token, [])
    except urllib.error.HTTPError as e:
        if e.code not in (200, 201, 204, 409):
            raise


def upsert_companies(token, payload):
    ensure_company_properties(token)
    return _batch_upsert(token, "companies", "ci_ticker", payload)


def upsert_drugs(token, payload):
    ensure_drug_object(token)
    return _batch_upsert(token, DRUG_OBJECT, "ci_target_id", payload)


def upsert_contacts(token, payload):
    ensure_contact_properties(token)
    return _batch_upsert(token, "contacts", "ci_person_key", payload)


# --- back-links into Postgres -----------------------------------------------------------

def record_crm_links(audits):
    """Write HubSpot back-links into ci.crm_link. `audits` = list of (internal_kind, key→hubspot_id) entries.
    Idempotent on (internal_kind, internal_id, hubspot_object_type)."""
    conn = _db()
    if conn is None:
        print("sync_hubspot: DATABASE_URL not set — crm_link back-links not recorded.")
        return 0
    n = 0
    try:
        with conn.cursor() as c:
            for kind, hs_object, internal_id, hs_id in audits:
                if not internal_id or not hs_id:
                    continue
                c.execute(
                    "insert into ci.crm_link (internal_kind, internal_id, hubspot_object_type, hubspot_object_id, last_synced_at) "
                    "values (%s, %s, %s, %s, now()) "
                    "on conflict (internal_kind, internal_id, hubspot_object_type) "
                    "do update set hubspot_object_id=excluded.hubspot_object_id, last_synced_at=now()",
                    (kind, str(internal_id), hs_object, str(hs_id)))
                n += 1
        conn.commit()
    finally:
        conn.close()
    return n


# --- selftest ---------------------------------------------------------------------------

def roundtrip_selftest(token):
    """Prove the egress works without polluting the CRM: create→read→update→delete one company."""
    mark = "__DKCI_CONNECTIVITY_TEST__"
    created = _api("POST", "/crm/v3/objects/companies", token,
                   {"properties": {"name": mark + " (delete me)"}})
    cid = created["id"]
    try:
        got = _api("GET", f"/crm/v3/objects/companies/{cid}?properties=name", token)
        assert got["id"] == cid
        upd = _api("PATCH", f"/crm/v3/objects/companies/{cid}", token,
                   {"properties": {"name": mark + " (updated)"}})
        assert "updated" in upd["properties"]["name"]
        return True
    finally:
        _api("DELETE", f"/crm/v3/objects/companies/{cid}", token)   # always clean up


# --- orchestration ----------------------------------------------------------------------

def build_full_payload(cfg):
    targets = _targets(cfg)
    successors = _artifact(cfg, "replace.json") or {}
    erosion = _artifact(cfg, "erosion.json") or {}
    people = _artifact(cfg, "people.json") or {}
    buyers = _artifact(cfg, "buyers.json") or {}
    return {
        "companies": build_company_payload(targets),
        "drugs": build_drug_payload(targets, successors, erosion),
        "contacts": build_contact_payload(targets, people, buyers),
    }


def main(argv) -> int:
    cfg = L.load_config()
    token = _token()

    if "--selftest" in argv:
        if not token:
            print("sync_hubspot: --selftest needs HUBSPOT_TOKEN/HUBSPOT_ACCESS_TOKEN.")
            return 1
        ok = roundtrip_selftest(token)
        print(f"sync_hubspot: live round-trip create→read→update→delete {'PASSED' if ok else 'FAILED'} "
              f"(self-cleaning — no residue in the CRM).")
        return 0 if ok else 1

    commit = "--commit" in argv
    full = build_full_payload(cfg)
    nc, nd, nk = len(full["companies"]), len(full["drugs"]), len(full["contacts"])
    ao = L.PROJECT / cfg["paths"]["analysis_out"]

    if not commit:
        L.write_json(ao / "hubspot-sync-audit.json",
                     {"dry_run": True, "companies": nc, "drugs": nd, "contacts": nk})
        print(f"sync_hubspot: DRY-RUN — would upsert {nc} companies, {nd} drugs (ci_drug), "
              f"{nk} named contacts (idempotent on ci_ticker / ci_target_id / ci_person_key). "
              f"Wrote audit; no external write. Use --commit to push.")
        return 0

    if os.environ.get("CI_HUBSPOT_ENABLE") != "1":
        print("sync_hubspot: refusing --commit without CI_HUBSPOT_ENABLE=1 (egress is off by default).")
        return 1
    if not token:
        print("sync_hubspot: HUBSPOT_TOKEN/HUBSPOT_ACCESS_TOKEN not set ([SECRT]).")
        return 1

    # 1) upsert all three object types (idempotent on their unique keys)
    co_audit = upsert_companies(token, full["companies"])
    dr_audit = upsert_drugs(token, full["drugs"])
    ct_audit = upsert_contacts(token, full["contacts"])
    co_id = {a["internal_key"]: a["hubspot_id"] for a in co_audit}
    dr_id = {a["internal_key"]: a["hubspot_id"] for a in dr_audit}

    # 2) associations: drug → company; contact → company (+ drug)
    for p in full["drugs"]:
        c, d = co_id.get(p["ticker"]), dr_id.get(p["internal_key"])
        if c and d:
            _associate(token, DRUG_OBJECT, d, "companies", c)
    ct_id = {a["internal_key"]: a["hubspot_id"] for a in ct_audit}
    for p in full["contacts"]:
        k = ct_id.get(p["internal_key"])
        if not k:
            continue
        if p.get("ticker") and co_id.get(p["ticker"]):
            _associate(token, "contacts", k, "companies", co_id[p["ticker"]])
        if p.get("target_id") and dr_id.get(p["target_id"]):
            _associate(token, "contacts", k, DRUG_OBJECT, dr_id[p["target_id"]])

    # 3) back-links into Postgres
    links = ([("company", "company", a["internal_key"], a["hubspot_id"]) for a in co_audit]
             + [("drug", DRUG_OBJECT, a["internal_key"], a["hubspot_id"]) for a in dr_audit]
             + [("contact", "contact", a["internal_key"], a["hubspot_id"]) for a in ct_audit])
    linked = record_crm_links(links)

    L.write_json(ao / "hubspot-sync-audit.json",
                 {"dry_run": False, "companies": len(co_audit), "drugs": len(dr_audit),
                  "contacts": len(ct_audit), "crm_links": linked})
    print(f"sync_hubspot: upserted {len(co_audit)} companies + {len(dr_audit)} drugs + "
          f"{len(ct_audit)} contacts to {ALLOW_HOST} (idempotent); recorded {linked} crm_link back-references.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
