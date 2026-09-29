"""`dk.app-harness.v1`: the constants, and a validator that collects every error.

Hand-rolled for the same reason `packs/validate.py` is: `jsonschema` is dev-only (D004)
and the messages are the point. `dkify.schemas.app_harness_schema()` is built from the
constants below, so the exported schema and this validator cannot drift (R8, D031).

Two layers:

- `check_document(doc, harness)` is the shape the exported schema can also state: keys,
  types, grammar, the contract constant. The dual-validation test holds the two to the
  same verdict.
- `validate_harness(harness_dir, core_verbs=...)` adds what a JSON Schema cannot: the name equals
  the directory, paths resolve inside the harness, each SKILL.md carries a description,
  verbs are unique, command IDs are short and unreserved, the range parses.

`requires_error` evaluates `requires.dkify` against the running dkify (FR-021). It is
separate so verify can report it as its own check (b).

This module reads files and imports no scaffold writer. [NOHRN]
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

import yaml
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

from dkify.app_harness.model import AppHarness, HarnessCli, HarnessError, Skill

SCHEMA = "dk.app-harness.v1"
CLI_CONTRACT = "dk.app-harness-cli.v1"
MANIFEST = "harness.yaml"

#: End of input, exactly. The exported schema carries these patterns, and Python's
#: `re.search` (which `jsonschema` uses) lets a bare `$` match before a final newline, so
#: `"0.1.0\n"` would be schema-valid but hand-invalid. `(?!\n)` refuses that in Python and
#: is a no-op in ECMA-262, where `$` already means end of input.
_END = r"$(?!\n)"

#: Name and verb grammar (amendment A001): no trailing '-', no '--', no dot.
NAME = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*" + _END)
SEMVER = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
                    r"(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?" + _END)
MAX_COMMAND_ID = 64

TOP_KEYS = frozenset({"$schema", "name", "version", "requires", "cli", "skills", "rules",
                      "gates", "worktree_setup"})
REQUIRED = frozenset({"name", "version", "requires", "skills"})
REQUIRES_KEYS = frozenset({"dkify", "plugins"})
REQUIRES_REQUIRED = frozenset({"dkify"})
CLI_KEYS = frozenset({"command", "contract"})
SKILL_KEYS = frozenset({"verb", "source", "lane"})
SKILL_REQUIRED = frozenset({"verb", "source"})
#: Accepted and ignored until #431 (`lane`) and #424 (`worktree_setup`) land.
RESERVED_KEYS = frozenset({"lane", "worktree_setup"})

#: Names reserved for plugins in 3.1 (FR-007). With `dk`, `dk-*` and every core verb
#: (from the catalog, see `reserved_reason`) these make up RESERVED.
RESERVED_PLUGIN_NAMES = frozenset({"plane", "hubspot", "google", "slack", "plaid"})

#: A `--describe --json` command name: space-separated words (FR-002, `dk.app-harness-cli.v1`).
CLI_COMMAND_WORD = re.compile(r"^[a-z][a-z0-9-]*" + _END)
CLI_COMMAND_NAME = re.compile(r"^[a-z][a-z0-9-]*( [a-z][a-z0-9-]*)*" + _END)
CLI_DESCRIBE_REQUIRED = frozenset({"contract", "commands"})

#: CI-skip markers a render must never carry (FR-025). Matched case-insensitively.
CI_SKIP_TOKENS = ("[skip ci]", "[ci skip]", "[no ci]", "[skip actions]", "[actions skip]",
                  "***NO_CI***")
CI_SKIP_LINE = re.compile(r"^\s*skip-checks:\s*true\s*$", re.MULTILINE | re.IGNORECASE)

#: The generated context block's begin and end markers (`scaffold/context.py`). A
#: description is copied into that block, and one carrying a marker would split it: the
#: next splice ends the block early and the file grows on every refresh.
CONTEXT_MARKER = re.compile(r"<!--\s*dk:generated:(begin|end)\b", re.IGNORECASE)


def core_verbs(templates_dir: Path | None = None) -> frozenset[str]:
    """Every `<verb>` of a `dk-<verb>` in the catalog: the core bare aliases."""
    from dkify.commands import load_catalog
    from dkify.scaffold.init import _find_templates_dir

    specs = load_catalog(templates_dir or _find_templates_dir())
    return frozenset(s.name[3:] for s in specs if s.name.startswith("dk-"))


def reserved_reason(name: str, verbs: Iterable[str]) -> str | None:
    """Why `name` may not be a harness name, or None (FR-007)."""
    if name == "dk" or name.startswith("dk-"):
        return "is reserved for core (dk, dk-*)"
    if name in frozenset(verbs):
        return f"is a core verb (the bare alias of dk-{name})"
    if name in RESERVED_PLUGIN_NAMES:
        return "is reserved for a plugin"
    return None


# ---------- shape (what the exported schema states too) ----------


def _unknown(data: dict, allowed: frozenset[str], where: str, harness: str,
             errors: list[HarnessError]) -> None:
    for key in sorted(set(data) - allowed, key=str):
        errors.append(HarnessError(harness, f"{where}{key}", "unknown key"))


def _missing(data: dict, required: frozenset[str], where: str, harness: str,
             errors: list[HarnessError]) -> None:
    for key in sorted(required - set(data)):
        errors.append(HarnessError(harness, f"{where}{key}", "is required"))


def _string_list(value: Any, where: str, harness: str, errors: list[HarnessError],
                 *, non_empty: bool = False) -> None:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        errors.append(HarnessError(harness, where, "must be a list of strings"))
    elif non_empty and (not value or not all(value)):
        errors.append(HarnessError(harness, where, "must be a non-empty list of non-empty strings"))


def check_document(doc: Any, harness: str) -> list[HarnessError]:
    """Every shape error in a parsed harness.yaml."""
    errors: list[HarnessError] = []
    if not isinstance(doc, dict):
        return [HarnessError(harness, MANIFEST, "must be a mapping")]
    _unknown(doc, TOP_KEYS, "", harness, errors)
    _missing(doc, REQUIRED, "", harness, errors)

    if "$schema" in doc and not isinstance(doc["$schema"], str):
        errors.append(HarnessError(harness, "$schema", "must be a string"))
    if "name" in doc and not (isinstance(doc["name"], str) and NAME.fullmatch(doc["name"])):
        errors.append(HarnessError(harness, "name", f"must match {NAME.pattern}"))
    if "version" in doc and not (isinstance(doc["version"], str) and SEMVER.fullmatch(doc["version"])):
        errors.append(HarnessError(harness, "version", "must be a semver string, e.g. 0.1.0"))

    if "requires" in doc:
        requires = doc["requires"]
        if not isinstance(requires, dict):
            errors.append(HarnessError(harness, "requires", "must be a mapping"))
        else:
            _unknown(requires, REQUIRES_KEYS, "requires.", harness, errors)
            _missing(requires, REQUIRES_REQUIRED, "requires.", harness, errors)
            if "dkify" in requires and not isinstance(requires["dkify"], str):
                errors.append(HarnessError(harness, "requires.dkify", "must be a version range string"))
            if "plugins" in requires:
                _string_list(requires["plugins"], "requires.plugins", harness, errors)

    if "cli" in doc:
        cli = doc["cli"]
        if not isinstance(cli, dict):
            errors.append(HarnessError(harness, "cli", "must be a mapping"))
        else:
            _unknown(cli, CLI_KEYS, "cli.", harness, errors)
            _missing(cli, CLI_KEYS, "cli.", harness, errors)
            if "command" in cli:
                _string_list(cli["command"], "cli.command", harness, errors, non_empty=True)
            if "contract" in cli and cli["contract"] != CLI_CONTRACT:
                errors.append(HarnessError(harness, "cli.contract", f"must be {CLI_CONTRACT!r}"))

    if "skills" in doc:
        skills = doc["skills"]
        if not isinstance(skills, list) or not skills:
            errors.append(HarnessError(harness, "skills", "must be a non-empty list"))
        else:
            for i, entry in enumerate(skills):
                where = f"skills[{i}]"
                if not isinstance(entry, dict):
                    errors.append(HarnessError(harness, where, "must be a mapping"))
                    continue
                _unknown(entry, SKILL_KEYS, f"{where}.", harness, errors)
                _missing(entry, SKILL_REQUIRED, f"{where}.", harness, errors)
                if "verb" in entry and not (isinstance(entry["verb"], str) and NAME.fullmatch(entry["verb"])):
                    errors.append(HarnessError(harness, f"{where}.verb", f"must match {NAME.pattern}"))
                if "source" in entry and not (isinstance(entry["source"], str) and entry["source"]):
                    errors.append(HarnessError(harness, f"{where}.source", "must be a non-empty string"))

    if "rules" in doc and not (isinstance(doc["rules"], str) and doc["rules"]):
        errors.append(HarnessError(harness, "rules", "must be a non-empty string"))
    for key in ("gates", "worktree_setup"):
        if key in doc:
            _string_list(doc[key], key, harness, errors)
    return errors


# ---------- semantics (what a JSON Schema cannot state) ----------


def _inside(harness_dir: Path, rel: str, where: str, harness: str,
            errors: list[HarnessError]) -> Path | None:
    """The resolved file `rel` names, if it lies inside the harness and exists (FR-004)."""
    if PurePosixPath(rel).is_absolute() or Path(rel).is_absolute():
        errors.append(HarnessError(harness, where, f"{rel!r} must be a relative path"))
        return None
    if ".." in PurePosixPath(rel).parts:
        errors.append(HarnessError(harness, where, f"{rel!r} must not contain '..'"))
        return None
    resolved = (harness_dir / rel).resolve()
    if not resolved.is_relative_to(harness_dir.resolve()):
        errors.append(HarnessError(harness, where, f"{rel!r} escapes harness/{harness} via symlink"))
        return None
    if not resolved.is_file():
        errors.append(HarnessError(harness, where, f"{rel!r} does not name an existing file"))
        return None
    return resolved


def skill_description(path: Path) -> str | None:
    """The stripped frontmatter `description` of a SKILL.md, or None."""
    from dkify.commands import CatalogError, strip_frontmatter

    try:
        front, _ = strip_frontmatter(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, CatalogError):
        return None
    value = front.get("description")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def validate_harness(harness_dir: Path, *, core_verbs: Iterable[str]) -> tuple[AppHarness | None, list[HarnessError]]:
    """Parse and validate `harness_dir/harness.yaml`; every error, or the harness."""
    harness_dir = Path(harness_dir)
    name = harness_dir.name
    verbs = frozenset(core_verbs)
    try:
        doc = yaml.safe_load((harness_dir / MANIFEST).read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        return None, [HarnessError(name, MANIFEST, f"unreadable: {exc}")]
    errors = check_document(doc, name)
    if not isinstance(doc, dict):
        return None, errors

    declared = doc.get("name")
    if isinstance(declared, str) and declared != name:
        errors.append(HarnessError(name, "name", f"{declared!r} must equal the directory name {name!r}"))
    if not NAME.fullmatch(name):
        errors.append(HarnessError(name, MANIFEST, f"directory harness/{name} must match {NAME.pattern}"))
    else:
        reason = reserved_reason(name, verbs)
        if reason:
            errors.append(HarnessError(name, "name", f"{name!r} {reason}"))

    version = doc.get("version")
    if isinstance(version, str) and SEMVER.fullmatch(version):
        try:
            Version(version)
        except InvalidVersion:
            errors.append(HarnessError(name, "version", f"{version!r} is not a valid version"))

    requires = doc.get("requires") if isinstance(doc.get("requires"), dict) else {}
    dkify_range = requires.get("dkify")
    if isinstance(dkify_range, str):
        try:
            SpecifierSet(dkify_range)
        except InvalidSpecifier:
            errors.append(HarnessError(name, "requires.dkify", f"{dkify_range!r} is not a version range"))

    rules = doc.get("rules")
    if isinstance(rules, str) and rules:
        _inside(harness_dir, rules, "rules", name, errors)

    skills: list[Skill] = []
    seen: dict[str, int] = {}
    entries = doc.get("skills") if isinstance(doc.get("skills"), list) else []
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        where = f"skills[{i}]"
        verb, source = entry.get("verb"), entry.get("source")
        verb_ok = isinstance(verb, str) and NAME.fullmatch(verb)
        if verb_ok:
            if verb in seen:
                errors.append(HarnessError(name, f"{where}.verb", f"{verb!r} repeats skills[{seen[verb]}]"))
            seen.setdefault(verb, i)
            command_id = f"{name}-{verb}"
            if len(command_id) > MAX_COMMAND_ID:
                errors.append(HarnessError(name, f"{where}.verb",
                                           f"command ID {command_id!r} exceeds {MAX_COMMAND_ID} characters"))
            if command_id in verbs:
                errors.append(HarnessError(name, f"{where}.verb",
                                           f"command ID {command_id!r} is a core verb "
                                           f"(the bare alias of dk-{command_id})"))
        if not (isinstance(source, str) and source):
            continue
        resolved = _inside(harness_dir, source, f"{where}.source", name, errors)
        if resolved is None:
            continue
        description = skill_description(resolved)
        if description is None:
            errors.append(HarnessError(name, f"{where}.source",
                                       f"{source!r} has no non-empty frontmatter description"))
            continue
        if CONTEXT_MARKER.search(description):
            errors.append(HarnessError(name, f"{where}.source",
                                       f"{source!r}: the description contains a "
                                       "dk:generated context marker, which would break the "
                                       "generated context block; remove it"))
            continue
        if verb_ok:
            source_rel = f"harness/{name}/{PurePosixPath(source).as_posix()}"
            skills.append(Skill(verb, source, source_rel, description, f"{name}-{verb}"))

    if errors:
        return None, errors
    cli = doc.get("cli")
    return AppHarness(
        name=name,
        version=doc["version"],
        requires_dkify=dkify_range,
        requires_plugins=tuple(requires.get("plugins") or ()),
        cli=HarnessCli(tuple(cli["command"]), cli["contract"]) if cli else None,
        skills=tuple(skills),
        rules=rules,
        gates=tuple(doc.get("gates") or ()),
        root=harness_dir,
        manifest_path=f"harness/{name}/{MANIFEST}",
    ), []


def names_prerelease(spec: SpecifierSet) -> bool:
    """Whether any specifier in `spec` names a pre-release version.

    A specifier whose version does not parse as a `Version` (`===foo`, a `==3.*`
    wildcard) names no pre-release.
    """
    for specifier in spec:
        try:
            if Version(specifier.version).is_prerelease:
                return True
        except InvalidVersion:
            continue
    return False


def requires_error(name: str, dkify_range: str, version: str | None = None) -> HarnessError | None:
    """`requires.dkify` against the running dkify, or `version` (FR-021).

    A pre-release satisfies a range only when some specifier in that range names a
    pre-release: `3.1.0rc1` fails `>=3.1` and `>=3.0,<4`, and passes `>=3.1.0rc1,<4`.
    The rule is applied here rather than left to `packaging`'s default, which changed
    between releases (`>=3.0,<4` rejects `3.1.0rc1` under packaging 25 and admits it
    under 26), so the answer never depends on the environment dkify is installed in.
    """
    if version is None:
        from dkify import __version__ as version
    try:
        spec = SpecifierSet(dkify_range)
    except InvalidSpecifier:
        return HarnessError(name, "requires.dkify", f"{dkify_range!r} is not a version range")
    if spec.contains(Version(version), prereleases=names_prerelease(spec)):
        return None
    return HarnessError(name, "requires.dkify",
                        f"requires dkify {dkify_range}, but this is dkify {version}")
