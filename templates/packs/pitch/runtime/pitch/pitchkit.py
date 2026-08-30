"""pitchkit.py — the HTML/SVG deck renderer.

Structurally modeled on ci/deckkit.py, and themed entirely from `design/<brand>.tokens.yaml`
(the shipped `example` tokens are light surface, deep
navy headings, a SINGLE clay accent per page, Public Sans + IBM Plex Mono, FLAT (no shadows, no glow,
square-cornered tables), wide print margins, one slide per printed page. Self-contained — no CDN, no
runtime JS; every chart is deterministic SVG. Consumes the deck spec from deck.py.
"""
from __future__ import annotations

import yaml

from ._ctx import root, config

W, H = 1280, 720


def _tokens() -> dict:
    # The default names the token file this pack SHIPS. It used to name the originating
    # deployment's brand, so a project that never set `brand:` looked for a tokens file that is
    # not in the template and died on a path nobody had written down.
    brand = config().get("brand", "example")
    p = root() / "design" / f"{brand}.tokens.yaml"
    return yaml.safe_load(p.read_text())


_T = _tokens()
C = _T["colors"]
SANS = f"'{_T['fonts']['sans']}', 'Helvetica Neue', Arial, system-ui, sans-serif"
MONO = f"'{_T['fonts']['mono']}', ui-monospace, 'SF Mono', Menlo, monospace"
MF = MONO  # SVG text font-family (with fallbacks so charts stay monospace without the brand font installed)


def e(s) -> str:
    return (str(s) if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _m(v) -> str:
    """USD → tidy chart label ($17.2M / $1.0M / $300.8B)."""
    if v is None:
        return "—"
    v = float(v)
    if abs(v) >= 1e9:
        return f"${v/1e9:.1f}B"
    if abs(v) >= 1e6:
        return f"${v/1e6:.1f}M"
    if abs(v) >= 1e3:
        return f"${v/1e3:.0f}K"
    return f"${v:.0f}"


# ── stylesheet (light, flat) ─────────────────────────────────────────────────
def _css() -> str:
    return f"""
@page {{ size: {W}px {H}px; margin: 0; }}
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{background:{C['neutral']}}}
body{{font-family:{SANS};color:{C['ink']};-webkit-font-smoothing:antialiased}}
.slide{{position:relative;width:{W}px;height:{H}px;margin:24px auto;padding:64px 80px;overflow:hidden;
 display:flex;flex-direction:column;page-break-after:always;background:{C['surface']};
 border:1px solid {C['line']}}}
.slide::before{{content:'';position:absolute;left:0;top:0;bottom:0;width:6px;background:{C['accent']}}}
.eyebrow{{font-family:{MONO};font-size:12px;letter-spacing:.22em;text-transform:uppercase;
 color:{C['secondary']};display:flex;justify-content:space-between;align-items:center}}
.eyebrow .pg{{color:{C['secondary']};opacity:.7;letter-spacing:.14em}}
.title{{font-family:{SANS};font-weight:700;font-size:38px;line-height:1.12;letter-spacing:-.01em;
 color:{C['primary']};max-width:1040px;margin:18px 0 6px}}
.title b{{color:{C['accent']}}}
.lede{{font-size:19px;line-height:1.5;color:{C['secondary']};max-width:820px;margin-top:8px}}
.body{{flex:1;display:flex;gap:52px;align-items:center;margin:20px 0 8px}}
.body.col{{flex-direction:column;align-items:stretch;justify-content:center;gap:16px}}
.points{{flex:1;min-width:0;display:flex;flex-direction:column;gap:18px;justify-content:center}}
.viz{{flex:0 0 580px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px}}
.pt{{display:flex;gap:14px;align-items:flex-start}}
.pt .tk{{flex:0 0 8px;width:8px;height:8px;border-radius:50%;background:{C['accent']};margin-top:9px}}
.pt .tx{{font-size:18.5px;line-height:1.46;color:{C['ink']}}}
.pt .tx b{{color:{C['primary']};font-weight:700}}
.pt .tx em{{font-style:normal;font-family:{MONO};color:{C['accent']};font-size:.92em}}
.stats{{display:flex;gap:0;margin-top:24px;border-top:1px solid {C['line']};padding-top:22px}}
.stat{{flex:1;padding-right:26px}}.stat+.stat{{border-left:1px solid {C['line']};padding-left:26px}}
.stat b{{font-family:{MONO};font-size:32px;color:{C['primary']};display:block;line-height:1.05;letter-spacing:-.01em}}
.stat span{{font-family:{MONO};font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:{C['secondary']};margin-top:6px;display:block}}
.callout{{background:{C['neutral']};border:1px solid {C['line']};border-left:4px solid {C['accent']};
 border-radius:4px;padding:14px 18px;font-size:16px;color:{C['ink']};margin-top:10px}}
.src{{font-family:{MONO};font-size:11px;line-height:1.5;color:{C['secondary']};border-top:1px solid {C['line']};
 padding-top:12px;margin-top:14px}}
.src b{{color:{C['primary']};font-weight:500}}
.tag{{font-family:{MONO};font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:{C['accent']};
 border:1px solid {C['accent']};border-radius:4px;padding:4px 10px;display:inline-block}}
.dtab{{width:100%;border-collapse:collapse;font-size:15px}}
.dtab th{{background:{C['primary']};color:{C['surface']};text-align:left;padding:10px 14px;font-weight:600;
 font-size:13px;letter-spacing:.02em}}
.dtab td{{padding:9px 14px;border-bottom:1px solid {C['line']};color:{C['ink']}}}
.dtab td.num{{font-family:{MONO};text-align:right}}
.dtab tr:nth-child(even) td{{background:{C['neutral']}}}
.dtab tr.hi td{{background:rgba(200,112,45,.08);font-weight:600}}
.cover{{flex:1;display:flex;flex-direction:column;justify-content:center}}
.cover .wm{{font-family:{SANS};font-weight:800;font-size:64px;letter-spacing:-.02em;color:{C['primary']}}}
.cover .sub{{font-size:22px;color:{C['secondary']};margin-top:10px;max-width:840px;line-height:1.4}}
.cover .round{{font-family:{MONO};font-size:13px;letter-spacing:.2em;text-transform:uppercase;
 color:{C['accent']};margin-top:18px}}
.logos{{display:flex;flex-wrap:wrap;gap:10px;margin-top:22px;align-items:center}}
.logos .lg{{font-family:{SANS};font-weight:600;font-size:15px;color:{C['primary']};border:1px solid {C['line']};
 border-radius:4px;padding:6px 12px;background:{C['neutral']}}}
.logos .cap{{font-family:{MONO};font-size:11px;color:{C['secondary']};width:100%;margin-top:6px}}
.cards{{display:grid;grid-template-columns:1fr 1fr;gap:12px;width:100%}}
.card{{border:1px solid {C['line']};border-left:3px solid {C['accent']};border-radius:4px;padding:14px 16px}}
.card .h{{font-weight:700;font-size:15px;color:{C['primary']}}}
.card .d{{font-size:13.5px;color:{C['secondary']};margin-top:4px;line-height:1.4}}
.bars{{width:100%}}
.barrow{{display:flex;align-items:center;gap:12px;margin:9px 0}}
.barlbl{{flex:0 0 200px;font-size:14.5px;color:{C['ink']}}}
.bartrack{{flex:1;height:18px;background:{C['neutral']};border:1px solid {C['line']}}}
.barfill{{height:100%}}
.barval{{flex:0 0 84px;text-align:right;font-family:{MONO};font-size:13.5px}}
@media print{{.slide{{margin:0;border:none}}}}
"""


# ── slide composition ─────────────────────────────────────────────────────────
def _eyebrow(label, page=""):
    pg = f"<span class='pg'>{e(page)}</span>" if page else ""
    return f"<div class='eyebrow'><span>{e(label)}</span>{pg}</div>"


def _points(items):
    return "<div class='points'>" + "".join(
        f"<div class='pt'><span class='tk'></span><div class='tx'>{p}</div></div>" for p in items) + "</div>"


def _src(text):
    return f"<div class='src'><b>Source</b> · {e(text)}</div>" if text else ""


def _stats(cards):
    return "<div class='stats'>" + "".join(
        f"<div class='stat'><b>{e(v)}</b><span>{e(k)}</span></div>" for v, k in cards) + "</div>"


def _html_table(headers, rows, hi_label=None):
    head = "".join(f"<th>{e(h)}</th>" for h in headers)
    body = ""
    for r in rows:
        cls = " class='hi'" if hi_label and str(r[0]).startswith(hi_label) else ""
        cells = "".join(f"<td class='num'>{e(c)}</td>" if i and _isnum(c) else f"<td>{e(c)}</td>"
                        for i, c in enumerate(r))
        body += f"<tr{cls}>{cells}</tr>"
    return f"<table class='dtab'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _isnum(s) -> bool:
    return any(ch.isdigit() for ch in str(s))


# ── charts (deterministic SVG, navy + single clay accent) ─────────────────────
def arr_ramp(series, w=580, h=320):
    ramp = series.get("ramp") or []
    if len(ramp) < 2:
        return ""
    pad_l, pad_r, pad_t, pad_b = 10, 16, 30, 34
    n = len(ramp)
    vmax = max(ramp) or 1
    def px(i): return pad_l + (w - pad_l - pad_r) * i / (n - 1)
    def py(v): return pad_t + (h - pad_t - pad_b) * (1 - v / vmax)
    poly = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(ramp))
    area = f"{px(0):.1f},{h-pad_b:.1f} {poly} {px(n-1):.1f},{h-pad_b:.1f}"
    dots = ""
    for i in (0, n - 1):
        anc = "start" if i == 0 else "end"
        dots += (f"<circle cx='{px(i):.1f}' cy='{py(ramp[i]):.1f}' r='4.5' fill='{C['accent']}'/>"
                 f"<text x='{px(i):.1f}' y='{py(ramp[i])-12:.1f}' text-anchor='{anc}' font-family=\"{MF}\" "
                 f"font-size='15' font-weight='700' fill='{C['primary']}'>{_m(ramp[i])}</text>")
    xl = "".join(f"<text x='{px(i):.1f}' y='{h-10:.1f}' text-anchor='middle' font-family=\"{MF}\" "
                 f"font-size='10.5' fill='{C['secondary']}'>{'Now' if i==0 else ('M24' if i==n-1 else 'Q'+str(i))}</text>"
                 for i in range(n))
    return (f"<svg viewBox='0 0 {w} {h}' width='{w}' height='{h}'>"
            f"<defs><linearGradient id='rr' x1='0' y1='0' x2='0' y2='1'>"
            f"<stop offset='0' stop-color='{C['accent']}' stop-opacity='.22'/>"
            f"<stop offset='1' stop-color='{C['accent']}' stop-opacity='.02'/></linearGradient></defs>"
            f"<polygon points='{area}' fill='url(#rr)'/>"
            f"<polyline points='{poly}' fill='none' stroke='{C['accent']}' stroke-width='2.5'/>{dots}{xl}</svg>")


def _hbars(rows, w=580, h=300, hi=None):
    """rows: [(label, value, sublabel)]. Horizontal bars, value labels in mono; `hi` label gets accent.
    Layout via CSS classes (.bar*) so the mono font stack never lands inside an inline style attr."""
    rows = rows or []
    if not rows:
        return ""
    vmax = max(v for _, v, _ in rows) or 1
    bw = w - 250
    out = []
    for label, v, sub in rows:
        accent = bool(hi and str(label).startswith(hi))
        fill = C["accent"] if accent else C["primary"]
        width = max(2, bw * v / vmax)
        weight = 700 if accent else 500
        out.append(
            f"<div class='barrow'><div class='barlbl'>{e(label)}</div>"
            f"<div class='bartrack'><div class='barfill' style='width:{width:.0f}px;background:{fill}'></div></div>"
            f"<div class='barval' style='font-weight:{weight};color:{fill}'>{_m(v)}</div></div>")
    return f"<div class='bars'>{''.join(out)}</div>"


def scenario_ladder(rows, w=580, h=300):
    data = [(r["label"], r["total_arr"], "") for r in (rows or [])]
    return _hbars(data, w, h, hi="Base")


def usefunds_bars(allocs, w=580, h=320):
    label = {"sales_acceleration": "Direct GTM", "partner_ecosystem": "Partner (programmatic)",
             "key_hires": "Key hires (GM+CTO)", "engineering_platform": "Platform R&D",
             "runway_gna": "Runway / G&A", "demand_gen": "Demand-gen", "operating_buffer": "Buffer"}
    data = [(label.get(a["category"], a["category"]), a["amount_usd"], "") for a in allocs]
    return _hbars(data, w, h, hi="Direct GTM")


def ownership_donut(founder_after, size=260):
    import math
    f = max(0.0, min(1.0, float(founder_after or 0)))
    r = size / 2 - 18
    cx = cy = size / 2
    circ = 2 * math.pi * r
    return (f"<svg viewBox='0 0 {size} {size}' width='{size}' height='{size}'>"
            f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='{C['line']}' stroke-width='18'/>"
            f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='{C['accent']}' stroke-width='18' "
            f"stroke-linecap='butt' stroke-dasharray='{circ*f:.1f} {circ:.1f}' transform='rotate(-90 {cx} {cy})'/>"
            f"<text x='{cx}' y='{cy-2}' text-anchor='middle' font-family=\"{MF}\" font-size='40' "
            f"font-weight='700' fill='{C['primary']}'>{f*100:.0f}%</text>"
            f"<text x='{cx}' y='{cy+24}' text-anchor='middle' font-family=\"{MF}\" font-size='11' "
            f"letter-spacing='1.2' fill='{C['secondary']}'>FOUNDER AFTER</text></svg>")


_CHARTS = {"arr_ramp": arr_ramp, "scenario_ladder": scenario_ladder,
           "usefunds_bars": usefunds_bars, "ownership_donut": ownership_donut}


def _chart(spec):
    if not spec:
        return ""
    fn = _CHARTS.get(spec.get("type"))
    return fn(spec.get("data")) if fn else ""


# ── per-slide renderers ───────────────────────────────────────────────────────
def _slide_cover(s):
    logos = ""
    lg = s.get("logos")
    if lg:
        chips = "".join(f"<span class='lg'>{e(n)}</span>" for n in lg["names"])
        logos = f"<div class='logos'>{chips}<span class='cap'>{e(lg['caption'])}</span></div>"
    stats = _stats(s["stats"]) if s.get("stats") else ""
    return (f"<div class='cover'><div class='wm'>{e(s['wordmark'])}</div>"
            f"<div class='sub'>{e(s['subtitle'])}</div>"
            f"<div class='round'>{e(s['round'])}</div>{logos}</div>{stats}")


def _slide_close(s):
    return (f"<div class='cover'><div class='title'>{s['title']}</div>"
            f"<div class='lede'>{e(s.get('lede',''))}</div>"
            f"<div class='round'>{e(s.get('cta',''))}</div></div>")


def _slide_content(s):
    pts = _points(s["points"]) if s.get("points") else ""
    chart = _chart(s.get("chart"))
    callout = f"<div class='callout'>{s['callout']}</div>" if s.get("callout") else ""
    if s.get("table"):
        t = s["table"]
        inner = f"<div class='body col'>{_html_table(t['headers'], t['rows'], t.get('hi'))}{callout}</div>"
    elif chart:
        inner = f"<div class='body'>{pts}<div class='viz'>{chart}</div></div>"
    elif s.get("cards"):
        cards = "".join(f"<div class='card'><div class='h'>{e(h)}</div><div class='d'>{e(d)}</div></div>"
                        for h, d in s["cards"])
        inner = f"<div class='body col'><div class='cards'>{cards}</div>{callout}</div>"
    else:
        inner = f"<div class='body'>{pts}</div>{callout}"
    lede = f"<div class='lede'>{e(s['lede'])}</div>" if s.get("lede") else ""
    return f"<div class='title'>{s['title']}</div>{lede}{inner}"


def _render_slide(s):
    kind = s.get("kind", "content")
    body = {"cover": _slide_cover, "close": _slide_close}.get(kind, _slide_content)(s)
    eb = _eyebrow(s.get("eyebrow", ""), s.get("page", ""))
    src = _src(s.get("source"))
    return f"<section class='slide'>{eb}{body}{src}</section>"


def render(spec) -> str:
    slides = "".join(_render_slide(s) for s in spec["slides"])
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{e(spec.get('title',''))}</title><style>{_css()}</style></head>"
            f"<body>{slides}</body></html>")
