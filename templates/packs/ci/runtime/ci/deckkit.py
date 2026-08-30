"""deckkit.py — the shared premium deck design system + chart helpers for every DK deck.

Research-grounded (McKinsey action titles + Minto pyramid; one-idea-per-slide; 25-40 words/slide;
data-as-proof; generous whitespace). A dark editorial "decision-intelligence" aesthetic: each slide
carries ONE assertion title that the visual below it proves, 2-3 short points, real SVG data-viz
(erosion curve, LOE countdown, concentration donut, ranked committee), and a single muted source line
instead of mono clutter on every bullet. 16:9 (1280x720). One accent per company archetype.

Used by deck.py (archetype decks) and render_agentic_deck.py (the multi-agent deep deck).
"""
from __future__ import annotations

W, H = 1280, 720

FONTS = ("<link rel='preconnect' href='https://fonts.googleapis.com'>"
         "<link href='https://fonts.googleapis.com/css2?"
         "family=Fraunces:opsz,wght@9..144,400;9..144,500;9..144,600&"
         "family=Hanken+Grotesk:wght@400;500;600;700&"
         "family=JetBrains+Mono:wght@400;500;700&display=swap' rel='stylesheet'>")


def e(s):
    return (str(s) if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _rgba(hexc, a):
    h = (hexc or "#5ec8e8").lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{a})"


def money(v):
    """USD millions → tidy label. None → 'GAP'."""
    if not v:
        return "GAP"
    v = float(v)
    return f"${v/1000:.1f}B" if v >= 1000 else f"${round(v)}M"


CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:#06080b}
body{font-family:'Hanken Grotesk',system-ui,sans-serif;color:#eef2f6;-webkit-font-smoothing:antialiased}
.slide{position:relative;width:1280px;height:720px;margin:26px auto;padding:62px 76px;overflow:hidden;
 display:flex;flex-direction:column;page-break-after:always;border:1px solid #1b222b;border-radius:16px;
 background:radial-gradient(1200px 460px at 90% -14%,var(--glow,rgba(94,200,232,.13)),transparent 58%),
  linear-gradient(180deg,#0e1117,#0b0e13)}
.slide::after{content:'';position:absolute;left:0;top:0;bottom:0;width:5px;background:var(--acc,#5ec8e8);opacity:.9}
.eyebrow{font-family:'JetBrains Mono',monospace;font-size:12px;letter-spacing:.24em;text-transform:uppercase;
 color:var(--acc,#5ec8e8);display:flex;justify-content:space-between;align-items:center}
.eyebrow .pg{color:#5c6672;letter-spacing:.18em}
.title{font-family:'Fraunces',Georgia,serif;font-weight:500;font-size:40px;line-height:1.1;letter-spacing:-.01em;
 color:#f6f9fc;max-width:1060px;margin:16px 0 6px}
.title b{color:var(--acc,#5ec8e8);font-weight:600}
.lede{font-family:'Hanken Grotesk',sans-serif;font-size:18px;line-height:1.5;color:#aeb9c6;max-width:760px;margin-top:8px}
.body{flex:1;display:flex;gap:54px;align-items:center;margin:18px 0 6px}
.body.col{flex-direction:column;align-items:stretch;justify-content:center;gap:14px}
.col-points{flex:1;min-width:0;display:flex;flex-direction:column;gap:20px;justify-content:center}
.col-viz{flex:0 0 560px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px}
.pt{display:flex;gap:15px;align-items:flex-start}
.pt .tk{flex:0 0 9px;width:9px;height:9px;border-radius:50%;background:var(--acc,#5ec8e8);margin-top:9px;
 box-shadow:0 0 0 4px var(--glow,rgba(94,200,232,.13))}
.pt .tx{font-size:18.5px;line-height:1.46;color:#dde4ec}.pt .tx b{color:#fff;font-weight:600}
.pt .tx em{font-style:normal;font-family:'JetBrains Mono',monospace;color:var(--acc,#5ec8e8);font-size:.92em}
.hero{display:flex;flex-direction:column;gap:2px}
.heronum{font-family:'JetBrains Mono',monospace;font-weight:700;font-size:74px;line-height:1;color:#fff;letter-spacing:-.02em}
.heronum .u{color:var(--acc,#5ec8e8)}
.herolab{font-family:'JetBrains Mono',monospace;font-size:12.5px;letter-spacing:.16em;text-transform:uppercase;color:#8b97a4;margin-top:8px}
.stats{display:flex;gap:0;margin-top:auto;border-top:1px solid #20272f;padding-top:22px}
.stat{flex:1;padding-right:26px}.stat+.stat{border-left:1px solid #20272f;padding-left:26px}
.stat b{font-family:'JetBrains Mono',monospace;font-size:34px;color:#fff;display:block;line-height:1.05;letter-spacing:-.01em}
.stat span{font-family:'JetBrains Mono',monospace;font-size:11px;letter-spacing:.13em;text-transform:uppercase;color:#7c8896;margin-top:6px;display:block}
.quote{font-family:'Fraunces',Georgia,serif;font-weight:400;font-size:34px;line-height:1.34;color:#f4f7fa;max-width:980px;margin:auto 0}
.quote .qm{color:var(--acc,#5ec8e8)}
.attr{font-family:'JetBrains Mono',monospace;font-size:13px;color:#8b97a4;margin-top:22px}
.card{background:rgba(255,255,255,.025);border:1px solid #232b34;border-left:3px solid var(--acc,#5ec8e8);
 border-radius:10px;padding:15px 18px;display:flex;gap:16px;align-items:center}
.card .rank{font-family:'JetBrains Mono',monospace;font-size:22px;font-weight:700;color:var(--acc,#5ec8e8);flex:0 0 26px}
.card .nm{font-size:17px;color:#fff;font-weight:600}.card .rl{font-size:13px;color:#9aa6b2;margin-top:2px}
.card .why{margin-left:auto;font-family:'JetBrains Mono',monospace;font-size:11px;color:#7c8896;text-align:right;max-width:230px}
.src{font-family:'JetBrains Mono',monospace;font-size:11px;line-height:1.5;color:#5c6672;border-top:1px solid #181e25;
 padding-top:12px;margin-top:14px}
.src b{color:#7c8896;font-weight:500}
.tag{font-family:'JetBrains Mono',monospace;font-size:11px;letter-spacing:.14em;text-transform:uppercase;
 color:var(--acc,#5ec8e8);border:1px solid var(--acc,#5ec8e8);border-radius:6px;padding:5px 12px}
.barrow{display:flex;align-items:center;gap:14px;margin:11px 0}
.barrow .bl{flex:0 0 230px;font-size:15px;color:#dde4ec}.barrow .bl small{color:#8b97a4;display:block;font-size:12px;margin-top:1px}
.bar{flex:1;height:10px;background:#1a212a;border-radius:5px;overflow:hidden}
.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--acc,#5ec8e8),var(--acc,#5ec8e8))}
.bar i.coming{opacity:.45}
.barrow .bf{font-family:'JetBrains Mono',monospace;font-size:13px;color:var(--acc,#5ec8e8);flex:0 0 52px;text-align:right}
.credline{font-family:'JetBrains Mono',monospace;font-size:11.5px;color:#5fae8e;margin-top:6px}
.caveat{font-family:'JetBrains Mono',monospace;font-size:11px;line-height:1.5;color:#c9a24a;
 background:rgba(201,162,74,.07);border:1px solid rgba(201,162,74,.28);border-radius:8px;
 padding:9px 12px;margin:10px 0 4px;max-width:1080px}
"""


def slide(inner, accent="#5ec8e8"):
    return (f"<section class='slide' style='--acc:{accent};--glow:{_rgba(accent, .14)}'>"
            f"{inner}</section>")


def eyebrow(label, page=""):
    return f"<div class='eyebrow'><span>{e(label)}</span>{f'<span class=' + chr(39) + 'pg' + chr(39) + '>'+e(page)+'</span>' if page else ''}</div>"


def points(items):
    """items: list of html strings (already escaped where needed). Renders accent-ticked points."""
    return "<div class='col-points'>" + "".join(
        f"<div class='pt'><span class='tk'></span><div class='tx'>{p}</div></div>" for p in items) + "</div>"


def source(text):
    return f"<div class='src'><b>Source</b> · {e(text)}</div>" if text else ""


# ── data-viz: the slide's proof ───────────────────────────────────────────────
def erosion_chart(curve, accent="#5ec8e8", w=560, h=300):
    """Area chart of the post-LOE revenue decay. curve: [{'year'|'year_offset':int,'musd'|'value':num}].
    Marks the pre-LOE peak and the year-1 cliff; a dashed LOE line sits at the cliff edge."""
    pts = []
    for c in (curve or []):
        y = c.get("year", c.get("year_offset"))
        v = c.get("musd", c.get("value"))
        if y is not None and v is not None:
            pts.append((int(y), float(v)))
    pts = sorted(set(pts))
    if len(pts) < 2:
        return ""
    pad_l, pad_r, pad_t, pad_b = 8, 14, 26, 30
    xs = [p[0] for p in pts]
    vmax = max(p[1] for p in pts) or 1
    x0, x1 = min(xs), max(xs)
    def px(x): return pad_l + (w - pad_l - pad_r) * (x - x0) / max(1, (x1 - x0))
    def py(v): return pad_t + (h - pad_t - pad_b) * (1 - v / vmax)
    poly = " ".join(f"{px(x):.1f},{py(v):.1f}" for x, v in pts)
    area = f"{px(x0):.1f},{h-pad_b:.1f} {poly} {px(x1):.1f},{h-pad_b:.1f}"
    cliff_x = px(x0) + (px(xs[1]) - px(x0)) * 0.5 if len(pts) > 1 else px(x0)
    dots = ""
    for i, (x, v) in enumerate(pts):
        lab = money(v)
        anc = "start" if i == 0 else ("end" if i == len(pts) - 1 else "middle")
        dx = 2 if i == 0 else (-2 if i == len(pts) - 1 else 0)
        dots += (f"<circle cx='{px(x):.1f}' cy='{py(v):.1f}' r='4' fill='{accent}'/>"
                 f"<text x='{px(x)+dx:.1f}' y='{py(v)-12:.1f}' text-anchor='{anc}' "
                 f"font-family='JetBrains Mono' font-size='14' font-weight='700' fill='#fff'>{lab}</text>")
    xl = "".join(f"<text x='{px(x):.1f}' y='{h-9:.1f}' text-anchor='middle' font-family='JetBrains Mono' "
                 f"font-size='11' fill='#7c8896'>{'LOE' if x==x0 else f'+{x}y'}</text>" for x, _ in pts)
    return (f"<svg viewBox='0 0 {w} {h}' width='{w}' height='{h}'>"
            f"<defs><linearGradient id='er' x1='0' y1='0' x2='0' y2='1'>"
            f"<stop offset='0' stop-color='{accent}' stop-opacity='.34'/>"
            f"<stop offset='1' stop-color='{accent}' stop-opacity='.02'/></linearGradient></defs>"
            f"<line x1='{cliff_x:.1f}' y1='{pad_t-6}' x2='{cliff_x:.1f}' y2='{h-pad_b}' stroke='#3a4450' "
            f"stroke-dasharray='3 4' stroke-width='1'/>"
            f"<polygon points='{area}' fill='url(#er)'/>"
            f"<polyline points='{poly}' fill='none' stroke='{accent}' stroke-width='2.5'/>{dots}{xl}</svg>")


def countdown(months, date=None, accent="#5ec8e8", w=560, h=240, label="TO LOSS OF EXCLUSIVITY", cliff="CLIFF"):
    """LOE countdown: a big number + a track with the cliff marked at the right. `label`/`cliff` let the
    caller tell the truth for an ESTIMATED biologic floor (e.g. 'TO LIKELY BIOSIMILAR ENTRY (EST.)')."""
    months = months if months is not None else "?"
    track_y = 150
    fill = 0.30  # visual "time elapsed/remaining" cue
    return (f"<svg viewBox='0 0 {w} {h}' width='{w}' height='{h}'>"
            f"<text x='4' y='84' font-family='JetBrains Mono' font-size='86' font-weight='700' fill='#fff'>{e(months)}"
            f"<tspan font-size='34' fill='{accent}'> mo</tspan></text>"
            f"<text x='6' y='116' font-family='JetBrains Mono' font-size='12' letter-spacing='3' fill='#8b97a4'>{e(label)}</text>"
            f"<line x1='6' y1='{track_y}' x2='{w-90}' y2='{track_y}' stroke='#1f2730' stroke-width='8' stroke-linecap='round'/>"
            f"<line x1='6' y1='{track_y}' x2='{6+(w-96)*fill:.0f}' y2='{track_y}' stroke='{accent}' stroke-width='8' stroke-linecap='round'/>"
            f"<circle cx='{w-90}' cy='{track_y}' r='9' fill='#0e1117' stroke='{accent}' stroke-width='3'/>"
            f"<text x='{w-78}' y='{track_y-16}' font-family='JetBrains Mono' font-size='13' font-weight='700' fill='{accent}'>{e(cliff)}</text>"
            f"<text x='{w-78}' y='{track_y+20}' font-family='JetBrains Mono' font-size='12' fill='#8b97a4'>{e(date or '')}</text>"
            f"<text x='6' y='{track_y+28}' font-family='JetBrains Mono' font-size='12' fill='#8b97a4'>today</text></svg>")


def donut(pct, accent="#5ec8e8", label="", size=230):
    """Concentration ring. pct in [0,1]."""
    pct = max(0.0, min(1.0, float(pct or 0)))
    r = size / 2 - 16
    cx = cy = size / 2
    import math
    circ = 2 * math.pi * r
    return (f"<svg viewBox='0 0 {size} {size}' width='{size}' height='{size}'>"
            f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='#1a212a' stroke-width='16'/>"
            f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='{accent}' stroke-width='16' "
            f"stroke-linecap='round' stroke-dasharray='{circ*pct:.1f} {circ:.1f}' "
            f"transform='rotate(-90 {cx} {cy})'/>"
            f"<text x='{cx}' y='{cy-2}' text-anchor='middle' font-family='JetBrains Mono' font-size='42' "
            f"font-weight='700' fill='#fff'>{pct*100:.0f}%</text>"
            f"<text x='{cx}' y='{cy+24}' text-anchor='middle' font-family='JetBrains Mono' font-size='11' "
            f"letter-spacing='1.5' fill='#8b97a4'>{e(label)}</text></svg>")


def committee(rows, accent="#5ec8e8"):
    """Ranked buying-committee cards. rows: [{rank,name,role,why}]."""
    cards = "".join(
        f"<div class='card'><div class='rank'>{e(r.get('rank',''))}</div>"
        f"<div><div class='nm'>{e(r.get('name',''))}</div><div class='rl'>{e(r.get('role',''))}</div></div>"
        f"{f'<div class=' + chr(39) + 'why' + chr(39) + '>'+e(r.get('why',''))+'</div>' if r.get('why') else ''}</div>"
        for r in rows)
    return f"<div style='display:flex;flex-direction:column;gap:12px;width:100%'>{cards}</div>"


def fit_bars(rows, accent="#5ec8e8"):
    """Capability AVAILABILITY bars. rows: [{name, use_case, fit(0-1), status}]. The right-hand label is the
    STATUS (live / coming), NOT a percentage: the fit score is a static relevance flag, not a measured
    confidence, so rendering it as '100%' would assert a precision that does not exist (deck-audit finding)."""
    out = ""
    for r in rows:
        live = r.get("status") in ("live", None)
        cm = "" if live else " coming"
        width = 100 if live else 55                      # a visual cue (live=full, coming=partial), not a measured %
        out += (f"<div class='barrow'><div class='bl'>{e(r.get('name',''))}<small>{e(r.get('use_case',''))}</small></div>"
                f"<div class='bar'><i class='{cm.strip()}' style='width:{width}%'></i></div>"
                f"<div class='bf'>{'live' if live else 'coming'}</div></div>")
    return f"<div style='width:100%'>{out}</div>"


_WORLD_MODEL = [
    ("Knowledge Graph", "Persistent intelligence that compounds with every signal."),
    ("Agent Mesh", "Specialized agents that argue and cross-validate, so conclusions are stress-tested."),
    ("BehaviorLabs LLM", "A 12-model mixture-of-experts tuned for pharma complexity."),
    ("Synthetics Layer", "Synthetic HCPs, payers & rivals — war-game before the field."),
    ("Rules Engine", "Six rule families, clinical → economic, that keep it honest."),
    ("Evidence Engine", "Verifiable, citable evidence, processed continuously."),
]


def world_model(accent="#5ec8e8"):
    """The six interconnected World Model components as a deterministic capability strip — so every deck
    NAMES all six (the synthesis can only surface a couple in prose)."""
    cells = ""
    for i, (name, desc) in enumerate(_WORLD_MODEL, 1):
        cells += (f"<div style='border:1px solid {_rgba(accent, .30)};border-radius:9px;padding:10px 12px;"
                  f"background:{_rgba(accent, .05)}'>"
                  f"<div style='font:600 13.5px Hanken Grotesk,sans-serif;color:#fff'>"
                  f"<span style='color:{accent};font-family:JetBrains Mono,monospace;font-size:11px'>{i:02d}</span>"
                  f"&nbsp;&nbsp;{e(name)}</div>"
                  f"<div style='font-size:11.5px;color:#8b97a4;margin-top:4px;line-height:1.35'>{e(desc)}</div></div>")
    return f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:9px;width:100%'>{cells}</div>"


def document(body, accent="#5ec8e8"):
    return (f"<!doctype html><html><head><meta charset='utf-8'>{FONTS}<style>{CSS}</style></head>"
            f"<body style='--acc:{accent};--glow:{_rgba(accent,.14)}'>{body}</body></html>")
