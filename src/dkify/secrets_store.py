"""What an app's Kubernetes Secrets are, read from their encrypted SOPS files without decrypting one (intent 930).

A custody repository keeps every Secret as `secrets/<target>/<namespace>/**/<file>.sops.yaml`, encrypted with
`encrypted_regex: ^(data|stringData)$`, so `metadata`, the key names under `data`/`stringData` and the `sops`
block stay readable. That is all this module reads: names, recipients, timestamps and whether each value carries
SOPS's `ENC[` marker. It never runs `sops`, never holds a plaintext value, and never returns a value it read.

An app declares the Secrets it reads in `.dk/secrets.toml`:

    schema = "dk.secrets.v1"
    target = "<cluster>"            # the folder under secrets/ its namespaces live in

    [[secret]]
    name = "app-db"                 # the Kubernetes Secret's metadata.name
    namespaces = ["app-stage", "app-prd"]
    keys = ["password", "ca.crt"]   # the keys its workloads mount or read

Names only. A declaration that carries anything else is refused.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = "dk.secrets.v1"
MANIFEST = ".dk/secrets.toml"
INVENTORY = ".dk/secrets-inventory.json"
INVENTORY_SCHEMA = "dk.secrets-inventory.v1"
PQ_PREFIX = "age1pq1"
ENC_PREFIX = "ENC["
VALUE_SECTIONS = ("data", "stringData")

NAME = re.compile(r"^[a-z0-9]([-a-z0-9.]{0,251}[a-z0-9])?$")  # a Kubernetes object name
PART = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")  # a namespace or target: one path segment
KEY = re.compile(r"^[-._a-zA-Z0-9]{1,253}$")  # a Secret data key


class ManifestError(ValueError):
    """The declaration cannot be read: exit 2, naming the pointer, never echoing a value."""


@dataclass(frozen=True)
class Declared:
    name: str
    namespaces: tuple[str, ...]
    keys: tuple[str, ...]


@dataclass(frozen=True)
class Manifest:
    target: str
    secrets: tuple[Declared, ...]


@dataclass(frozen=True)
class SecretFile:
    path: str  # relative to the custody root
    namespace: str  # metadata.namespace
    folder: str  # the namespace folder the file sits in
    name: str
    keys: tuple[str, ...]
    plaintext: tuple[str, ...]  # keys whose value is not SOPS ciphertext
    recipients: tuple[str, ...]
    lastmodified: str


@dataclass(frozen=True)
class Finding:
    rule: str
    pointer: str
    message: str
    level: str = "error"

    def as_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "pointer": self.pointer, "message": self.message, "level": self.level}


@dataclass
class Scan:
    files: list[SecretFile] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)


# ----------------------------------------------------------------------------- the declaration


def load_manifest(path: Path) -> Manifest:
    """`.dk/secrets.toml`, checked closed: unknown keys, bad names and empty lists are refused by pointer."""
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ManifestError(f"{path.name}: not TOML ({exc.args[0].split('(')[0].strip()})") from None
    _closed(doc, {"schema", "target", "secret"}, "")
    if doc.get("schema") != SCHEMA:
        raise ManifestError(f"/schema: must be {SCHEMA!r}")
    target = doc.get("target")
    if not isinstance(target, str) or not PART.match(target):
        raise ManifestError("/target: must be one lowercase path segment, the folder under secrets/")
    raw = doc.get("secret", [])
    if not isinstance(raw, list) or not raw:
        raise ManifestError("/secret: declare at least one [[secret]]")
    out: list[Declared] = []
    seen: set[tuple[str, str]] = set()
    for index, entry in enumerate(raw):
        at = f"/secret/{index}"
        if not isinstance(entry, dict):
            raise ManifestError(f"{at}: must be a table")
        _closed(entry, {"name", "namespaces", "keys"}, at)
        name = entry.get("name")
        if not isinstance(name, str) or not NAME.match(name):
            raise ManifestError(f"{at}/name: must be a Kubernetes Secret name")
        namespaces = _names(entry.get("namespaces"), PART, f"{at}/namespaces", "namespace")
        keys = _names(entry.get("keys"), KEY, f"{at}/keys", "Secret key")
        for namespace in namespaces:
            if (namespace, name) in seen:
                raise ManifestError(f"{at}: {namespace}/{name} is declared twice")
            seen.add((namespace, name))
        out.append(Declared(name, namespaces, keys))
    return Manifest(target, tuple(out))


def _closed(doc: dict, allowed: set[str], at: str) -> None:
    extra = sorted(set(doc) - allowed)
    if extra:
        raise ManifestError(f"{at}/{extra[0]}: unknown key (names, namespaces and keys only; never a value)")


def _names(value: object, pattern: re.Pattern[str], at: str, what: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ManifestError(f"{at}: must be a non-empty list of {what}s")
    for index, item in enumerate(value):
        if not isinstance(item, str) or not pattern.match(item):
            raise ManifestError(f"{at}/{index}: not a valid {what}")
    if len(set(value)) != len(value):
        raise ManifestError(f"{at}: lists a {what} twice")
    return tuple(value)


# ----------------------------------------------------------------------------- the encrypted files


def target_root(custody: Path, target: str) -> Path:
    return custody / "secrets" / target


def scan(custody: Path, target: str) -> Scan:
    """Every `*.sops.yaml` under `secrets/<target>/`, as names and markers. A file that is not one encrypted
    Kubernetes Secret is a finding, not a crash."""
    import yaml

    out = Scan()
    root = target_root(custody, target)
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*.sops.yaml")):
        rel = path.relative_to(custody).as_posix()
        folder = path.relative_to(root).parts[0]
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            out.findings.append(Finding("secrets.parse", rel, "is not YAML"))
            continue
        if not isinstance(doc, dict) or doc.get("kind") != "Secret":
            out.findings.append(Finding("secrets.parse", rel, "is not one Kubernetes Secret"))
            continue
        meta = doc.get("metadata") or {}
        sops = doc.get("sops")
        if not isinstance(sops, dict):
            out.findings.append(Finding("secrets.plaintext", rel, "has no sops block: the file is not encrypted"))
            continue
        keys: list[str] = []
        plaintext: list[str] = []
        for section in VALUE_SECTIONS:
            body = doc.get(section) or {}
            if not isinstance(body, dict):
                continue
            for key, value in body.items():
                keys.append(str(key))
                if not (isinstance(value, str) and value.startswith(ENC_PREFIX)):
                    plaintext.append(str(key))
        recipients = tuple(str(entry.get("recipient", "")) for entry in (sops.get("age") or [])
                           if isinstance(entry, dict))
        out.files.append(SecretFile(
            path=rel, namespace=str(meta.get("namespace", "")), folder=folder, name=str(meta.get("name", "")),
            keys=tuple(sorted(keys)), plaintext=tuple(sorted(plaintext)), recipients=recipients,
            lastmodified=str(sops.get("lastmodified", "")),
        ))
    return out


def file_findings(files: list[SecretFile]) -> list[Finding]:
    """What is wrong with the tree on its own: plaintext, classical or missing recipients, a namespace that is not
    its folder's, and one Secret defined twice."""
    out: list[Finding] = []
    seen: dict[tuple[str, str], str] = {}
    for item in files:
        if item.plaintext:
            out.append(Finding("secrets.plaintext", item.path,
                               f"{len(item.plaintext)} value(s) are not SOPS ciphertext: {', '.join(item.plaintext)}"))
        if not item.recipients:
            out.append(Finding("secrets.recipient", item.path, "names no age recipient"))
        elif any(not r.startswith(PQ_PREFIX) for r in item.recipients):
            out.append(Finding("secrets.recipient", item.path,
                               f"has a recipient that is not {PQ_PREFIX}…: only post-quantum recipients"))
        if item.namespace != item.folder:
            out.append(Finding("secrets.namespace", item.path,
                               f"metadata.namespace {item.namespace!r} is not its folder {item.folder!r}"))
        ident = (item.namespace, item.name)
        if ident in seen:
            out.append(Finding("secrets.duplicate", item.path,
                               f"{item.namespace}/{item.name} is also defined in {seen[ident]}"))
        else:
            seen[ident] = item.path
    return out


def findings(manifest: Manifest, custody: Path) -> list[Finding]:
    """The declaration against the tree: every declared Secret and key present once, and the tree itself sound
    in every namespace the declaration names. Secrets in those namespaces nobody declared are warnings."""
    scanned = scan(custody, manifest.target)
    namespaces = {ns for declared in manifest.secrets for ns in declared.namespaces}
    files = [item for item in scanned.files if item.folder in namespaces]
    out = [f for f in scanned.findings if f.pointer.split("/")[2:3] and f.pointer.split("/")[2] in namespaces]
    out += file_findings(files)
    by_ident = {(item.namespace, item.name): item for item in files}
    declared_idents: set[tuple[str, str]] = set()
    for index, declared in enumerate(manifest.secrets):
        for namespace in declared.namespaces:
            declared_idents.add((namespace, declared.name))
            item = by_ident.get((namespace, declared.name))
            at = f"{MANIFEST}#/secret/{index}"
            folder = f"secrets/{manifest.target}/{namespace}/"
            if item is None:
                out.append(Finding("secrets.missing", at, f"{namespace}/{declared.name} is in no file under {folder}"))
                continue
            for key in declared.keys:
                if key not in item.keys:
                    out.append(Finding("secrets.key", at,
                                       f"{namespace}/{declared.name} has no key {key!r} ({item.path})"))
    for item in files:
        if (item.namespace, item.name) not in declared_idents:
            out.append(Finding("secrets.undeclared", item.path,
                               f"{item.namespace}/{item.name} is in the folder but not declared", level="warn"))
    return out


# ----------------------------------------------------------------------------- the inventory


def inventory(custody: Path) -> dict[str, Any]:
    """Every Secret under `secrets/`, every target, as value-free rows plus the tree's own findings. Stable
    order, so the committed copy changes only when a file does."""
    rows: list[dict[str, Any]] = []
    problems: list[Finding] = []
    root = custody / "secrets"
    targets = sorted(p.name for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    for target in targets:
        scanned = scan(custody, target)
        problems += scanned.findings + file_findings(scanned.files)
        flagged: dict[str, list[str]] = {}
        for finding in problems:
            flagged.setdefault(finding.pointer, []).append(finding.rule)
        for item in scanned.files:
            rows.append({
                "target": target, "namespace": item.namespace, "name": item.name, "path": item.path,
                "keys": list(item.keys), "lastmodified": item.lastmodified,
                "recipients": len(item.recipients),
                "flags": sorted(set(flagged.get(item.path, []))),
            })
    rows.sort(key=lambda r: (r["target"], r["namespace"], r["name"], r["path"]))
    return {
        "schema": INVENTORY_SCHEMA,
        "secrets": rows,
        "findings": [f.as_dict() for f in sorted(problems, key=lambda f: (f.pointer, f.rule))],
    }
