"""render_pptx.py — render the deck spec into a native, editable PowerPoint (.pptx).

Same spec, same numbers as the HTML (pitchkit) — just the format an investor expects to receive and
edit. Modeled on the technique in ci/render_agentic_pptx.py (python-pptx slide building) but themed from
the same `design/<brand>.tokens.yaml` the HTML renderer reads, and driven by deck.build_spec()
so the two renderers can never diverge. Charts are NATIVE (add_chart) so the recipient can edit the data.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import pitchkit

_C = pitchkit.C
NAVY = _C["primary"]
CLAY = _C["accent"]
SLATE = _C["secondary"]
NEUTRAL = _C["neutral"]
INK = _C["ink"]
LINE = _C["line"]
SURFACE = _C["surface"]


def _rgb(hexc):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(hexc.lstrip("#").upper())


def _plain(s) -> str:
    """Strip the inline HTML (<b>/<em>) the spec carries for the HTML renderer, unescape entities."""
    s = re.sub(r"<[^>]+>", "", str(s))
    return (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            .replace("&rarr;", "→").replace("&nbsp;", " "))


# ── low-level builders ────────────────────────────────────────────────────────
def _textbox(slide, l, t, w, h, anchor=None):
    from pptx.util import Inches
    from pptx.enum.text import MSO_ANCHOR
    tb = slide.shapes.add_textbox(Inches(l), Inches(t), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    if anchor is not None:
        tf.vertical_anchor = anchor
    return tf


def _run(p, text, size, color, bold=False, font=None, italic=False):
    from pptx.util import Pt
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.name = font or SANS
    r.font.color.rgb = _rgb(color)
    return r


def _rect(slide, l, t, w, h, color, line=None):
    from pptx.util import Inches
    from pptx.enum.shapes import MSO_SHAPE
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(l), Inches(t), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = _rgb(color)
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = _rgb(line)
    sh.shadow.inherit = False
    return sh


# Fonts come from the brand tokens (same source as the HTML renderer), not hardcoded.
SANS = pitchkit._T["fonts"]["sans"]
MONO = pitchkit._T["fonts"]["mono"]


def _chrome(slide, s):
    """Accent rule + eyebrow + page number — on every slide."""
    _rect(slide, 0, 0, 0.07, 7.5, CLAY)
    tf = _textbox(slide, 0.83, 0.42, 9.0, 0.4)
    _run(tf.paragraphs[0], _plain(s.get("eyebrow", "")).upper(), 11, SLATE, font=MONO)
    pg = s.get("page", "")
    if pg:
        tf2 = _textbox(slide, 11.6, 0.42, 0.9, 0.4)
        from pptx.enum.text import PP_ALIGN
        tf2.paragraphs[0].alignment = PP_ALIGN.RIGHT
        _run(tf2.paragraphs[0], str(pg), 11, SLATE, font=MONO)


def _title(slide, text, top=0.95, width=11.7):
    tf = _textbox(slide, 0.83, top, width, 1.2)
    _run(tf.paragraphs[0], _plain(text), 30, NAVY, bold=True)
    return tf


def _bullets(slide, points, l=0.83, t=2.5, w=6.0, h=4.0):
    tf = _textbox(slide, l, t, w, h)
    from pptx.util import Pt
    for i, pt in enumerate(points):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(12)
        _run(p, "•  ", 18, CLAY, bold=True)
        _run(p, _plain(pt), 16, INK)


def _source(slide, text):
    if not text:
        return
    tf = _textbox(slide, 0.83, 6.95, 11.7, 0.4)
    _run(tf.paragraphs[0], f"Source · {_plain(text)}", 10, SLATE, font=MONO)


# ── native charts ─────────────────────────────────────────────────────────────
def _chart_frame(slide, l=6.95, t=2.2, w=5.55, h=3.8):
    from pptx.util import Inches
    return (Inches(l), Inches(t), Inches(w), Inches(h))


def _style_plot(chart, color, legend=False):
    from pptx.util import Pt
    chart.has_legend = legend
    try:
        for s in chart.series:
            s.format.fill.solid()
            s.format.fill.fore_color.rgb = _rgb(color)
            s.format.line.color.rgb = _rgb(color)
    except Exception:
        pass
    for ax in (getattr(chart, "category_axis", None), getattr(chart, "value_axis", None)):
        try:
            ax.tick_labels.font.size = Pt(10)
            ax.tick_labels.font.name = MONO
        except Exception:
            pass


def _chart_arr_ramp(slide, data):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    ramp = (data or {}).get("ramp") or []
    cd = CategoryChartData()
    cd.categories = ["Now" if i == 0 else ("M24" if i == len(ramp) - 1 else f"Q{i}") for i in range(len(ramp))]
    cd.add_series("ARR", [v / 1e6 for v in ramp])  # $M
    gf = slide.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, *_chart_frame(slide), cd)
    _style_plot(gf.chart, CLAY)


def _chart_bars(slide, cats, vals, hi_idx=None):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series("$M", [v / 1e6 for v in vals])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, *_chart_frame(slide), cd)
    chart = gf.chart
    _style_plot(chart, NAVY)
    if hi_idx is not None:
        try:
            pt = chart.series[0].points[hi_idx]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = _rgb(CLAY)
        except Exception:
            pass


def _chart_donut(slide, founder):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    f = float(founder or 0)
    cd = CategoryChartData()
    cd.categories = ["Founder", "New investors"]
    cd.add_series("Ownership", [f, max(0.0, 1 - f)])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, *_chart_frame(slide), cd)
    chart = gf.chart
    chart.has_legend = True
    try:
        pts = chart.plots[0].series[0].points
        for pt, col in zip(pts, (CLAY, LINE)):
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = _rgb(col)
    except Exception:
        pass


def _chart(slide, spec):
    t = spec.get("type")
    d = spec.get("data")
    if t == "arr_ramp":
        _chart_arr_ramp(slide, d)
    elif t == "scenario_ladder":
        rows = d or []
        hi = next((i for i, r in enumerate(rows) if str(r.get("label", "")).startswith("Base")), None)
        _chart_bars(slide, [r["label"].replace(" (recommended)", "") for r in rows],
                    [r["total_arr"] for r in rows], hi)
    elif t == "usefunds_bars":
        label = {"sales_acceleration": "Direct GTM", "partner_ecosystem": "Partner",
                 "key_hires": "Key hires", "engineering_platform": "Platform",
                 "runway_gna": "Runway/G&A", "demand_gen": "Demand-gen", "operating_buffer": "Buffer"}
        allocs = d or []
        _chart_bars(slide, [label.get(a["category"], a["category"]) for a in allocs],
                    [a["amount_usd"] for a in allocs], 0)
    elif t == "ownership_donut":
        _chart_donut(slide, d)


# ── table ─────────────────────────────────────────────────────────────────────
def _table(slide, headers, rows, hi=None):
    from pptx.util import Inches, Pt
    nrows, ncols = len(rows) + 1, len(headers)
    gf = slide.shapes.add_table(nrows, ncols, Inches(0.83), Inches(2.4), Inches(11.7),
                                Inches(min(4.2, 0.5 * nrows)))
    tbl = gf.table
    for j, htext in enumerate(headers):
        cell = tbl.cell(0, j)
        cell.fill.solid(); cell.fill.fore_color.rgb = _rgb(NAVY)
        p = cell.text_frame.paragraphs[0]
        _run(p, _plain(htext), 12, SURFACE, bold=True)
    for i, row in enumerate(rows, start=1):
        hot = hi and str(row[0]).startswith(hi)
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.fill.solid()
            cell.fill.fore_color.rgb = _rgb(NEUTRAL if (i % 2 == 0 or hot) else SURFACE)
            p = cell.text_frame.paragraphs[0]
            _run(p, _plain(val), 11, INK, bold=bool(hot), font=(MONO if j and any(c.isdigit() for c in str(val)) else SANS))


# ── per-slide ─────────────────────────────────────────────────────────────────
def _slide_cover(slide, s):
    from pptx.util import Pt
    tf = _textbox(slide, 0.83, 2.0, 11.0, 1.2)
    _run(tf.paragraphs[0], _plain(s["wordmark"]), 52, NAVY, bold=True)
    tf2 = _textbox(slide, 0.83, 3.3, 10.5, 0.9)
    _run(tf2.paragraphs[0], _plain(s["subtitle"]), 20, SLATE)
    tf3 = _textbox(slide, 0.83, 4.15, 10.5, 0.5)
    _run(tf3.paragraphs[0], _plain(s["round"]).upper(), 12, CLAY, font=MONO)
    lg = s.get("logos")
    if lg:
        tf4 = _textbox(slide, 0.83, 4.7, 11.5, 0.8)
        _run(tf4.paragraphs[0], "   ".join(lg["names"]), 13, NAVY, bold=True)
        p = tf4.add_paragraph()
        _run(p, _plain(lg["caption"]), 10, SLATE, font=MONO)
    stats = s.get("stats") or []
    for i, (v, k) in enumerate(stats):
        x = 0.83 + i * 3.0
        tf5 = _textbox(slide, x, 6.0, 2.9, 1.0)
        _run(tf5.paragraphs[0], _plain(v), 26, NAVY, bold=True, font=MONO)
        p = tf5.add_paragraph()
        _run(p, _plain(k).upper(), 10, SLATE, font=MONO)


def _slide_close(slide, s):
    tf = _textbox(slide, 0.83, 2.6, 11.0, 1.6)
    _run(tf.paragraphs[0], _plain(s["title"]), 34, NAVY, bold=True)
    tf2 = _textbox(slide, 0.83, 4.2, 10.5, 0.8)
    _run(tf2.paragraphs[0], _plain(s.get("lede", "")), 18, SLATE)
    tf3 = _textbox(slide, 0.83, 5.0, 10.5, 0.6)
    _run(tf3.paragraphs[0], _plain(s.get("cta", "")).upper(), 13, CLAY, font=MONO)


def _slide_content(slide, s):
    has_side = bool(s.get("chart"))
    _title(slide, s["title"])
    if s.get("lede"):
        tf = _textbox(slide, 0.83, 1.85, 11.0, 0.7)
        _run(tf.paragraphs[0], _plain(s["lede"]), 16, SLATE)
    if s.get("table"):
        t = s["table"]
        _table(slide, t["headers"], t["rows"], t.get("hi"))
    elif s.get("cards"):
        from pptx.util import Pt
        tf = _textbox(slide, 0.83, 2.5, 11.7, 4.0)
        for i, (h, d) in enumerate(s["cards"]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(10)
            _run(p, f"{_plain(h)} — ", 16, NAVY, bold=True)
            _run(p, _plain(d), 15, INK)
    else:
        w = 5.7 if has_side else 11.5
        _bullets(slide, s.get("points", []), w=w)
        if has_side:
            _chart(slide, s["chart"])
    if s.get("callout"):
        tf = _textbox(slide, 0.83, 6.2, 11.7, 0.7)
        _run(tf.paragraphs[0], _plain(s["callout"]), 13, INK, italic=True)


def render(spec, out_path) -> Path:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    for s in spec["slides"]:
        slide = prs.slides.add_slide(blank)
        _chrome(slide, s)
        kind = s.get("kind", "content")
        if kind == "cover":
            _slide_cover(slide, s)
        elif kind == "close":
            _slide_close(slide, s)
        else:
            _slide_content(slide, s)
        _source(slide, s.get("source"))
    out = Path(out_path)
    prs.save(str(out))
    return out
