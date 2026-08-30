"""render_agentic_pptx.py — render the agentic deck spec into a native, editable PowerPoint (.pptx).

Same INTELLIGENCE + same cited content as render_agentic_deck.py's HTML — just the PowerPoint format a
pharma client expects to receive and edit. Reads result["deck"] (the agentic synthesis) + the dossier,
mirrors the HTML storyline (intro → opening quote → the 7 contract sections wow/economics/competitive/
decision/platform/programs/reality → bottom line → credibility → ask), and reuses render_agentic_deck's
bullet-condensing so copy never differs.
Zero fabrication — it only re-formats the already-synthesized, cited deck.

  python3 .ci/bin/render_agentic_pptx.py <AGENTIC_<id>.json> <dossier.json> <out.pptx> [drug] [company]
"""
from __future__ import annotations
import json
import os
import sys

from . import render_agentic_deck as R # reuse _short / _wsclip / _rank / _SHOTS_DIR + credibility copy (HTML-identical)
from . import deckkit as K # _WORLD_MODEL (the six components)


def _accent(dossier):
    hexc = ((dossier.get("pitch") or {}).get("accent") or "#5ec8e8").lstrip("#")
    return tuple(int(hexc[i:i + 2], 16) for i in (0, 2, 4))


def _png_size(path):
    """(width, height) from a PNG IHDR header — no PIL dependency. Returns None on any failure."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    except Exception:
        return None


def _downscaled(path, max_w=1400):
    """A downscaled PNG as a BytesIO (preserving aspect, so the crop math is unchanged) so the .pptx doesn't
    embed a ~1MB retina capture. Falls back to the original path if Pillow is unavailable."""
    try:
        import io
        from PIL import Image
        im = Image.open(path).convert("RGB")
        if im.width > max_w:
            im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        buf.seek(0)
        return buf
    except Exception:
        return path


def _ui_pic(s, kind, left, top, width, height):
    """Place a real product-UI screenshot (.dk/shots/tab-<kind>.png) cropped to the (width×height) banner box
    WITHOUT distortion (symmetric crop to the box aspect) — the live-product proof (reviewer comments 6/7).
    No-op if the file is absent so rendering never breaks."""
    from pptx.util import Inches
    if kind not in R._CLIENT_SAFE_SHOTS:        # internal-dashboard shots leak scoring tokens + wrong drug
        return None
    path = os.path.join(R._SHOTS_DIR, f"tab-{kind}.png")
    if not os.path.exists(path):
        return None
    pic = s.shapes.add_picture(_downscaled(path), Inches(left), Inches(top), Inches(width), Inches(height))
    sz = _png_size(path)
    if sz and sz[1]:
        native, target = sz[0] / sz[1], width / height
        if native > target:                         # image wider than the box → crop the sides
            c = (1 - target / native) / 2
            pic.crop_left = pic.crop_right = c
        else:                                        # image taller → crop top/bottom to a banner
            c = (1 - native / target) / 2
            pic.crop_top = pic.crop_bottom = c
    return pic


def render_pptx(result, dossier, out_path, drug=None, company=None):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    import json as _json
    R._VALID_DECK_IDS = set(R._NCT.findall(_json.dumps(dossier)))   # anti-fabrication: dossier-grounded trial ids only
    deck = result["deck"]
    t = dossier.get("target") or {}
    drug = drug or t.get("brand", "")
    company = company or t.get("company", "")
    ero = dossier.get("erosion") or {}
    traj = dossier.get("revenue_trajectory") or {}

    BG = RGBColor(0x0B, 0x0E, 0x12); INK = RGBColor(0xEE, 0xF2, 0xF6)
    DIM = RGBColor(0x8B, 0x97, 0xA4); SOFT = RGBColor(0xC9, 0xD3, 0xDF)
    ACC = RGBColor(*_accent(dossier))
    prs = Presentation(); prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    def slide():
        s = prs.slides.add_slide(blank)
        s.background.fill.solid(); s.background.fill.fore_color.rgb = BG
        return s

    def tx(s, left, top, w, h, lines, size, color=INK, bold=False, serif=False, gap=False):
        b = s.shapes.add_textbox(Inches(left), Inches(top), Inches(w), Inches(h)); tf = b.text_frame
        tf.word_wrap = True
        for i, ln in enumerate(lines if isinstance(lines, list) else [lines]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            if gap:
                p.space_after = Pt(8)
            r = p.add_run(); r.text = ln
            r.font.size = Pt(size); r.font.bold = bold; r.font.color.rgb = color
            r.font.name = "Georgia" if serif else "Arial"
        return b

    def eyebrow(s, text):
        tx(s, 0.7, 0.45, 12, 0.4, text.upper(), 11, ACC, bold=True)

    def src(s, text):
        if text:
            tx(s, 0.7, 7.0, 12, 0.4, "Source · " + text, 9, DIM)

    SZ = R.sanitize                                          # the shared KILL_LIST sanitizer (HTML-identical)
    wow = deck.get("wow") or {}
    loe = t.get("loe_months"); loe_date = ero.get("effective_loe") or ""
    conc = traj.get("concentration_pct"); est = t.get("loe_label") == "ESTIMATED"

    # 1 · COVER ----------------------------------------------------------------
    intro = deck.get("intro") or {}
    s = slide()
    eyebrow(s, "BehaviorLabs — a DataKinetic company · Lifecycle Decision-Intelligence")
    tx(s, 0.7, 1.5, 12, 2.2, SZ(deck.get("deck_title", drug)), 34, INK, bold=True, serif=True)
    if intro.get("headline"):
        tx(s, 0.7, 3.9, 12, 1.2, SZ(intro["headline"]), 17, SOFT)
    ks = intro.get("key_stats") or []
    for i, k in enumerate(ks[:3]):
        left = 0.7 + i * 4.2
        tx(s, left, 5.4, 4.0, 0.7, SZ(str(k.get("value", ""))), 30, ACC, bold=True)
        tx(s, left, 6.2, 4.0, 0.5, SZ(str(k.get("label", ""))).upper(), 10, DIM)

    # 2 · OPENING QUOTE --------------------------------------------------------
    oq = deck.get("opening_quote") or {}
    # render ONLY a real AND strategically-urgent quote (cliff/exclusivity/competitive imperative or the cliff
    # horizon); a bland 'good quarter' pleasantry is omitted — empty beats bland (reviewer comments 2+3).
    if R.is_real_quote(oq.get("quote")) and R.is_urgent_quote(oq.get("quote"), loe_date):
        s = slide(); eyebrow(s, f"The opening · {company} in its own words")
        tx(s, 0.9, 2.3, 11.5, 3, '“' + SZ(oq["quote"]) + '”', 22, SOFT, serif=True)
        tx(s, 0.9, 5.6, 11.5, 0.5, "— " + SZ(oq.get("attribution") or company), 13, DIM)

    # 3..N · STORYLINE SECTIONS — WHITELIST: only the CONTRACT sections render -----
    for sl in [x for x in deck.get("slides", []) if (x.get("section") or "").lower() in R.CONTRACT_SECTIONS]:
        sec = (sl.get("section") or "").lower()
        s = slide(); eyebrow(s, SZ(sl.get("kicker") or sec))
        tx(s, 0.7, 0.95, 12, 1.3, SZ(sl.get("title", "")), 26, INK, bold=True, serif=True)
        # WOW — the exclusive insight is the body (a hero line + its data basis), no bullet column
        if sec == "wow":
            insight = SZ(R._wsclip(wow.get("insight") or wow.get("text") or "", 200))
            basis = SZ(R._wsclip(wow.get("data_basis") or wow.get("evidence") or "", 180))
            # Fixed client eyebrow — never the internal generator name (two-dates / cross-signal / comparable-cliff).
            tx(s, 0.7, 2.3, 12, 0.4, "THE NON-OBVIOUS READ", 11, ACC, bold=True)
            tx(s, 0.7, 2.85, 11.8, 2.6, insight, 30, INK, serif=True)
            if basis:
                tx(s, 0.7, 5.7, 11.8, 1.0, basis, 12, DIM)
            src(s, SZ(R._sources(sl.get("bullets", []))))
            continue
        bullets = [("• " + SZ(R._short(b.get("text", "")))) for b in sl.get("bullets", [])[:4] if b.get("text")]
        tx(s, 0.7, 2.5, 7.1, 4.2, bullets, 15, SOFT, gap=True)
        # right-column proof, mirroring the HTML section viz
        rx = 8.1
        if sec == "platform":
            tx(s, rx, 2.4, 4.5, 0.4, "THE WORLD MODEL", 11, ACC, bold=True)
            tx(s, rx, 2.85, 4.6, 4.0, [f"{i:02d}  {n}" for i, (n, _d) in enumerate(K._WORLD_MODEL, 1)], 12, SOFT, gap=True)
            # comment 6 — a client-safe product screenshot, IF one is registered (the internal dashboard is not).
            if _ui_pic(s, R._SHOT_FOR["platform"][0], rx, 5.2, 4.8, 1.55):
                tx(s, rx, 4.85, 4.6, 0.3, R._SHOT_FOR["platform"][1].upper(), 9, ACC, bold=True)
        elif sec == "economics" and (ero.get("curve")):
            tx(s, rx, 2.4, 4.5, 0.4, "MODELLED EROSION", 11, ACC, bold=True)
            rows = [f"{('Y'+str(p.get('year', p.get('year_offset', i)))):>4}   ${int(p.get('musd', p.get('value', 0))):,}M"
                    for i, p in enumerate(ero["curve"][:5])]
            tx(s, rx, 2.85, 4.6, 4, rows, 14, SOFT, gap=True)
        elif sec == "decision":
            # the window-gauge as text: the dated action window + the stakes carried in it
            months = (loe + 24) if (est and loe is not None) else loe
            clabel = "TO LIKELY BIOSIMILAR ENTRY (EST.)" if est else "ACTION WINDOW — TODAY → THE DATED CLIFF"
            if months is not None:
                tx(s, rx, 2.4, 4.6, 1.0, f"{months} mo", 40, ACC, bold=True)
                tx(s, rx, 3.5, 4.6, 0.4, clabel, 10, DIM)
                line = []
                if loe_date:
                    line.append(f"Cliff: {loe_date}")
                if conc and conc * 100 >= 1:                 # only a meaningful, non-artifact share (>=1%)
                    line.append(f"{conc*100:.0f}% of company revenue rides on the window")
                tx(s, rx, 4.1, 4.6, 1.5, line, 13, SOFT, gap=True)
        elif sec == "competitive":
            comps = dossier.get("competitors") or []
            succ = [c for c in comps if c.get("kind") == "successor"][:2]
            riv = [c for c in comps if c.get("kind") == "competitor" and R._is_genuine_rival(c)][:3]
            lines = [f"↳ {SZ(c.get('comp_molecule') or '')[:34]}  ({c.get('phase', '')})" for c in succ]
            lines += [f"• {SZ(c.get('comp_molecule') or '')[:34]}  ({c.get('phase', '')})" for c in riv]
            if lines:
                tx(s, rx, 2.4, 4.5, 0.4, "SUCCESSOR + RIVALS", 11, ACC, bold=True)
                tx(s, rx, 2.85, 4.6, 4, lines, 13, SOFT, gap=True)
        # PROGRAMS — the play's hero metric (the client's own stake) is a HERO stat (large, top of the right column)
        if sec == "programs":
            if sl.get("headline_metric"):
                tx(s, rx, 2.4, 4.6, 1.0, SZ(str(sl["headline_metric"])), 40, ACC, bold=True)
            # comment 7 — the play, running in the live product: a real dashboard screenshot banner.
            tx(s, rx, 3.7, 4.6, 0.3, R._SHOT_FOR["programs"][1].upper(), 9, ACC, bold=True)
            _ui_pic(s, R._SHOT_FOR["programs"][0], rx, 4.05, 4.8, 2.6)
        elif sl.get("headline_metric"):
            tx(s, rx, 5.7, 4.6, 1.2, SZ(str(sl["headline_metric"])), 28, ACC, bold=True)
        src(s, SZ(R._sources(sl.get("bullets", []))))

    # N+1 · BOTTOM LINE --------------------------------------------------------
    if deck.get("bottom_line"):
        s = slide(); eyebrow(s, "The bottom line")
        tx(s, 0.8, 2.2, 11.7, 3.5, SZ(deck["bottom_line"]), 20, INK, serif=True)

    # N+2 · CREDIBILITY — real proof only (cited engagements, else the methodology); never fabricated clients
    head, cards, note = R.credibility_content(deck, dossier)
    s = slide(); eyebrow(s, "Credibility · why this holds up")
    tx(s, 0.7, 0.95, 12, 1.0, head, 26, INK, bold=True, serif=True)
    for i, c in enumerate(cards[:3]):
        left = 0.7 + i * 4.15
        tx(s, left, 2.6, 3.9, 0.5, SZ(c["nm"]), 15, ACC, bold=True)
        tx(s, left, 3.25, 3.9, 2.4, SZ(c["rl"]), 13, SOFT)
    tx(s, 0.7, 6.2, 12, 0.8, note, 11, DIM)

    # N+3 · THE ASK — always emitted, mirroring the HTML renderer (which renders this slide even when
    # closing_ask is empty, using the same fixed working-session title) so both formats ship the SAME slides.
    s = slide(); eyebrow(s, "The conversation · a working session")
    tx(s, 0.8, 1.7, 11.7, 1.3, f"One working session on defending {drug} through its cliff.", 26, INK, bold=True, serif=True)
    if deck.get("closing_ask"):
        tx(s, 0.8, 3.3, 11.7, 2.0, SZ(deck["closing_ask"]), 18, SOFT)
    cred = deck.get("credibility_line") or deck.get("anti_generic_statement")
    if cred:
        tx(s, 0.8, 5.7, 11.7, 1.2, SZ(cred), 12, DIM)

    prs.save(str(out_path))
    return True


if __name__ == "__main__":
    result = json.loads(open(sys.argv[1]).read())
    dossier = json.loads(open(sys.argv[2]).read())
    out = sys.argv[3]
    render_pptx(result, dossier, out, sys.argv[4] if len(sys.argv) > 4 else None,
                sys.argv[5] if len(sys.argv) > 5 else None)
    print("wrote", out)
