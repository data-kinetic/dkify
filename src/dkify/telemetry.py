"""The telemetry contract family as this build ships it: `dk.telemetry.v1` and the two contracts it binds.

The hub's `schemas/` is the one source; dkify carries a copy of each file under `share/data/` so a command can read
the contract with no hub checkout and no network. A copy is pinned by its sha256 in `CONTRACTS` and verified before it
is parsed: two copies of one contract that disagree are two contracts, and a drifted copy is refused, never read.
The copy is pinned, not resolved: `share/data/` is dkify's own, and nobody's override may rewrite the contract.

`dkify telemetry check` reports where a collector configuration disagrees with that copy: an attribute the collector
must set from its environment and this config never sets (`missing`), an attribute the contract requires at ingest
that a log or trace transform deletes (`dropped`), or a `dk.` attribute the contract does not name (`unknown`). It
composes the document as nodes, so a finding names a line and never a configured value, and a ConfigMap is unwrapped
to the configurations it carries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkify import emit, paths

# contract id -> (file name under share/data/, sha256 of the hub's canonical file). Re-vendoring means re-pinning.
CONTRACTS: dict[str, tuple[str, str]] = {
    "dk.telemetry.v1": (
        "dk.telemetry.v1.yaml",
        "6f1a2f6929cb9e4abf1c6d69eb0416c8017d26c6aae3b464b185957371e580eb",
    ),
    "dk.log.v1": (
        "dk.log.v1.json",
        "8769941152a73da8484acef29a42707807a589afbb5313749e8e9d4f9a41a120",
    ),
    "dk.metrics.v1": (
        "dk.metrics.v1.json",
        "913b4fec9f342ca78f4f010c8dabe668bad55b3e72af32fbd8cfad0703f8436d",
    ),
}


class TelemetryError(Exception):
    """A copy that is not the pinned document, or a contract id this build does not ship."""


def _unknown(contract_id: str) -> str:
    """The message every unknown-id refusal carries: the id, and the ids this build does ship."""
    return f"unknown contract {contract_id!r}: this build ships {', '.join(sorted(CONTRACTS))}"


def vendored_path(contract_id: str = "dk.telemetry.v1") -> Path:
    """Where this build's copy of `contract_id` lives: `share/data/`, as shipped, never overridden."""
    try:
        name, _ = CONTRACTS[contract_id]
    except KeyError:
        raise TelemetryError(_unknown(contract_id)) from None
    return paths.PACKAGE_SHARE / "data" / name


def copy_bytes(contract_id: str = "dk.telemetry.v1") -> bytes:
    """The vendored file's bytes, verified against its pin. Fail closed: a drifted copy is never returned, so no
    caller ever parses a document the pin does not name."""
    raw = vendored_path(contract_id).read_bytes()
    name, pinned = CONTRACTS[contract_id]
    digest = hashlib.sha256(raw).hexdigest()
    if digest != pinned:
        raise TelemetryError(
            f"{name} is sha256 {digest}, not the pinned {pinned}: re-vendor and re-pin it, or refuse the copy"
        )
    return raw


def contract(contract_id: str = "dk.telemetry.v1") -> dict:
    """`contract_id` as the mapping a command reads, parsed from its verified copy: YAML for the telemetry family's
    own file, JSON for the log and metric contracts it binds."""
    raw = copy_bytes(contract_id)
    if CONTRACTS[contract_id][0].endswith(".yaml"):
        import yaml  # lazy: only this contract family's own file is YAML

        doc = yaml.safe_load(raw)
    else:
        doc = json.loads(raw)
    if not isinstance(doc, dict):
        raise TelemetryError(
            f"{CONTRACTS[contract_id][0]} parses as a {type(doc).__name__}, not a mapping: a contract is a document"
        )
    return doc


# ---------------------------------------------------------------------------------------- telemetry check

CONTRACT_ID = "dk.telemetry.v1"
SETS = re.compile(r"""set\(\s*resource\.attributes\[\s*["']([^"']+)["']""")  # an OTTL statement that sets a resource attr
DELETES = re.compile(r"""delete_key\(\s*(?:resource\.)?attributes\s*,\s*["']([^"']+)["']\s*\)""")  # … that deletes one
YAML_SUFFIXES = (".yaml", ".yml")  # a ConfigMap data key naming one of these holds a collector config
SETTING = ("insert", "upsert")  # the actions that set a value; `update`, `delete`, `hash` and `extract` do not add one

_YAML: Any = None  # PyYAML, imported on the first compose: nothing else here needs it


@dataclass(frozen=True, slots=True)
class Finding:
    """One place a collector configuration disagrees with the contract. `path` is how the command names the file, and
    `line` is 1-based in that file; `message` never holds a configured value."""

    rule: str
    attribute: str
    path: str
    line: int
    message: str


@dataclass(frozen=True, slots=True)
class Checked:
    """One file's answer: its findings, and the `data` entries it could not check (a ConfigMap's non-YAML payload)."""

    findings: tuple[Finding, ...]
    skipped: tuple[str, ...]


def _yaml() -> Any:
    """The PyYAML module, imported the first time a document is composed."""
    global _YAML
    if _YAML is None:
        import yaml  # lazy: only a check parses YAML
        _YAML = yaml
    return _YAML


def _pairs(node: Any) -> list[tuple[Any, Any]]:
    """A mapping node's (key, value) pairs; [] for any other node."""
    return list(node.value) if isinstance(node, _yaml().MappingNode) else []


def _items(node: Any) -> list[Any]:
    """A sequence node's children; [] for any other node."""
    return list(node.value) if isinstance(node, _yaml().SequenceNode) else []


def _scalar(node: Any) -> str | None:
    """A scalar node's text; None for a collection, or for a node that is not there."""
    return node.value if isinstance(node, _yaml().ScalarNode) else None


def _line(node: Any) -> int:
    """The 1-based line a node starts on."""
    return int(node.start_mark.line) + 1


def _fields(node: Any) -> dict[str, Any]:
    """A mapping node's children by key text: a key that is not a scalar names nothing we read."""
    return {name: value for key, value in _pairs(node) if (name := _scalar(key)) is not None}


def _why(exc: Exception) -> str:
    """A YAML error's first line: the rest is the position, and a finding's line already names that."""
    return str(exc).splitlines()[0] if str(exc) else type(exc).__name__


def _matches(node: Any, pattern: re.Pattern[str]) -> list[tuple[str, int]]:
    """(attribute, 1-based line) for each `pattern` match in a statement's text, or in the `statements` of each
    `{context, statements}` block, at any depth. A block scalar's text starts on the line after its `|`/`>` indicator,
    so its first row is one line lower than the node's own mark; a quoted or plain scalar's text sits on the mark."""
    text = _scalar(node)
    if text is not None:
        base = _line(node) + (1 if node.style in ("|", ">") else 0)
        return [(name, base + offset) for offset, row in enumerate(text.splitlines()) for name in pattern.findall(row)]
    found: list[tuple[str, int]] = []
    for item in _items(node):
        found += _matches(item, pattern)
    if not _items(node):
        block = _fields(node).get("statements")
        if block is not None:
            found += _matches(block, pattern)
    return found


def _statements(node: Any) -> list[tuple[str, int]]:
    """What a `*_statements` value sets: each `set(resource.attributes["<name>"], …)` in its text. Any name counts, not
    only a `dk.` one: the contract also requires standard attributes."""
    return _matches(node, SETS)


def _deletes(node: Any) -> list[tuple[str, int]]:
    """What a `*_statements` value deletes: each `delete_key(attributes, "<name>")` in its text."""
    return _matches(node, DELETES)


def _actions(node: Any) -> list[tuple[str, int]]:
    """(attribute, 1-based line) for each `attributes[]`/`actions[]` entry that sets a value. A missing `action` is the
    collector's own default, `upsert`."""
    found: list[tuple[str, int]] = []
    for entry in _items(node):
        fields = _fields(entry)
        key = fields.get("key")
        name = _scalar(key)
        if name is None:
            continue
        action = _scalar(fields.get("action"))
        if (action or "upsert").strip().lower() in SETTING:
            found.append((name, _line(key)))
    return found


def _resource_attributes(node: Any) -> tuple[list[tuple[str, int]], list[tuple[str, int]], int]:
    """(attribute, 1-based line) for every resource attribute a collector config sets, the same for each attribute a
    log or trace transform deletes, and the 1-based line of its `processors` key (1 when it has none: a finding still
    needs a line). A processor's type is the name before its `/`, so `resource/dk_contract` is the `resource`
    processor; a metric transform's deletes are expected, so they are not collected."""
    pair = next(((key, body) for key, body in _pairs(node) if _scalar(key) == "processors"), None)
    if pair is None:
        return [], [], 1
    at, processors = pair
    found: list[tuple[str, int]] = []
    deleted: list[tuple[str, int]] = []
    for key, body in _pairs(processors):
        kind = (_scalar(key) or "").split("/", 1)[0]
        fields = _fields(body)
        if kind == "resource":
            found += _actions(fields.get("attributes"))
        elif kind == "attributes":
            found += _actions(fields.get("actions"))
        elif kind == "transform":
            for name, value in _pairs(body):
                field = (_scalar(name) or "").split("/", 1)[0]
                if field.endswith("_statements"):
                    found += _statements(value)
                if field in ("log_statements", "trace_statements"):
                    deleted += _deletes(value)
    return found, deleted, _line(at)


def _unknown_message(name: str, known: set[str]) -> str:
    """The finding's sentence: the attribute the contract does not name, and the nearest name it does."""
    import difflib  # lazy: only an unknown attribute searches for one

    near = difflib.get_close_matches(name, sorted(known), n=1, cutoff=0.6)
    return f"{name} is not in {CONTRACT_ID}" + (f" (did you mean {near[0]}?)" if near else "")


def _findings(node: Any, offset: int, required: list[str], dropped_required: set[str], known: set[str], path: str,
              fixed_line: int | None = None) -> list[Finding]:
    """The findings for one collector config, its lines shifted by `offset`: a ConfigMap's `data` content starts lower
    in the file than the line its own document counts. `fixed_line` overrides the shift for a value that is not a
    literal block: its text sits on the document value's own line, so no inner line is added."""
    attributes, deleted, processors = _resource_attributes(node)
    present = {name for name, _ in attributes}

    def at(line: int) -> int:
        return fixed_line if fixed_line is not None else line + offset

    found = [
        Finding("missing", name, path, at(processors),
                f"{name} is required by {CONTRACT_ID} and this config never sets it")
        for name in required if name not in present
    ]
    dropped: dict[str, int] = {}
    for name, line in deleted:
        if name in dropped_required:
            dropped.setdefault(name, at(line))  # the first place it is deleted is the one to point at
    found += [
        Finding("dropped", name, path, line,
                f"{name} is required at ingest by {CONTRACT_ID} and this config deletes it")
        for name, line in dropped.items()
    ]
    unknown: dict[str, int] = {}
    for name, line in attributes:
        if name.startswith("dk.") and name not in known:
            unknown.setdefault(name, at(line))  # the first place it is set is the one to point at
    found += [Finding("unknown", name, path, line, _unknown_message(name, known)) for name, line in unknown.items()]
    return found


def check(raw: bytes, path: str, required: list[str], dropped_required: set[str], known: set[str]) -> Checked:
    """One file's answer, for `path` as a finding names it. A document with `kind: ConfigMap` is unwrapped: each `data`
    entry whose key names a YAML file holds a collector config, and a key that does not (`config.alloy`) is reported as
    skipped, never parsed as one. Raises `TelemetryError` when the bytes are not a YAML mapping: a config the platform
    cannot read is a precondition failure, not a clean result."""
    yaml = _yaml()
    try:
        root = yaml.compose(raw)
    except yaml.YAMLError as exc:
        raise TelemetryError(f"{path} is not YAML: {_why(exc)}") from None
    fields = _fields(root)
    if (_scalar(fields.get("kind")) or "") == "ConfigMap":
        findings: list[Finding] = []
        skipped: list[str] = []
        for key, value in _pairs(fields.get("data")):
            name = _scalar(key) or ""
            if not name.lower().endswith(YAML_SUFFIXES):
                skipped.append(f"{path}: data.{name} is not YAML, nothing to check")
                continue
            text = _scalar(value)
            if text is None:
                raise TelemetryError(f"{path}: data.{name} is not text: a ConfigMap holds its config as a string")
            try:
                inner = yaml.compose(text)
            except yaml.YAMLError as exc:
                raise TelemetryError(f"{path}: data.{name} is not YAML: {_why(exc)}") from None
            # a block scalar's content starts on the line after its `|`/`>` indicator, which is the node's own mark;
            # any other scalar's text sits on the document value's own line, so its inner lines never shift past the file
            if value.style in ("|", ">"):
                findings += _findings(inner, _line(value), required, dropped_required, known, path)
            else:
                findings += _findings(inner, 0, required, dropped_required, known, path, fixed_line=_line(value))
        return Checked(tuple(findings), tuple(skipped))
    if not isinstance(root, yaml.MappingNode):
        raise TelemetryError(f"{path} is not a YAML mapping: a collector config is one")
    return Checked(tuple(_findings(root, 0, required, dropped_required, known, path)), ())


def targets(given: list[str], doc: dict, project: Path | None) -> list[Path]:
    """Every file to check: each PATH (a directory searched recursively for `*.yaml`/`*.yml`), or the artifacts the
    contract's `generated` section names in `project` when none is given. Raises `TelemetryError` for an argument that
    names nothing readable: a path this command cannot open is a precondition failure."""
    if given:
        files: list[Path] = []
        for argument in given:
            path = Path(argument)
            if path.is_dir():
                files += sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in YAML_SUFFIXES)
            elif path.is_file():
                files.append(path)
            else:
                raise TelemetryError(f"no such collector config: {argument}")
        return files
    if project is None:
        raise TelemetryError(f"no dkify project here: name a collector config, or run this where {CONTRACT_ID}'s "
                             "generated ConfigMaps live")
    paths_ = [project / str(entry["path"]) for entry in doc.get("generated") or []]
    missing = [str(path) for path in paths_ if not path.is_file()]
    if missing:
        raise TelemetryError(f"no generated ConfigMap: {', '.join(missing)}")
    return paths_


def label(path: Path, project: Path | None) -> str:
    """`path` as a finding names it: repository-relative inside the project, else as it was given."""
    try:
        return str(path.resolve().relative_to(project.resolve())) if project else str(path)
    except (ValueError, OSError):
        return str(path)


def cmd_check(args: argparse.Namespace) -> int:
    """A collector configuration against the shipped contract: one `missing` finding per attribute the collector must
    set from its environment and this config never sets, one `dropped` per attribute the contract requires at ingest
    that a log or trace transform deletes, one `unknown` per `dk.` attribute the contract does not name. Exit 2 on any
    finding, or on a path that cannot be read or parsed: a config the platform cannot satisfy is a precondition
    failure."""
    project = paths.find_project()
    try:
        doc = contract()
        attributes = doc["resource_attributes"]
        collector = doc.get("collector") or {}
        required = [str(entry["attribute"]) for entry in collector.get("resource_attributes_from_env") or []]
        dropped_required = {str(name) for name in collector.get("required_at_ingest") or []}
        known = {str(entry["name"]) for entry in attributes}
        files = targets(args.paths, doc, project)
    except (TelemetryError, KeyError, TypeError, AttributeError) as exc:  # a contract or a flag we cannot read
        emit.event("error", str(exc), log=False)
        return 2
    findings: list[Finding] = []
    for path in files:
        name = label(path, project)
        try:
            checked = check(path.read_bytes(), name, required, dropped_required, known)
        except OSError as exc:
            emit.event("error", f"cannot read {name}: {exc.strerror or exc}", log=False)
            return 2
        except TelemetryError as exc:
            emit.event("error", str(exc), log=False)
            return 2
        for note in checked.skipped:
            emit.event("telemetry.skip", note, log=False)
        findings += checked.findings
    findings.sort(key=lambda finding: (finding.path, finding.line, finding.attribute))
    for finding in findings:
        emit.event("telemetry.finding", f"{finding.rule:<7} {finding.path}:{finding.line}: {finding.message}",
                   rule=finding.rule, attribute=finding.attribute, path=finding.path, line=finding.line, log=False)
    payload = {
        "command": "telemetry",
        "check": {
            "files": len(files),
            "findings": len(findings),
            "contract": {"id": str(doc.get("contract") or doc.get("id") or CONTRACT_ID),
                         "version": doc.get("version", 1)},
        },
        "findings": [{"rule": finding.rule, "attribute": finding.attribute, "path": finding.path, "line": finding.line}
                     for finding in findings],
    }
    summary = (f"telemetry check: {len(findings)} finding(s) in {len(files)} file(s)" if findings
               else f"telemetry check: {len(files)} file(s) satisfy {CONTRACT_ID}")
    emit.result(payload, summary)
    return 2 if findings else 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("telemetry", help=f"the telemetry contract: the {CONTRACT_ID} copies this build ships and a "
                                        "collector config checked against it")
    tsub = p.add_subparsers(dest="telemetry_action", metavar="<action>", required=True)
    c = tsub.add_parser("check", help=f"a collector config against {CONTRACT_ID}: each missing or unknown resource "
                                      "attribute")
    c.add_argument("paths", nargs="*", metavar="PATH",
                   help="a collector YAML file, or a directory searched for *.yaml/*.yml (default: this project's "
                        "generated ConfigMaps)")
    c.set_defaults(fn=cmd_check)
