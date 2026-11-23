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
SCHEMA_SHA256 = "2c9be4e5957da3e8951ee0f5d18c513618334f911f83126a6cd50ff85b38862b"  # platform-v1.1.0 (role_identifiers; dk-alchemy-v3 platform-v1.1.0)
COVERED = ("platform.json", SCHEMA_FILE)  # what a release's SHA256SUMS covers
INCOMPLETE = ""  # release_index's key for a half-committed .dk/platform/: no tag can be trusted
PACKAGED_PLATFORM_TAG = "platform-v1.1.0"  # the release whose schema this build vendors (SCHEMA_SHA256 above)


def schema_mismatch_warning(pinned_tag: str | None) -> str:
    """#871: with no committed `.dk/platform/`, the check uses this build's schema. Say when that is not the schema the
    app pins, so a refusal is not read as the app being wrong — `app pin` is what brings the pinned one in."""
    if not pinned_tag or pinned_tag == PACKAGED_PLATFORM_TAG:
        return ""
    return (f"validated against the packaged {PACKAGED_PLATFORM_TAG} schema, not {pinned_tag}: `dkify app pin` commits "
            f"the pinned release's schema into .dk/platform/, and the check uses that one")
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
    if missing := next((entry["missing"] for entry in releases.values() if entry.get("missing")), None):
        return [("pin-published", "/platform", f"no .dk/platform/{missing}: the committed release is incomplete")]
    if pin["tag"] not in releases:
        return [("pin-published", "/platform/tag", f"{pin['tag']} is not a published release")]
    entry = releases[pin["tag"]]
    sums = dict(reversed(line.split(None, 1)) for line in entry.get("SHA256SUMS", "").splitlines() if line.strip())
    untrusted = entry.get("mismatched", ())  # committed assets that are not what their SHA256SUMS says
    bad = list(dict.fromkeys([*untrusted, *(name for name in COVERED if pin["sha256"][name] != sums.get(name))]))
    return [("pin-published", _ptr("platform", "sha256", name), f"does not match {pin['tag']} SHA256SUMS")
            for name in bad]


def release_index(project: Path, releases: str | None) -> dict | None:
    """--releases (dkav3's recorded index: a list, or `{"releases": [...]}`, of entries whose assets map each name to
    its text or `{"base64": ...}`; anything else is a ValueError), else the pin updater's committed `.dk/platform/`:
    its RELEASE tag and SHA256SUMS, with `mismatched` naming every committed asset that is not what those sums say
    (or `missing` when RELEASE or SHA256SUMS itself is absent). None: nothing to check against."""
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
    release, manifest = pinned / "RELEASE", pinned / "SHA256SUMS"
    if not release.is_file() and not manifest.is_file():
        return None
    if not release.is_file() or not manifest.is_file():  # half-committed: no release to trust, but not nothing
        return {INCOMPLETE: {"SHA256SUMS": "", "missing": "RELEASE" if not release.is_file() else "SHA256SUMS"}}
    sums = manifest.read_text()
    mismatched = [name for name in COVERED
                  if not (pinned / name).is_file()
                  or f"{hashlib.sha256((pinned / name).read_bytes()).hexdigest()}  {name}" not in sums.splitlines()]
    return {release.read_text().strip(): {"SHA256SUMS": sums, "mismatched": mismatched}}


def cmd_check(args: argparse.Namespace) -> int:
    project = paths.find_project() or Path.cwd()
    target = Path(args.file) if args.file else project / ".dk" / "app.toml"
    if not target.is_file():
        emit.event("error", f"no {target}: an app declares itself there (dkav3.app.v1)", log=False)
        return 2
    committed = project / ".dk" / "platform" / SCHEMA_FILE
    source = committed if committed.is_file() else paths.PACKAGE_SHARE / "contracts" / SCHEMA_FILE
    if source != committed:
        import tomllib

        try:
            pinned_tag = tomllib.loads(target.read_text(encoding="utf-8")).get("platform", {}).get("tag")
        except (OSError, ValueError, tomllib.TOMLDecodeError):
            pinned_tag = None
        if note := schema_mismatch_warning(pinned_tag):
            emit.warn(note)
    raw = source.read_bytes()
    if source != committed and hashlib.sha256(raw).hexdigest() != SCHEMA_SHA256:
        emit.event("error", f"vendored {SCHEMA_FILE} is not sha256 {SCHEMA_SHA256[:12]}", log=False)
        return 2
    try:
        releases = release_index(project, args.releases)
    except (OSError, ValueError, KeyError, TypeError) as exc:  # a usage error, never a traceback
        emit.event("error", f"--releases {args.releases}: {exc}", log=False)
        return 2
    found = check(target.read_bytes(), json.loads(raw), releases)
    found = [f for f in found if f[0] == "pin-published"] if args.only == "pin" else found
    if args.only == "pin" and releases is None:
        emit.event("error", "no release to check the pin against: no .dk/platform/RELEASE and SHA256SUMS, no --releases", log=False)
        return 2
    for rule, pointer, message in found:
        emit.event("app.finding", f"{rule:<24} {pointer or '(document)'}: {message}", rule=rule, pointer=pointer,
                   message=message, log=False)
    pin_note = "" if releases is not None else "; pin-published not checked (no release index)"
    emit.result({"file": str(target), "schema": str(source), "findings": [dict(zip(("rule", "pointer", "message"), f))
                 for f in found]}, f"app check: {len(found)} finding(s){pin_note}" if found else f"app check: valid{pin_note}")
    return 1 if found else 0


def cmd_compat_plan(args: argparse.Namespace) -> int:
    """The platform-compat matrix: per channel (`current` required, `next` a warning) the CNPG image and major for the
    app's environment, from the committed, SHA256SUMS-verified .dk/platform/platform.json, plus the app's commands."""
    import tomllib

    project = paths.find_project() or Path.cwd()
    releases, pinned = release_index(project, None), project / ".dk" / "platform"
    # None: nothing committed; otherwise RELEASE and SHA256SUMS must both be there and the assets must hash to them
    if not releases or any(entry.get("missing") or entry.get("mismatched") for entry in releases.values()):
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
