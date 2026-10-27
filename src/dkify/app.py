"""`dkify app check`: an app's own `.dk/app.toml` against dkav3's `dkav3.app.v1` (#792, C8).

dkav3 owns the contract (dk-alchemy-v3 `platform/`); dkify vendors the ratified schema behind SCHEMA_SHA256 and checks
it the way dkav3's validator does, so one conformance corpus holds both. Stages run in order and stop at the first
with findings: toml-parse, schema-major, schema, the semantic rules, pin-published. A `secrets` entry holding `=` is
a value: its schema finding is deferred to secret-names-only, and no message ever repeats a secret's text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from dkify import emit, paths

SCHEMA_ID = "dkav3.app.v1"
SCHEMA_FILE = "dkav3.app.v1.schema.json"
SCHEMA_SHA256 = "192b87b16b77d1f4f880840b67d4df6ea23f62e8066815b44a50e23ed50a6a18"  # platform-v1.0.0 (dk-alchemy-v3 f3f78f16)
PACKAGED = {  # tag -> (path under share/contracts, sha256 of that release's schema asset)
    "platform-v1.0.0": (SCHEMA_FILE, SCHEMA_SHA256),
    "platform-v1.1.0": (f"platform-v1.1.0/{SCHEMA_FILE}", "2c9be4e5957da3e8951ee0f5d18c513618334f911f83126a6cd50ff85b38862b"),
}
COVERED = ("platform.json", SCHEMA_FILE)  # what a release's SHA256SUMS covers
MAX_SECRET_NAME = 128


def _ptr(*parts: object) -> str:
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def subset(schema: dict, doc: object, root: dict | None = None, at: str = "") -> list[tuple[str, str]]:
    """(pointer, message) for every violation of the agreed keyword subset. A missing required property points at
    its own path; the document root is ""."""
    root, out = root or schema, []
    if "$ref" in schema:
        schema = root["$defs"][schema["$ref"].rsplit("/", 1)[-1]]
    kind = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int}
    if kind and not (isinstance(doc, types[kind]) and not (kind == "integer" and isinstance(doc, bool))):
        return [(at, f"is not a {kind}")]
    if "const" in schema and doc != schema["const"]:
        out.append((at, f"must be {schema['const']!r}"))
    if "enum" in schema and doc not in schema["enum"]:
        out.append((at, f"must be one of {', '.join(map(str, schema['enum']))}"))
    if isinstance(doc, str):
        if "pattern" in schema and not re.search(schema["pattern"], doc):
            out.append((at, "does not match the allowed form"))  # never the value: it may be a secret
        if len(doc) < schema.get("minLength", 0):
            out.append((at, "is too short"))
    if isinstance(doc, list):
        out += [(at, "has too few items")] if len(doc) < schema.get("minItems", 0) else []
        for i, item in enumerate(doc):
            out += subset(schema.get("items", {}), item, root, f"{at}/{i}") if "items" in schema else []
    if isinstance(doc, dict):
        props, extra = schema.get("properties", {}), schema.get("additionalProperties", True)
        out += [(at, "has too few properties")] if len(doc) < schema.get("minProperties", 0) else []
        out += [(_ptr_join(at, k), "is required") for k in schema.get("required", []) if k not in doc]
        for k, v in doc.items():
            if k in props:
                out += subset(props[k], v, root, _ptr_join(at, k))
            elif extra is False:
                out.append((_ptr_join(at, k), "is not allowed here"))
            elif isinstance(extra, dict):
                out += subset(extra, v, root, _ptr_join(at, k))
    return out


def _ptr_join(at: str, key: object) -> str:
    return at + _ptr(key)


def semantic(doc: dict) -> list[tuple[str, str, str]]:
    """(rule, pointer, message): the cross-field rules the subset cannot express, on schema-valid input."""
    out = [("overlay-per-environment", _ptr("environments", i), f"environment {env!r} has no kustomize.overlays entry")
           for i, env in enumerate(doc["environments"]) if env not in doc["kustomize"]["overlays"]]
    seen: dict[str, str] = {}
    for component, repo in doc["images"].items():
        if repo in seen:
            out.append(("unique-images", _ptr("images", component), f"repository already used by {seen[repo]!r}"))
        seen.setdefault(repo, component)
    port = doc["commands"]["readiness"]["port"]
    out += [("port-range", "/commands/readiness/port", f"port {port} is outside 1-65535")] if not 1 <= port <= 65535 else []
    for i, name in enumerate(doc.get("secrets", [])):
        if "=" in name or len(name) > MAX_SECRET_NAME:
            out.append(("secret-names-only", _ptr("secrets", i), "contains '=': key names only, never values" if "=" in name
                        else f"key name is longer than {MAX_SECRET_NAME} characters"))
    return out


def check(data: bytes, schema: dict, releases: dict | None) -> list[tuple[str, str, str]]:
    """Every stage in order, stopping at the first with findings. `releases` is {tag: {asset: text}}; None means the
    pin cannot be checked (the caller says so)."""
    import tomllib

    try:
        doc = tomllib.loads(data.decode("utf-8"))
    except UnicodeDecodeError:
        return [("toml-parse", "", "app.toml is not UTF-8")]
    except tomllib.TOMLDecodeError as exc:
        return [("toml-parse", "", f"not valid TOML ({exc})")]
    if doc.get("schema") != SCHEMA_ID:
        return [("schema-major", "/schema", f"{'missing' if 'schema' not in doc else 'unknown schema major'}; expected {SCHEMA_ID!r}")]
    deferred = {_ptr("secrets", i) for i, s in enumerate(doc.get("secrets") or []) if isinstance(s, str) and "=" in s}
    if found := [("schema", p, m) for p, m in subset(schema, doc) if p not in deferred]:
        return found
    if found := semantic(doc):
        return found
    if releases is None:
        return []
    pin = doc["platform"]
    if pin["tag"] not in releases:
        return [("pin-published", "/platform/tag", f"{pin['tag']} is not a published release")]
    sums = dict(reversed(line.split(None, 1)) for line in releases[pin["tag"]].get("SHA256SUMS", "").splitlines()
                if line.strip())
    return [("pin-published", _ptr("platform", "sha256", name), f"does not match {pin['tag']} SHA256SUMS")
            for name in COVERED if pin["sha256"][name] != sums.get(name)]


def release_index(project: Path, releases: str | None) -> dict | None:
    """--releases (dkav3's recorded index: a list, or `{"releases": [...]}`, of entries whose assets map each name to
    its text or `{"base64": ...}`; anything else is a ValueError), else the pin updater's committed `.dk/platform/`:
    its RELEASE tag and SHA256SUMS, kept only when the committed assets hash to it. None: nothing to check against."""
    if releases:
        import base64

        doc = json.loads(Path(releases).read_text())
        rows = doc.get("releases") if isinstance(doc, dict) else doc
        if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get("tag_name"), str)
                                                 and isinstance(r.get("assets"), dict) for r in rows):
            raise ValueError("not a release index: a list, or {\"releases\": [...]}, of entries with tag_name and an assets map")
        text = lambda v: base64.b64decode(v["base64"], validate=True).decode() if isinstance(v, dict) else v
        index = {r["tag_name"]: {n: text(v) for n, v in r["assets"].items()} for r in rows if not r.get("draft")
                 and not r.get("prerelease") and re.fullmatch(r"platform-v\d+\.\d+\.\d+", r["tag_name"])}
        if not all(isinstance(v, str) for assets in index.values() for v in assets.values()):
            raise ValueError("an asset is neither text nor {\"base64\": ...}")
        return index
    pinned = project / ".dk" / "platform"
    if not (pinned / "RELEASE").is_file() or not (pinned / "SHA256SUMS").is_file():
        return None
    sums = (pinned / "SHA256SUMS").read_text()
    for name in COVERED:  # a committed asset that is not what SHA256SUMS says: no release to trust
        if f"{hashlib.sha256((pinned / name).read_bytes()).hexdigest()}  {name}" not in sums.splitlines():
            return {}
    return {(pinned / "RELEASE").read_text().strip(): {"SHA256SUMS": sums}}


def schema_source(project: Path, tag: str | None, releases: dict | None) -> tuple[bytes, str] | None:
    """(bytes, where) of the schema for `tag`: the committed .dk/platform/ one, else the release index's asset when it
    hashes to its SHA256SUMS entry, else the packaged one (no tag: the newest); None when none answers. A packaged file
    that is not its hash raises ValueError."""
    committed = project / ".dk" / "platform" / SCHEMA_FILE
    if committed.is_file():
        return committed.read_bytes(), str(committed)
    assets = (releases or {}).get(tag) or {}
    asset = assets.get(SCHEMA_FILE, "").encode()
    if asset and f"{hashlib.sha256(asset).hexdigest()}  {SCHEMA_FILE}" in assets.get("SHA256SUMS", "").splitlines():
        return asset, f"{tag} release asset"
    if (entry := PACKAGED.get(tag or max(PACKAGED))) is None:
        return None
    file = paths.PACKAGE_SHARE / "contracts" / entry[0]
    if hashlib.sha256(raw := file.read_bytes()).hexdigest() != entry[1]:
        raise ValueError(f"vendored {entry[0]} is not sha256 {entry[1][:12]}")
    return raw, str(file)


def cmd_check(args: argparse.Namespace) -> int:
    project = paths.find_project() or Path.cwd()
    target = Path(args.file) if args.file else project / ".dk" / "app.toml"
    if not target.is_file():
        emit.event("error", f"no {target}: an app declares itself there (dkav3.app.v1)", log=False)
        return 2
    import tomllib

    try:  # only the pin: a document that does not parse gets its own findings from the stages
        tag = tomllib.loads(target.read_text()).get("platform", {}).get("tag")
    except (OSError, ValueError, AttributeError):
        tag = None
    try:
        releases = release_index(project, args.releases)
    except (OSError, ValueError, KeyError, TypeError) as exc:  # a usage error, never a traceback
        emit.event("error", f"--releases {args.releases}: {exc}", log=False)
        return 2
    try:
        chosen = schema_source(project, tag if isinstance(tag, str) else None, releases)
    except ValueError as exc:  # a packaged file that is not its hash
        emit.event("error", str(exc), log=False)
        return 2
    if chosen is None and releases is not None and tag not in releases:  # FR-004: the pin finding, not exit 2
        raw, source, found = b"{}", None, [("pin-published", "/platform/tag", f"{tag} is not a published release")]
    elif chosen is None and args.only == "pin":  # the pin check needs no schema; the tag is in the index here
        raw, source, found = b"{}", None, []
    elif chosen is None:
        emit.event("error", f"{tag} is not a schema this dkify packages and no verified .dk/platform/ or --releases asset "
                   "supplies it: commit .dk/platform/ with `dkify app pin`, or upgrade dkify", log=False)
        return 2
    else:
        raw, source = chosen
        found = check(target.read_bytes(), json.loads(raw), releases)
    found = [f for f in found if f[0] == "pin-published"] if args.only == "pin" else found
    if args.only == "pin" and releases is None:
        emit.event("error", "no release to check the pin against: no .dk/platform/RELEASE and SHA256SUMS, no --releases", log=False)
        return 2
    for rule, pointer, message in found:
        emit.event("app.finding", f"{rule:<24} {pointer or '(document)'}: {message}", rule=rule, pointer=pointer,
                   message=message, log=False)
    pin_note = "" if releases is not None else "; pin-published not checked (no release index)"
    emit.result({"file": str(target), "schema": source, "findings": [dict(zip(("rule", "pointer", "message"), f))
                 for f in found]}, f"app check: {len(found)} finding(s){pin_note}" if found else f"app check: valid{pin_note}")
    return 1 if found else 0


def cmd_compat_plan(args: argparse.Namespace) -> int:
    """The platform-compat matrix: per channel (`current` required, `next` a warning) the CNPG image and major for the
    app's environment, from the committed, SHA256SUMS-verified .dk/platform/platform.json, plus the app's commands."""
    import tomllib

    project = paths.find_project() or Path.cwd()
    releases, pinned = release_index(project, None), project / ".dk" / "platform"
    if not releases:  # None: nothing committed; {}: committed assets that do not hash to SHA256SUMS
        emit.event("error", "no verified .dk/platform/ (RELEASE, SHA256SUMS, platform.json): run the pin updater", log=False)
        return 2
    doc = tomllib.loads((project / ".dk" / "app.toml").read_text())
    env = args.env or next((e for e in ("stage", "prd", "local") if e in doc["environments"]), doc["environments"][0])
    channels = json.loads((pinned / "platform.json").read_text())["channels"]
    plan = {"tag": next(iter(releases)), "platform_sha256": hashlib.sha256((pinned / "platform.json").read_bytes()).hexdigest(),
            "env": env, "commands": doc["commands"], "channels": [
                {"channel": c, "required": c == "current", **{k: channels[c][env]["cnpg"][k] for k in ("image", "major")}}
                for c in ("current", "next")]}
    emit.result(plan, "\n".join(f"{c['channel']:<8} {'required' if c['required'] else 'warning '} postgres {c['major']} "
                                 f"{c['image']}" for c in plan["channels"]))
    return 0


def cmd_pin(args: argparse.Namespace) -> int:
    """Pin a downloaded dkav3 release: its assets, verified against its SHA256SUMS, into .dk/platform/, and the tag and
    sha256 values into app.toml's [platform]. Offline: the pin-updater job downloads (dkav3 is private)."""
    project, src = paths.find_project() or Path.cwd(), Path(args.source)
    sums = (src / "SHA256SUMS").read_text() if (src / "SHA256SUMS").is_file() else ""
    digests = {n: hashlib.sha256((src / n).read_bytes()).hexdigest() for n in COVERED if (src / n).is_file()}
    if len(digests) < len(COVERED) or any(f"{d}  {n}" not in sums.splitlines() for n, d in digests.items()):
        emit.event("error", f"{src}: platform.json and {SCHEMA_FILE} must be there and match its SHA256SUMS; nothing pinned", log=False)
        return 2
    toml = project / ".dk" / "app.toml"
    text, n = re.subn(r'(\[platform\]\s*\ntag\s*=\s*)"[^"]*"', rf'\g<1>"{args.tag}"', toml.read_text())
    for name, digest in digests.items():
        text, k = re.subn(rf'("{re.escape(name)}"\s*=\s*)"[0-9a-f]{{64}}"', rf'\g<1>"{digest}"', text)
        n += k
    if n != 1 + len(COVERED):
        emit.event("error", f"{toml}: no [platform] tag and sha256 entries to update; add them once by hand", log=False)
        return 2
    import os

    def put(path: Path, data: bytes) -> None:  # write-temp-then-replace: nothing half-written
        path.with_name(f".{path.name}.tmp").write_bytes(data)
        os.replace(path.with_name(f".{path.name}.tmp"), path)

    pinned = project / ".dk" / "platform"
    pinned.mkdir(parents=True, exist_ok=True)
    for name in (*COVERED, "SHA256SUMS"):
        put(pinned / name, (src / name).read_bytes())
    put(pinned / "RELEASE", f"{args.tag}\n".encode())
    put(toml, text.encode())
    emit.result({"tag": args.tag, "sha256": digests}, f"pinned {args.tag} in {toml.relative_to(project)} and .dk/platform/")
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("app", help="an app's own .dk/app.toml against dkav3's dkav3.app.v1 contract")
    asub = p.add_subparsers(dest="app_action", metavar="<action>", required=True)
    c = asub.add_parser("check", help="validate .dk/app.toml: toml-parse, schema-major, schema, semantic rules, pin")
    c.add_argument("--file", help="the app.toml to check (default: .dk/app.toml)")
    c.add_argument("--releases", help="a dkav3 release index (JSON); default: the committed .dk/platform/ assets")
    c.add_argument("--only", choices=["pin"], help="report only the pin-published rule (the PLATFORM-PIN tag)")
    c.set_defaults(fn=cmd_check)
    m = asub.add_parser("compat-plan", help="the platform-compat CI matrix: each channel's CNPG image for the app's env")
    m.add_argument("--env", choices=["local", "stage", "prd"], help="the environment to prove (default: stage, prd, local "
                   "in that order of the app's environments)")
    m.set_defaults(fn=cmd_compat_plan)
    q = asub.add_parser("pin", help="pin a downloaded dkav3 release into .dk/platform/ and app.toml (the pin updater)")
    q.add_argument("--tag", required=True, help="the release tag, e.g. platform-v1.0.0")
    q.add_argument("--from", dest="source", required=True, help="the directory holding its downloaded assets and SHA256SUMS")
    q.set_defaults(fn=cmd_pin)
