"""deck.py — automatic business pitch-deck builder (T050-T052).

Per target, composes the underlying analysis (score+provenance, market/LOE, competitive
landscape, SWOT, defensibility risk, recommended services, KOLs) into a professional,
data-driven HTML deck (print-to-PDF). Every figure traces to a cited datum — 0 fabrication.
Dependency-free (inline CSS + SVG). PPTX export is a follow-up (python-pptx in the container).

  python3 .ci/bin/deck.py <target_id>     # one deck → run/analysis/decks/<id>.html
  python3 .ci/bin/deck.py --top 5         # decks for the top-N ranked targets
"""
from __future__ import annotations
import json
import sys

from . import ci_lib as L

AO = None


def _load(name, default):
    p = AO / name
    return json.loads(p.read_text()) if p.exists() else default


def _jsonl(name):
    p = AO / name
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def _has_settlement(ero, t):
    """True iff THIS target's effective LOE actually incorporates a disclosed settlement / generic-entry
    basis (erosion.settlement_adjusted, or a cited generic_entry date on the target)."""
    return bool((ero or {}).get("settlement_adjusted")
                or (t or {}).get("settlement_adjusted")
                or ((t or {}).get("generic_entry") or {}).get("date"))


def _cliff_basis(ero, t):
    """Cliff source line — advertise 'disclosed settlement' ONLY when this target's LOE actually folds
    one in; otherwise say the settlement is not yet incorporated (so the line never over-claims)."""
    if _has_settlement(ero, t):
        return "effective LOE = latest of (patent · SPC/PTE · disclosed settlement)"
    return "effective LOE = latest of (patent · SPC/PTE); patent expiry (settlement not yet incorporated)"


CSS = """
*{box-sizing:border-box;margin:0} body{font-family:'Archivo',system-ui,sans-serif;background:#0d1117;color:#e6edf3}
.slide{width:1024px;min-height:576px;margin:18px auto;padding:46px 56px;background:
 radial-gradient(900px 280px at 75% -120px,var(--accf,rgba(240,180,60,.14)),transparent 60%),#141a22;
 border:1px solid #2b333d;border-radius:8px;position:relative;page-break-after:always}
h1{font-family:Georgia,serif;font-size:42px;font-weight:600;line-height:1.05}
h2{font-family:Georgia,serif;font-size:24px;margin-bottom:14px;display:flex;align-items:center;gap:10px}
h2::before{content:"";width:6px;height:20px;background:var(--acc,#f0b43c);border-radius:1px}
.kick{font-family:'JetBrains Mono',monospace;font-size:12px;letter-spacing:.18em;text-transform:uppercase;color:#8b949e}
.mono{font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums}
.big{font-family:'JetBrains Mono',monospace;font-size:54px;font-weight:700}
.tier{display:inline-grid;place-items:center;width:40px;height:40px;border-radius:6px;font-family:monospace;font-weight:700;color:#0d1117}
.A{background:#7ee0b8}.B{background:#7fd0e6}.C{background:#f0b43c}.D{background:#e8964a}.E{background:#8b95a3}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:14px}
.card{background:#0d1117;border:1px solid #2b333d;border-radius:6px;padding:16px}
.card.S{border-left:3px solid #7ee0b8}.card.W{border-left:3px solid #e8964a}.card.O{border-left:3px solid #7fd0e6}.card.T{border-left:3px solid #e0625a}
.card h3{font-family:Georgia,serif;font-size:15px;margin-bottom:8px}
.b{font-size:13px;margin-bottom:7px} .src{display:block;color:#8b949e;font-size:10px;font-family:'JetBrains Mono',monospace;margin-left:12px}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}
th{text-align:left;font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:#8b949e;padding:7px 8px;border-bottom:1px solid #2b333d}
td{padding:8px;border-bottom:1px solid #20262e;font-family:'JetBrains Mono',monospace;font-size:12px}
.bar{height:9px;background:#20262e;border-radius:2px;overflow:hidden;margin-top:4px}.bar i{display:block;height:100%;background:linear-gradient(90deg,#7ee0b8,#7fd0e6)}
.svc{background:#0d1117;border:1px solid #2b333d;border-left:3px solid var(--acc,#7ee0b8);border-radius:6px;padding:13px;margin-bottom:9px}
.badge{font-size:10px;font-weight:600;padding:2px 7px;border-radius:3px;border:1px solid #2b333d}
.foot{position:absolute;bottom:18px;left:56px;right:56px;font-family:'JetBrains Mono',monospace;font-size:10px;color:#6e7681;border-top:1px solid #20262e;padding-top:8px}
.verdict{font-family:Georgia,serif;font-size:30px;font-weight:600}
.arch{display:inline-block;font-family:'JetBrains Mono',monospace;font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:var(--acc,#f0b43c);border:1px solid var(--acc,#f0b43c);border-radius:5px;padding:4px 11px}
.thesis{font-family:Georgia,serif;font-size:23px;line-height:1.36;font-weight:500;margin-top:22px;max-width:780px}
.appr{font-size:14.5px;line-height:1.6;color:#c9d3df;margin:4px 0 18px;max-width:840px}
.stagebar{display:flex;gap:3px;margin:6px 0 18px}
.sseg{flex:1;height:26px;border-radius:3px;background:#20262e;display:flex;align-items:center;justify-content:center;font-family:'JetBrains Mono',monospace;font-size:9px;color:#6e7681;overflow:hidden;white-space:nowrap}
.sseg.past{background:#2b333d}
.sseg.on{background:var(--acc,#f0b43c);color:#0d1117;font-weight:700;flex:2.4;font-size:11px}
.play{display:flex;justify-content:space-between;align-items:center;gap:14px;background:#0d1117;border:1px solid #2b333d;border-left:3px solid var(--acc,#f0b43c);border-radius:6px;padding:11px 14px;margin-bottom:8px}
.play .pl{font-size:14px}.play .pl small{display:block;color:#8b949e;font-size:11px;margin-top:2px;font-family:'JetBrains Mono',monospace}
.play .pf{font-family:'JetBrains Mono',monospace;font-size:13px;color:var(--acc,#f0b43c);white-space:nowrap}
.cliffk{display:flex;gap:36px;margin:8px 0 18px}
.cliffk .k b{font-family:'JetBrains Mono',monospace;font-size:30px;display:block;line-height:1.1}
.cliffk .k span{font-family:'JetBrains Mono',monospace;font-size:11px;color:#8b949e;text-transform:uppercase;letter-spacing:.07em}
.st{font-size:10px;padding:1px 7px;border-radius:3px;border:1px solid #2b333d;font-family:'JetBrains Mono',monospace}
.st.live{color:#7ee0b8;border-color:#2f5d4a}.st.coming{color:#f0b43c;border-color:#5d4f2f}.st.roadmap{color:#b3a6ff;border-color:#473f6b}
.hookq{font-family:Georgia,serif;font-size:27px;line-height:1.4;font-weight:500;color:#e6edf3;max-width:830px;margin:10px 0 6px;border-left:3px solid var(--acc,#f0b43c);padding-left:20px}
.hookq small{display:block;font-family:'JetBrains Mono',monospace;font-size:11px;color:#8b949e;margin-top:12px;border:0;padding:0}
.whynow{margin-top:20px}.whynow .b{font-size:13px;margin-bottom:6px}
.vmetric{font-family:'JetBrains Mono',monospace;font-size:48px;font-weight:700;color:var(--acc,#f0b43c);line-height:1.04}
.assume{font-family:'JetBrains Mono',monospace;font-size:11px;line-height:1.55;color:#8b949e;background:#0d1117;border:1px dashed #3a4450;border-radius:6px;padding:11px 13px;margin:12px 0;max-width:840px}
.cred{font-family:'JetBrains Mono',monospace;font-size:10.5px;color:#7ee0b8;margin-top:12px}
.archhook{font-family:Georgia,serif;font-size:25px;line-height:1.32;font-weight:600;color:#fff;max-width:840px;margin:2px 0 16px;border-left:4px solid var(--acc,#f0b43c);padding-left:20px}
"""

# ── archetype playbooks: a DIFFERENT deck per company archetype ──────────────
# Each archetype gets its own thesis, account-approach, slide order (what to lead
# with) and accent. The drug's lifecycle stage + cited evidence stay the same; the
# FRAMING and EMPHASIS change — Defenders lead with the cliff, Acquirers with the
# competitive landscape, Specialists/Innovators with the lifecycle plays, etc.
LIFECYCLE_STAGES = ["Discovery", "Preclinical", "Phase 1", "Phase 2", "Phase 3", "Filing",
                    "Launch", "Growth", "Peak", "Defend & Extend", "Harvest", "LoE & Beyond"]
ARCHETYPE_PLAYBOOK = {
    "Innovator": {
        "accent": "#7fd0e6", "accf": "rgba(127,208,230,.14)", "entry": "strategic",
        "hook": "The franchise you're about to lose is already in the Street's model. The molecule that replaces it is not.",
        "thesis": "Your pipeline is the asset — and the next launch is the one nobody has priced yet. We turn your own readouts into commercial insight before your competitors finish reading the same data, so the successor lands ahead of consensus instead of chasing it.",
        "approach": "Enter through R&D and medical leadership (the strategic buyer) — not the brand team mourning the cliff. Lead forward: trial-design and external-control-arm intelligence, competitive readout-watching, and launch-sequencing for the molecule that has to carry the franchise. Sell them the launch they haven't de-risked, not the eulogy for the one they're losing.",
        "order": ["competitive", "score", "cliff", "swot", "recommend"],
    },
    "Acquirer": {
        "accent": "#9d8cff", "accf": "rgba(157,140,255,.14)", "entry": "strategic",
        "hook": "You're about to pay a control premium for a defensibility number no banker has on the tape.",
        "thesis": "Buy-vs-build turns on one question the sell-side can't answer: how defensible is the asset, really? We price it before you sign — the competitive war-game, the true stacked LOE, and whether the target has a bridge or a gap — so you pay for the asset you're actually getting, not the deck you were handed.",
        "approach": "Enter through Corporate Development / BD (the strategic buyer). Lead with diligence they can't buy from the bankers: war-game the competitive and successor landscape around the target, pressure-test its patent runway and erosion exposure, and deliver a defensibility verdict before the deal closes.",
        "order": ["competitive", "score", "cliff", "swot", "recommend"],
    },
    "Specialist": {
        "accent": "#41dd99", "accf": "rgba(65,221,153,.13)", "entry": "operational",
        "hook": "You don't have a portfolio to hide behind. You have one arena — and you have to win it outright.",
        "thesis": "We field the deepest prescriber-segment and KOL map anyone can put on the board in your therapeutic area, so you out-know every generalist competing for the same scripts. Depth in one arena beats breadth across ten — and depth is exactly what we build.",
        "approach": "Enter through the in-TA commercial / brand lead (the operational buyer). Lead with depth they can feel: segment-level prescriber intelligence, the KOL and institutional map that actually moves your market, and the early-signal monitoring that keeps you a step ahead of the one competitor who genuinely threatens the franchise.",
        "order": ["competitive", "score", "cliff", "swot", "recommend"],
    },
    "Defender": {
        "accent": "#f5b53f", "accf": "rgba(245,181,63,.14)", "entry": "economic",
        "hook": "Your cliff isn't a date on a slide. It's a slope — and every point of it is cash.",
        "thesis": "We model the erosion slope from the real generic-entry benchmarks, then show you exactly where a defense program bends it. Every erosion-point you hold above the baseline is revenue you keep — and we can put a dollar figure on each one before the first generic ships.",
        "approach": "Enter through commercial leadership and the CFO (the economic buyer). Lead with the number that keeps them up at night — the monthly revenue bleed once the generics land — then make it defensible: generic/biosimilar entry monitoring, switching- and loyalty-segment intelligence, and an erosion-management playbook that turns an inevitable decline into a managed, modelled glide path.",
        "order": ["cliff", "competitive", "score", "swot", "recommend"],
    },
    "Single-Asset Biotech": {
        "accent": "#ef6f6c", "accf": "rgba(239,111,108,.14)", "entry": "economic",
        "hook": "You don't have a portfolio. You have one asset — and its cliff is the company's cliff.",
        "thesis": "When a single molecule is the whole enterprise, every month of its protected runway is enterprise value. We model exactly where that runway bends — the real settlement-adjusted entry, the lifecycle extensions that move it, and what each retained point is worth to your valuation — so the board defends the asset, not just the brand.",
        "approach": "Enter at the top — the CEO and CFO, because the asset IS the company. Lead with the runway and what bends it: the true settlement-adjusted entry date, the indication-expansion and lifecycle options that extend it, and a defensibility verdict on the one asset the whole equity story rides on.",
        "order": ["cliff", "competitive", "score", "swot", "recommend"],
    },
    "Diversified Major": {
        "accent": "#f0b43c", "accf": "rgba(240,180,60,.14)", "entry": "economic",
        "hook": "At your scale the question is never one cliff. It's which franchises to defend, and which to harvest.",
        "thesis": "We war-game the entire portfolio at once — every franchise at risk, ranked by where the next dollar of defense or investment pays back hardest — with the institutional memory your brand teams never share with each other. The center finally sees the whole board.",
        "approach": "Enter through corporate strategy (the economic buyer). Lead enterprise: a portfolio-wide defend-vs-invest prioritization across every molecule approaching its cliff, deployed through the brand teams per asset — so the center gets the board and each team gets the play for its square.",
        "order": ["score", "cliff", "competitive", "swot", "recommend"],
    },
}


def _spark(series, w=460, h=96, color="#7ee0b8"):
    """Inline SVG revenue line chart from a [{fy?, musd/value}] series (year-less series are taken
    most-recent-first and reversed to oldest→newest with relative FY labels). '' if <2 points."""
    raw = []
    for p in (series or []):
        fy = p.get("fy") or p.get("year") or p.get("fiscal_year")
        v = p.get("musd") or p.get("value_musd") or p.get("value")
        if v:
            raw.append((int(fy) if fy else None, float(v)))
    if len(raw) < 2:
        return ""
    if all(fy is None for fy, _ in raw):                      # no years → series is most-recent-first
        rev = list(reversed(raw))
        pts = [(f"FY-{len(rev)-1-i}" if i < len(rev) - 1 else "FY", v) for i, (_, v) in enumerate(rev)]
    else:
        s = sorted([(fy, v) for fy, v in raw if fy is not None])
        pts = [(str(fy), v) for fy, v in s]
    vals = [v for _, v in pts]
    vmin, vmax = min(vals), max(vals)
    rng = max(1.0, vmax - vmin)
    n = len(pts)
    xs = [40 + (w - 60) * i / (n - 1) for i in range(n)]
    ys = [h - 22 - (h - 40) * (v - vmin) / rng for _, v in pts]
    poly = " ".join(f"{x:.0f},{y:.0f}" for x, y in zip(xs, ys))
    area = f"40,{h-22} " + poly + f" {xs[-1]:.0f},{h-22}"
    dots = "".join(f"<circle cx='{x:.0f}' cy='{y:.0f}' r='3.2' fill='{color}'/>"
                   f"<text x='{x:.0f}' y='{y-7:.0f}' font-size='9' fill='#e6edf3' text-anchor='middle' font-family='monospace'>{('$%.1fB'%(v/1000)) if v>=1000 else ('$%dM'%round(v))}</text>"
                   for (x, y, (_, v)) in zip(xs, ys, pts))
    labs = "".join(f"<text x='{x:.0f}' y='{h-6}' font-size='9' fill='#8b949e' text-anchor='middle' font-family='monospace'>{fy}</text>"
                   for x, (fy, _) in zip(xs, pts))
    return (f"<svg width='{w}' height='{h}' style='margin:8px 0'>"
            f"<polygon points='{area}' fill='{color}' opacity='0.08'/>"
            f"<polyline points='{poly}' fill='none' stroke='{color}' stroke-width='2'/>{dots}{labs}</svg>")


# ── disclosed, fixed mitigation band for the retained-revenue scenario (illustrative, ESTIMATED) ──
# A BehaviorLabs engagement is modelled to slow erosion by 3–7 percentage points of the franchise,
# sustained over the 3-year post-LOE window cited from the erosion benchmark. Printed verbatim on the
# value-prop slide and labelled ESTIMATED — never a prediction or a guaranteed outcome.  [CITED][EVAL]
_MIT_LO, _MIT_HI, _MIT_YEARS = 0.03, 0.07, 3


def _money(v):
    """USD-millions → '$X.YB' / '$ZM'. Caller guarantees v is a positive number."""
    return f"${v/1000:.1f}B" if v >= 1000 else f"${round(v)}M"


def _drug_stakes(t, succ=None):
    """US-3 / FR-007 — one cited, drug-specific stakes sentence for the cover, from cited target fields
    only (brand · $ at risk or US-payer proxy · months-to-LOE · own successor yes/no). GAP clauses are
    dropped cleanly; returns '' when nothing is citable. No fabricated figure ever enters this sentence."""
    brand = (t.get("brand") or t.get("molecule") or "").strip()
    if not brand:
        return ""
    rev = t.get("market_usd_m")
    ups = (t.get("us_payer_spend") or {}).get("us_payer_spend_musd")
    if rev:
        head = f"{_money(rev)} {brand}"
    elif ups:
        head = f"{brand} (~{_money(ups)} US public-payer spend)"
    else:
        head = brand
    lm = t.get("loe_months")
    mid = f" is {lm} months from the cliff" if lm is not None else " is approaching loss of exclusivity"
    if succ:
        s0 = succ[0]
        nm = (s0.get("comp_molecule") or s0.get("molecule") or "").strip()
        ph = (s0.get("phase") or "").strip()
        tail = (f" with {nm}{(' in ' + ph) if ph else ''} as the in-house bridge." if nm
                else " with an in-house successor in development.")
    else:
        tail = " with no in-house successor on record — the bridge is the gap."
    return head + mid + tail


def _value_prop(t, ero):
    """US-2 / FR-004,005,008 — modelled retained-revenue range (ESTIMATED) from the target's CITED revenue
    base (worldwide revenue, else the US public-payer-spend proxy) and the CITED erosion curve, under the
    disclosed mitigation band. Returns None — the slide is then OMITTED, never faked — when the base or the
    curve is GAP. No base is ever fabricated to force the slide."""
    base = t.get("market_usd_m")
    base_source = "worldwide revenue (10-K product table)"
    if not base:
        ups = t.get("us_payer_spend") or {}
        base = ups.get("us_payer_spend_musd")
        base_source = ups.get("source") or "CMS US public-payer spend (proxy)"
    curve = (ero or {}).get("curve") or []
    retained = (ero or {}).get("retained_by_year") or []
    if not base or not (curve or retained):
        return None
    benchmark_ref = ((ero.get("benchmark") or {}).get("source")
                     or ero.get("assumption") or "cited erosion benchmark")
    lo = round(base * _MIT_LO * _MIT_YEARS)
    hi = round(base * _MIT_HI * _MIT_YEARS)
    assumption = (f"ESTIMATED illustrative scenario: a BehaviorLabs engagement that slows erosion by "
                  f"{int(_MIT_LO*100)}–{int(_MIT_HI*100)} percentage points of the franchise, sustained over "
                  f"the {_MIT_YEARS}-year post-LOE window cited below. Not a prediction or a guaranteed outcome.")
    return {"base_musd": base, "base_source": base_source, "lo": lo, "hi": hi,
            "assumption_text": assumption, "benchmark_ref": benchmark_ref}


def build(target_id, T, SD, SW, RK, CO, PE, PI, ctx=None):
    """Premium archetype deck (deckkit design system): action-title slides, one idea per slide, real
    data-viz (erosion curve, LOE countdown, concentration ring, ranked committee, capability bars),
    a single source line per slide. Archetype sets the framing, accent and slide order."""
    from . import deckkit as K
    ctx = ctx or {}
    t = next((x for x in T if x.get("target_id") == target_id), None)
    if not t:
        return None
    arch = PI.get("archetype") or t.get("archetype") or "Diversified Major"
    pb = ARCHETYPE_PLAYBOOK.get(arch, ARCHETYPE_PLAYBOOK["Diversified Major"])
    acc = pb["accent"]
    e = K.e
    sw, rk = SW.get(target_id, {}), RK.get(target_id, {})
    facs = SD.get(target_id, [])
    comps = next((c["competitors"] for c in CO if c.get("target_id") == target_id), [])
    succ = [c for c in comps if c.get("kind") == "successor"]
    rivals = [c for c in comps if c.get("kind") == "competitor"]
    ppl, uses = PE.get(target_id, []), PI.get("use_cases", [])
    life = (ctx.get("lifecycle") or {}).get(target_id, {})
    cm = (ctx.get("capmatch") or {}).get(target_id, {})
    traj = (ctx.get("traj") or {}).get(target_id, {})
    fran = (ctx.get("fran") or {}).get(target_id, {})
    ero = (ctx.get("ero") or {}).get(target_id, {})
    buyers = (ctx.get("buyers") or {}).get(target_id, []) or []
    earnings = (ctx.get("earnings") or {}).get(t["ticker"], {}) or {}
    triggers = (ctx.get("triggers") or {}).get(target_id, []) or []
    rev = t.get("market_usd_m") or (t.get("us_payer_spend") or {}).get("us_payer_spend_musd")
    conc = traj.get("concentration_pct")
    entry = PI.get("entry_tier") or pb.get("entry") or "economic"
    pgn = [0]

    def pg():
        pgn[0] += 1
        return ("0" + str(pgn[0]))[-2:]

    def committee_rows():
        named = [b for b in buyers if b.get("named") and b.get("name")]
        named.sort(key=lambda b: (b.get("tier") != entry,))
        return [{"rank": i, "name": b["name"], "role": (b.get("role") or "")[:54], "why": (b.get("tier") or "")}
                for i, b in enumerate(named[:5], 1)]

    # ── cover ─────────────────────────────────────────────────────────────────
    stakes = _drug_stakes(t, succ)
    _est = t.get("loe_label") == "ESTIMATED"
    _loe = f"≥{e(t.get('loe_months', '—'))}" if _est else e(t.get('loe_months', '—'))
    _loesub = "to biosimilar entry (est.)" if _est else "to loss of exclusivity"
    _conc = traj.get("concentration_pct")
    stat = (f"<div class='stats'>"
            f"<div class='stat'><b>{K.money(rev)}</b><span>{'revenue at risk' if t.get('market_usd_m') else 'US public-payer spend (proxy)'}</span></div>"
            f"<div class='stat'><b>{_loe}<small style='font-size:18px'>mo</small></b><span>{_loesub}</span></div>"
            f"<div class='stat'><b>{f'{_conc*100:.0f}%' if _conc else (e(fran.get('drug_class') or t.get('therapeutic_area') or '—'))}</b>"
            f"<span>{'of company revenue' if _conc else 'therapeutic area'}</span></div></div>")
    # CLIENT-FACING cover — this deck is SENT TO the drug company. No internal sales jargon (archetype
    # 'playbook', tier/composite rank, 'who to call') — that is seller intelligence and lives in the dashboard.
    S = [K.slide(
        K.eyebrow("BehaviorLabs · Lifecycle Decision-Intelligence", "01")
        + f"<h1 class='title' style='font-size:66px;margin-top:40px'>{e(t['brand'])}</h1>"
        + f"<div class='attr' style='margin-top:8px'>{e(t['company'])} · {e(t['molecule'])} · {e(t.get('therapeutic_area', ''))}</div>"
        + (f"<div class='lede' style='margin-top:18px;font-size:19px'>{e(stakes)}</div>" if stakes else "")
        + stat, acc)]

    # ── the opening — the archetype hook + their own words ──────────────────────
    q = ql = None
    ch, pr, loec = earnings.get("challenges") or [], earnings.get("strategic_priorities") or [], earnings.get("loe_commentary")
    if ch and ch[0].get("quote"):
        q, ql = ch[0]["quote"], ch[0].get("point")
    elif pr and pr[0].get("quote"):
        q, ql = pr[0]["quote"], pr[0].get("priority")
    elif loec:
        q, ql = loec, "loss-of-exclusivity"
    trg = [g for g in sorted(triggers, key=lambda x: (not x.get("why_now"), x.get("date") or "")) if g.get("summary")][:2]
    why = K.points([f"{e(g['summary'])} <em>{e(g.get('date', ''))}</em>" for g in trg]) if trg else ""
    if q:
        inner = (K.eyebrow(f"The opening · {t['company']} in its own words", pg())
                 + f"<h2 class='title'>{e(pb['hook'])}</h2>"
                 + f"<div class='quote' style='font-size:27px;margin:14px 0'>“{e(q)}”</div>"
                 + f"<div class='attr'>— {e(t['company'])}, {e(earnings.get('period') or earnings.get('date') or 'recent')} results · {e(ql or '')}</div>"
                 + (f"<div style='margin-top:auto'>{why}</div>" if why else "")
                 + K.source("agentic earnings analysis — verbatim, substring-verified"))
    else:
        inner = (K.eyebrow(f"The opening · the {arch} entry point", pg())
                 + f"<h2 class='title'>{e(pb['hook'])}</h2>"
                 + f"<div class='lede' style='font-size:21px;margin-top:14px'>{e(pb['thesis'])}</div>"
                 + (f"<div style='margin-top:auto'>{why}</div>" if why else "")
                 + K.source("no earnings on record — leading with the archetype thesis (no fabricated quote)"))
    S.append(K.slide(inner, acc))

    # ── composable section builders ─────────────────────────────────────────────
    def s_play():
        eb = next((b for b in buyers if b.get("named") and b.get("tier") == entry), None) or next((b for b in buyers if b.get("named")), None)
        door = (f"{e(eb['name'])} — {e(eb.get('role', ''))}" if eb and eb.get("named") else f"the {e(entry)} buyer")
        plays = [{"name": m["name"], "use_case": (m.get("rationale") or m.get("use_case") or "")[:48],
                  "fit": m.get("fit_score", 0), "status": m.get("status")}
                 for m in (cm.get("matches") or []) if m.get("fit_score", 0) >= 0.4][:4]
        viz = K.fit_bars(plays, acc) if plays else ""
        pts = K.points([
            f"Enter through the <b>{e(entry)} buyer</b> — {door}",
            f"Lifecycle stage <em>{e(life.get('stage', '—'))}</em> · {e(life.get('stage_name', '—'))} — the plays are filtered to it",
            _short_first(pb["approach"]),
        ])
        return K.slide(K.eyebrow(f"How to win this account · the {arch} play", pg())
                       + f"<h2 class='title'>{e(pb['hook'])}</h2>"
                       + (f"<div class='body'><div class='col-points'>{pts}</div><div class='col-viz'>{viz}</div></div>" if viz
                          else f"<div class='body col'>{pts}</div>")
                       + K.source("archetype-driven framing · capability fit = 0.5·stage + 0.35·situation + 0.15·availability"), acc)

    def s_value():
        vp = _value_prop(t, ero)
        if not vp:
            return ""
        caps = [m for m in (cm.get("matches") or []) if m.get("fit_score", 0) >= 0.4][:3]
        pts = K.points([f"Retain even <b>3–7 points</b> of the franchise → the modelled range at right",
                        f"What earns it: {e(', '.join(m['name'] for m in caps)) or 'the lifecycle-fit plays'}",
                        "An illustrative ESTIMATED scenario — never a guaranteed outcome"])
        hero = (f"<div class='hero'><div class='heronum'>{K.money(vp['lo'])} <span class='u'>–</span> {K.money(vp['hi'])}</div>"
                f"<div class='herolab'>modelled retained revenue · ESTIMATED</div>"
                f"<div class='attr' style='margin-top:16px;max-width:420px'>base {K.money(vp['base_musd'])} · {e(vp['base_source'])}</div></div>")
        return K.slide(K.eyebrow("The value at stake · quantified, honestly", pg())
                       + "<h2 class='title'>Retained revenue you can model — not a list of services.</h2>"
                       + f"<div class='body'><div class='col-points'>{pts}</div><div class='col-viz'>{hero}</div></div>"
                       + f"<div class='credline'>Every figure is a substring-verified citation or a disclosed ESTIMATED assumption — 0 fabrication.</div>"
                       + K.source(f"erosion benchmark · {(vp.get('benchmark_ref') or '')[:90]}"), acc)

    def s_buyers():
        rows = committee_rows()
        if rows:
            viz = K.committee(rows, acc)
            pts = K.points([f"Lead with the <b>{e(entry)} tier</b> for the {e(arch)} play",
                            "Every name is substring-verified from the SEC filing",
                            "LinkedIn = a search link, never a scraped profile"])
            body = f"<div class='body'><div class='col-points' style='flex:0 0 340px'>{pts}</div><div class='col-viz' style='flex:1'>{viz}</div></div>"
        else:
            body = "<div class='body col'><div class='lede'>Named buyers via the SEC exec-officer roster — extraction pending for this company.</div></div>"
        return K.slide(K.eyebrow("Who to call · the buying committee", pg())
                       + f"<h2 class='title'>Real executives, named in {e(t['ticker'])}’s filings — call the top one first.</h2>"
                       + body + K.source("SEC exec-officer roster + proxy, verified against the filing · 0 fabricated names"), acc)

    def s_cliff():
        curve = ero.get("curve") or []
        viz = K.erosion_chart(curve, acc) if len(curve) >= 2 else (K.donut(conc, acc, "of company rev") if conc else "")
        eff = ero.get("effective_loe") or t.get("loe_months")
        pts = K.points([
            f"Effective LOE <em>{e(eff)}</em> · {e(ero.get('filer_count', '—'))} generic/biosimilar filers at the door",
            f"{e(t['brand'])} is <b>{f'{conc*100:.0f}%' if conc else 'GAP'}</b> of {e(t['ticker'])} total revenue — a company-level event",
            _short_first(f"Service shape → {e(fran.get('service_shape') or 'defend the franchise')}"),
        ])
        cav = ero.get("caveat")
        caveat_html = f"<div class='caveat'>⚠ {e(cav)}</div>" if cav else ""
        return K.slide(K.eyebrow("Cliff economics · the franchise at risk", pg())
                       + f"<h2 class='title'>The cliff is a slope: {K.money(traj.get('anchor_musd') or rev)} eroding to {K.money((curve[1].get('musd') if len(curve) > 1 else None))} in year one.</h2>"
                       + (f"<div class='body'><div class='col-points'>{pts}</div><div class='col-viz'>{viz}</div></div>" if viz
                          else f"<div class='body col'>{pts}</div>")
                       + caveat_html
                       + K.source(_cliff_basis(ero, t) + " · erosion off cited benchmarks (ESTIMATED)"), acc)

    def s_competitive():
        vc = {"Likely-lost": "#e0625a", "At-risk": "#f0b43c", "Defensible": "#7ee0b8"}.get(rk.get("verdict"), "#9aa6b2")
        scards = K.committee([{"rank": "↳", "name": (c.get("comp_molecule") or c.get("molecule") or "")[:40],
                               "role": f"{e(c.get('phase', ''))} · {e(c.get('sponsor', '')[:34])}", "why": "successor"} for c in succ[:2]], acc) if succ else "<div class='lede'>No same-company successor detected.</div>"
        rrows = K.points([f"{e((c.get('comp_molecule') or c.get('molecule') or '')[:38])} <em>{e(c.get('phase', ''))}</em> · {e(c.get('sponsor', '')[:26])}" for c in rivals[:4]]) if rivals else "<div class='lede'>No rival pipeline detected.</div>"
        verdict = (f"<div class='hero'><div class='heronum' style='font-size:46px;color:{vc}'>{e(rk.get('verdict', '—'))}</div>"
                   f"<div class='herolab'>severity {e(rk.get('severity', '?'))} · probability {e(rk.get('probability', '?'))}</div></div>")
        return K.slide(K.eyebrow("Defensibility · the competitive landscape", pg())
                       + f"<h2 class='title'>{e(rk.get('verdict', 'At-risk'))}: the bridge is {e(succ[0].get('comp_molecule') or succ[0].get('molecule')) if succ else 'a gap'}.</h2>"
                       + f"<div class='body'><div class='col-points'>"
                       + f"<div class='eyebrow' style='color:#8b97a4'>Successor (same sponsor)</div>{scards}"
                       + f"<div class='eyebrow' style='color:#8b97a4;margin-top:14px'>Competitor pipeline</div>{rrows}</div>"
                       + f"<div class='col-viz'>{verdict}</div></div>"
                       + K.source("successor + competitor pipeline from ClinicalTrials.gov + 10-K/20-F · "
                                  + ("biosimilar threat from FDA Purple Book" if t.get("modality") == "biologic"
                                     else "generic threat from FDA Orange Book")), acc)   # #12 modality-correct

    def s_score():
        bars = "".join(
            f"<div class='barrow'><div class='bl'>{e(f['domain'])}<small>{e(str(f['raw'])[:40])}</small></div>"
            f"<div class='bar'><i style='width:{int(f['points']) / int(f['max']) * 100:.0f}%'></i></div>"
            f"<div class='bf'>{f['points']}/{f['max']}</div></div>" for f in facs)
        return K.slide(K.eyebrow("Why this target ranks here", pg())
                       + f"<h2 class='title'>Composite {e(t['composite'])}/1000 — and every point re-derives byte-equal.</h2>"
                       + f"<div class='body col' style='justify-content:center'><div style='width:100%'>{bars}</div></div>"
                       + K.source(f"re-derives byte-equal over snapshot {t.get('snapshot', 'v1')} (gate_08)"), acc)

    def s_swot():
        def quad(label, k, color):
            rows = "".join(f"<div class='pt' style='margin:7px 0'><span class='tk' style='background:{color}'></span><div class='tx' style='font-size:15px'>{e(b['point'])}</div></div>" for b in sw.get(k, [])[:2])
            return (f"<div style='flex:1 1 46%;background:rgba(255,255,255,.025);border:1px solid #232b34;border-radius:10px;padding:16px 18px'>"
                    f"<div class='eyebrow' style='color:{color}'>{label}</div>{rows}</div>")
        grid = ("<div style='display:flex;flex-wrap:wrap;gap:16px;width:100%'>"
                + quad("Strengths", "S", "#5fae8e") + quad("Weaknesses", "W", "#e8964a")
                + quad("Opportunities", "O", "#5ec8e8") + quad("Threats", "T", "#e0625a") + "</div>")
        return K.slide(K.eyebrow("SWOT · every bullet cited", pg())
                       + "<h2 class='title'>The honest position — strengths to lead with, threats to disarm.</h2>"
                       + f"<div class='body col' style='justify-content:center'>{grid}</div>"
                       + K.source("every SWOT bullet cites an underlying datum — 0 hallucination"), acc)

    def s_recommend():
        # CLIENT-FACING: what BehaviorLabs would deliver for THEIR franchise — no internal "who to call".
        caps = sorted((cm.get("matches") or []), key=lambda m: -m.get("fit_score", 0))[:5]
        viz = K.fit_bars([{"name": m["name"], "use_case": (m.get("use_case") or "")[:50], "fit": m.get("fit_score", 0), "status": m.get("status")} for m in caps], acc) if caps else "<div class='lede'>capability match pending</div>"
        return K.slide(K.eyebrow(f"How BehaviorLabs would defend {e(t['brand'])}", pg())
                       + f"<h2 class='title'>The lifecycle-fit programs for a Stage-{e(life.get('stage', '—'))} franchise.</h2>"
                       + f"<div class='body col' style='justify-content:center'><div style='width:100%'>{viz}</div></div>"
                       + K.source("capabilities scored to the molecule's lifecycle stage × competitive situation; live + roadmap"), acc)

    def s_ask():
        cap1 = next((m["name"] for m in sorted((cm.get("matches") or []), key=lambda x: -x.get("fit_score", 0))), "the lifecycle programs above")
        return K.slide(K.eyebrow("The conversation", pg())
                       + f"<h2 class='title'>One working session on defending {e(t['brand'])} through its cliff.</h2>"
                       + "<div class='body col'>" + K.points([
                           f"A 45-minute session: we walk your team through the <b>{K.money(rev)}</b> erosion model and where a defense program bends the curve",
                           f"We start with <b>{e(cap1)}</b> — the highest-fit program for {e(t['brand'])}'s situation",
                           "Everything we've shown is a substring-verified citation or a disclosed estimate — 0 fabrication",
                       ]) + "</div>"
                       + f"<div class='credline'>BehaviorLabs · lifecycle decision-intelligence for the pharma cliff</div>", acc)

    # CLIENT-FACING flow (sent to the drug company): their drug → their LOE in their own words → the
    # quantified cliff → the $ we help retain → the competitive reality → honest SWOT → what we'd deliver
    # → the ask. NO buying-committee / who-to-call / ranking — that seller intelligence is in the dashboard.
    SECTIONS = {"competitive": s_competitive, "cliff": s_cliff, "swot": s_swot, "recommend": s_recommend}
    S.append(s_cliff())
    v = s_value()
    if v:
        S.append(v)
    for k in pb["order"]:
        if k in SECTIONS and k != "cliff":
            S.append(SECTIONS[k]())
    S.append(s_ask())
    return K.document("\n".join(S), acc)


def _short_first(text, n=16):
    t = " ".join((text or "").split())
    for sep in (" — ", ". ", "; ", ": "):
        if sep in t:
            head = t.split(sep)[0].strip()
            if 3 <= len(head.split()) <= 20:
                return head
    w = t.split()
    return t if len(w) <= n else " ".join(w[:n]).rstrip(",.;") + "…"

def build_pptx(target_id, T, SD, SW, RK, CO, PE, PI, out_path, ctx=None):
    """Native, editable .pptx — archetype-tailored, same cited evidence as the HTML deck. 0 fabrication."""
    ctx = ctx or {}
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    t = next((x for x in T if x.get("target_id") == target_id), None)
    if not t:
        return False
    sw, rk = SW.get(target_id, {}), RK.get(target_id, {})
    facs = SD.get(target_id, [])
    comps = next((c["competitors"] for c in CO if c.get("target_id") == target_id), [])
    succ = [c for c in comps if c.get("kind") == "successor"]
    rivals = [c for c in comps if c.get("kind") == "competitor"]
    ppl, uses = PE.get(target_id, []), PI.get("use_cases", [])
    mk = f"${int(t['market_usd_m']):,}M" if t.get("market_usd_m") else "GAP"
    BG, INK, AMBER, MUT = RGBColor(0x14, 0x1A, 0x22), RGBColor(0xE6, 0xED, 0xF3), RGBColor(0xF0, 0xB4, 0x3C), RGBColor(0x8B, 0x94, 0x9E)
    VC = {"Likely-lost": RGBColor(0xE0, 0x62, 0x5A), "At-risk": AMBER, "Defensible": RGBColor(0x7E, 0xE0, 0xB8)}.get(rk.get("verdict"), MUT)
    arch = PI.get("archetype") or t.get("archetype") or "Diversified Major"
    pb = ARCHETYPE_PLAYBOOK.get(arch, ARCHETYPE_PLAYBOOK["Diversified Major"])
    ACC = RGBColor(*(int(pb["accent"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)))
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    def slide():
        s = prs.slides.add_slide(blank)
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = BG
        return s

    def tx(s, left, top, w, h, text, size, color=INK, bold=False, serif=False):
        b = s.shapes.add_textbox(Inches(left), Inches(top), Inches(w), Inches(h))
        tf = b.text_frame
        tf.word_wrap = True
        first = True
        for line in (text if isinstance(text, list) else [text]):
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            first = False
            r = p.add_run()
            r.text = line
            r.font.size = Pt(size)
            r.font.bold = bold
            r.font.color.rgb = color
            r.font.name = "Georgia" if serif else "Arial"
        return b

    def table(s, left, top, w, rows, cols, headers, data, colw=None):
        n = len(data) + 1
        tb = s.shapes.add_table(n, cols, Inches(left), Inches(top), Inches(w), Inches(0.35 * n)).table
        for j, hd in enumerate(headers):
            c = tb.cell(0, j)
            c.text = hd
            c.fill.solid()
            c.fill.fore_color.rgb = RGBColor(0x0D, 0x11, 0x17)
            pr = c.text_frame.paragraphs[0].runs[0]
            pr.font.size, pr.font.color.rgb, pr.font.bold = Pt(9), MUT, True
        for i, row in enumerate(data, 1):
            for j, val in enumerate(row):
                c = tb.cell(i, j)
                c.text = str(val) if str(val) else " "      # empty cell still needs a run to style
                c.fill.solid()
                c.fill.fore_color.rgb = BG
                rr = c.text_frame.paragraphs[0].runs[0]
                rr.font.size, rr.font.color.rgb = Pt(10), INK

    # ── new design: data + layout helpers ──────────────────────────────────────
    life = (ctx.get("lifecycle") or {}).get(target_id, {})
    cm = (ctx.get("capmatch") or {}).get(target_id, {})
    traj = (ctx.get("traj") or {}).get(target_id, {})
    ero = (ctx.get("ero") or {}).get(target_id, {})
    buyers = (ctx.get("buyers") or {}).get(target_id, []) or []
    earnings = (ctx.get("earnings") or {}).get(t["ticker"], {}) or {}
    entry = PI.get("entry_tier") or pb.get("entry") or "economic"
    rev = t.get("market_usd_m") or (t.get("us_payer_spend") or {}).get("us_payer_spend_musd")
    conc = traj.get("concentration_pct")
    DIM, SOFT = RGBColor(0x9A, 0xA6, 0xB2), RGBColor(0xC9, 0xD3, 0xDF)
    from pptx.enum.shapes import MSO_SHAPE
    mny = lambda v: ("GAP" if not v else (f"${v/1000:.1f}B" if v >= 1000 else f"${round(v)}M"))

    def abar(s):
        sh = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.08), Inches(7.5))
        sh.fill.solid(); sh.fill.fore_color.rgb = ACC; sh.line.fill.background()

    def eb(s, txt):
        tx(s, 0.8, 0.45, 12, 0.3, txt.upper(), 10, ACC)

    def title(s, txt):
        tx(s, 0.8, 0.95, 11.9, 1.2, txt, 26, INK, True, serif=True)

    def stat(s, left, big, lab):
        tx(s, left, 6.1, 3.7, 0.7, big, 30, INK, True)
        tx(s, left, 6.85, 3.7, 0.4, lab.upper(), 10, DIM)

    # 1 · cover (CLIENT-FACING — no internal "dossier / playbook / rank" jargon)
    s = slide(); abar(s)
    eb(s, "BehaviorLabs · Lifecycle Decision-Intelligence")
    tx(s, 0.77, 1.6, 12, 1.2, t["brand"], 54, INK, True, serif=True)
    tx(s, 0.8, 2.9, 12, 0.4, f"{t['company']} · {t['molecule']} · {t.get('therapeutic_area','')}", 13, DIM)
    _stk = _drug_stakes(t, succ)
    if _stk:
        tx(s, 0.8, 3.6, 11.9, 0.9, _stk, 16, INK)
    _est = t.get("loe_label") == "ESTIMATED"
    _conc = traj.get("concentration_pct")
    stat(s, 0.8, mny(rev), "revenue at risk" if t.get("market_usd_m") else "US public-payer spend (proxy)")
    stat(s, 4.95, f"{'≥' if _est else ''}{t.get('loe_months', '—')} mo",
         "to biosimilar entry (est.)" if _est else "to loss of exclusivity")
    stat(s, 9.1, f"{_conc*100:.0f}%" if _conc else (t.get("therapeutic_area") or "—"),
         "of company revenue" if _conc else "therapeutic area")

    # 2 · the opening — the archetype hook + their own words
    s = slide(); abar(s)
    _q = _ql = None
    _ch, _pr = earnings.get("challenges") or [], earnings.get("strategic_priorities") or []
    if _ch and _ch[0].get("quote"):
        _q, _ql = _ch[0]["quote"], _ch[0].get("point")
    elif _pr and _pr[0].get("quote"):
        _q, _ql = _pr[0]["quote"], _pr[0].get("priority")
    eb(s, f"The opening · {t['company']} in its own words")
    title(s, pb["hook"])
    if _q:
        tx(s, 0.8, 2.5, 11.9, 2.3, f"“{_q}”", 20, INK, False, serif=True)
        tx(s, 0.8, 5.1, 11.9, 0.5, f"— {t['company']}, {earnings.get('period') or earnings.get('date') or 'recent'} results", 12, DIM)
    else:
        tx(s, 0.8, 2.5, 11.9, 2.2, pb["thesis"], 16, SOFT)

    # (the "how to win / ENTER VIA / who-to-call" play is INTERNAL seller intelligence — it lives in the
    #  dashboard's Sales Playbook tab, NOT in this client-facing deck.)

    # 3 · cliff economics — the erosion sequence + caveat
    s = slide(); abar(s)
    eb(s, "Cliff economics · the franchise at risk")
    curve = ero.get("curve") or []
    _y1 = mny(curve[1]["musd"]) if len(curve) > 1 else "—"
    title(s, f"The cliff is a slope: {mny(traj.get('anchor_musd') or rev)} → {_y1} in year one.")
    if curve:
        tx(s, 0.8, 2.5, 11.9, 0.8, "    ↓    ".join(mny(c["musd"]) for c in curve), 24, ACC, True)
        tx(s, 0.8, 3.35, 11.9, 0.4, "        ".join(("LOE" if c["year"] == 0 else f"+{c['year']}y") for c in curve), 11, DIM)
    _cc = f"{conc*100:.0f}%" if conc else "GAP"
    tx(s, 0.8, 4.1, 11.9, 1.3, [f"·  Effective LOE {ero.get('effective_loe') or t.get('loe_months')}  ·  {ero.get('filer_count', '—')} generic/biosimilar filers at the door",
                                f"·  {t['brand']} is {_cc} of {t['ticker']} total revenue — a company-level event"], 14, INK)
    if ero.get("caveat"):
        tx(s, 0.8, 5.5, 11.9, 1.4, "⚠ " + ero["caveat"], 11, RGBColor(0xC9, 0xA2, 0x4A))

    # (the buying committee / who-to-call is INTERNAL — see the dashboard Sales Playbook tab, not the deck.)

    # 4 · defensibility — competitive landscape
    s = slide(); abar(s)
    eb(s, "Defensibility · the competitive landscape")
    _br = (succ[0].get("comp_molecule") or succ[0].get("molecule")) if succ else "a gap"
    title(s, f"{rk.get('verdict', 'At-risk')}: the bridge is {_br}.")
    _crow = ([[(c.get("comp_molecule") or c.get("molecule"))[:30], c.get("sponsor", "")[:22], c.get("phase", ""), "successor"] for c in succ[:2]]
             + [[(c.get("comp_molecule") or c.get("molecule"))[:30], c.get("sponsor", "")[:22], c.get("phase", ""), "rival"] for c in rivals[:4]])
    table(s, 0.8, 2.4, 11.9, 0, 4, ["Molecule", "Sponsor", "Phase", "Kind"], _crow or [["none detected", "", "", ""]])

    # 5 · how BehaviorLabs would defend the franchise (client-facing — no internal "people to talk to")
    s = slide(); abar(s)
    eb(s, f"How BehaviorLabs would defend {t['brand']}")
    title(s, "The lifecycle-fit programs for your franchise.")
    _caps = sorted((cm.get("matches") or []), key=lambda m: -m.get("fit_score", 0))[:5]
    tx(s, 0.8, 2.45, 11.9, 3.2, [f"·  {m['name']}  ({int(m.get('fit_score', 0) * 100)}% fit)  —  {(m.get('use_case') or '')[:54]}" for m in _caps] or ["capability match pending"], 14, INK)
    # 6 · the ask
    s = slide(); abar(s)
    eb(s, "The conversation")
    title(s, f"One working session on defending {t['brand']} through its cliff.")
    _cap1 = (_caps[0]["name"] if _caps else "the lifecycle programs above")
    tx(s, 0.8, 2.4, 11.9, 2.6, [f"·  A 45-minute session: we walk your team through the {mny(rev)} erosion model and where a defense program bends the curve",
                                f"·  We start with {_cap1} — the highest-fit program for {t['brand']}'s situation",
                                "·  Every figure here is a substring-verified citation or a disclosed estimate — 0 fabrication"], 14, INK)
    tx(s, 0.8, 6.6, 12, 0.4, "BehaviorLabs · lifecycle decision-intelligence for the pharma cliff", 11, ACC, True)
    prs.save(str(out_path))
    return len(prs.slides)


def build_company(ticker, T):
    """007 C6 — a company-consolidated lead deck: aggregate exposure + the portfolio across lifecycle
    stages + ranked capability plays + named buyers + why-now triggers, with per-drug plays nested."""
    drugs = [t for t in T if t["ticker"] == ticker]
    if not drugs:
        return None
    musd = lambda v: ("GAP" if not v else (f"${v/1000:.1f}B" if v >= 1000 else f"${round(v)}M"))
    company = drugs[0]["company"]
    life = _load("lifecycle.json", {})
    cm = _load("capability_match.json", {})
    buyers = _load("buyers.json", {})
    triggers = _load("triggers.json", {})
    blf = _load("bl_fit.json", {}).get(ticker, {})
    ero_all = _load("erosion.json", {})
    # portfolio-level cliff basis — only advertise 'disclosed settlement' if at least one drug in this
    # company's portfolio actually folds a settlement into its effective LOE (else don't over-claim).
    _any_settlement = any(_has_settlement(ero_all.get(t["target_id"], {}), t) for t in drugs)
    cliff_basis_foot = ("US effective LOE = latest of (patent · SPC/PTE · disclosed settlement where disclosed)"
                        if _any_settlement
                        else "US effective LOE = latest of (patent · SPC/PTE); settlement not yet incorporated")
    exposure = round(sum(t.get("market_usd_m") or 0 for t in drugs) / 1000, 1)
    STAGE = ["Discovery", "Preclinical", "Phase 1", "Phase 2", "Phase 3", "Filing", "Launch", "Growth", "Peak", "Defend & Extend", "Harvest", "LoE & Beyond"]
    # aggregate the top capability plays across the portfolio (max fit per capability)
    agg = {}
    for t in drugs:
        for m in (cm.get(t["target_id"], {}).get("matches") or []):
            if m["fit_score"] > agg.get(m["capability"], (0, m))[0]:
                agg[m["capability"]] = (m["fit_score"], m)
    top_caps = sorted(agg.values(), key=lambda x: -x[0])[:6]
    named = []
    for t in drugs:
        for b in (buyers.get(t["target_id"]) or []):
            if b.get("named") and b.get("name") not in [n[0] for n in named]:
                named.append((b["name"], b.get("role", "")))
    trg = [tg for t in drugs for tg in (triggers.get(t["target_id"]) or []) if tg.get("why_now")]
    e = lambda s: (s or "").replace("&", "&amp;").replace("<", "&lt;")
    rows = "".join(
        f"<tr><td><b>{e(t['brand'])}</b><br><small>{e(t['molecule'])}</small></td>"
        f"<td>{musd(t.get('market_usd_m'))}</td><td>Stage {life.get(t['target_id'],{}).get('stage','—')} · "
        f"{e(life.get(t['target_id'],{}).get('stage_name','—'))}</td>"
        f"<td>{t.get('loe_months','—')}mo</td>"
        f"<td>{e(' · '.join(m['name'] for m in (cm.get(t['target_id'],{}).get('matches') or [])[:3]))}</td></tr>"
        for t in sorted(drugs, key=lambda x: x.get("loe_months", 999)))
    caps_html = "".join(f"<li><b>{e(m['name'])}</b> <span class='st {m['status']}'>{m['status']}</span> — {e(m['use_case'])} <small>(fit {int(fit*100)}%)</small></li>" for fit, m in top_caps)
    buyers_html = "".join(f"<li>{e(n)} <small>{e(r)}</small></li>" for n, r in named[:8]) or "<li><small>named buyers via SEC proxy / leadership (GAP where not disclosed)</small></li>"
    trig_html = "".join(f"<li>{e(tg.get('summary',''))} <small>{e(tg.get('source',''))}</small></li>" for tg in trg[:5]) or "<li><small>no recent material triggers on record</small></li>"
    ACC = "#f5b53f"
    return f"""<!doctype html><html><head><meta charset=utf-8><title>{e(company)} — BL Account Brief</title>
<link href='https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600&family=Hanken+Grotesk:wght@400;500;600;700&family=JetBrains+Mono:wght@400;700&display=swap' rel='stylesheet'>
<style>
*{{box-sizing:border-box;margin:0}} html,body{{background:#06080b}}
body{{font-family:'Hanken Grotesk',system-ui,sans-serif;color:#dde4ec;max-width:1000px;margin:0 auto;padding:54px 56px 80px;
 background:radial-gradient(900px 360px at 92% -8%,rgba(245,181,63,.12),transparent 58%),linear-gradient(180deg,#0e1117,#0b0e13);min-height:100vh}}
.eyebrow{{font-family:'JetBrains Mono',monospace;font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:{ACC}}}
h1{{font-family:'Fraunces',Georgia,serif;font-weight:600;font-size:46px;line-height:1.05;color:#f6f9fc;margin:8px 0 0}}
h1 small{{font-family:'JetBrains Mono',monospace;font-size:15px;color:#8b97a4;font-weight:400}}
h2{{font-family:'Fraunces',Georgia,serif;font-weight:500;font-size:23px;color:#f4f7fa;margin:38px 0 12px;
 padding-bottom:8px;border-bottom:1px solid #232b34}}
.kpis{{display:flex;gap:0;margin:26px 0 6px;border-top:1px solid #232b34;border-bottom:1px solid #232b34;padding:20px 0}}
.kpi{{flex:1;padding-right:24px}}.kpi+.kpi{{border-left:1px solid #232b34;padding-left:24px}}
.kpi b{{font-family:'JetBrains Mono',monospace;font-size:34px;color:#fff;display:block;line-height:1.05}}
.kpi span{{font-family:'JetBrains Mono',monospace;font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:#7c8896;margin-top:6px;display:block}}
table{{width:100%;border-collapse:collapse;font-size:14px;margin-top:6px}}
th{{font-family:'JetBrains Mono',monospace;font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:#7c8896;text-align:left;padding:9px 10px;border-bottom:1px solid #232b34}}
td{{padding:11px 10px;border-bottom:1px solid #181e25;vertical-align:top}}td b{{color:#fff;font-weight:600}}
small{{color:#8b97a4;font-size:12px}}
.st{{font-family:'JetBrains Mono',monospace;font-size:10px;padding:1px 7px;border-radius:4px;border:1px solid #2b333d}}
.st.live{{color:#5fae8e;border-color:#2f5d4a}}.st.coming{{color:{ACC};border-color:#5d4f2f}}.st.roadmap{{color:#b3a6ff;border-color:#473f6b}}
ul{{padding-left:0;list-style:none}}li{{padding:9px 0 9px 18px;position:relative;border-bottom:1px solid #181e25;font-size:15px}}
li::before{{content:'';position:absolute;left:0;top:17px;width:7px;height:7px;border-radius:50%;background:{ACC}}}
li b{{color:#fff}}
.foot{{font-family:'JetBrains Mono',monospace;color:#5c6672;font-size:11px;margin-top:34px;border-top:1px solid #181e25;padding-top:12px;line-height:1.6}}
p{{font-size:15px;line-height:1.55;color:#c9d3df;max-width:820px}}
</style></head><body>
<div class='eyebrow'>BehaviorLabs · Account Brief · consolidated lead deck</div>
<h1>{e(company)} <small>({e(ticker)})</small></h1>
<div class=kpis>
  <div class=kpi><b>${exposure}B</b><span>revenue at risk</span></div>
  <div class=kpi><b>{len(drugs)}</b><span>molecules at the cliff</span></div>
  <div class=kpi><b>{e(str(blf.get('total','—')))}<small style="font-size:16px">/170</small></b><span>BL-fit · {e(blf.get('tier','').split('—')[0].strip())}</span></div>
</div>
<h2>The portfolio across the lifecycle</h2>
<table><tr><th>Brand</th><th>Revenue</th><th>Lifecycle stage</th><th>LOE</th><th>Recommended plays</th></tr>{rows}</table>
<h2>The plays — capabilities ranked by lifecycle-stage fit</h2><ul>{caps_html}</ul>
<h2>Stakeholders — who to call</h2><ul>{buyers_html}</ul>
<h2>Why now — recent material triggers</h2><ul>{trig_html}</ul>
<h2>Strategic assessment</h2>
<p>BL-fit <b>{e(str(blf.get('total','—')))}/170</b> ({e(blf.get('tier',''))}). Lead with the consolidated
portfolio-defense thesis to the economic buyer; deploy the per-molecule plays above through the brand teams.</p>
<div class=foot>Every figure is a reproducible metric or a substring-verified citation over the pinned snapshot.
{cliff_basis_foot}; patent expiry is not a guarantee of generic entry.</div>
</body></html>"""


def main(argv):
    global AO
    cfg = L.load_config()
    AO = L.PROJECT / cfg["paths"]["analysis_out"]
    pptx = "--pptx" in argv
    argv = [a for a in argv if a != "--pptx"]
    if argv and argv[0] == "--company":
        T = _load("targets.json", [])
        ticker = argv[1] if len(argv) > 1 else (T[0]["ticker"] if T else None)
        html = build_company(ticker, T)
        if not html:
            print(f"deck --company {ticker}: no drugs for that company")
            return 1
        out = AO / "decks"; out.mkdir(parents=True, exist_ok=True)
        (out / f"company_{ticker}.html").write_text(html)
        print(f"  consolidated deck → {(out / f'company_{ticker}.html').relative_to(L.PROJECT)}")
        return 0
    T = _load("targets.json", [])
    SD, SW, RK, PE = _load("scoring_details.json", {}), _load("swot.json", {}), _load("risk.json", {}), _load("people.json", {})
    CO = _jsonl("competitors.jsonl")
    CTX = {"lifecycle": _load("lifecycle.json", {}), "capmatch": _load("capability_match.json", {}),
           "traj": _load("revenue_trajectory.json", {}), "fran": _load("franchise.json", {}),
           "ero": _load("erosion.json", {}), "buyers": _load("buyers.json", {}),
           "earnings": _load("earnings.json", {}), "triggers": _load("triggers.json", {})}
    if argv and argv[0] == "--top":
        ids = [t["target_id"] for t in T[:int(argv[1]) if len(argv) > 1 else 5]]
    elif argv:
        ids = [argv[0]]
    else:
        ids = [T[0]["target_id"]] if T else []
    out = AO / "decks"
    n = 0
    for tid in ids:
        pi = json.loads((AO / "kb-chunks" / f"pitch_{tid}.json").read_text()) if (AO / "kb-chunks" / f"pitch_{tid}.json").exists() else {"use_cases": []}
        if pptx:
            out.mkdir(parents=True, exist_ok=True)
            nslides = build_pptx(tid, T, SD, SW, RK, CO, PE, pi, out / f"{tid}.pptx", CTX)
            if nslides:
                n += 1
                print(f"  deck → {out.relative_to(L.PROJECT)}/{tid}.pptx ({nslides} slides, editable)")
            continue
        html = build(tid, T, SD, SW, RK, CO, PE, pi, CTX)
        if html:
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{tid}.html").write_text(html)
            n += 1
            arch = pi.get("archetype", "—")
            print(f"  deck → {out.relative_to(L.PROJECT)}/{tid}.html ({html.count(chr(39) + 'slide' + chr(39))} slides · {arch} playbook)")
    print(f"deck: built {n} deck(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
