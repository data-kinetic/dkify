"""`gtm` / `python -m gtm` dispatcher.

Usage: gtm <command> [scenario]
  ingest <f> build the snapshot from a CRM deals dump (jsonl) or MCP results (json)
  crm        summarize the latest CRM snapshot
  ci         pull the target universe (intelligence backend) → outputs/gtm/targets/
  forecast   realistic Base-case revenue forecast (2 motions, universe-grounded) → outputs/gtm/growth/
  model      bottoms-up ARR build → outputs/gtm/growth/
  scenarios  Conservative/Base/Aggressive → outputs/gtm/scenarios/
  unitecon   CAC/LTV/payback/margin → outputs/gtm/unit-economics/
  usefunds   use-of-funds plan → outputs/gtm/use-of-funds/
  valuation  ARR×multiple reconciled to the round → outputs/gtm/valuation/
  round      financing options (raise size → expansion → dilution/multiples) → outputs/gtm/valuation/
  memo       investment-case memo → outputs/gtm/investment-memo/
  allocate   capital-allocation harness — spend patterns → ARR/efficiency → outputs/gtm/allocation/
  sensitivity tornado — driver → M24 ARR / valuation swing → outputs/gtm/sensitivity/
  dataroom   generate the diligence pack (KPI sheet, terms, index) → outputs/gtm/data-room/
  publish    write all key values to the database for the dashboard
  dashboard  provision Metabase (investor + ops dashboards) from the published tables
  validate   reconcile the raise figures + check every figure traces to a source
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from . import allocate, ci, forecast, ingest, metabase, model, round as roundmod, scenarios, sensitivity, snapshot, store, unit_econ, usefunds, valuation, validate as validatemod, db
from ._ctx import config
from .report import money, pct, rel, table, write

TODAY = dt.date.today().isoformat()


def _company() -> str:
    """Confidential header label for reports — from config (no hardcoded company name)."""
    c = config().get("company", {}) or {}
    names = c.get("legal_names") or []
    if names:
        return " / ".join(names[:2])
    return c.get("name") or config().get("name", "Company")


def _scenario_arg(rest):
    return rest[0] if rest else None


# ─── renders ──────────────────────────────────────────────────────────
def cmd_crm():
    snap = snapshot.load()
    if not snap:
        print("No CRM snapshot in the gtm pack's data/ directory. Run /gtm.crm (the command pulls via the CRM MCP/CLI).")
        return 1
    s = snap.get("summary", {})
    print(f"  Snapshot {snapshot.latest_path().name} · as-of {snap.get('as_of')}")
    print(f"  deals={s.get('deal_count')}  open=${(s.get('open_pipeline_usd') or 0):,.0f}  "
          f"weighted=${(s.get('weighted_pipeline_usd') or 0):,.0f}  won_ttm=${(s.get('won_ttm_usd') or 0):,.0f}")
    return 0


def cmd_model(rest):
    r = model.build(_scenario_arg(rest))
    seg = table(["Segment", "Customers", "Avg ARR", "ARR"],
                [[s["segment"], s["customers"], money(s["avg_arr"]), money(s["arr"])] for s in r["segments"]])
    ramp = table(["Q" + str(i) for i in range(len(r["arr_ramp_quarterly"]))],
                 [[money(x) for x in r["arr_ramp_quarterly"]]])
    pl = r["pipeline"]
    pl_line = (f"open ${pl['open_pipeline_usd']:,.0f} · won-ttm ${pl['won_ttm_usd']:,.0f} · "
               f"deals {pl['deal_count']} · coverage {r['pipeline_coverage_x']}× of modeled ARR"
               if pl.get("have") else "_no CRM snapshot — pipeline unsourced (run /gtm.crm)_")
    content = f"""# Growth / ARR model — {r['scenario_label']}

**{_company()} · {TODAY} · confidential · scenario `{r['scenario']}`**

> Bottoms-up ARR from the segment mix × pricing, phased to M24. Feeds the cap-table engine's
> `arrRampQuarterly`. Pipeline actuals from the CRM snapshot (the gtm pack's `data/`).

## Headline
- **Total ARR (M24): {money(r['total_arr'])}** across **{r['customers']}** customers
- Gross profit {money(r['gross_profit'])} ({pct(r['gross_margin'])} margin)
- M24 ARR (ramp end): {money(r['m24_arr'])}

## Segment build
{seg}

## ARR ramp (quarterly, → cap-table forecast.arrRampQuarterly)
{ramp}

## Pipeline reconciliation
{pl_line}

## Source
`config.yaml: scenarios/pricing`; CRM snapshot; cap-table engine (forecast). Assumptions in `config.yaml: assumptions`.
"""
    p = write("growth", f"growth-model-{TODAY}.md", content)
    print(f"  {r['scenario_label']}: ARR {money(r['total_arr'])}, {r['customers']} customers. Report: {rel(p)}")
    return 0


def cmd_scenarios():
    scs = scenarios.build()
    legacy = config()["scenarios"].get("legacy_app_targets", {})
    rows = [[s["label"], pct(s["confidence"]), s["fde_headcount"], s["key_accounts"],
             s["molecules_per_account"], s["partners"], money(s["total_arr"]), money(s["gross_profit"])]
            for s in scs]
    t = table(["Scenario", "Confidence", "FDEs", "Key accts", "Units/acct", "Partners", "M24 ARR", "Gross profit"], rows)
    mix = table(["Scenario", "Base", "Partner", "Key accounts"],
                [[s["label"], money(s["split"]["base"]), money(s["split"]["partner"]), money(s["split"]["fde"])] for s in scs])
    ramps = "\n\n".join(f"**{s['label']}** — " + " · ".join(money(x) for x in s["ramp"]) for s in scs)
    addr = scs[0].get("addressable_accounts")
    leg = " · ".join(f"{k} {money(v)}" for k, v in legacy.items()) if legacy else "—"
    content = f"""# Growth scenarios (re-based bottoms-up)

**{TODAY} · confidential · blended GM {pct(config()['scenarios']['blended_gross_margin'])}**

> Each scenario is the **same two-motion forecast engine** run with raise-funded growth levers — the
> raise funds **key-account headcount → key accounts** (expansion into new accounts, bounded by the
> **{addr} addressable** target-universe accounts) + the partner ecosystem. ARR is computed, not assumed.

{t}

## Motion mix at M24 (net-new on the confirmed base)
{mix}

## Quarterly ARR ramp (Q0→M24)
{ramps}

## Source
`config.yaml: scenarios.list[*].drivers` → `gtm.forecast` engine; key accounts grounded in the
configured target universe. Superseded legacy app targets (reference only): {leg}.
"""
    p = write("scenarios", f"scenarios-{TODAY}.md", content)
    print(f"  {len(scs)} scenarios (re-based): " +
          ", ".join(f"{s['label'].split(' ')[0]} {money(s['total_arr'])}" for s in scs))
    print(f"  Report: {rel(p)}")
    return 0


def cmd_unitecon(rest):
    u = unit_econ.compute(_scenario_arg(rest))
    t = table(["Metric", "Tier 1 (private)", "Tier 2 (SaaS)"], [
        ["Gross margin", pct(u["gross_margin_tier1"]), pct(u["gross_margin_tier2"])],
        ["Avg ARR / use case", money(u["avg_arr_tier1"]), money(u["avg_arr_tier2"])],
        ["LTV", money(u["ltv_tier1"]), money(u["ltv_tier2"])],
    ])
    cac_rows = [[("**" + v["label"] + "**" if v["lead"] else v["label"]),
                 v["customers"], money(v["cac"]), f"{v['ltv_cac']}×",
                 f"~{v['payback_months_tier2']}mo", v["note"]] for v in u.get("cac_variants", [])]
    cac_t = table(["CAC basis", "Customers", "CAC", "LTV:CAC", "Tier-2 payback", "Note"], cac_rows) \
        if cac_rows else "_CAC: " + u["cac_basis"] + "_"
    content = f"""# Unit economics

**{TODAY} · confidential · scenario `{u['scenario']}`**

- Blended gross margin **{pct(u['gross_margin_blended'])}** · gross retention {pct(u['retention'])} · NRR {u['nrr']}× · lifetime ~{u['lifetime_years']}y · blended LTV **{money(u.get('ltv_blended'))}**
- **CAC {money(u['cac'])} · LTV:CAC {u['ltv_cac_ratio']}×** (led on actuals — {u['cac_basis']})

### CAC, three ways — lead with the defensible (actuals) figure, modeled is the upside
{cac_t}

{t}

## Source
Margins from `config.yaml: pricing`. CAC numerator = trailing-12mo operating spend from the configured
spend store ({money(u.get('opex_ttm_usd'))} TTM); denominators = {u.get('won_customers_actual')} won customers
(actuals) vs. modeled M24 customers. Opex is total operating spend, so CAC is conservative until
sales+marketing is tagged separately. Retention/NRR are `config.yaml: assumptions`.
"""
    p = write("unit-economics", f"unit-economics-{TODAY}.md", content)
    print(f"  GM {pct(u['gross_margin_blended'])} · LTV:CAC {u['ltv_cac_ratio']}× (lead on actuals). Report: {rel(p)}")
    return 0


def cmd_usefunds():
    uf = usefunds.build()
    rows = [[a["category"], pct(a["pct"]), money(a["amount_usd"]), a["basis"]] for a in uf["allocations"]]
    t = table(["Category", "%", "Amount", "Basis"], rows)
    hires = "\n".join(f"- {h['count']}× {h['role']}" for h in uf["hires"])
    content = f"""# Use of funds

**{TODAY} · confidential · raise {money(uf['raise_amount_usd'])} into {uf['entity']} ({pct(uf['dilution_pct'])})**

{t}

**Total allocated:** {money(uf['total_allocated'])}

## Key hires
{hires}

## Source
`config.yaml: use_of_funds` (bridge split + categories + hires).
Raise = `config.yaml: raise.canonical`.
"""
    p = write("use-of-funds", f"use-of-funds-{TODAY}.md", content)
    print(f"  {money(uf['raise_amount_usd'])} allocated. Report: {rel(p)}")
    return 0


def cmd_valuation():
    v = valuation.value()
    sens = table(["ARR", "Multiple", "Valuation"],
                 [[money(s["arr"]), f"{s['multiple']}×", money(s["valuation"])] for s in v["sensitivity"]])
    verdict = "✓ within ±15% of the round" if v["consistent"] else "⚠ outside ±15% — reconcile"
    b = v.get("comp_band") or {}
    band_str = f"{b.get('low')}× / {b.get('median')}× / {b.get('high')}×" if b else "—"
    em = v["entry_multiples"]
    floor_note = ("— at/below the band floor, an explicit discount for unproven paid-GTM"
                  if v["at_or_below_band_floor"] else "— within the comp band")
    content = f"""# Valuation

**{TODAY} · confidential · priced on {v['basis'].upper()} forward-ARR**

- NTM ARR (M12) **{money(v['ntm_arr'])}** × **{v['forward_multiple']}×** = implied **{money(v['implied_valuation'])}**
- Round post-money **{money(v['round_post_money'])}** ({money(v['raise_amount'])} @ {pct(v['dilution_pct'])}, {v['entity']})
- Δ vs round: **{pct(v['delta_pct'])}** — {verdict}
- **Entry multiples the round implies: {em['ntm_multiple']}× NTM · {em['m24_multiple']}× M24** {floor_note}.

## Why NTM, and why this multiple
Trailing ARR is too small a base to multiply credibly; we price on **forward (NTM) ARR** like the
vertical-AI Series A market. Comp band (NTM forward-ARR): **{band_str}** (low/median/high) from
`config.yaml: valuation_comps`. Sitting at/below the floor is the deliberate haircut for unproven paid-GTM;
on the **M24 build the entry is {em['m24_multiple']}×**. Comp median Series A post-money ≈ {money(v['median_series_a_post_usd'])}.

## Sensitivity (±20% NTM ARR)
{sens}

## Source
Comp set + band: `config.yaml: valuation_comps` (researched, cited; see `/gtm.compset`). Reconcile mirrors
the cap-table engine's ±15% band. Raise = `config.yaml: raise.canonical`.
"""
    p = write("valuation", f"valuation-{TODAY}.md", content)
    print(f"  {v['basis'].upper()} {money(v['ntm_arr'])} × {v['forward_multiple']}× → {money(v['implied_valuation'])} vs post {money(v['round_post_money'])} ({verdict}; {em['ntm_multiple']}× NTM / {em['m24_multiple']}× M24). Report: {rel(p)}")
    return 0


def cmd_memo(rest):
    f = forecast.compute()
    scs = forecast.scenarios()
    u = unit_econ.compute("base")
    uf = usefunds.build()
    mkt = config().get("market", {})
    uni = ci.load() or {}
    d = f.get("ci_drivers") or {}
    rnd = roundmod.model()
    base = next((s for s in scs if s.get("recommended")), scs[0])
    sens_top = sensitivity.compute()["rows"][0]   # widest M24 swing — the case's load-bearing driver

    ladder = table(["Scenario", "Hires→key accts", "Partners", "M24 ARR"],
                   [[s["label"], f"{s['fde_headcount']}→{s['key_accounts']}", s["partners"], money(s["total_arr"])]
                    for s in scs])
    ropts = table(["Option", "Raise", "Post", "Dilution", "Founder", "NTM/M24 mult", "Funds"],
                  [[o["label"], money(o["raise_usd"]), money(o["post_money_usd"]), pct(o["dilution_pct"]),
                    pct(o["founder_pct_after"]), f"{o['ntm_multiple']}×/{o['m24_multiple']}×",
                    rnd["scenarios"][o["funds_scenario"]]["label"].split(" ")[0]] for o in rnd["options"]])
    mot = f["motion_won_actuals"] or {}
    motline = " · ".join(f"{k} {money(v['usd'])}/{v['count']}w" for k, v in mot.items()) or "—"
    # Provenance-honest opportunity figure: report per-unit revenue-at-risk when the backend carries it,
    # fall back to a company-revenue estimate only when it does not — never label one as the other.
    _risk, _est = d.get("total_revenue_at_risk_musd"), d.get("total_revenue_est_musd")
    _use_est = _est is not None and _risk is None
    opp_label = "addressable customer revenue (est)" if _use_est else "addressable revenue-at-risk"
    opp_value = money(((_est if _use_est else _risk) or 0) * 1_000_000)
    opp_uni = (f"- **{uni.get('account_count','—')} named accounts · {uni.get('molecule_count','—')} expansion units** from the "
               f"target universe — **{d.get('addressable_accounts','—')} addressable** (Tier A/B).\n"
               f"- **{opp_value}** of {opp_label}; "
               f"top accounts carry **~{d.get('runway_molecules_per_account','—')} expansion units each** — a deep "
               f"land-and-expand runway.\n") if uni else ""
    content = f"""# Investment memo — {_company()}

**{TODAY} · confidential**

## Premise
<!-- TODO: 2-3 sentences — what the company sells, to whom, and the wedge that makes it defensible. -->

## Opportunity — a named, scored target universe
{opp_uni}- {mkt.get('example_segment','—')} TAM {money(mkt.get('tam_2025_usd'))} → {money(mkt.get('tam_2031_usd'))} ({pct(mkt.get('cagr'))} CAGR); catalyst: {mkt.get('catalyst','—')}.

## Traction (confirmed)
- **{money(f['confirmed_base_usd'])} ARR** today (CRM won, TTM) · win rate **{pct(f['win_rate'])}** · motion split (won): {motline}.
- Proven both motions: **partner-led** + **key-account** land-and-expand.

## Growth — bottoms-up, two motions on the confirmed base
- **Base case M24 ARR {money(f['m24_realistic_arr'])}** — base {money(f['base_series'][-1])} / partner {money(f['partner_series'][-1])} / key accounts {money(f['fde_series'][-1])}.
- Key accounts grounded in the universe: {f['fde_key_accounts_m24']} accounts × {f['fde_molecules_per_account_m24']} units (of ~{d.get('runway_molecules_per_account','—')} runway) × use-cases at Tier-1 pricing.

### Scenario ladder — the raise funds expansion into new accounts
{ladder}

_Sensitivity: the case rests most on **{sens_top['label'].lower()}** (±{money(sens_top['m24_swing']//2)} on M24 ARR). Full tornado: `../sensitivity/latest.md`._

## Unit economics
- Blended GM **{pct(u['gross_margin_blended'])}** · LTV:CAC **{u['ltv_cac_ratio']}×** · NRR {u['nrr']}×.

## The ask — financing options
NTM ARR (M12) **{money(rnd['ntm_arr'])}** · founder pre-round **{pct(rnd['founder_pct_pre'])}**. The Base case is a
**{rnd['options'][0]['ntm_multiple']}× NTM** price at the current post — but only **{rnd['options'][0]['m24_multiple']}× the M24 build**, so capital sizing is a live choice:

{ropts}

- Current plan: raise **{money(uf['raise_amount_usd'])}** into **{uf['entity']}** at **{pct(uf['dilution_pct'])}** — funds the **Base** case.
- Bigger ambition (Aggressive, {money(scs[-1]['total_arr'])}) needs ~{money(rnd['funding']['aggressive']['capital_need_usd'])} → a larger round.

## Sources
CRM pipeline (win rate, motion split, confirmed ARR) · target universe ·
`config.yaml` pricing + scenario drivers · spend-store actuals · cap-table engine. Run `/gtm.validate`.
"""
    p = write("investment-memo", f"investment-memo-{TODAY}.md", content)
    print(f"  Investment memo assembled (Base {money(f['m24_realistic_arr'])}, {len(scs)} scenarios, {len(rnd['options'])} round options). Report: {rel(p)}")
    return 0


def _ci_grounding_line(r):
    d = r.get("ci_drivers")
    if not d:
        return ("- Key accounts/units from `config.yaml: forecast.motions.fde` "
                "_(no target universe — run `/gtm.targets` to ground them in the intelligence backend)_.")
    rev = d.get("total_revenue_est_musd") or d.get("total_revenue_at_risk_musd")
    rev_clause = f"; addressable customer revenue (est) {money(rev * 1_000_000)}" if rev else ""
    runway = d.get("runway_molecules_per_account")
    mol_clause = (f"~{runway} expansion units/account (runway), modeling {r['fde_molecules_per_account_m24']} "
                  f"as the portfolio average" if runway else
                  f"median {r['fde_molecules_per_account_m24']} expansion unit(s)/account")
    return (f"- **Key accounts grounded in the target universe** ({d.get('source')}): "
            f"{d.get('addressable_accounts')} addressable accounts → "
            f"{r['fde_key_accounts_m24']} modeled at M24 (capacity bound); {mol_clause}{rev_clause}.")


def cmd_ci():
    if not ci.enabled():
        print("  Target universe disabled (sources.customer_intelligence.enabled: false).")
        print("  The forecast will fall back to config.yaml: forecast.motions.fde drivers.")
        return 0
    u = ci.build_universe()
    d = ci.drivers(u) or {}
    accts = u["accounts"]

    # Provenance-honest revenue label: a backend that carries per-unit revenue-at-risk reports it as
    # such; only a backend that lacks it falls back to a company-revenue estimate. Never label one as
    # the other.
    have_risk = d.get("total_revenue_at_risk_musd") is not None
    have_est = d.get("total_revenue_est_musd") is not None
    use_est = have_est and not have_risk
    rev_label = "customer revenue (est)" if use_est else "revenue-at-risk"
    rev_total = d.get("total_revenue_est_musd") if use_est else d.get("total_revenue_at_risk_musd")

    def _rev(a):
        v = a.get("revenue_est_musd") if use_est else a.get("revenue_at_risk_musd")
        return money(v * 1_000_000) if v else "—"
    rows = [[a.get("rank"), a["company"], a.get("ticker"), a.get("best_tier"),
             a.get("exposure"), a.get("at_risk_molecules"), _rev(a),
             a.get("soonest_loe_months") or "—", a.get("archetype")] for a in accts[:25]]
    t = table(["#", "Account", "Ticker", "Tier", "Exposure", "Expansion units",
               rev_label.title(), "Soonest event (mo)", "Archetype"], rows)
    mol_lines = []
    for a in accts[:8]:
        for m in a.get("molecules", []):
            mol_lines.append([a.get("ticker"), m.get("brand"), m.get("molecule"),
                              m.get("therapeutic_area"), m.get("tier"), m.get("composite"),
                              m.get("loe_months"),
                              (money(m["market_usd_m"] * 1_000_000) if m.get("market_usd_m") else "—")])
    mt = table(["Account", "Brand", "Unit", "Segment", "Tier", "Composite", "Event (mo)", "Market"],
               mol_lines)
    content = f"""# Target universe — key accounts

**{_company()} · {TODAY} · confidential**

> The named **key accounts** and **expansion units** behind the key-account (FDE) motion, pulled from the
> configured intelligence backend. Source: `{u['source']}`.

## Coverage
- **{u['account_count']} accounts · {u['molecule_count']} units** in the universe.
- Addressable (Tier {", ".join(config()['sources']['customer_intelligence']['viable_tiers'])}):
  **{d.get('addressable_accounts','—')} accounts** ({d.get('tierA_accounts','—')} Tier-A) ·
  median **{d.get('median_molecules_per_account','—')} expansion units/account** ·
  addressable {rev_label} **{money((rev_total or 0) * 1_000_000)}**.

## Key accounts (by exposure)
{t}

## Named units behind the top accounts (land-and-expand surface)
{mt}

## How this feeds the model
These addressable accounts cap the key-account motion's `key_accounts_m24`, and the median
expansion-unit count sets `molecules_per_account_m24` in `/gtm.forecast` — the key-account revenue is
grounded in this universe, not an assumption.

## Source
The configured intelligence backend (`{u['source']}`) — `/companies`, `/targets`, `/buyers`. Read-only;
snapshot cached in the gtm pack's `data/` (gitignored).
"""
    p = write("targets", f"target-universe-{TODAY}.md", content)
    print(f"  Target universe: {u['account_count']} accounts / {u['molecule_count']} units "
          f"(addressable {d.get('addressable_accounts','—')}, median {d.get('median_molecules_per_account','—')} units/acct).")
    print(f"  Source: {u['source']}")
    print(f"  Report: {rel(p)}  ·  snapshot: {rel(Path(u['path']))}")
    return 0


def cmd_forecast():
    r = forecast.compute()
    ramp = table(["Q" + str(i) for i in range(len(r["ramp"]))], [[money(x) for x in r["ramp"]]])
    mot = r["motion_won_actuals"] or {}
    motline = " · ".join(f"{k}: {v['count']} won / {money(v['usd'])}" for k, v in mot.items()) or "—"
    scs = forecast.scenarios()
    lad = table(["Scenario", "FDEs", "Key accts", "Units/acct", "Partners", "M24 ARR", "vs Base"],
                [[s["label"], s["fde_headcount"], s["key_accounts"], s["molecules_per_account"],
                  s["partners"], money(s["total_arr"]),
                  "—" if s["recommended"] else f"{(s['total_arr']/r['m24_realistic_arr']-1)*100:+.0f}%"]
                 for s in scs])
    addr = r.get("addressable_accounts")
    content = f"""# Revenue forecast — Base case + re-based scenario ladder (bottoms-up)

**{_company()} · {TODAY} · confidential**

> Grounded in CRM actuals + the go-forward pricing matrix + the configured target universe. Two motions
> drive net-new ARR on the confirmed base. The scenario ladder below is the **same engine** run at
> different raise-funded expansion levels.

## Confirmed today (CRM)
- **Confirmed ARR base: {money(r['confirmed_base_usd'])}** (won, TTM) · win rate **{pct(r['win_rate'])}**
- Motion split (won): {motline}

## Base case → M24 ARR **{money(r['m24_realistic_arr'])}**
- Partner-led (Tier-2): {money(r['arr_per_logo'])}/logo · Key-account (Tier-1): {money(r['arr_per_account_m24'])}/account at M24
{_ci_grounding_line(r)}
- Quarterly ARR ramp (base + partner + key accounts):

{ramp}

## Scenario ladder — expansion funded by the raise
The raise funds **key-account headcount → key accounts** (each hire supports {config()['forecast']['motions']['fde'].get('fde_capacity_accounts',3)} accounts)
and the partner ecosystem. Key-account expansion is bounded by the **{addr} addressable** target-universe accounts.

{lad}

## Source
CRM snapshot (win rate, motion split); `config.yaml: forecast.motions` + `pricing` (go-forward);
key accounts grounded in the target universe. Scenario drivers in `config.yaml: scenarios.list[*].drivers`.
"""
    p = write("growth", f"forecast-{TODAY}.md", content)
    print(f"  Base M24 ARR {money(r['m24_realistic_arr'])} (confirmed base {money(r['confirmed_base_usd'])}, win {pct(r['win_rate'])}).")
    print("  Ladder: " + ", ".join(f"{s['label'].split(' ')[0]} {money(s['total_arr'])}" for s in scs))
    print(f"  Report: {rel(p)}")
    return 0


def cmd_round():
    r = roundmod.model()
    rows = []
    for o in r["options"]:
        rows.append([
            o["label"], money(o["raise_usd"]), money(o["post_money_usd"]), pct(o["dilution_pct"]),
            pct(o["founder_pct_after"]), f"{o['ntm_multiple']}× / {o['m24_multiple']}×",
            f"{r['scenarios'][o['funds_scenario']]['label'].split(' ')[0]} ({money(o['funds_scenario_arr'])})",
            "✓" if o["covers_need"] else "short",
        ])
    t = table(["Option", "Raise", "Post-money", "Dilution", "Founder after",
               "Entry mult (NTM/M24)", "Funds → M24", "Covers cost"], rows)
    fund = table(["Scenario", "FDEs", "Partners", "Key accts", "24-mo capital need", "M24 ARR"],
                 [[s["label"], s["fde_headcount"], s["partners"], s["key_accounts"],
                   money(r["funding"][sid]["capital_need_usd"]), money(s["total_arr"])]
                  for sid, s in r["scenarios"].items()])
    content = f"""# Round options — financing the re-based ladder

**{_company()} · {TODAY} · confidential**

> The raise **size** funds expansion (key-account + partner headcount → key accounts → ARR). The Base case
> (**{money(r['m24_arr'])}** M24) is a **~{r['options'][0]['ntm_multiple']}× NTM ARR** price at the current
> post — but only **{r['options'][0]['m24_multiple']}× the M24 build** — so sizing and pricing are a real
> choice. NTM ARR (M12) **{money(r['ntm_arr'])}** · founder pre-round **{pct(r['founder_pct_pre'])}**.

## Capital each scenario needs (24-mo GTM team + first paid demand-gen + platform/G&A)
{fund}

## Financing structures
{t}

## Source
`config.yaml: round` (cost model + options); ladder from `gtm.forecast`; founder % from the pro-forma
cap table. Entry multiples on the Base NTM/M24 ARR.
"""
    p = write("valuation", f"round-options-{TODAY}.md", content, latest_name="round-options-latest.md")
    print(f"  {len(r['options'])} options modeled (NTM {money(r['ntm_arr'])}, M24 {money(r['m24_arr'])}). Report: {rel(p)}")
    return 0


def cmd_allocate():
    """Capital-allocation harness — challenge the use of funds: map dollars → motion capacity → the live
    forecast engine → ARR + capital efficiency, compare spend archetypes, and recommend the best split."""
    r = allocate.compute()
    cur, rec, bf, pub = r["current"], r["recommendation"], r["base_facts"], r["published"]
    unc = r["optimizer"]["unconstrained"]
    post_canonical = config()["raise"]["canonical"]["post_money_usd"]

    def mixp(e, k):
        return pct(e["mix"][k] / e["m24_arr"]) if e["m24_arr"] else "—"

    def eff(e):
        return f"{e['efficiency']:.2f}×" if e["efficiency"] else "—"

    def dsig(x):
        return ("−" + money(-x)) if x < 0 else ("+" + money(x))

    # 1. spend-pattern scenarios (archetypes + recommendation) — raises in table cells (validate-safe)
    scen = table(["Scenario", "Direct heads", "Key accts", "Partner spend", "Key hires", "M24 ARR",
                  "Direct mix", "Partner mix", "Implied raise", "Dilution", "Capital eff"],
                 [[e["label"], e["direct_heads"], e["key_accounts"],
                   f"{e['partner_mode']} {money(e['lines']['partner'])}", money(e["lines"]["key_hires"]),
                   money(e["m24_arr"]), mixp(e, "fde"), mixp(e, "partner"),
                   money(e["raise_usd"]), pct(e["dilution_pct"]), eff(e)]
                  for e in r["archetypes"] + [rec]])

    # 2. use-of-funds reallocation: published bridge split vs recommended bottoms-up
    rl = rec["lines"]
    realloc = table(["Line", "Published (bridge split)", "Recommended (bottoms-up)", "Δ"], [
        ["Direct GTM (sales/delivery heads)", money(pub["sales_acceleration"]), money(rl["direct_gtm"]),
         dsig(rl["direct_gtm"] - pub["sales_acceleration"])],
        ["Partner (→ programmatic)", money(pub["partner_ecosystem"]), money(rl["partner"]),
         dsig(rl["partner"] - pub["partner_ecosystem"])],
        ["Key hires (leadership)", money(pub["key_hires"]), money(rl["key_hires"]), dsig(rl["key_hires"])],
        ["Platform / engineering", money(pub["engineering_platform"]), money(rl["platform_rnd"]),
         dsig(rl["platform_rnd"] - pub["engineering_platform"])],
        ["G&A / runway", money(0), money(rl["gna_runway"]), dsig(rl["gna_runway"])],
        ["Demand-gen (first paid GTM)", money(0), money(rl["demand_gen"]), dsig(rl["demand_gen"])],
    ])

    # 3. efficiency frontier (sweep direct heads)
    fr_rows = []
    for e in r["frontier"]:
        tag = " ← rec" if e["direct_heads"] == rec["direct_heads"] else (
            " ← saturation" if e["direct_heads"] == bf["saturation_heads"] else "")
        fr_rows.append([f"{e['direct_heads']}{tag}", e["key_accounts"], money(e["m24_arr"]),
                        money(e["raise_usd"]), pct(e["dilution_pct"]), eff(e)])
    frontier = table(["Direct heads", "Key accts", "M24 ARR", "Implied raise", "Dilution", "Capital eff"], fr_rows)

    overstate = pub["partner_ecosystem"] / cur["lines"]["partner"] if cur["lines"]["partner"] else 0
    ceil_m = (r["optimizer"]["raise_ceiling_usd"] or 0) / 1e6

    content = f"""# Capital allocation — challenging the use of funds

**{_company()} · {TODAY} · confidential**

> Maps each dollar to motion capacity through the live forecast engine, so spend patterns are judged on the
> ARR + capital efficiency they actually produce — not a top-down split. **The harness never mutates config**;
> every figure here is an option. Current canonical plan: {money(bf['canonical_raise'])} / {money(post_canonical)}.
> Addressable universe: **{bf['addressable']} key accounts** (the direct-motion ceiling).

## The finding — the partner line is ~{overstate:.1f}× its real cost
The published use-of-funds puts **{money(pub['partner_ecosystem'])}** into the partner ecosystem, but the
partner motion's real cost (channel managers at the modeled ratio) is only **{money(cur['lines']['partner'])}**
— a ~{overstate:.1f}× overstatement — while **key hires get {money(pub['key_hires'])}**. Reallocating the
difference into the direct motion and funding the leadership hires is unambiguously more capital-efficient.

## Spend-pattern scenarios
{scen}

_Capital eff = net-new M24 ARR ÷ implied raise · mix = share of M24 ARR from each motion · the implied raise
flexes to each plan's bottoms-up 24-month need, and dilution prices off that plan's NTM ARR._

## Use-of-funds reallocation (recommended vs published)
{realloc}

## Model impact vs the current plan
- **M24 ARR** {money(cur['m24_arr'])} → builds to {money(rec['m24_arr'])} under the recommendation.
- **Motion mix:** partner share {mixp(cur,'partner')} → {mixp(rec,'partner')} · direct {mixp(cur,'fde')} → {mixp(rec,'fde')}.
- **Capital efficiency:** {eff(cur)} → {eff(rec)} net-new ARR per $1 raised.
- **Round (raise flexes):** implied raise {money(cur['raise_usd'])} → {money(rec['raise_usd'])}, dilution {pct(cur['dilution_pct'])} → {pct(rec['dilution_pct'])} — valuation scales with the ARR the capital builds, tempering dilution despite the larger raise.
- **Key hires:** {money(cur['lines']['key_hires'])} → {money(rec['lines']['key_hires'])} (leadership funded explicitly).

## Efficiency frontier (direct heads swept · programmatic partners · hires funded)
{frontier}

Efficiency improves with every direct head until the **{bf['addressable']}-account universe saturates at
~{bf['saturation_heads']} heads** ({money(unc['raise_usd'])} need, {eff(unc)}); beyond that, ARR is capped and
efficiency falls. The headline recommendation stays inside a realistic ~${ceil_m:.0f}M envelope; the frontier
shows the full trade-off if you choose to go bigger.

## Recommendation
**{rec['label']}** — {rec['direct_heads']} direct heads ({rec['key_accounts']} key accounts); partners run
**programmatic** ({money(rec['lines']['partner'])} vs the published {money(pub['partner_ecosystem'])}); leadership
funded ({money(rec['lines']['key_hires'])}). Builds **{money(rec['m24_arr'])} M24 ARR** at **{eff(rec)}** capital
efficiency for an implied raise of **{money(rec['raise_usd'])}** ({pct(rec['dilution_pct'])} dilution). The
canonical round can be sized to any point on the frontier (current plan: {money(bf['canonical_raise'])} /
{money(post_canonical)}); this is the efficiency-optimal pick within the ~${ceil_m:.0f}M envelope.

## Sources
`config.yaml: capital_planning` (role costs, archetypes — ASSUMPTION inputs) · the live `forecast.compute()`
engine · the configured target universe. Funding-only model: direct heads conflate role types at one loaded
rate. Run `/gtm.validate`.
"""
    p = write("allocation", f"allocation-{TODAY}.md", content)
    print(f"  Capital allocation: {len(r['archetypes'])} archetypes + optimizer over {len(r['frontier'])} points.")
    print(f"  Finding: partner line {money(pub['partner_ecosystem'])} is ~{overstate:.1f}× the motion's real cost {money(cur['lines']['partner'])}.")
    print(f"  Recommendation: {rec['direct_heads']} direct heads → {money(rec['m24_arr'])} M24 at {eff(rec)} eff (implied raise {money(rec['raise_usd'])}). Report: {rel(p)}")
    return 0


def cmd_sensitivity():
    """Tornado sensitivity — how each load-bearing driver moves M24 ARR + the implied valuation. The
    diligence-proofing answer to "which assumptions is this case resting on, and by how much?\""""
    s = sensitivity.compute()
    base = s["base"]
    rows = table(["Driver", "Confidence", "Range tested", "M24 ARR (low → high)", "Implied valuation (low → high)", "M24 swing"],
                 [[r["label"], r["confidence"], f"{r['down_disp']} → {r['up_disp']}",
                   f"{money(r['m24_down'])} → {money(r['m24_up'])}",
                   f"{money(r['val_down'])} → {money(r['val_up'])}", money(r["m24_swing"])]
                  for r in s["rows"]])
    content = f"""# Sensitivity — tornado on the load-bearing drivers

**{_company()} · {TODAY} · confidential**

> Each driver perturbed to a plausible down/up value on the live forecast + valuation engine; the Base
> case is unchanged. Ordered by M24-ARR swing (widest first). **Base: M24 ARR {money(base['m24'])} · NTM
> ARR {money(base['ntm'])} · implied valuation {money(base['val'])}** (NTM × entry multiple).

{rows}

## How to read this
- **Confidence** — `CONFIRMED` (CRM/cited actual), `MODELED` (a modeling choice), `ASSUMPTION` (a
  market/pricing input). The widest swings on `ASSUMPTION` rows are where diligence should push hardest.
- The entry-multiple row moves the **valuation only**, not the build.

_Regenerated by `/gtm.sensitivity`; reconciles to `FACTS.md` (Base column = canonical M24/NTM)._
"""
    p = write("sensitivity", f"sensitivity-{TODAY}.md", content)
    flag = "" if s["restored_ok"] else "  ⚠ config not restored to base — investigate"
    print(f"  Sensitivity tornado: {len(s['rows'])} drivers, base M24 {money(base['m24'])}.{flag}")
    print(f"  Widest swing: {s['rows'][0]['label']} (±{money(s['rows'][0]['m24_swing']//2)} M24). Report: {rel(p)}")
    return 0


def cmd_dataroom():
    """Generate the diligence pack from the canonical model, so it can never drift from the figures of
    record. Emits a KPI fact sheet, a round-terms sheet, and a diligence index — all under
    outputs/gtm/data-room/*latest.md, so `gtm.validate` reconciles them like any other output."""
    facts = {f["key"]: f for f in validatemod.canonical_facts()}
    f = forecast.compute()
    u = unit_econ.compute("base")
    uf = usefunds.build()
    rnd = roundmod.model()
    uni = ci.load() or {}
    d = f.get("ci_drivers") or {}
    can = config()["raise"]["canonical"]

    def fx(key):  # canonical display value, by ledger key — single source of truth
        return facts.get(key, {}).get("display", "—")

    def cf(key):  # canonical confidence tag (provenance), by ledger key
        return facts.get(key, {}).get("confidence", "—")

    kpi = table(["Metric", "Value", "Confidence", "Basis"], [
        ["ARR today (confirmed)", money(f["confirmed_base_usd"]), "CONFIRMED", "CRM won, TTM"],
        ["Win rate", fx("win_rate"), cf("win_rate"), "CRM won/(won+lost)"],
        ["Base M24 ARR", fx("m24_base_arr_usd"), cf("m24_base_arr_usd"), "bottoms-up forecast, two motions"],
        ["NTM ARR (M12)", fx("ntm_arr_usd"), cf("ntm_arr_usd"), "Base ramp mid (S-curve)"],
        ["Blended gross margin", fx("blended_gross_margin"), cf("blended_gross_margin"), "config.scenarios"],
        ["LTV:CAC (defensible)", fx("ltv_cac"), cf("ltv_cac"), "actuals — opex ÷ won customers"],
        ["NRR", f"{u['nrr']}×", "ASSUMPTION", "config.scenarios"],
        ["Key-account ARR / account (M24)", fx("fde_arr_per_account_usd"), cf("fde_arr_per_account_usd"),
         "pricing × expansion units × use-cases"],
    ])
    metrics = f"""# Data room — KPI fact sheet

**{_company()} · {TODAY} · confidential**

> Single source of truth for diligence KPIs. Every figure traces to `FACTS.md` and is regenerated by
> `/gtm.dataroom`; `/gtm.validate` reconciles this sheet to the ledger.
> **Confidence:** `CONFIRMED` (CRM/cited actual) · `DERIVED` (decided from confirmed inputs + comps) ·
> `MODELED` (forecast/valuation output) · `ASSUMPTION` (market/pricing input).

{kpi}
"""

    ropts = table(["Option", "Raise", "Post", "Dilution", "Founder after", "NTM/M24 mult"],
                  [[o["label"], money(o["raise_usd"]), money(o["post_money_usd"]), pct(o["dilution_pct"]),
                    pct(o["founder_pct_after"]), f"{o['ntm_multiple']}×/{o['m24_multiple']}×"] for o in rnd["options"]])
    uses = table(["Use", "Amount", "Share"],
                 [[w.get("category", w.get("label", "—")).replace("_", " ").title(),
                   money(w["amount_usd"]), pct(w["pct"])] for w in uf["allocations"]])
    terms = f"""# Data room — round & terms summary

**{_company()} · {TODAY} · confidential**

> Generated from `config.raise.canonical` + the round model. Reconciles to `FACTS.md`.

## Recommended round
- Raise **{fx('raise_amount_usd')}** into **{can['entity']}** at **{fx('dilution_pct')}** dilution → **{fx('post_money_usd')}** post-money.
- Priced on NTM forward-ARR: **{fx('ntm_entry_multiple')} NTM** · **{fx('m24_entry_multiple')} M24**.
- Founder ownership after: **{pct(rnd['options'][0]['founder_pct_after'])}** (pre-round {pct(rnd['founder_pct_pre'])}).

## Financing options
{ropts}

## Use of funds (24 months)
{uses}
"""

    # Provenance-honest thesis figure (see cmd_memo): revenue-at-risk when the backend carries it.
    _risk, _est = d.get("total_revenue_at_risk_musd"), d.get("total_revenue_est_musd")
    _use_est = _est is not None and _risk is None
    thesis_label = "addressable customer revenue (est)" if _use_est else "addressable revenue-at-risk (cited)"
    thesis_val = money(((_est if _use_est else _risk) or 0) * 1_000_000)
    top = (uni.get("accounts") or [])[:5]
    thesis = ", ".join(f"{a.get('company')} ({a.get('at_risk_molecules')})" for a in top) or "—"
    thesis_block = (f"## Thesis — named opportunity universe\n"
                    f"- **{uni.get('account_count','—')} accounts · {uni.get('molecule_count','—')} units**; "
                    f"**{d.get('addressable_accounts','—')} addressable** (Tier A/B).\n"
                    f"- **{thesis_val}** of {thesis_label}. Top accounts: {thesis}.\n\n") if uni else ""
    index = f"""# Data room — diligence index

**{_company()} · {TODAY} · confidential**

> The model-grounded half of the diligence room. Every linked artifact is generated by the gtm harness
> and reconciles to the canonical ledger (`FACTS.md`) — run `/gtm.validate` to prove it.

## Figures of record
- Raise **{fx('raise_amount_usd')}** @ {fx('dilution_pct')} / **{fx('post_money_usd')}** post into {can['entity']}.
- Base M24 ARR **{fx('m24_base_arr_usd')}** · NTM ARR **{fx('ntm_arr_usd')}** · ARR today {money(f['confirmed_base_usd'])}.

{thesis_block}## Generated diligence artifacts
| Item | Source | Status |
|---|---|---|
| Investment memo | `../investment-memo/latest.md` | ✅ generated |
| KPI fact sheet | `./metrics-latest.md` | ✅ generated |
| Round & terms summary | `./round-terms-latest.md` | ✅ generated |
| Target universe / thesis | `../targets/latest.md` | ✅ generated |
| Growth forecast | `../growth/latest.md` | ✅ generated |
| Scenario ladder | `../scenarios/latest.md` | ✅ generated |
| Sensitivity / tornado | `../sensitivity/latest.md` | ✅ generated |
| Valuation reconciliation | `../valuation/latest.md` | ✅ generated |
| Round options | `../valuation/round-options-latest.md` | ✅ generated |
| Unit economics | `../unit-economics/latest.md` | ✅ generated |
| Use of funds | `../use-of-funds/latest.md` | ✅ generated |

_Refresh: `/gtm.forecast` → `/gtm.valuation` → `/gtm.round` → `/gtm.memo` → `/gtm.dataroom` → `/gtm.validate`._
"""

    p1 = write("data-room", f"metrics-{TODAY}.md", metrics, latest_name="metrics-latest.md")
    p2 = write("data-room", f"round-terms-{TODAY}.md", terms, latest_name="round-terms-latest.md")
    p3 = write("data-room", f"index-{TODAY}.md", index, latest_name="index-latest.md")
    print(f"  Data-room pack generated (3 artifacts, grounded in {len(facts)} canonical figures):")
    for p in (p3, p1, p2):
        print(f"    {rel(p)}")
    print("  Run /gtm.validate to reconcile the pack to the ledger.")
    return 0


def cmd_publish(rest):
    res = store.publish_all(_scenario_arg(rest))
    print(f"  Published to {res['engine']} (run {res['run_date']}): " +
          ", ".join(f"{k}={v}" for k, v in res["rows"].items()))
    return 0


def cmd_dashboard():
    res = metabase.provision()
    if res.get("generated_password"):
        print(f"  Metabase admin created — password saved to .env.local")
        print(f"  (METABASE_ADMIN_PASSWORD={res['generated_password']})")
    for d in res["dashboards"]:
        print(f"  Dashboard '{d['name']}': {d['cards']} cards → {d['url']}")
    for e in res.get("errors", []):
        print(f"  ⚠ {e}")
    print(f"  Open {res['base']}")
    return 0


def cmd_validate(rest=None):
    cfg = config()
    can = cfg["raise"]["canonical"]
    facts_path = validatemod.write_facts_md()
    # Both renderings, on every run. The JSON feed is what the downstream packs read; while
    # only the markdown was written, every consumer defaulted its missing keys to `[verify]`
    # and no output anywhere said the feed had never been produced.
    facts_json = validatemod.write_facts_json()
    print(f"  Canonical raise: {money(can['amount_usd'])} @ {pct(can['dilution_pct'])} / "
          f"{money(can['post_money_usd'])} into {can['entity']}")
    print(f"  Figures ledger refreshed: {rel(facts_path)} + {rel(facts_json)} "
          f"({len(validatemod.canonical_facts())} canonical figures)")

    v = valuation.value()
    print(f"  Valuation reconcile: NTM {money(v['ntm_arr'])} × {v['forward_multiple']}× = "
          f"{money(v['implied_valuation'])} vs post {money(v['round_post_money'])} → "
          f"{'✓ within ±15%' if v['consistent'] else '⚠ outside ±15% — see /gtm.round'}")
    print(f"  CRM snapshot: {'present' if snapshot.have_snapshot() else 'MISSING — run /gtm.crm'}  ·  Database: {db.kind()}")

    findings = validatemod.run()
    blocks, warns = validatemod.V.summarize(findings)
    print(f"\n  Output lint: {blocks} BLOCK · {warns} WARN")
    for f in findings:
        if f.level == validatemod.V.BLOCK:
            print(f"    {f.line()}")
    for f in [x for x in findings if x.level == validatemod.V.WARN][:20]:
        print(f"    {f.line()}")
    if blocks:
        print(f"\n  GATE FAILED — {blocks} blocking drift(s). Fix or regenerate, then re-run /gtm.validate.")
        return 1
    print(f"\n  GATE PASSED — every current output reconciles to the ledger.")
    return 0


_COMMANDS = {
    "ingest": lambda rest: ingest.main(rest),
    "crm": lambda rest: cmd_crm(),
    "ci": lambda rest: cmd_ci(),
    "targets": lambda rest: cmd_ci(),
    "forecast": lambda rest: cmd_forecast(),
    "model": cmd_model,
    "scenarios": lambda rest: cmd_scenarios(),
    "unitecon": cmd_unitecon,
    "usefunds": lambda rest: cmd_usefunds(),
    "valuation": lambda rest: cmd_valuation(),
    "round": lambda rest: cmd_round(),
    "memo": cmd_memo,
    "allocate": lambda rest: cmd_allocate(),
    "sensitivity": lambda rest: cmd_sensitivity(),
    "dataroom": lambda rest: cmd_dataroom(),
    "publish": cmd_publish,
    "dashboard": lambda rest: cmd_dashboard(),
    "validate": lambda rest: cmd_validate(),
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in _COMMANDS:
        print(__doc__)
        return 0 if not argv else 2
    return _COMMANDS[argv[0]](argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
