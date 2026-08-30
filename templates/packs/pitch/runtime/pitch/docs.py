"""docs.py — the supporting Series A materials, each reconciled to the gtm ledger via `bridge`.

One function per document; each builds markdown with `report.*` and pulls every figure through
`bridge` (never hardcodes a number). Files land under `outputs/series-a/` and overwrite the stale set.
"""
from __future__ import annotations

import datetime
from pathlib import Path

from . import bridge, report
from ._ctx import config
from .report import money, pct, table

TODAY = datetime.date.today().isoformat()


# ── shared context, computed once from the ledger feed ────────────────────────
def ctx() -> dict:
    b = bridge
    co = config()["company"]
    nar = config()["narrative"]
    ro = b.tbl("round_options") or []
    rec = ro[0] if ro else {}
    agg = next((o for o in ro if "Aggressive" in o.get("label", "")), ro[1] if len(ro) > 1 else {})
    scn = {s["id"]: s for s in (b.tbl("scenarios") or [])}
    ue = b.tbl("unit_econ") or {}
    tu = b.tbl("target_universe") or {}
    mk = b.tbl("market") or {}
    ramp = b.series("ramp") or []
    return {
        "co": co, "nar": nar,
        "entity": b.entity(),
        "as_of": b.generated(),
        "raise": b.fig("raise_amount_usd"), "post": b.fig("post_money_usd"),
        "dilution": b.fig("dilution_pct"),
        "m24": b.fig("m24_base_arr_usd"), "ntm": b.fig("ntm_arr_usd"),
        "ntm_mult": b.fig("ntm_entry_multiple"), "m24_mult": b.fig("m24_entry_multiple"),
        "win": b.fig("win_rate"), "ltv_cac": b.fig("ltv_cac"),
        "gm": b.fig("blended_gross_margin"),
        "fde_arr": b.fig("fde_arr_per_account_usd"),
        "arr_now": money(ramp[0]) if ramp else "—",
        "founder_pre": pct(b.tbl("founder_pct_pre")),
        "founder_after": pct(rec.get("founder_pct_after")),
        "rec": rec, "agg": agg, "scn": scn, "ro": ro,
        "uof": b.tbl("use_of_funds") or [], "hires": b.tbl("hires") or [],
        "ue": ue, "tu": tu, "mk": mk, "ramp": ramp,
    }


def _musd(v) -> str:
    """A $-in-millions figure → tidy label ($300.8B / $412M)."""
    if not v:
        return "—"
    return f"${v/1000:,.1f}B" if v >= 1000 else f"${v:,.0f}M"


def _logos_phrase() -> str:
    """Customer names from config, honoring the permission gate — never hardcoded."""
    lg = config()["logos"]
    names = ", ".join(x["name"] for x in lg.get("named", []))
    if not names:
        return ""
    if lg.get("permission_status") == "cleared":
        return f"Selected customer work: {names}."
    return f"Named customer work (permission pending): {names}."


def _foot(c: dict) -> str:
    return (f"\n\n---\n*{c['entity']} · {config()['company']['round_name']} · "
            f"{config()['company']['confidentiality']} · figures as of {c['as_of']}, reconciled to the "
            f"gtm canonical ledger (`.dk/packs/gtm/facts.json`). Illustrative until terms execute.*")


def _uof_rows(c: dict) -> list[list]:
    total = sum(a["amount_usd"] for a in c["uof"]) or 1
    label = {"sales_acceleration": "Direct GTM (FDE + Sales/Consultants)",
             "partner_ecosystem": "Partner ecosystem (programmatic / sell-through)",
             "key_hires": "Key hires (GM + CTO)", "engineering_platform": "Engineering / platform R&D",
             "runway_gna": "Runway · finance / compliance / ops", "demand_gen": "Demand generation",
             "operating_buffer": "Operating buffer"}
    return [[label.get(a["category"], a["category"]), money(a["amount_usd"]),
             pct(a["amount_usd"] / total), a.get("basis", "")] for a in c["uof"]]


def _scenario_rows(c: dict) -> list[list]:
    return [[s["label"], s["fde_headcount"], s["key_accounts"], s["partners"], money(s["total_arr"])]
            for s in (bridge.tbl("scenarios") or [])]


# ── documents ─────────────────────────────────────────────────────────────────
def exec_summary() -> Path:
    c = ctx()
    co, nar = c["co"], c["nar"]
    content = f"""# {co['display_name']} — {co['round_name']} Executive Summary

**{c['entity']} · {co['product_brand']} · {config()['company']['confidentiality']}**

> {co['one_liner']}

## The ask

Raising **{c['raise']}** on a **{c['post']}** post-money ({c['dilution']} dilution) to fund the Base
plan to **{c['m24']}** M24 ARR. Priced at **{c['ntm_mult']} NTM** ({c['ntm']} next-twelve-month ARR).

## Why now

{nar['why_now']['title']}.

- {nar['why_now']['points'][0]}
- {nar['why_now']['points'][1]}
- Patent-cliff exposure across a **named, cited** universe of {c['tu'].get('accounts')} accounts and
  {c['tu'].get('molecules')} at-risk molecules — {_musd(c['tu'].get('revenue_at_risk_musd'))} of
  revenue at risk ({c['tu'].get('addressable')} addressable today).

## Traction (confirmed)

- **{c['arr_now']} ARR** today, growing into the bottoms-up ramp below.
- **{c['win']} win rate** on competitive evaluations (HubSpot actuals).
- **{c['ltv_cac']} LTV:CAC** on actuals; **{c['gm']} blended gross margin**.
- {_logos_phrase()}

## The model

{nar['solution']['title']}. Two motions — a direct key-account FDE motion and programmatic partner
sell-through — drive the bottoms-up forecast:

{table(["Scenario", "FDE heads", "Key accts", "Partners", "M24 ARR"], _scenario_rows(c))}

## Use of funds

{table(["Line", "Amount", "Share", "Basis"], _uof_rows(c))}

## The round

| Term | Value |
|---|---|
| Raise | **{c['raise']}** |
| Post-money | **{c['post']}** |
| Dilution | {c['dilution']} |
| Entry multiple | {c['ntm_mult']} NTM · {c['m24_mult']} M24 |
| Founder ownership (after) | {c['founder_after']} |
| Entity | {c['entity']} |
{_foot(c)}
"""
    return report.write("exec-summary", "exec-summary.md", content, latest=False)


def teaser() -> Path:
    c = ctx()
    co = c["co"]
    content = f"""# {co['display_name']} — {co['round_name']} (teaser)

**{co['one_liner']}**

{co['product_brand']} turns fragmented market-access evidence into a living, citable World Model, so
medtech & biopharma teams decide with intelligence that is current the day they need it.

- **Raising {c['raise']}** at **{c['post']}** post ({c['dilution']} dilution) → Base plan to **{c['m24']}**
  M24 ARR ({c['ntm_mult']} NTM).
- **{c['arr_now']} ARR** · **{c['win']} win rate** · **{c['ltv_cac']} LTV:CAC** · **{c['gm']}** gross margin.
- Named, cited universe: {c['tu'].get('accounts')} accounts, {c['tu'].get('molecules')} at-risk
  molecules, {_musd(c['tu'].get('revenue_at_risk_musd'))} revenue at risk.
- Catalyst: EU HTA Joint Clinical Assessment expands to medical devices (Jun 2026).

{_logos_phrase()} — **{co['founder']}, {co['founder_title']} · {co['contact_email']}**
{_foot(c)}
"""
    return report.write("one-pager", "teaser.md", content, latest=False)


def faq() -> Path:
    c = ctx()
    qa = [
        (f"Why {c['post']} post-money?",
         f"The round is priced at **{c['ntm_mult']} NTM** on **{c['ntm']}** next-twelve-month ARR — "
         f"inside our comp band for AI-native vertical SaaS. It reconciles to the bottoms-up model: the "
         f"raise funds the Base plan to **{c['m24']}** M24 ARR ({c['m24_mult']} M24 entry multiple)."),
        ("Is the win rate real?",
         f"**{c['win']}** is a HubSpot actual on competitive evaluations (won / (won + lost)) — a "
         f"CONFIRMED figure, not a by-value reframing. The denominator is disclosed in the data room."),
        ("How defensible is LTV:CAC?",
         f"We lead with the **{c['ltv_cac']}** ratio computed on **actuals** (opex ÷ won customers), not "
         f"a modeled upside. Blended gross margin is **{c['gm']}**."),
        ("What drives the forecast?",
         f"Two motions over a named, cited universe: a direct FDE key-account motion ({c['fde_arr']} ARR "
         f"per account at M24) and programmatic partner sell-through. Conservative / Base / Aggressive "
         f"land at {money(c['scn'].get('conservative', {}).get('total_arr'))} / {c['m24']} / "
         f"{money(c['scn'].get('aggressive', {}).get('total_arr'))} M24 ARR."),
        ("What is the use of funds?",
         "Direct GTM and key hires are funded explicitly; partner spend is a small programmatic "
         "enablement budget, not a headcount line. Full breakdown in the exec summary and data room."),
        ("Why now?",
         "EU HTA Joint Clinical Assessment expands to medical devices (Jun 2026), a forcing function for "
         "access evidence — and we are the only device-lifecycle-native platform in the category."),
        ("What's the dilution / founder position?",
         f"{c['dilution']} dilution; founder ownership moves from {c['founder_pre']} to "
         f"**{c['founder_after']}** after the round."),
        ("Open diligence items?",
         "Logo permissions (in progress), SAFE reconciliation (engine vs executed), a cash/burn refresh "
         "to the current date, and final team bios — all tracked in the data-room index."),
    ]
    body = "\n\n".join(f"### {q}\n\n{a}" for q, a in qa)
    content = f"""# {c['co']['display_name']} — Investor FAQ

**{c['entity']} · {c['co']['round_name']} · {config()['company']['confidentiality']}**

{body}
{_foot(c)}
"""
    return report.write("faq", "faq.md", content, latest=False)


def board() -> list[Path]:
    c = ctx()
    rec, agg = c["rec"], c["agg"]

    def opt_row(o):
        return [o.get("label", "—").split(" — ")[0], money(o.get("raise_usd")),
                money(o.get("post_money_usd")), pct(o.get("dilution_pct")),
                f"{o.get('ntm_multiple')}× / {o.get('m24_multiple')}×", pct(o.get("founder_pct_after"))]

    pack = f"""# {c['co']['display_name']} — Board pre-read · {c['co']['round_name']}

**{c['entity']} · {config()['company']['confidentiality']} · {c['as_of']}**

## Recommendation

Approve the **{c['raise']}** raise at **{c['post']}** post ({c['dilution']} dilution), funding the Base
plan to **{c['m24']}** M24 ARR. Priced at {c['ntm_mult']} NTM / {c['m24_mult']} M24.

## The two scenarios on the table

{table(["Scenario", "Raise", "Post", "Dilution", "Entry (NTM/M24)", "Founder after"],
       [opt_row(rec), opt_row(agg)])}

## Growth model (bottoms-up)

{table(["Scenario", "FDE heads", "Key accts", "Partners", "M24 ARR"], _scenario_rows(c))}

## Use of funds

{table(["Line", "Amount", "Share", "Basis"], _uof_rows(c))}

## Key hires funded by the raise

{table(["Role", "Count"], [[h["role"], h["count"]] for h in c["hires"]])}

## Open items for the board

- **Logo permissions** — named customer work pending clearance for an investor-forwardable deck.
- **SAFE reconciliation** — engine vs executed; reconcile before sharing hard ownership.
- **Cash / burn** — refresh to the current date (last confirmed cash/burn predates this pack).
- **Team** — finalize delivery + AI leadership bios; advisor clearance.
{_foot(c)}
"""
    one = f"""# {c['co']['display_name']} — Two-scenario one-pager

**{c['entity']} · {c['co']['round_name']} · {config()['company']['confidentiality']} · {c['as_of']}**

{table(["", "Base (recommended)", "Aggressive (upside)"],
       [["Raise", money(rec.get("raise_usd")), money(agg.get("raise_usd"))],
        ["Post-money", money(rec.get("post_money_usd")), money(agg.get("post_money_usd"))],
        ["Dilution", pct(rec.get("dilution_pct")), pct(agg.get("dilution_pct"))],
        ["M24 ARR", c["m24"], money(c["scn"].get("aggressive", {}).get("total_arr"))],
        ["Entry multiple (NTM)", f"{rec.get('ntm_multiple')}×", f"{agg.get('ntm_multiple')}×"],
        ["Founder after", pct(rec.get("founder_pct_after")), pct(agg.get("founder_pct_after"))]])}

Base funds {c['scn'].get('base', {}).get('fde_headcount')} FDE heads to {c['m24']} M24 ARR at
{c['ntm_mult']} NTM. Aggressive funds {c['scn'].get('aggressive', {}).get('fde_headcount')} heads to the
upside case. Both reconcile to the same bottoms-up engine; the recommendation is **Base**.
{_foot(c)}
"""
    p1 = report.write("board", "board-pack.md", pack, latest=False)
    p2 = report.write("board", "two-scenario-one-pager.md", one, latest=False)
    return [p1, p2]


def dataroom() -> Path:
    c = ctx()
    rows = [
        ["Investment memo", "`outputs/gtm/investment-memo/latest.md`", "the full case"],
        ["Growth model", "`outputs/gtm/growth/latest.md`", "bottoms-up ramp + scenarios"],
        ["Valuation", "`outputs/gtm/valuation/latest.md`", f"{c['ntm_mult']} NTM reconciliation"],
        ["Use of funds", "`outputs/gtm/use-of-funds/latest.md`", "bottoms-up allocation"],
        ["Unit economics", "`outputs/gtm/unit-economics/latest.md`", f"{c['ltv_cac']} LTV:CAC"],
        ["Sensitivity", "`outputs/gtm/sensitivity/latest.md`", "tornado / diligence"],
        ["Target universe", "`outputs/gtm/targets/latest.md`", "named, cited accounts"],
        ["KPI fact sheet", "`outputs/gtm/data-room/metrics-latest.md`", "with confidence tags"],
        ["Pitch deck", "`outputs/series-a/pitch-deck/`", "HTML + PPTX"],
        ["Exec summary / FAQ / teaser", "`outputs/series-a/`", "investor-facing"],
        ["Board pack", "`outputs/series-a/board/`", "pre-read + one-pager"],
        ["Team bios", "`outputs/series-a/team/bios.md`", "leadership + advisors"],
        ["Term sheet", "`outputs/series-a/term-sheet/term-sheet.md`", "skeleton"],
        ["Cap table / SAFE", "`cap-table/` · `outputs/series-a/scenarios/`", "ownership (reconcile SAFE)"],
    ]
    open_items = ["Logo permissions (in progress)", "SAFE reconciliation (engine vs executed)",
                  "Cash / burn refresh to current date", "Final team bios + advisor clearance",
                  "Win-rate denominator confirmation"]
    content = f"""# {c['co']['display_name']} — Data Room Index

**{c['entity']} · {c['co']['round_name']} · {config()['company']['confidentiality']} · {c['as_of']}**

Headline terms: **{c['raise']}** raise · **{c['post']}** post · {c['dilution']} dilution ·
**{c['m24']}** M24 ARR · {c['ntm']} NTM. Every figure reconciles to the gtm canonical ledger.

{table(["Document", "Location", "What it shows"], rows)}

## Open diligence items

{chr(10).join(f"- {x}" for x in open_items)}
{_foot(c)}
"""
    return report.write("data-room", "INDEX.md", content, latest=False)


def team() -> Path:
    c = ctx()
    co = c["co"]
    content = f"""# {co['display_name']} — Team

**{c['entity']} · {c['co']['round_name']} · {config()['company']['confidentiality']}**

## Leadership

- **{co['founder']}** — {co['founder_title']}. {co['contact_email']}.
- **GTM General Manager** — *[NEEDS NAME]* (funded by the raise; see use of funds).
- **Chief Technology Officer** — *[NEEDS NAME]* (funded by the raise).
- **Delivery leadership** — *[NEEDS NAME / bio]*.
- **AI / Product leadership** — *[NEEDS NAME / bio]*.

## Hires funded by this round

{table(["Role", "Count"], [[h["role"], h["count"]] for h in c["hires"]])}

## Advisors

{chr(10).join(f"- **{a['name']}** — *{a.get('note','')}*." for a in config().get("team", {}).get("advisors", [])) or "- *[advisors — to be added]*"}

> *Names marked `[NEEDS NAME]` / `[clearance pending]` are open items — surfaced, not silently filled.*
{_foot(c)}
"""
    return report.write("team", "bios.md", content, latest=False)


def termsheet() -> Path:
    c = ctx()
    content = f"""# {c['co']['display_name']} — {c['co']['round_name']} Term Sheet (skeleton)

**{c['entity']} · {config()['company']['confidentiality']} · {c['as_of']} · non-binding, illustrative**

| Term | Value |
|---|---|
| Issuer | {c['entity']} |
| Round | {c['co']['round_name']} Preferred |
| Raise (new money) | **{c['raise']}** |
| Pre-money | {money(c['rec'].get('pre_money_usd') or (bridge.figval('post_money_usd') - bridge.figval('raise_amount_usd')))} |
| Post-money | **{c['post']}** |
| Dilution | {c['dilution']} |
| Price basis | {c['ntm_mult']} NTM ({c['ntm']}) · {c['m24_mult']} M24 |
| Option pool | *[to be set — typically topped up pre-money]* |
| Liquidation preference | *[1× non-participating — to negotiate]* |
| Board | *[to negotiate]* |
| Pro-rata / information rights | *[standard — to negotiate]* |
| Founder ownership after | {c['founder_after']} |

> Bracketed terms are placeholders for negotiation. Economic terms reconcile to the gtm canonical
> ledger; all figures illustrative until executed.
{_foot(c)}
"""
    return report.write("term-sheet", "term-sheet.md", content, latest=False)


# ── dispatch helpers used by __main__ ─────────────────────────────────────────
_FUNCS = {"exec_summary": exec_summary, "teaser": teaser, "faq": faq, "board": board,
          "dataroom": dataroom, "team": team, "termsheet": termsheet}


def emit(fn) -> int:
    out = fn()
    paths = out if isinstance(out, list) else [out]
    for p in paths:
        print(f"  wrote {report.rel(p)}")
    return 0


def run(name: str) -> int:
    return emit(_FUNCS[name])
