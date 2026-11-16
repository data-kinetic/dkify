"""Installed plugin step kinds: what is installed, what a step may pass, and what a result must be.

A plugin declares the step kinds a workflow may name in its own `plugin.yaml`:

    steps:
      - kind: reconcile
        description: Reconcile one account for one period.
        inputs: schemas/reconcile.input.json    # a JSON Schema file inside the plugin root
        outputs: schemas/reconcile.output.json
        entry: dk-plugin-qbo-reconcile          # optional; `runtime.entry` when absent

A workflow step names one as `<plugin>.<kind>`. The index reads `.dk/dkify.lock` and the
content-addressed cache only: `plan` never fetches, and a plugin whose tree this machine does not
hold is a refusal, not a network call.

The schema subset is closed — `type`, `required`, `properties`, `additionalProperties`, `items`,
`enum`, `pattern` — and any other keyword is refused when the plugin's kinds are loaded, so a
plugin never believes a schema is enforced when it is not. dkify core ships no kind of its own
(FR-011): every kind in the index names a plugin.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from dkify import gitsrc, lock, validate

PLUGIN_FILE = validate.PLUGIN_FILE
STEP_KEYS = frozenset({"kind", "description", "inputs", "outputs", "entry"})
KEYWORDS = frozenset({"type", "required", "properties", "additionalProperties", "items",
                      "enum", "pattern"})
TYPES = frozenset({"object", "array", "string", "number", "integer", "boolean", "null"})
INPUT_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class StepKindError(ValueError):
    """Kinds that cannot be indexed or addressed, with every problem found."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True, slots=True)
class Kind:
    """One declared step kind: its address, its schemas and the console script that runs it."""

    name: str  # "<plugin>.<kind>"
    plugin: str
    kind: str
    description: str
    inputs: dict
    outputs: dict
    entry: str


@dataclass(frozen=True, slots=True)
class Index:
    """What is installed: the kinds, the plugins that could be read, and every problem found."""

    kinds: dict[str, Kind]
    plugins: frozenset[str]
    problems: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a kind's runtime did. `reason` is None when the result matched its schema."""

    state: str  # "ran" | "failed"
    exit: int
    reason: str | None = None
    detail: str = ""


def _where(path: str) -> str:
    return json.dumps(path) if path else "the value"


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def schema_problems(schema: object, where: str) -> list[str]:
    """A schema this validator can enforce, or every keyword (or shape) it cannot."""
    if not isinstance(schema, dict):
        return [f"{where}: a schema must be a JSON object"]
    problems = [f"{where}: unsupported keyword {json.dumps(key)}"
                for key in sorted(set(schema) - KEYWORDS)]
    declared = schema.get("type")
    names = declared if isinstance(declared, list) else [declared]
    if declared is not None and not all(isinstance(n, str) and n in TYPES for n in names):
        problems.append(f"{where}: type must be one of {', '.join(sorted(TYPES))}")
    required = schema.get("required")
    if "required" in schema and not (isinstance(required, list)
                                     and all(isinstance(k, str) for k in required)):
        problems.append(f"{where}: required must be a list of names")
    properties = schema.get("properties")
    if properties is not None and not isinstance(properties, dict):
        problems.append(f"{where}: properties must be a mapping")
    elif isinstance(properties, dict):
        for name, child in properties.items():
            problems += schema_problems(child, f"{where}.{name}")
    additional = schema.get("additionalProperties")
    if isinstance(additional, dict):
        problems += schema_problems(additional, f"{where}.additionalProperties")
    elif additional is not None and not isinstance(additional, bool):
        problems.append(f"{where}: additionalProperties must be true, false or a schema")
    if "items" in schema:
        problems += schema_problems(schema["items"], f"{where}[]")
    if "enum" in schema and not isinstance(schema["enum"], list):
        problems.append(f"{where}: enum must be a list")
    if "pattern" in schema:
        pattern = schema["pattern"]
        if not isinstance(pattern, str):
            problems.append(f"{where}: pattern must be a string")
        else:
            try:
                re.compile(pattern)
            except re.error:
                problems.append(f"{where}: pattern is not a regular expression")
    return problems


def _type_ok(name: str, value: object) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    return value is None


def validate_value(schema: object, value: object, *, subject: str = "the schema",
                   path: str = "") -> list[str]:
    """Every way `value` breaks `schema`, each message naming `subject` (a kind's address)."""
    if not isinstance(schema, dict):
        return [f"{subject}: its schema is not a JSON object"]
    problems: list[str] = []
    declared = schema.get("type")
    wanted = declared if isinstance(declared, list) else [declared] if declared is not None else []
    wanted = [name for name in wanted if isinstance(name, str)]
    if wanted and not any(_type_ok(name, value) for name in wanted):
        # a shape mismatch misnames every later check
        return [f"{_where(path)} must be {' or '.join(wanted)}"]
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{_where(path)} must be one of {json.dumps(schema['enum'])}")
    pattern = schema.get("pattern")
    if isinstance(pattern, str) and isinstance(value, str) and not re.search(pattern, value):
        problems.append(f"{_where(path)} must match {json.dumps(pattern)}")
    if isinstance(value, dict):
        declared_required = schema.get("required")
        declared_required = declared_required if isinstance(declared_required, list) else []
        problems += [f"{subject} requires {json.dumps(key)}"
                     for key in declared_required if key not in value]
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        for key, child in properties.items():
            if key in value:
                problems += validate_value(child, value[key], subject=subject,
                                           path=_join(path, key))
        additional = schema.get("additionalProperties", True)
        for key in value:
            if key in properties:
                continue
            if additional is False:
                problems.append(f"{_where(_join(path, key))} is not declared by {subject}")
            elif isinstance(additional, dict):
                problems += validate_value(additional, value[key], subject=subject,
                                           path=_join(path, key))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            problems += validate_value(schema["items"], item, subject=subject,
                                       path=f"{path}[{index}]" if path else f"[{index}]")
    return problems


def parse_inputs(pairs: list[str]) -> tuple[dict[str, str], list[str]]:
    """`NAME=VALUE` entries as one mapping, plus every entry that is not one or repeats a name."""
    mapping: dict[str, str] = {}
    problems: list[str] = []
    for pair in pairs:
        name, separator, value = pair.partition("=")
        if not separator or not INPUT_NAME.match(name):
            problems.append(f"input {json.dumps(pair)} must be NAME=VALUE")
        elif name in mapping:
            problems.append(f"input {name} is given twice")
        else:
            mapping[name] = value
    return mapping, problems


def inputs_for(kind: Kind, pairs: list[str]) -> tuple[dict[str, str] | None, list[str]]:
    """The mapping a step's `inputs` claim, or why the kind's input schema refuses them."""
    mapping, problems = parse_inputs(pairs)
    if problems:
        return None, problems
    problems = validate_value(kind.inputs, mapping, subject=kind.name)
    return (mapping if not problems else None), problems


def outcome(kind: Kind, code: int, stdout: str) -> Outcome:
    """What the kind's exit and last stdout line prove: a result matching its schema, or not."""
    if code != 0:
        return Outcome("failed", code, "output", f"{kind.name} exited {code}")
    lines = [line for line in stdout.splitlines() if line.strip()]
    if not lines:
        return Outcome("failed", 0, "output", f"{kind.name} printed no result")
    try:
        result = json.loads(lines[-1])
    except ValueError:
        return Outcome("failed", 0, "output",
                       f"{kind.name} printed no JSON object as its last line")
    if not isinstance(result, dict):
        return Outcome("failed", 0, "output",
                       f"{kind.name} printed a {type(result).__name__}, not a result object")
    problems = validate_value(kind.outputs, result, subject=kind.name)
    if problems:
        return Outcome("failed", 0, "output", "; ".join(problems))
    return Outcome("ran", 0)


def _schema_file(root: Path, rel: object, where: str) -> tuple[dict | None, list[str]]:
    if not isinstance(rel, str) or not rel.strip():
        return None, [f"{where}: must name a JSON Schema file inside the plugin"]
    path = root / rel
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        return None, [f"{where}: {rel!r} must name a file inside the plugin"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None, [f"{where}: {rel!r} is not valid JSON"]
    problems = schema_problems(doc, f"{where} ({rel})")
    return (doc if not problems else None), problems


def load_kinds(root: Path, name: str) -> tuple[dict[str, Kind], list[str]]:
    """The kinds `root/plugin.yaml` declares, keyed `<name>.<kind>`, or every problem found.

    A problem names its place (`steps[1].outputs`) but not the file: the caller knows which file it
    read, and `validate.load_plugin` reports it as a `Problem` of that manifest.
    """
    file = f"plugins/{name}/{PLUGIN_FILE}"
    doc, problems = validate.read_yaml(root / PLUGIN_FILE, file)
    if problems:
        return {}, [str(problem) for problem in problems]
    if not isinstance(doc, dict):
        return {}, ["must be a mapping"]
    declared = doc.get("steps")
    if declared is None:
        return {}, []
    if not isinstance(declared, list):
        return {}, ["steps must be a list"]
    runtime = doc.get("runtime") if isinstance(doc.get("runtime"), dict) else {}
    default_entry = runtime.get("entry") if isinstance(runtime.get("entry"), str) else None
    found: dict[str, Kind] = {}
    out: list[str] = []
    for index, raw in enumerate(declared, 1):
        where = f"steps[{index}]"
        if not isinstance(raw, dict):
            out.append(f"{where} must be a mapping")
            continue
        out += [f"{where} has unknown key {json.dumps(key)}"
                for key in sorted(set(raw) - STEP_KEYS)]
        kind = raw.get("kind")
        if not isinstance(kind, str) or validate.name_problem(kind):
            out.append(f"{where} has no valid kind (a lowercase slug)")
            continue
        full = f"{name}.{kind}"
        if full in found:
            out.append(f"{where}: duplicate kind {json.dumps(full)}")
            continue
        before = len(out)
        description = raw.get("description")
        if not isinstance(description, str) or not description.strip():
            out.append(f"{where} has no description")
        inputs, input_problems = _schema_file(root, raw.get("inputs"), f"{where}.inputs")
        out += input_problems
        outputs, output_problems = _schema_file(root, raw.get("outputs"), f"{where}.outputs")
        out += output_problems
        entry = raw.get("entry", default_entry)
        if not isinstance(entry, str) or not validate.RUNTIME_ENTRY.match(entry):
            out.append(f"{where} needs an entry: set `entry` or `runtime.entry`")
        if len(out) == before and inputs is not None and outputs is not None:
            found[full] = Kind(name=full, plugin=name, kind=kind, description=description.strip(),
                               inputs=inputs, outputs=outputs, entry=str(entry))
    # One bad declaration refuses the plugin's kinds: a plugin is never half-validated.
    return ({} if out else found), out


def index(project: Path) -> Index:
    """Every installed plugin's kinds, from the lock and this machine's cache. Never fetches."""
    try:
        locked = lock.load(project)
    except lock.LockError as exc:
        return Index({}, frozenset(), (str(exc),))
    kinds: dict[str, Kind] = {}
    plugins: set[str] = set()
    problems: list[str] = []
    for name, row in sorted(locked.items()):
        if row.get("kind") != "plugin":
            continue
        try:
            cache = gitsrc.cached(name, row["sha"], row["content_hash"])
        except (gitsrc.SourceError, gitsrc.IntegrityError) as exc:
            problems.append(f"plugin {name}: {exc}")
            continue
        if cache is None:
            problems.append(f"plugin {name} is not in this machine's cache; "
                            f"run `dkify plugin add {name}`")
            continue
        found, found_problems = load_kinds(cache, name)
        problems += [f"plugin {name}: {problem}" for problem in found_problems]
        kinds.update(found)
        if not found_problems:
            plugins.add(name)
    return Index(kinds, frozenset(plugins), tuple(problems))


def resolve(loaded: Index, name: str) -> tuple[Kind | None, str | None]:
    """The installed kind `name`, or why nothing provides it: absent plugin, or absent kind."""
    found = loaded.kinds.get(name)
    if found is not None:
        return found, None
    plugin, _dot, kind = name.partition(".")
    if plugin not in loaded.plugins:
        return None, f'no installed plugin declares kind "{name}"; {plugin} is not installed'
    return None, f'plugin {plugin} declares no step kind "{kind}"'
