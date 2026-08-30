"""market_funnel.py — TAM / SAM / SOM per molecule (005, revises D005 → anchor + funnel).

  TAM = addressable_population × net_annual_price
  SAM = TAM × dx_rate × tx_rate × indication_filter
  SOM = reported revenue-at-risk (the anchor — the molecule's obtained share; cross-checks SAM)

Every input is CITED (epi.py population, 10-K revenue) or DISCLOSED-ESTIMATED (manifest rates + TA
price bracket) — six-label provenance carries the uncertainty, so a modelled number is never shown
as fact. Missing population → TAM/SAM GAP (never a fabricated funnel). Reproducible.
"""
from __future__ import annotations

from . import ci_lib as L


def _cfg():
    return (L.load_capabilities() or {}).get("market_funnel", {})


def _price(ta):
    p = _cfg().get("net_annual_price_usd", {})
    return p.get(ta, p.get("_default", 20000))


def funnel(m, rev_musd):
    """Return the TAM/SAM/SOM funnel for a molecule. GAP-safe; rev_musd is the cited revenue anchor."""
    cfg = _cfg()
    ta = m.get("therapeutic_area", "_default")
    price = _price(ta)
    epi = m.get("epi")
    pop = epi.get("value") if epi else None
    inputs = [{"name": "net_annual_price_usd", "value": price, "label": "ESTIMATED",
               "source": f"manifest TA bracket ({ta})"}]
    som = round(rev_musd, 1) if rev_musd else None
    if som is not None:
        inputs.append({"name": "revenue_at_risk_musd", "value": som, "label": "CONFIRMED",
                       "source": f"{m['ticker']} {m.get('filing', {}).get('form', '10-K')} (the anchor)"})
    if not pop:
        return {"tam_musd": None, "sam_musd": None, "som_musd": som, "share": None,
                "reconciles": None, "label": "GAP",
                "note": "addressable population GAP — TAM/SAM need a cited epi input (revenue anchor stands)",
                "inputs": inputs}
    inputs.append({"name": "addressable_population", "value": int(pop), "label": epi.get("label", "CONFIRMED"),
                   "source": epi.get("source", "epi.py")})
    dx, tx, filt = cfg.get("dx_rate", 0.7), cfg.get("tx_rate", 0.6), cfg.get("indication_filter", 0.5)
    inputs += [{"name": n, "value": v, "label": "ESTIMATED", "source": "manifest default (disclosed)"}
               for n, v in (("dx_rate", dx), ("tx_rate", tx), ("indication_filter", filt))]
    tam = pop * price / 1e6                                # → $M
    sam = tam * dx * tx * filt                             # the MODELLED serviceable market (keep it honest)
    if tam < sam:
        tam = sam
    # SANITY BOUNDS on a COARSE TA-price-bracket model (audit: the bracket priced an orphan ATTR drug at the
    # $6k chronic-cardio rate → Vyndaqel TAM $900M < its $6.4B revenue, share 3375%; and a $25k bracket × a
    # 39M migraine population → Nurtec TAM $975B). Two cited, defensible bounds:
    #  (1) obtained revenue (SOM) is a hard FLOOR on TAM and SAM — a product cannot earn more than its market;
    #  (2) a coarse high price × broad population overstates TAM by orders of magnitude — bound TAM at 50×
    #      obtained revenue (revenue anchored) or $200B (no anchor). Each bound is flagged, never silent.
    bound = None
    sam_floored = False
    if som:
        if sam < som:
            sam = float(som); sam_floored = True
            bound = "SAM floored to obtained revenue (bottom-up dx/tx/price bracket undershot)"
        if tam < sam:
            tam = sam
        if tam > 50 * som:
            tam = round(50.0 * som, 1)
            bound = "TAM bounded at 50× obtained revenue — the coarse TA price bracket overstates this drug's addressable market"
            if sam > tam:
                sam = tam
    elif tam > 200_000:
        tam = 200_000.0
        bound = "TAM bounded at $200B — coarse TA-bracket upper bound with no revenue anchor to calibrate the price"
        if sam > tam:
            sam = tam
    # share is meaningful only when SAM was independently modelled; if SAM was floored to revenue, a share of
    # ~1.0 would falsely imply the drug captures 100% of a real serviceable market → GAP it (with the note).
    share = None if sam_floored else (round(som / sam, 3) if (som and sam) else None)
    # reconcile: did the (bounded) serviceable market contain the obtained revenue (SOM ≤ SAM·~1.2)?
    reconciles = bool(som and sam and som <= sam * 1.2)
    note = ("SOM (obtained revenue) sits within the modelled serviceable market" if (reconciles and not bound)
            else bound if bound
            else ("obtained revenue (SOM) exceeds the modelled serviceable market — the dx/tx/price assumptions are conservative; SAM is the bottom-up model, SOM the disclosed actual"
                  if (som and sam and som > sam) else "serviceable-market model (dx × tx × indication)"))
    return {"tam_musd": round(tam, 1), "sam_musd": round(sam, 1), "som_musd": som, "share": share,
            "reconciles": reconciles, "label": "ESTIMATED", "note": note, "inputs": inputs}


if __name__ == "__main__":
    import json
    import sys
    from . import stages
    cfg = L.load_config()
    for m in stages.load_universe(cfg):
        if m["molecule"] == (sys.argv[1] if len(sys.argv) > 1 else m["molecule"]):
            print(json.dumps(funnel(m, stages._rev_of(m)), indent=1))
            break
