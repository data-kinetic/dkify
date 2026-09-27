"""`dk.findings.v1` — the one shape a finding has, whoever computed it. [TESTE]

dk-analyze reports findings in its result file's `payload.findings`. An external analyser
(Jev/TypeSafe, later) writes the same items as a document at
`.dk/specs/<feature>/findings/<tool>.json`. `loop_until: no_high` reads both and NEVER
passes on an absent or malformed report — that silent pass is what DK-OS item 20 found.

Validation is hand-rolled on purpose: dkify has no runtime `jsonschema` (see
`dkify/schemas/__init__.py`). `ITEM_SCHEMA`/`DOCUMENT_SCHEMA` are exported as
`schemas/dk.findings.v1.json` so producers can validate with their own tooling, and
`tests/test_schemas.py` pins that the schema and this reader agree, case by case. They
differ in exactly two places, both deliberate:

  * ids unique within a list — JSON Schema cannot state uniqueness of one key across array
    objects, so the schema's `id` description says it and this reader enforces it;
  * severity case (D13) — producers MUST emit lowercase (the schema's enum), but this reader
    lowercases what it gets, so a sloppy `HIGH` still blocks instead of being discarded.
    Case is the only normalisation: a padded `" high"` is rejected by both.

`location: null` is rejected by both: the key is optional, so omit it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

SCHEMA_ID = "dk.findings.v1"
SEVERITIES = ("critical", "high", "medium", "low", "info")
BLOCKING = frozenset({"critical", "high"})
FINDINGS_DIR = "findings"

ITEM_SCHEMA = {
    "type": "object",
    "required": ["id", "severity"],
    "properties": {
        "id": {
            "type": "string", "minLength": 1, "pattern": r"\S",
            "description": "Ids are unique within one findings list or document (the reader rejects a "
                           "repeated id; JSON Schema cannot enforce it). Keep the same id for "
                           "the same issue across runs.",
        },
        "severity": {
            "enum": list(SEVERITIES),
            "description": "Producers MUST emit lowercase. critical and high block "
                           "`loop_until: no_high`; nothing approves.",
        },
        "title": {"type": "string"},
        "location": {
            "type": "object",
            "required": ["path"],
            "properties": {
                "path": {"type": "string", "minLength": 1},
                "line": {"type": "integer", "minimum": 1},
            },
            "additionalProperties": False,
        },
        "source": {"type": "string", "minLength": 1, "pattern": r"\S"},
    },
    # Tools attach their own keys (a rule id, a fix hint); the reader ignores them.
    "additionalProperties": True,
}

DOCUMENT_SCHEMA = {
    "description": (
        "One external analyser's findings for a feature, written to "
        ".dk/specs/<feature>/findings/<tool>.json and merged by the dkify harness into "
        "dk-analyze's `loop_until: no_high` check. Findings may BLOCK progress but never "
        "APPROVE it: a critical or high item holds the loop, while an empty or all-low "
        "document is never an approval, never skips or replaces dk-analyze's own "
        "payload.findings report, and never skips or replaces any review or approval step. "
        "Producers MUST emit lowercase severities."
    ),
    "type": "object",
    "required": ["schema", "source", "findings"],
    "properties": {
        "schema": {"const": SCHEMA_ID},
        "source": {"type": "string", "minLength": 1, "pattern": r"\S"},
        "findings": {"type": "array", "items": ITEM_SCHEMA},
    },
    "additionalProperties": False,
}


class FindingsError(ValueError):
    """A findings list or document that does not match `dk.findings.v1`."""


def parse_findings(value: object, *, where: str, source: str | None = None) -> list[dict]:
    """Validated, severity-normalised copies of `value`'s items, or `FindingsError`."""
    if not isinstance(value, list):
        raise FindingsError(f"{where} must be a list, got {type(value).__name__}")
    out: list[dict] = []
    seen: set[str] = set()
    for i, item in enumerate(value):
        at = f"{where}[{i}]"
        if not isinstance(item, dict):
            raise FindingsError(f"{at} must be an object")
        ident = item.get("id")
        if not isinstance(ident, str) or not ident.strip():
            raise FindingsError(f"{at}.id must be a non-empty string")
        if ident in seen:
            raise FindingsError(f"{at}.id {ident!r} is repeated")
        seen.add(ident)
        severity = item.get("severity")
        if not isinstance(severity, str) or severity.lower() not in SEVERITIES:
            raise FindingsError(f"{at}.severity must be one of {', '.join(SEVERITIES)}; got {severity!r}")
        if "title" in item and not isinstance(item["title"], str):
            raise FindingsError(f"{at}.title must be a string")
        if "source" in item and (not isinstance(item["source"], str) or not item["source"].strip()):
            raise FindingsError(f"{at}.source must be a non-empty string")
        if "location" in item:
            location = item["location"]
            if (not isinstance(location, dict) or not isinstance(location.get("path"), str)
                    or not location["path"] or set(location) - {"path", "line"}):
                raise FindingsError(f"{at}.location must be {{path, line?}} with a non-empty path")
            if "line" in location:
                line = location["line"]
                # JSON has one number type: `1.0` IS the integer 1 to a JSON Schema
                # validator, so it is to this reader too. `true` is not a number.
                if (type(line) is float and line.is_integer()):
                    line = int(line)
                if type(line) is not int or line < 1:
                    raise FindingsError(f"{at}.location.line must be an integer >= 1")
                item = {**item, "location": {**location, "line": line}}
        # `_file` is the harness's own provenance mark for external documents; a producer
        # cannot set it.
        finding = {k: v for k, v in item.items() if k != "_file"}
        finding["severity"] = severity.lower()
        if source and "source" not in item:
            finding["source"] = source
        out.append(finding)
    return out


def load_external_findings(root: Path, feature: str | None) -> list[dict]:
    """Every `.dk/specs/<feature>/findings/*.json` document, validated, in name order."""
    if not feature:
        return []
    root = Path(root)
    out: list[dict] = []
    for path in sorted((root / ".dk" / "specs" / feature / FINDINGS_DIR).glob("*.json")):
        rel = path.relative_to(root).as_posix()
        try:
            doc = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise FindingsError(f"{rel}: not readable JSON ({exc})") from exc
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA_ID:
            raise FindingsError(f"{rel}: schema must be {SCHEMA_ID!r}")
        source = doc.get("source")
        if not isinstance(source, str) or not source.strip():
            raise FindingsError(f"{rel}: source must be a non-empty string")
        extra = set(doc) - {"schema", "source", "findings"}
        if extra:
            raise FindingsError(f"{rel}: unexpected keys {sorted(extra)}")
        items = parse_findings(doc.get("findings"), where=f"{rel}: findings", source=source)
        out.extend({**item, "_file": rel} for item in items)
    return out


@dataclass(frozen=True)
class LoopVerdict:
    met: bool
    reason: str
    findings: tuple[dict, ...] = ()


_MISSING = (
    "dk-analyze reported no payload.findings, so `loop_until: no_high` cannot be evaluated "
    "and does not pass. The result must carry a dk.findings.v1 list — [] when there are no "
    "findings. If .dk/overrides/commands/dk-analyze.md is locally modified, add "
    "the installed command's 'Findings report' section. Move the override aside, then run "
    "`dkify commands show dk-analyze` to inspect the installed body; keep it aside to use "
    "the installed command."
)


#: Said in the dk-analyze template and in any blocked reason an external item is part of.
IN_FORCE = ("An external findings document stays in force until its tool rewrites it or you "
            "delete `.dk/specs/<feature>/findings/<tool>.json`.")


def _name(finding: dict) -> str:
    """`TS9 (critical, jev: .dk/specs/<f>/findings/jev.json)` / `A1 (high, dk-analyze)`."""
    origin = finding.get("source") or "unknown source"
    if "_file" in finding:
        origin = f"{origin}: {finding['_file']}"
    return f"{finding['id']} ({finding['severity']}, {origin})"


def evaluate_no_high(payload: object, *, root: Path, feature: str | None) -> LoopVerdict:
    """Met iff a well-formed report exists and nothing in it, or in an external document,
    is critical or high."""
    if not isinstance(payload, dict) or "findings" not in payload:
        return LoopVerdict(False, _MISSING)
    try:
        findings = parse_findings(payload["findings"], where="payload.findings", source="dk-analyze")
        findings += load_external_findings(root, feature)
    except FindingsError as exc:
        return LoopVerdict(False, f"malformed findings, so `loop_until: no_high` does not pass: {exc}")
    blocking = [f for f in findings if f["severity"] in BLOCKING]
    if blocking:
        named = ", ".join(_name(f) for f in blocking[:5])
        more = f" and {len(blocking) - 5} more" if len(blocking) > 5 else ""
        reason = f"{len(blocking)} critical/high finding(s) remain: {named}{more}"
        if any("_file" in f for f in blocking):
            reason += f". {IN_FORCE}"
        return LoopVerdict(False, reason, tuple(findings))
    return LoopVerdict(True, f"no critical/high findings ({len(findings)} lower-severity)",
                       tuple(findings))
