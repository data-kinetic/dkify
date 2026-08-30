"""dk_runtime.verify — the shared verification engine for dkify packs.

Distills the two verification disciplines that packs had each reinvented:

  • cited-or-GAP (from the `ci` pack): a gate registry + dispatch + exit-code CLI, plus
    anti-hallucination primitives — `substring_verify` (a CONFIRMED figure must be a literal
    substring of its cited source quote) and `schema_validate`.
  • figures-ledger reconciliation (from the `gtm` pack): a config-derived canonical-facts
    ledger (`facts_ledger_md`) + an output linter (`scan_superseded`, `check_headlines`,
    `check_entity`, `check_family`, `check_placeholders`) that BLOCKs on drift across a
    project's rendered markdown.

Domain-neutral and stdlib-only: a pack supplies its own gates / facts / file set and composes
these helpers. Both `ci` and `gtm` dispatch through `run_gate` / `cli`, so neither keeps a
bespoke engine.

Findings: a gate's check fn returns a list of `Finding`s OR plain strings (a bare string is a
BLOCK — matching the `ci` pack's existing `check_*` contract, so those gates need no rewrite).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

BLOCK, WARN, OK = "BLOCK", "WARN", "OK"


@dataclass(frozen=True)
class Finding:
    level: str            # BLOCK | WARN | OK
    msg: str
    loc: str | None = None   # file / file:line

    def line(self) -> str:
        where = f"{self.loc} — " if self.loc else ""
        sigil = {"BLOCK": "✗ BLOCK", "WARN": "⚠ WARN", "OK": "✓ OK"}.get(self.level, self.level)
        return f"{sigil}  {where}{self.msg}"


def _as_finding(x) -> Finding:
    return x if isinstance(x, Finding) else Finding(BLOCK, str(x))


# ── Gate registry + dispatch + CLI ───────────────────────────────────────────
# `gates` is a {name: [check_fn, ...]} dict; each check_fn(cfg) -> list[Finding | str].
def run_gate(gates: dict[str, list[Callable]], name: str, cfg) -> tuple[bool, list[Finding]]:
    found: list[Finding] = []
    for fn in gates.get(name, []):
        found += [_as_finding(x) for x in (fn(cfg) or [])]
    ok = not any(f.level == BLOCK for f in found)
    return ok, found


def run_all(gates: dict[str, list[Callable]], cfg) -> tuple[bool, dict[str, list[Finding]]]:
    results = {name: run_gate(gates, name, cfg)[1] for name in gates}
    ok = not any(f.level == BLOCK for fs in results.values() for f in fs)
    return ok, results


def cli(gates: dict[str, list[Callable]], argv: Sequence[str], load_cfg: Callable[[], object]) -> int:
    """Shared `validate.py` entrypoint: `--gate <id>` runs one gate, `--all` runs every gate.
    Exit 0 = all pass · 1 = ≥1 BLOCK · 2 = usage."""
    if len(argv) >= 2 and argv[0] == "--gate":
        ok, found = run_gate(gates, argv[1], load_cfg())
        print(f"gate {argv[1]}: {'PASS' if ok else 'FAIL'}")
        for f in found:
            print("  ", f.line())
        return 0 if ok else 1
    if argv and argv[0] == "--all":
        ok, results = run_all(gates, load_cfg())
        for name, found in results.items():
            blocks = sum(1 for f in found if f.level == BLOCK)
            print(f"gate {name}: {'PASS' if not blocks else 'FAIL'}")
            for f in found:
                print("  ", f.line())
        return 0 if ok else 1
    print(f"usage: validate --gate <id> | --all   (gates: {', '.join(gates)})")
    return 2


# ── Cited-or-GAP primitives (anti-hallucination) ─────────────────────────────
def normalize_number(s) -> str:
    """Drop digit-grouping separators (comma or the European space) so a figure can be matched
    inside prose regardless of formatting."""
    return re.sub(r"(?<=\d)[ ,](?=\d)", "", str(s or ""))


def substring_verify(value, quote: str | None) -> bool:
    """True iff `value` (rounded to an int) appears as a literal substring of its cited `quote`
    (separators normalized). The contract behind a CONFIRMED figure: a value not in its quote is
    ATTRIBUTED prose, never CONFIRMED. Mirrors the `ci` pack's market gate."""
    if value is None or not quote:
        return False
    try:
        needle = str(int(round(float(value))))
    except (TypeError, ValueError):
        needle = str(value)
    return needle in normalize_number(quote)


_PY = {"string": str, "number": (int, float), "integer": int, "object": dict,
       "array": list, "boolean": bool, "null": type(None)}


def schema_validate(obj, schema: dict, path: str = "$") -> list[str]:
    """Minimal JSON-schema-lite validator (type/enum/required/properties/items, union types,
    bool-is-not-number). Ported from the ci pack so any pack can validate ledger rows."""
    errs: list[str] = []
    t = schema.get("type")
    if t:
        types = t if isinstance(t, list) else [t]
        pyt = tuple(_PY[x] for x in types if x in _PY)
        if isinstance(obj, bool) and "boolean" not in types and ("number" in types or "integer" in types):
            errs.append(f"{path}: bool is not a {'/'.join(types)}")
        elif pyt and not isinstance(obj, pyt):
            errs.append(f"{path}: expected {t}, got {type(obj).__name__}")
    if "enum" in schema and obj not in schema["enum"]:
        errs.append(f"{path}: {obj!r} not in enum {schema['enum']}")
    if t == "object" and isinstance(obj, dict):
        props = schema.get("properties", {})
        for r in schema.get("required", []):
            if r not in obj:
                errs.append(f"{path}: missing required '{r}'")
        if schema.get("additionalProperties") is False:
            for k in obj:
                if k not in props:
                    errs.append(f"{path}: unexpected property '{k}'")
        for k, sub in props.items():
            if k in obj:
                errs += schema_validate(obj[k], sub, f"{path}.{k}")
    if t == "array" and isinstance(obj, list) and "items" in schema:
        for i, it in enumerate(obj):
            errs += schema_validate(it, schema["items"], f"{path}[{i}]")
    return errs


# ── Money parsing + figures-ledger reconciliation ────────────────────────────
_MONEY = re.compile(r"\$\s?([\d][\d,]*(?:\.\d+)?)\s?([MmKkBb])?")
_SUFFIX = {"k": 1e3, "m": 1e6, "b": 1e9}


def money_value(num: str, suffix: str | None) -> float:
    return float(num.replace(",", "")) * _SUFFIX.get((suffix or "").lower(), 1)


def money_tokens(text: str):
    for m in _MONEY.finditer(text):
        yield m.group(0), money_value(m.group(1), m.group(2))


def near(a: float, b: float, tol_frac: float = 0.005) -> bool:
    return abs(a - b) <= max(1000.0, abs(b) * tol_frac)


def _rel(p: Path, root: Path | None) -> str:
    try:
        return str(p.relative_to(root)) if root else str(p)
    except ValueError:
        return str(p)


def facts_ledger_md(facts: Sequence[dict], *, title: str, intro: str) -> str:
    """Render a canonical figures ledger (one true value per figure) as committed markdown.
    Each fact: {key, label, display, source, runtime} and OPTIONALLY {confidence}. When any fact carries
    a `confidence` tag, a Confidence column (provenance) is added — backward-compatible for packs that don't."""
    has_conf = any("confidence" in f for f in facts)
    head = "| Key | Figure | Value | " + ("Confidence | " if has_conf else "") + "Source | Runtime field |"
    rule = "|---|---|---|" + ("---|" if has_conf else "") + "---|---|"
    lines = [f"# {title}", "", f"> {intro}", "", head, rule]
    for f in facts:
        conf = f"{f.get('confidence','—')} | " if has_conf else ""
        lines.append(f"| `{f['key']}` | {f['label']} | **{f['display']}** | {conf}{f.get('source','—')} | "
                     f"`{f.get('runtime','—')}` |")
    lines.append("")
    return "\n".join(lines)


def scan_superseded(files: Iterable[Path], superseded: Sequence[float], *,
                    allow_ctx: re.Pattern | None = None, root: Path | None = None,
                    level: str = BLOCK, tol: float = 2000) -> list[Finding]:
    """Flag any superseded money figure (e.g. a prior raise/post) that reads as current. Superseded
    values are exact literals, so match within a tight absolute `tol` — a coincidental computed figure
    (e.g. a $5,316,890 scenario ramp ≈ a $5.3M old raise) must not be a false positive."""
    out: list[Finding] = []
    for p in files:
        for i, ln in enumerate(p.read_text().splitlines(), 1):
            if allow_ctx and allow_ctx.search(ln):
                continue
            for raw, val in money_tokens(ln):
                for s in superseded:
                    if abs(val - s) <= tol:
                        out.append(Finding(level, f"superseded figure {raw} (≈${s:,.0f}) reads as current",
                                           f"{_rel(p, root)}:{i}"))
    return out


def check_headlines(files: Iterable[Path], checks: Sequence[tuple], *,
                    exclude_ctx: re.Pattern | None = None, root: Path | None = None) -> list[Finding]:
    """Each check = (compiled_pattern, canonical_value, label). BLOCK when a matched headline
    figure disagrees with the ledger. `exclude_ctx` skips comp/benchmark references."""
    out: list[Finding] = []
    for p in files:
        text = p.read_text()
        for pat, value, label in checks:
            for m in pat.finditer(text):
                if exclude_ctx and exclude_ctx.search(text[max(0, m.start() - 40):m.start()]):
                    continue
                val = money_value(m.group(1), None)
                if not near(val, value):
                    out.append(Finding(BLOCK, f"{label} ${val:,.0f} ≠ canonical ${value:,.0f}", _rel(p, root)))
    return out


def check_entity(path: Path, entity: str, pattern: re.Pattern, *, root: Path | None = None) -> list[Finding]:
    """BLOCK when a raise-context names a non-canonical entity (pattern's group(1) = the named entity)."""
    if not path.exists():
        return []
    m = pattern.search(path.read_text())
    if m and entity.lower() not in m.group(1).lower():
        return [Finding(BLOCK, f"entity '{m.group(1).strip()}' ≠ canonical '{entity}'", _rel(path, root))]
    return []


def check_family(root: Path, family_map: dict[str, str]) -> list[Finding]:
    """BLOCK when a `latest.md` points at the wrong report family (heading mismatch)."""
    out: list[Finding] = []
    for rel_name, want in family_map.items():
        p = root / rel_name
        if p.exists():
            head = next((l for l in p.read_text().splitlines() if l.startswith("# ")), "")
            if not head.startswith(want):
                out.append(Finding(BLOCK, f"latest points at wrong report — head '{head}', expected '{want}'",
                                   _rel(p, root)))
    return out


def check_placeholders(files: Iterable[Path], pattern: re.Pattern, *, root: Path | None = None) -> list[Finding]:
    """WARN on unresolved placeholders ([CONFIRM]/[TODO]/TBD/…)."""
    out: list[Finding] = []
    for p in files:
        for i, ln in enumerate(p.read_text().splitlines(), 1):
            m = pattern.search(ln)
            if m:
                out.append(Finding(WARN, f"unresolved placeholder: {m.group(0)}", f"{_rel(p, root)}:{i}"))
    return out


def summarize(findings: Sequence[Finding]) -> tuple[int, int]:
    """(block_count, warn_count)."""
    return (sum(1 for f in findings if f.level == BLOCK),
            sum(1 for f in findings if f.level == WARN))
