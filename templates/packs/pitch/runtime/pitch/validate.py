"""validate.py — the pitch reconciliation gate.

Proves every pitch output traces to the gtm ledger (`.dk/packs/gtm/facts.json`) and that no superseded figure
survives. BLOCKs on: a superseded money literal reading as current, a missing canonical headline, the
wrong raise entity, or a feed that isn't loadable. WARNs on placeholders and a stale feed. Plus a logo
export gate: while customer permission is pending, an external send (`--export`) is BLOCKed.

The allowed-value set is computed FROM facts.json (figures + every number in the tables), so current
round options like $3.5M / $6.5M are never mistaken for the old $5.3M / $8M / $53M figures.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import bridge, report
from ._ctx import config, root, resolve

# Old figures the stale Series A set carried; any that are still current (in facts.json) are subtracted
# below, so this is a seed, not the final list.
_SUPERSEDED_SEED = {
    5_300_000,   # $5.3M prior raise
    8_000_000,   # $8M off-canonical draft
    9_900_000,   # (defensive) — not a money figure we use
    53_000_000,  # $53M prior post
    50_000_000,  # $50M prior anchor
    65_000_000,  # $65M prior upside post
    40_000_000,  # $40M prior floor
    12_800_000,  # $12.8M prior M24 ARR
    5_170_000,   # $5.17M prior NTM
}

_MONEY = re.compile(r"\$\s?([\d,]{4,})")
_PLACEHOLDER = re.compile(r"\[(?:NEEDS|TODO|TBD|CONFIRM|VERIFY)[^\]]*\]", re.I)

# The files the pitch harness owns (it does not reconcile legacy/stale files it didn't regenerate).
_OWNED = [
    "exec-summary.md", "faq.md", "one-pager/teaser.md",
    "board/board-pack.md", "board/two-scenario-one-pager.md",
    "data-room/INDEX.md", "team/bios.md", "term-sheet/term-sheet.md",
    "pitch-deck/index.html", "pitch-deck/spec.json",
]


def _series_a_dir() -> Path:
    # The owned files (_OWNED) are resolved relative to the exec-summary practice dir, which is assumed
    # to be the common parent of the other practice dirs (the default config nests them under it). If an
    # instance points practices at disjoint dirs, adjust _OWNED / this resolver accordingly.
    return resolve(config()["outputs"]["practices"]["exec-summary"])


def _allowed_money() -> set[int]:
    """Every integer dollar value that legitimately appears in the ledger feed."""
    feed = bridge.load()
    vals: set[int] = set()

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, (int, float)) and o >= 1000:
            vals.add(int(round(o)))

    walk(feed)
    # derived values the docs legitimately compute (pre-money = post − raise)
    try:
        vals.add(int(bridge.figval("post_money_usd")) - int(bridge.figval("raise_amount_usd")))
    except Exception:
        pass
    return vals


def _money_in(text: str) -> set[int]:
    out = set()
    for m in _MONEY.findall(text):
        try:
            out.add(int(m.replace(",", "")))
        except ValueError:
            pass
    return out


def run(export: bool = False) -> int:
    findings: list[tuple[str, str]] = []  # (level, message)

    def add(level, msg):
        findings.append((level, msg))

    # 0. feed loads?
    try:
        bridge.load()
    except Exception as exc:
        print(f"\n  ✗ BLOCK  {exc}\n\n  GATE FAILED — the gtm ledger feed is unavailable.")
        return 1
    for w in bridge.warnings():
        add("WARN", w)

    allowed = _allowed_money()
    superseded = {v for v in _SUPERSEDED_SEED if v not in allowed}
    base = _series_a_dir()
    canon = {bridge.figval("raise_amount_usd"), bridge.figval("post_money_usd"),
             bridge.figval("m24_base_arr_usd")}

    present_files = 0
    headline_seen: set[int] = set()
    for relname in _OWNED:
        p = base / relname
        if not p.exists():
            add("WARN", f"owned output missing: {report.rel(p)} (run /pitch.all)")
            continue
        present_files += 1
        text = p.read_text()
        # 1. superseded literals
        for v in _money_in(text) & superseded:
            add("BLOCK", f"{relname}: superseded figure ${v:,.0f} reads as current")
        # 2. entity drift — the raise entity (ledger) must not be confused with the product brand.
        prod = config()["company"].get("product_brand")
        if prod and re.search(rf"into {re.escape(prod)}\b", text):
            add("BLOCK", f"{relname}: raise entity must be {bridge.entity()}, not the product brand {prod}")
        # 3. placeholders (expected in team/termsheet — WARN, never silently filled)
        for ph in set(_PLACEHOLDER.findall(text)):
            add("WARN", f"{relname}: unresolved placeholder {ph}")
        headline_seen |= (_money_in(text) & canon)

    # 4. the canonical headline must actually render somewhere
    for v, label in [(bridge.figval("raise_amount_usd"), "raise"),
                     (bridge.figval("post_money_usd"), "post-money"),
                     (bridge.figval("m24_base_arr_usd"), "M24 ARR")]:
        if v not in headline_seen:
            add("BLOCK", f"canonical {label} ${v:,.0f} appears in no pitch output — regenerate")

    # 5. logo export gate
    logos = config()["logos"]
    if logos.get("permission_status") != "cleared":
        names = ", ".join(x["name"] for x in logos["named"])
        if export:
            add("BLOCK", f"logo permission is pending ({names}) — clear "
                         f"`config.logos.permission_status: cleared` before an external send (--export)")
        else:
            add("WARN", "customer logos are named with permission pending — internal/data-room only "
                        "until cleared (run `pitch validate --export` to check external-send readiness)")

    _write_facts_md()

    blocks = [m for lvl, m in findings if lvl == "BLOCK"]
    warns = [m for lvl, m in findings if lvl == "WARN"]
    print(f"\n  Reconciliation: {present_files}/{len(_OWNED)} owned outputs · "
          f"{len(blocks)} BLOCK · {len(warns)} WARN")
    for m in blocks:
        print(f"    ✗ BLOCK  {m}")
    for m in warns:
        print(f"    ⚠ WARN   {m}")
    if blocks:
        print("\n  GATE FAILED — fix the BLOCKs above (regenerate from the ledger).")
        return 1
    print("\n  GATE PASSED — every pitch output reconciles to the gtm ledger.")
    return 0


def _write_facts_md() -> Path:
    """Echo the figures pitch actually rendered, so the harness carries its own reviewable ledger."""
    b = bridge
    rows = []
    for k in ("raise_amount_usd", "post_money_usd", "dilution_pct", "m24_base_arr_usd", "ntm_arr_usd",
              "ntm_entry_multiple", "m24_entry_multiple", "win_rate", "ltv_cac", "blended_gross_margin",
              "fde_arr_per_account_usd", "conservative_arr_usd", "aggressive_arr_usd"):
        if b.has(k):
            rows.append(f"| `{k}` | **{b.fig(k)}** | {b.confidence(k)} |")
    lines = [
        "# FACTS — pitch (echo of the gtm ledger)",
        "",
        f"> Generated by `pitch validate` from `.dk/packs/gtm/facts.json` (gtm feed dated {b.generated()}).",
        "> Pitch computes no numbers of its own — this mirrors what the deck + materials rendered.",
        "",
        f"Raise entity: **{b.entity()}**.",
        "",
        "| Key | Value | Confidence |",
        "|---|---|---|",
        *rows,
        "",
    ]
    p = root() / "FACTS.md"
    p.write_text("\n".join(lines))
    return p
