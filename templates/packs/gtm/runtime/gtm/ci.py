"""Target-universe connector — the named accounts behind the key-account (FDE) motion.

Pulls a **named target universe** (a cited "World Model" of opportunities → named buyers) from an
external intelligence backend and turns it into the account/molecule grounding for the forecast's
key-account / Forward-Deployed-Engineer motion.

This is OPTIONAL. If `sources.customer_intelligence.enabled` is false (or no backend/artifacts are
reachable), the forecast falls back to the `config.yaml: forecast.motions.fde` drivers and the model
still runs as a worked example.

Source precedence (first that answers wins), mirroring a CLI→MCP fallback pattern:
  1. an HTTP **API** (`sources.customer_intelligence.api.base_url`) — `/companies`, `/targets`, `/buyers`.
  2. a repo's **local artifact JSON** (`{repo}/{artifacts_dir}/{companies,targets,buyers}.json`).

Read-only. Writes the normalized universe to the gtm pack's `data/ci-universe-<date>.json` (gitignored), the
same way the CRM snapshot lives in `data/`.

Mapping into the business model (the field names are generic; adapt to your domain):
  - a universe **company** (ranked by `exposure`) → a **key account** for the FDE motion;
  - its `at_risk_molecules` (expansion units) → the **per-account expansion surface**;
  - each **target** → a unit we sell lifecycle use-cases against;
  - `best_tier` (A/B/C) → account prioritization / win-propensity sequencing.
"""
from __future__ import annotations

import datetime as dt
import json
import statistics

from dk_runtime.connectors import customer_intelligence as ci_conn

from ._ctx import config, data_dir


# ── source plumbing ──────────────────────────────────────────────────────────
def _cfg() -> dict:
    return (config().get("sources", {}) or {}).get("customer_intelligence", {}) or {}


def enabled() -> bool:
    return bool(_cfg().get("enabled"))


def fetch() -> dict:
    """Raw {companies, targets, buyers, source} from the intelligence backend — transport (HTTP API →
    on-disk artifact precedence + provenance) is the shared `dk_runtime.connectors.customer_intelligence`
    connector; this module only adapts the payload into the gtm domain model below."""
    return ci_conn.fetch(_cfg())


# ── normalize → the target universe ──────────────────────────────────────────
def _gtm_tier(_company: dict) -> str:
    # By default key-account universe companies are large enterprise accounts → Tier-1 (private
    # deployment) in the pricing matrix. Override per-archetype via config if a future universe carries
    # Tier-2 (smaller / multi-tenant) accounts.
    overrides = _cfg().get("tier_by_archetype", {}) or {}
    return overrides.get((_company.get("archetype") or "").strip(), "tier1")


def build_universe() -> dict:
    raw = fetch()
    by_ticker: dict[str, list] = {}
    for t in raw["targets"]:
        by_ticker.setdefault(t.get("ticker"), []).append(t)
    buyers = raw["buyers"]

    accounts = []
    for c in raw["companies"]:
        tk = c.get("ticker")
        mols = by_ticker.get(tk, [])
        accounts.append({
            "company": c.get("company"), "ticker": tk, "hq_country": c.get("hq_country"),
            "rank": c.get("rank"), "best_tier": c.get("best_tier"),
            "exposure": c.get("exposure"), "archetype": c.get("archetype"),
            "entry_tier": c.get("entry_tier"),
            "at_risk_molecules": c.get("at_risk_molecules") or len(mols),
            "revenue_at_risk_musd": c.get("revenue_at_risk_musd"),
            "revenue_est_musd": c.get("revenue_est_musd"),   # company revenue — TAM signal
            "soonest_loe_months": c.get("soonest_loe_months"),
            "gtm_tier": _gtm_tier(c),
            "molecules": [{
                "molecule": m.get("molecule"), "brand": m.get("brand"),
                "therapeutic_area": m.get("therapeutic_area"), "modality": m.get("modality"),
                "tier": m.get("tier"), "composite": m.get("composite"),
                "loe_months": m.get("loe_months"), "market_usd_m": m.get("market_usd_m"),
                "buyers": len(buyers.get(m.get("target_id"), []) or []),
            } for m in mols],
        })
    accounts.sort(key=lambda a: (a.get("exposure") or 0), reverse=True)
    universe = {
        "as_of": dt.date.today().isoformat(), "source": raw["source"],
        "account_count": len(accounts), "molecule_count": len(raw["targets"]),
        "accounts": accounts,
    }
    out = data_dir() / f"ci-universe-{universe['as_of']}.json"
    json.dump(universe, open(out, "w"), indent=2)
    universe["path"] = str(out)
    return universe


def latest_path():
    snaps = sorted(data_dir().glob("ci-universe-*.json"))
    return snaps[-1] if snaps else None


def load() -> dict | None:
    p = latest_path()
    return json.load(open(p)) if p else None


# ── derive the key-account (FDE) motion drivers from the universe ─────────────
def drivers(universe: dict | None = None) -> dict | None:
    """Turn the universe into the key-account motion drivers the forecast consumes.

    addressable_accounts = viable key accounts (best_tier in the configured set);
    median_molecules_per_account = the land-and-expand surface per account, from real expansion counts.
    Returns None when no universe is available, so the forecast falls back to `config.forecast`.
    """
    universe = universe or load()
    if not universe or not universe.get("accounts"):
        return None
    tiers = set(_cfg().get("viable_tiers", ["A", "B"]))
    viable = [a for a in universe["accounts"] if (a.get("best_tier") in tiers) or not tiers]
    if not viable:
        viable = universe["accounts"]

    def _molcount(a):
        return a.get("at_risk_molecules") or len(a.get("molecules", []))

    # The expansion RUNWAY = real depth on the expansion-rich accounts; single-unit accounts would
    # dilute it, so prefer the rich subset when present.
    rich = [a for a in viable if _molcount(a) > 1]
    runway_med = int(round(statistics.median([_molcount(a) for a in (rich or viable)]))) if viable else None
    # Modeled portfolio-average adoption is a bounded subset of that runway (we don't sell the whole
    # pipeline in 24mo); capped by the real runway so it can never exceed what the account actually has.
    cap = (config().get("forecast", {}).get("motions", {}).get("fde", {})
           .get("modeled_molecules_per_account"))
    modeled_mol = min(runway_med, cap) if (runway_med and cap) else runway_med
    rev = [a.get("revenue_at_risk_musd") for a in viable if a.get("revenue_at_risk_musd")]
    rev_est = [a.get("revenue_est_musd") for a in viable if a.get("revenue_est_musd")]
    return {
        "source": universe.get("source"), "as_of": universe.get("as_of"),
        "addressable_accounts": len(viable),
        "median_molecules_per_account": max(1, modeled_mol) if modeled_mol else None,
        "runway_molecules_per_account": runway_med,
        "molecule_cap": cap,
        "total_revenue_at_risk_musd": round(sum(rev)) if rev else None,
        "total_revenue_est_musd": round(sum(rev_est)) if rev_est else None,
        "tierA_accounts": sum(1 for a in viable if a.get("best_tier") == "A"),
        "top_accounts": [{
            "company": a["company"], "ticker": a["ticker"], "best_tier": a["best_tier"],
            "exposure": a["exposure"], "at_risk_molecules": a["at_risk_molecules"],
            "revenue_at_risk_musd": a["revenue_at_risk_musd"], "archetype": a["archetype"],
        } for a in viable[:15]],
    }
