"""deck.py — build the reconciled deck SPEC (one dict per slide) and render it.

The spec is the single source both renderers consume (pitchkit → HTML, render_pptx → PPTX), so the two
formats can never disagree. Every number is pulled through `bridge`; qualitative copy comes from
`config.narrative`. The spec is persisted to spec.json for audit + the reconciliation gate.
"""
from __future__ import annotations

import json
import re

from . import bridge, pitchkit, report
from ._ctx import config


def _logos_block():
    lg = config()["logos"]
    names = [x["name"] for x in lg["named"]]
    if lg.get("permission_status") == "cleared":
        return {"names": names, "caption": "Selected customer work."}
    return {"names": names, "caption": lg["caption_pending"]}


def build_spec() -> dict:
    b = bridge
    co = config()["company"]
    nar = config()["narrative"]
    ramp = b.series("ramp")
    scn = {s["id"]: s for s in (b.tbl("scenarios") or [])}
    base = scn.get("base", {})
    ro = b.tbl("round_options") or []
    rec = ro[0] if ro else {}
    uof = b.tbl("use_of_funds") or []
    hires = b.tbl("hires") or []
    tu = b.tbl("target_universe") or {}
    rev_risk = tu.get("revenue_at_risk_musd")
    rev_risk_disp = f"${rev_risk/1000:.1f}B" if rev_risk else "—"

    def P(label, page="", **kw):
        return {"eyebrow": label, "page": page, **kw}

    slides = [
        # 1 — cover
        {"kind": "cover", "eyebrow": co["confidentiality"], "page": "01",
         "wordmark": co["display_name"], "subtitle": co["one_liner"],
         "round": f"{co['product_brand']} · {co['round_name']}",
         "logos": _logos_block(),
         "stats": [(b.fig("raise_amount_usd"), "Raising"), (b.fig("post_money_usd"), "Post-money"),
                   (b.fig("win_rate"), "Win rate"), (pitchkit._m(ramp[0]) if ramp else "—", "ARR today")]},

        # 2 — problem
        P("The problem", "02", title=nar["problem"]["title"],
          points=[_b(p) for p in nar["problem"]["points"]], source=nar["problem"]["source"]),

        # 3 — solution / World Model
        P("The platform", "03", title=nar["solution"]["title"], lede=nar["solution"].get("lede"),
          cards=[(c["h"], c["d"]) for c in nar["solution"].get("cards", [])]),

        # 4 — why customers buy
        P("Why customers buy", "04", title=nar["why_buy"]["title"],
          points=[_b(p) for p in nar["why_buy"]["points"]]),

        # 5 — traction / proof
        P("Traction", "05", title=nar.get("proof", {}).get("title", "Traction"),
          points=[f"<b>{b.fig('win_rate')}</b> win rate on competitive evaluations <em>(HubSpot actuals)</em>.",
                  f"<b>{pitchkit._m(ramp[0])}</b> ARR today, on <b>{b.fig('blended_gross_margin')}</b> blended gross margin."]
                 + nar.get("proof", {}).get("points", []),
          callout=nar.get("proof", {}).get("callout")),

        # 6 — why now
        P("Why now", "06", title=nar["why_now"]["title"],
          points=[_b(nar["why_now"]["points"][0]), _b(nar["why_now"]["points"][1]),
                  f"Patent-cliff exposure across a named, cited universe: <b>{tu.get('accounts')}</b> accounts, "
                  f"<b>{tu.get('molecules')}</b> at-risk molecules, <em>{rev_risk_disp}</em> revenue at risk."],
          source=nar["why_now"]["source"]),

        # 7 — moat
        P("The moat", "07", title=nar["moat"]["title"], points=[_b(p) for p in nar["moat"]["points"]]),

        # 8 — business model
        P("Business model", "08", title="Land a key account, expand molecule-by-molecule",
          points=[f"Direct FDE motion lands Tier-1 key accounts at <b>{b.fig('fde_arr_per_account_usd')}</b> "
                  "ARR per account by M24.",
                  "Programmatic partner sell-through sustains Tier-2 logo volume at a fraction of the cost.",
                  f"Net revenue retention above 1.0× as franchises expand; <b>{b.fig('blended_gross_margin')}</b> "
                  "blended gross margin."]),

        # 9 — growth
        P("Growth", "09", title=f"Bottoms-up to <b>{b.fig('m24_base_arr_usd')}</b> M24 ARR",
          points=["Two motions over a named universe — not a top-down TAM guess.",
                  f"Next-twelve-month ARR <b>{b.fig('ntm_arr_usd')}</b>; the round is priced off it.",
                  f"Base case: <b>{base.get('fde_headcount')}</b> FDE heads, "
                  f"<b>{base.get('key_accounts')}</b> key accounts, <b>{base.get('partners')}</b> "
                  f"partners → <b>{b.fig('m24_base_arr_usd')}</b>."],
          chart={"type": "arr_ramp", "data": {"ramp": ramp}}),

        # 10 — scenarios
        P("Scenarios", "10", title="Conservative, Base, Aggressive — one engine",
          points=[f"Conservative <b>{_m(scn.get('conservative',{}).get('total_arr'))}</b> · "
                  f"Base <b>{b.fig('m24_base_arr_usd')}</b> · "
                  f"Aggressive <b>{_m(scn.get('aggressive',{}).get('total_arr'))}</b> M24 ARR.",
                  "The raise funds <b>Base</b>; Aggressive is the upside on the same model."],
          chart={"type": "scenario_ladder", "data": b.tbl("scenarios") or []}),

        # 11 — unit economics
        P("Unit economics", "11", title="Defensible economics, led on actuals",
          points=[f"<b>{b.fig('ltv_cac')}</b> LTV:CAC on actuals (opex ÷ won customers).",
                  f"<b>{b.fig('blended_gross_margin')}</b> blended gross margin.",
                  f"NRR <em>{_ratio((b.tbl('unit_econ') or {}).get('nrr'))}</em> — expansion inside the install base."]),

        # 12 — go-to-market
        P("Go-to-market", "12", title="A direct key-account motion + programmatic partners",
          points=[_b(p) for p in nar["gtm"]["points"]],
          callout=f"Universe: {tu.get('accounts')} accounts · {tu.get('addressable')} addressable today · "
                  f"{tu.get('tierA_accounts')} Tier-A."),

        # 13 — team
        P("Team", "13", title="Founder-led, with leadership funded by this round",
          cards=[(f"{co['founder']}", f"{co['founder_title']} · {co['contact_email']}")] +
                [(h["role"], f"{h['count']}× — funded by the raise") for h in hires]),

        # 14 — the ask
        P("The ask", "14", title=f"Raising <b>{b.fig('raise_amount_usd')}</b> at "
                                 f"<b>{b.fig('post_money_usd')}</b> post",
          points=[f"<b>{b.fig('dilution_pct')}</b> dilution; founder ownership "
                  f"<em>{_ratio_pct(rec.get('founder_pct_after'))}</em> after.",
                  f"Priced at <b>{b.fig('ntm_entry_multiple')} NTM</b> "
                  f"({b.fig('ntm_arr_usd')}) · {b.fig('m24_entry_multiple')} M24.",
                  f"Funds the Base plan to <b>{b.fig('m24_base_arr_usd')}</b> M24 ARR."],
          chart={"type": "ownership_donut", "data": rec.get("founder_pct_after")}),

        # 15 — use of funds
        P("Use of funds", "15", title="Direct GTM and key hires, funded explicitly",
          points=[f"<b>{report.money(uof[0]['amount_usd'])}</b> to the direct GTM motion "
                  f"({base.get('fde_headcount')} FDE/Sales heads).",
                  f"<b>{report.money(_uof(uof,'key_hires'))}</b> to key hires (GM + CTO) — funded, not a residual.",
                  "Partner spend is a small programmatic enablement budget, not a headcount line."],
          chart={"type": "usefunds_bars", "data": uof}),

        # 16 — close
        {"kind": "close", "eyebrow": "Let's build it", "page": "16",
         "title": _b(nar["close"]["title"]), "lede": co["one_liner"], "cta": nar["close"]["cta"]},

        # appendix A — round options
        P("Appendix · round options", "A",
          title="All financing options reconcile to one model",
          table={"headers": ["Option", "Raise", "Post", "Dilution", "NTM×", "Founder after"],
                 "rows": [[o["label"].split(" — ")[0], report.money(o["raise_usd"]),
                           report.money(o["post_money_usd"]), report.pct(o["dilution_pct"]),
                           f"{o['ntm_multiple']}×", report.pct(o["founder_pct_after"])] for o in ro],
                 "hi": "Recommended"}),

        # appendix B — ramp detail
        P("Appendix · ramp detail", "B", title="Quarterly ramp (bottoms-up)",
          table={"headers": ["Quarter"] + [("Now" if i == 0 else ("M24" if i == len(ramp)-1 else f"Q{i}"))
                                           for i in range(len(ramp))],
                 "rows": [["ARR"] + [report.money(v) for v in ramp]]}),

        # appendix C — methodology
        P("Appendix · methodology", "C", title="How to read the figures",
          points=["Every figure traces to the gtm canonical ledger (.dk/packs/gtm/facts.json); confidence tags "
                  "CONFIRMED / DERIVED / MODELED / ASSUMPTION in the data room.",
                  f"Win rate <b>{b.fig('win_rate')}</b> is a HubSpot actual (won / (won+lost)); denominator "
                  "disclosed in diligence.",
                  "Raise / valuation cases are illustrative until terms execute.",
                  f"Raise entity: <b>{b.entity()}</b>."]),
    ]

    for i, s in enumerate(slides):
        s.setdefault("kind", "content")
    return {"title": f"{co['display_name']} — {co['round_name']}", "slides": slides}


# ── tiny formatting helpers (kept local so the spec stays declarative) ─────────
def _b(text: str) -> str:
    return text


def _m(v) -> str:
    return pitchkit._m(v)


def _uof(uof, cat):
    return next((a["amount_usd"] for a in uof if a["category"] == cat), 0)


def _ratio(v):
    return f"{v:.2f}×" if isinstance(v, (int, float)) else "—"


def _ratio_pct(v):
    return f"{v*100:.1f}%" if isinstance(v, (int, float)) else "—"


def _basename() -> str:
    co = config()["company"]
    raw = f"{co.get('display_name', 'deck')}-{co.get('round_name', '')}".strip("-")
    return re.sub(r"[^A-Za-z0-9]+", "-", raw).strip("-") or "deck"


def generate() -> int:
    spec = build_spec()
    html = pitchkit.render(spec)
    p_html = report.write("pitch-deck", "index.html", html, latest=False)
    d = p_html.parent
    base = _basename()
    (d / "spec.json").write_text(json.dumps(spec, indent=2))
    print(f"  wrote {report.rel(p_html)}  ({len(spec['slides'])} slides)")
    print(f"  wrote {report.rel(d / 'spec.json')}")
    # editable PPTX (same spec)
    try:
        from . import render_pptx
        p_pptx = render_pptx.render(spec, d / f"{base}.pptx")
        print(f"  wrote {report.rel(p_pptx)}")
    except Exception as exc:  # pptx is optional at HTML-gen time; surfaced, not swallowed
        print(f"  ⚠ PPTX skipped: {exc}")
    # board-ready PDF (best-effort, via headless Chrome — true 16:9 from the @page rule)
    pdf = _render_pdf(p_html, d / f"{base}.pdf")
    print(f"  wrote {report.rel(pdf)}" if pdf else "  · PDF skipped (no headless Chrome found; "
          "open index.html and Print → Save as PDF)")
    return 0


def _render_pdf(html_path, out_path):
    """Print the HTML deck to a 16:9 PDF with headless Chrome if available; None if not found."""
    import shutil
    import subprocess
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chrome"),
    ]
    chrome = next((c for c in candidates if c and __import__("os").path.exists(c)), None)
    if not chrome:
        return None
    try:
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={out_path}", f"file://{html_path}"],
                       check=True, capture_output=True, timeout=120)
        return out_path if out_path.exists() else None
    except Exception:
        return None
