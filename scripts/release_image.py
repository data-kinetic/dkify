#!/usr/bin/env python3
"""The one build entry point of the dkify release image (contracts/release-image-cli.md).

Both workflows and every local rebuild call this script; nothing else runs `docker buildx build` for the image.
Stdlib only, Python >= 3.12, no import of `dkify`. It shells out to `git` and `docker` (buildx >= 0.13).

    python3 scripts/release_image.py <command> [options]

Progress goes to stderr; the result is one JSON object on stdout. When GITHUB_OUTPUT is set, each scalar field
of the result is also appended there as `key=value`. Exit codes: 0 ok; 1 a finding or failure (a build failed,
digests differ); 2 usage or a precondition (not a tag, version mismatch, commit not on main, no image
definition, a tool missing).
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

IMAGE = "ghcr.io/data-kinetic/dkify"
DESCRIPTION = "dkify: spec-driven development harness — the agent does the work, dkify reports and verifies."
TAG = re.compile(r"^(?:refs/tags/)?(v(\d+\.\d+\.\d+))$")
EXPORTER_OPTS = "oci-mediatypes=true,rewrite-timestamp=true"
_counter = itertools.count(1)


class Fail(Exception):
    """A command's refusal: `code` is its exit status, the message goes to stderr."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def run(cmd: list[str], *, cwd: Path | None = None, env: dict | None = None, check: bool = True,
        input_text: str | None = None, capture_stderr: bool = False) -> subprocess.CompletedProcess:
    """Run a child; stdout is captured, stderr is inherited (progress) unless `capture_stderr`. A missing tool
    is exit 2."""
    try:
        proc = subprocess.run(cmd, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, input=input_text,
                              stderr=subprocess.PIPE if capture_stderr else None, check=False)
    except FileNotFoundError as exc:
        raise Fail(2, f"{cmd[0]} is not installed or not on PATH") from exc
    if check and proc.returncode != 0:
        raise Fail(1, f"`{' '.join(cmd[:4])}…` exited {proc.returncode}")
    return proc


def git(*args: str, cwd: Path | None = None, check: bool = True) -> str:
    proc = run(["git", *args], cwd=cwd, check=False)
    if check and proc.returncode != 0:
        raise Fail(2, f"git {' '.join(args)} failed")
    return proc.stdout.strip() if proc.returncode == 0 else ""


def emit(result: dict) -> None:
    print(json.dumps(result, sort_keys=True))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            for key, value in result.items():
                if isinstance(value, bool):
                    fh.write(f"{key}={'true' if value else 'false'}\n")
                elif isinstance(value, (str, int)):
                    fh.write(f"{key}={value}\n")
                elif value is None:
                    fh.write(f"{key}=\n")


# --------------------------------------------------------------------------------------------- the commit

@dataclass
class Context:
    commit: str
    version: str
    epoch: int
    created: str
    ref: str
    tag: str | None
    buildkit: str | None
    binfmt: str | None

    def result(self) -> dict:
        return {"image": IMAGE, "version": self.version, "commit": self.commit, "epoch": self.epoch,
                "created": self.created, "ref": self.ref, "tag": self.tag, "buildkit": self.buildkit,
                "binfmt": self.binfmt}


def _show(rev: str, path: str) -> str | None:
    proc = run(["git", "show", f"{rev}:{path}"], check=False)
    return proc.stdout if proc.returncode == 0 else None


def resolve_context(rev: str = "HEAD", ref: str | None = None, *, release: bool = False) -> Context:
    commit = git("rev-parse", "--verify", f"{rev}^{{commit}}", check=False)
    if not commit:
        raise Fail(2, f"{rev} is not a commit in this repository")
    epoch = int(git("show", "-s", "--format=%ct", commit))
    created = datetime.datetime.fromtimestamp(epoch, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    pyproject = _show(commit, "pyproject.toml")
    if pyproject is None:
        raise Fail(2, f"no pyproject.toml at {commit[:12]}")
    version = tomllib.loads(pyproject)["project"]["version"]
    ref = ref or os.environ.get("GITHUB_REF") or None
    if not ref:
        tags = [t for t in git("tag", "--points-at", commit).splitlines() if TAG.match(t)]
        ref = tags[0] if len(tags) == 1 else commit
    m = TAG.match(ref)
    tag = m.group(1) if m else None
    pins = {}
    builder = _show(commit, "image/builder.toml")
    if builder is not None:
        pins = tomllib.loads(builder)
    ctx = Context(commit, version, epoch, created, ref, tag, pins.get("buildkit"), pins.get("binfmt"))
    if release:
        _check_release(ctx, commit)
    return ctx


def _check_release(ctx: Context, commit: str) -> None:
    m = TAG.match(ctx.ref)
    if not m:
        raise Fail(2, f"{ctx.ref} is not a release tag (refs/tags/vX.Y.Z): only a tag is released")
    tag_commit = git("rev-parse", "--verify", f"refs/tags/{m.group(1)}^{{commit}}", check=False)
    if tag_commit != commit:
        raise Fail(2, f"tag {m.group(1)} points at {tag_commit[:12] or 'nothing'}, not at {commit[:12]}")
    if m.group(2) != ctx.version:
        raise Fail(2, f"tag {m.group(1)} does not match pyproject.toml version {ctx.version}")
    if not git("rev-parse", "--verify", "origin/main", check=False):
        raise Fail(2, "origin/main is not present: fetch it (actions/checkout fetch-depth: 0) before a release")
    if run(["git", "merge-base", "--is-ancestor", commit, "origin/main"], check=False).returncode != 0:
        raise Fail(2, f"{commit[:12]} is not on main: only a commit on main is released")
    if run(["git", "cat-file", "-e", f"{commit}:image/Dockerfile"], check=False).returncode != 0:
        raise Fail(2, f"{commit[:12]} has no image/Dockerfile: v3.8.1 and earlier have no image definition")
    if not ctx.buildkit or not ctx.binfmt:
        raise Fail(2, f"{commit[:12]} has no image/builder.toml pins")


@contextlib.contextmanager
def archived(commit: str):
    """`git archive <commit>` extracted into a fresh temp dir, removed on exit: tracked files only."""
    tmp = Path(tempfile.mkdtemp(prefix="dkify-image-ctx-"))
    try:
        tar = tmp / "tree.tar"
        with open(tar, "wb") as fh:
            try:
                proc = subprocess.run(["git", "archive", "--format=tar", commit], stdout=fh, check=False)
            except FileNotFoundError as exc:
                raise Fail(2, "git is not installed or not on PATH") from exc
        if proc.returncode != 0:
            raise Fail(2, f"git archive {commit[:12]} failed")
        tree = tmp / "tree"
        tree.mkdir()
        with tarfile.open(tar) as tf:
            tf.extractall(tree, filter="data")
        tar.unlink()
        yield tree
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def pins_of(tree: Path) -> dict:
    path = tree / "image" / "builder.toml"
    if not (tree / "image" / "Dockerfile").is_file() or not path.is_file():
        raise Fail(2, "this commit has no image definition (image/Dockerfile and image/builder.toml)")
    pins = tomllib.loads(path.read_text())
    for key in ("buildkit", "binfmt"):
        if "@sha256:" not in str(pins.get(key, "")):
            raise Fail(2, f"image/builder.toml: {key} is not pinned by digest")
    return pins


# -------------------------------------------------------------------------------------------- the builders

def builder_exists(name: str) -> bool:
    return run(["docker", "buildx", "inspect", name], check=False).returncode == 0


def create_builder(name: str, pins: dict, cpuset: str | None) -> None:
    cmd = ["docker", "buildx", "create", "--name", name, "--driver", "docker-container",
           "--driver-opt", f"image={pins['buildkit']}"]
    if cpuset:
        cmd += ["--driver-opt", f"cpuset-cpus={cpuset}"]
    log(f"creating builder {name}")
    run(cmd)
    run(["docker", "buildx", "inspect", "--bootstrap", name])


def remove_builder(name: str) -> None:
    """By exact name; a builder that is already gone is fine."""
    if builder_exists(name):
        log(f"removing builder {name}")
        run(["docker", "buildx", "rm", name], check=False)


def own_builder_name() -> str:
    prefix = os.environ.get("DKIFY_IMAGE_BUILDER_PREFIX", "dkify-image")
    return f"{prefix}-{os.getpid()}-{next(_counter)}"


@contextlib.contextmanager
def builder(name: str | None, pins: dict, cpuset: str | None):
    """A named builder belongs to the caller (created if absent, reused, never removed here); an unnamed one
    is created for this use and removed by its exact name on the way out, success or failure."""
    if name:
        if not builder_exists(name):
            create_builder(name, pins, cpuset)
        yield name
        return
    own = own_builder_name()
    try:
        create_builder(own, pins, cpuset)
        yield own
    finally:
        remove_builder(own)


# ---------------------------------------------------------------------------------------------- the build

def build_image(ctx: Context, tree: Path, pins: dict, platforms: list[str], output: str, target: str | None,
                builder_name: str, no_cache: bool) -> str | None:
    """One `docker buildx build`. `output` is load, oci or push; `target` is the image name or OCI path.
    Returns containerimage.digest from the metadata file."""
    meta = tree.parent / f"metadata-{next(_counter)}.json"
    cmd = ["docker", "buildx", "build", "--builder", builder_name, "--platform", ",".join(platforms),
           "-f", str(tree / "image" / "Dockerfile"), "--provenance=false", "--sbom=false", "--progress=plain",
           "--build-arg", f"SOURCE_DATE_EPOCH={ctx.epoch}",
           "--build-arg", f"DKIFY_SOURCE_SHA={ctx.commit}",
           "--build-arg", f"DKIFY_REF={ctx.tag or ctx.commit}",
           "--build-arg", f"DKIFY_VERSION={ctx.version}",
           "--build-arg", f"DKIFY_CREATED={ctx.created}",
           "--metadata-file", str(meta)]
    if no_cache:
        cmd.append("--no-cache")
    if len(platforms) > 1:
        cmd += ["--annotation", f"index:org.opencontainers.image.description={DESCRIPTION}"]
    if output == "load":
        cmd += ["--load", "--tag", str(target)]
    elif output == "oci":
        cmd += ["--output", f"type=oci,dest={target},{EXPORTER_OPTS}"]
    elif output == "push":
        cmd += ["--output", f"type=image,name={IMAGE},push=true,push-by-digest=true,name-canonical=true,"
                            f"{EXPORTER_OPTS}"]
    else:  # pragma: no cover - callers pass a fixed set
        raise Fail(2, f"unknown output {output}")
    cmd.append(str(tree))
    env = {**os.environ, "SOURCE_DATE_EPOCH": str(ctx.epoch)}
    log(f"building {','.join(platforms)} -> {output}")
    run(cmd, env=env)
    try:
        digest = json.loads(meta.read_text()).get("containerimage.digest")
    except (OSError, ValueError) as exc:
        raise Fail(1, "the build wrote no metadata file") from exc
    finally:
        meta.unlink(missing_ok=True)
    if output != "load" and not digest:
        raise Fail(1, "the build reported no containerimage.digest")
    return digest


def _platforms(value: str) -> list[str]:
    plats = [p.strip() for p in value.split(",") if p.strip()]
    if not plats or any(not re.fullmatch(r"linux/(amd64|arm64)", p) for p in plats):
        raise Fail(2, f"unsupported platform list {value!r} (linux/amd64, linux/arm64)")
    return plats


# --------------------------------------------------------------------------------------------- commands

def cmd_context(args: argparse.Namespace) -> int:
    emit(resolve_context(args.commit, args.ref, release=args.release).result())
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    platforms = _platforms(args.platform)
    chosen = [bool(args.load), bool(args.oci), args.push_by_digest]
    if sum(chosen) != 1:
        raise Fail(2, "choose exactly one of --load NAME, --oci PATH, --push-by-digest")
    if args.load and len(platforms) != 1:
        raise Fail(2, "--load takes exactly one platform")
    ctx = resolve_context(args.commit, args.ref)
    with archived(ctx.commit) as tree:
        pins = pins_of(tree)
        with builder(args.builder, pins, args.cpuset) as name:
            if args.load:
                digest = build_image(ctx, tree, pins, platforms, "load", args.load, name, args.no_cache)
                output = "load"
            elif args.oci:
                digest = build_image(ctx, tree, pins, platforms, "oci", args.oci, name, args.no_cache)
                output = "oci"
            else:
                digest = build_image(ctx, tree, pins, platforms, "push", None, name, args.no_cache)
                output = "push"
    emit({"digest": digest, "platforms": platforms, "output": output})
    return 0


def cmd_verify_reproducible(args: argparse.Namespace) -> int:
    platforms = _platforms(args.platform)
    ctx = resolve_context(args.commit, args.ref)
    digests: list[str] = []
    with archived(ctx.commit) as tree:
        pins = pins_of(tree)
        out = tree.parent / "repro"
        out.mkdir()
        first = own_builder_name()
        try:
            create_builder(first, pins, args.cpuset)
            digests.append(build_image(ctx, tree, pins, platforms, "oci", out / "a.tar", first, True))
        finally:
            remove_builder(first)
        (out / "a.tar").unlink(missing_ok=True)
        second = args.keep_builder or own_builder_name()
        try:
            if not builder_exists(second):
                create_builder(second, pins, args.cpuset)
            digests.append(build_image(ctx, tree, pins, platforms, "oci", out / "b.tar", second, True))
        finally:
            if not args.keep_builder:
                remove_builder(second)
        (out / "b.tar").unlink(missing_ok=True)
    equal = digests[0] == digests[1]
    emit({"digest": digests[0] if equal else None, "digests": digests, "equal": equal})
    if not equal:
        raise Fail(1, f"two cacheless builds of {ctx.commit[:12]} differ: {digests[0]} != {digests[1]}")
    return 0


# ------------------------------------------------------------------------------------------------- smoke

INIT_SCRIPT = (
    'd="$(mktemp -d)"; cd "$d"; git init -q; '
    'git -c user.name=smoke -c user.email=smoke@example.invalid commit -q --allow-empty -m init; '
    "dkify init . --agents claude; dkify sync --check"
)


def _docker_run(image: str, platform: str, *args: str, user: str | None = None,
                entrypoint: str | None = None) -> subprocess.CompletedProcess:
    cmd = ["docker", "run", "--rm", "--platform", platform]
    if user:
        cmd += ["--user", user]
    if entrypoint:
        cmd += ["--entrypoint", entrypoint]
    return run([*cmd, image, *args], check=False)


def smoke_checks(image: str, platform: str, version: str, commit: str) -> list[dict]:
    """Each check is its own `docker run`; no shell pipeline, so each exit status is the check's own."""
    results: list[dict] = []

    def record(name: str, ok: bool, detail: str) -> None:
        results.append({"name": name, "ok": ok, "detail": detail})

    want = f"dkify {version} ({commit[:12]})"
    proc = _docker_run(image, platform, "--version")
    got = proc.stdout.strip()
    record("version", proc.returncode == 0 and got == want, f"exit {proc.returncode}, printed {got!r}, want {want!r}")

    proc = _docker_run(image, platform)
    record("help", proc.returncode == 0 and "usage" in proc.stdout.lower(),
           f"exit {proc.returncode}, {len(proc.stdout)} bytes of output")

    proc = _docker_run(image, platform, "-u", entrypoint="id")
    uid = proc.stdout.strip()
    record("user", proc.returncode == 0 and uid.isdigit() and int(uid) != 0, f"exit {proc.returncode}, uid {uid!r}")

    for name, user in (("init-default-user", None), ("init-any-uid", "1001:1001")):
        proc = _docker_run(image, platform, "-eu", "-c", INIT_SCRIPT, user=user, entrypoint="sh")
        record(name, proc.returncode == 0, f"dkify init and sync --check exited {proc.returncode}")

    wheel = f"dkify-{version}-py3-none-any.whl"
    listing = _docker_run(image, platform, "-c", "import os; print('\\n'.join(sorted(os.listdir('/dkify/dist'))))",
                          entrypoint="python3")
    files = listing.stdout.split()
    build = _docker_run(
        image, platform, "-c",
        "import glob, zipfile; print(zipfile.ZipFile(glob.glob('/dkify/dist/*.whl')[0]).read('dkify/_build.json').decode())",
        entrypoint="python3")
    try:
        sha = json.loads(build.stdout).get("sha")
    except ValueError:
        sha = None
    ok = listing.returncode == 0 and files == [wheel] and build.returncode == 0 and sha == commit
    record("wheel-depot", ok, f"files {files}, _build.json sha {sha!r}")
    return results


def cmd_smoke(args: argparse.Namespace) -> int:
    results = smoke_checks(args.image, args.platform, args.version, args.commit)
    emit({"image": args.image, "platform": args.platform, "checks": results})
    failed = [c for c in results if not c["ok"]]
    for c in results:
        log(f"smoke {args.platform} {c['name']}: {'ok' if c['ok'] else 'FAILED'} ({c['detail']})")
    if failed:
        raise Fail(1, "smoke checks failed: " + ", ".join(c["name"] for c in failed))
    return 0


# ---------------------------------------------------------------------------------------------- publish

DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
ABSENT = re.compile(r"not found|manifest unknown|name unknown|404", re.I)


def _digest_arg(value: str, what: str) -> str:
    if not DIGEST_RE.match(value):
        raise Fail(2, f"{what} {value!r} is not sha256:<64 hex>")
    return value


def resolve(ref: str) -> str | None:
    """The digest a registry reference points at, or None when the registry says it does not exist."""
    proc = run(["docker", "buildx", "imagetools", "inspect", ref, "--format", "{{.Manifest.Digest}}"],
               check=False, capture_stderr=True)
    if proc.returncode == 0:
        digest = proc.stdout.strip()
        if not DIGEST_RE.match(digest):
            raise Fail(1, f"{ref} resolved to {digest!r}, not a digest")
        return digest
    if ABSENT.search(proc.stderr or ""):
        return None
    raise Fail(1, f"could not resolve {ref}: {(proc.stderr or '').strip()[:300]}")


def cmd_publish(args: argparse.Namespace) -> int:
    expect = _digest_arg(args.expect, "--expect")
    tags = list(dict.fromkeys(args.tag))
    if not tags:
        raise Fail(2, "give at least one --tag")
    current = {t: resolve(f"{IMAGE}:{t}") for t in tags}
    for t, d in current.items():
        if d is not None and d != expect:
            raise Fail(1, f"{t} already points at {d}; a release tag never moves")
    if all(d == expect for d in current.values()):
        log("every tag already points at the expected digest: nothing to push")
        emit({"digest": expect, "pushed": False, "tags": tags})
        return 0
    ctx = resolve_context(args.commit, args.ref)
    with archived(ctx.commit) as tree:
        pins = pins_of(tree)
        with builder(args.builder, pins, None) as name:
            pushed = build_image(ctx, tree, pins, ["linux/amd64", "linux/arm64"], "push", None, name, False)
    if pushed != expect:
        raise Fail(1, f"the pushed image is {pushed}, not the reproduced {expect}: no tag was written")
    missing = [t for t, d in current.items() if d != expect]
    run(["docker", "buildx", "imagetools", "create", *[x for t in missing for x in ("--tag", f"{IMAGE}:{t}")],
         f"{IMAGE}@{expect}"])
    for t in tags:
        got = resolve(f"{IMAGE}:{t}")
        if got != expect:
            raise Fail(1, f"{IMAGE}:{t} resolves to {got}, expected {expect}")
    emit({"digest": expect, "pushed": True, "tags": tags})
    return 0


def cmd_platforms(args: argparse.Namespace) -> int:
    proc = run(["docker", "buildx", "imagetools", "inspect", args.image, "--raw"])
    try:
        index = json.loads(proc.stdout)
    except ValueError as exc:
        raise Fail(1, f"{args.image} did not return a manifest index") from exc
    found: dict[str, str] = {}
    for m in index.get("manifests", []):
        if "vnd.docker.reference.type" in (m.get("annotations") or {}):
            continue  # an attestation manifest, not a platform
        plat = m.get("platform") or {}
        found[f"{plat.get('os')}/{plat.get('architecture')}"] = m.get("digest", "")
    if set(found) != {"linux/amd64", "linux/arm64"}:
        raise Fail(1, f"expected linux/amd64 and linux/arm64, found {sorted(found)}")
    emit({**found, "amd64": found["linux/amd64"], "arm64": found["linux/arm64"]})
    return 0


# ------------------------------------------------------------------------------------------------ record

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "dk.release-image.v1.json"
SCHEMA_KEYWORDS = {"$schema", "$id", "title", "description", "type", "const", "enum", "pattern", "required",
                   "properties", "additionalProperties", "items", "minItems", "maxItems", "minimum"}
PLATFORM_ORDER = ["linux/amd64", "linux/arm64"]
REPO_URL = "https://github.com/data-kinetic/dkify"


def validate(value, schema: dict, where: str = "$") -> list[str]:
    """The JSON Schema keywords dk.release-image.v1 uses, and no others: an unknown keyword is an error, never
    silently ignored (the schema must not say more than this checks)."""
    problems = [f"{where}: unsupported schema keyword {k}" for k in schema if k not in SCHEMA_KEYWORDS]
    if "const" in schema and value != schema["const"]:
        problems.append(f"{where}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{where}: must be one of {schema['enum']}")
    kind = schema.get("type")
    checks = {"object": dict, "array": list, "string": str, "integer": int}
    if kind and (not isinstance(value, checks[kind]) or isinstance(value, bool)):
        return problems + [f"{where}: must be a {kind}"]
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        problems.append(f"{where}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, int) and not isinstance(value, bool) and value < schema.get("minimum", value):
        problems.append(f"{where}: below {schema['minimum']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", len(value)):
            problems.append(f"{where}: needs {schema.get('minItems', 0)}..{schema.get('maxItems', 'n')} items")
        for i, item in enumerate(value):
            problems += validate(item, schema.get("items", {}), f"{where}[{i}]")
    if isinstance(value, dict):
        problems += [f"{where}: missing {k}" for k in schema.get("required", []) if k not in value]
        props = schema.get("properties", {})
        for k, v in value.items():
            if k in props:
                problems += validate(v, props[k], f"{where}.{k}")
            elif schema.get("additionalProperties") is False:
                problems.append(f"{where}: unexpected {k}")
    return problems


def _pairs(values: list[str], what: str) -> dict[str, str]:
    out = {}
    for v in values:
        key, sep, val = v.partition("=")
        if not sep or key not in PLATFORM_ORDER:
            raise Fail(2, f"{what} {v!r} is not linux/<amd64|arm64>=<value>")
        out[key] = val
    return out


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def release_notes(rec: dict) -> str:
    ref, tag, ver = rec["reference"], rec["tag"], rec["version"]
    rows = "\n".join(f"| `{p['platform']}` | `{p['digest']}` |" for p in rec["platforms"])
    att = rec.get("attestations", {})
    extra = ""
    if att.get("provenance"):
        extra += f"\nBuild provenance: {att['provenance']}\n"
    for plat, url in sorted(att.get("sbom", {}).items()):
        extra += f"SBOM ({plat}): {url}\n"
    return f"""# dkify {ver} - image

Pin this image by digest:

```
{ref}
```

| Platform | Digest |
|---|---|
{rows}

Tags `{tag}` and `{rec['commit']}` point at the same digest and never move. Two cacheless builds of this commit gave the digest above before it was pushed.

## Run it

```
docker run --rm {ref} --version
docker run --rm -v "$PWD:/workspace" --user "$(id -u):$(id -g)" {ref} check
```

Install its wheel into your own environment (the image holds exactly one wheel, at `{rec['wheel']}`):

```
id=$(docker create {ref}) && docker cp "$id":/dkify/dist/. ./dist && docker rm "$id"
pip install ./dist/dkify-{ver}-py3-none-any.whl
```

## Verify where it came from

```
gh attestation verify oci://{ref} -R data-kinetic/dkify --source-ref refs/tags/{tag}
```
{extra}
## Links

- Commit: {REPO_URL}/commit/{rec['commit']}
- Run: {rec['run']}
- Guide: {REPO_URL}/blob/{tag}/image/README.md
- Changelog: {REPO_URL}/blob/{tag}/CHANGELOG.md
"""


def cmd_record(args: argparse.Namespace) -> int:
    m = re.fullmatch(r"v(\d+\.\d+\.\d+)", args.tag)
    if not m:
        raise Fail(2, f"--tag {args.tag!r} is not vX.Y.Z")
    digest = _digest_arg(args.digest, "--digest")
    plats = _pairs(args.platform, "--platform")
    if sorted(plats) != PLATFORM_ORDER:
        raise Fail(2, "--platform needs both linux/amd64=<digest> and linux/arm64=<digest>")
    for p, d in plats.items():
        _digest_arg(d, f"--platform {p}")
    repro = [_digest_arg(d, "--reproduced") for d in args.reproduced.split(",")]
    if len(set(repro)) != 1 or repro[0] != digest:
        raise Fail(1, f"the reproduced digests {repro} do not all equal {digest}")
    rec: dict = {
        "schema": "dk.release-image.v1", "image": IMAGE, "version": m.group(1), "tag": args.tag,
        "commit": args.commit, "digest": digest, "reference": f"{IMAGE}@{digest}", "tags": [args.tag, args.commit],
        "platforms": [{"platform": p, "digest": plats[p]} for p in PLATFORM_ORDER], "created": args.created,
        "reproduced": {"builds": len(repro), "digest": repro[0]},
        "wheel": f"/dkify/dist/dkify-{m.group(1)}-py3-none-any.whl", "run": args.run_url,
    }
    att: dict = {}
    if args.provenance:
        att["provenance"] = args.provenance
    if args.sbom:
        att["sbom"] = _pairs(args.sbom, "--sbom")
    if att:
        rec["attestations"] = att
    problems = validate(rec, json.loads(SCHEMA_PATH.read_text()))
    if problems:
        raise Fail(2, "the record is malformed: " + "; ".join(problems))
    notes = release_notes(rec)
    write_atomic(Path(args.out), json.dumps(rec, indent=2, sort_keys=True) + "\n")
    write_atomic(Path(args.notes), notes)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as fh:
            fh.write(notes + "\n")
    emit({"record": str(args.out), "notes": str(args.notes), "reference": rec["reference"]})
    return 0


# ------------------------------------------------------------------------------------------- github-release

def _gh(*args: str, check: bool = True, capture_stderr: bool = False) -> subprocess.CompletedProcess:
    repo = os.environ.get("GITHUB_REPOSITORY")
    return run(["gh", *args, *(["-R", repo] if repo else [])], check=check, capture_stderr=capture_stderr)


def cmd_github_release(args: argparse.Namespace) -> int:
    record_path, notes_path = Path(args.record), Path(args.notes)
    if record_path.name != "image.json":
        raise Fail(2, "the release asset is named after the record file: it must be image.json")
    try:
        rec = json.loads(record_path.read_text())
    except (OSError, ValueError) as exc:
        raise Fail(2, f"cannot read the record {record_path}: {exc}") from exc
    problems = validate(rec, json.loads(SCHEMA_PATH.read_text()))
    if problems:
        raise Fail(2, "the record is malformed: " + "; ".join(problems))
    if not notes_path.is_file():
        raise Fail(2, f"no notes file {notes_path}")
    tag = rec["tag"]
    view = _gh("release", "view", tag, "--json", "assets", check=False, capture_stderr=True)
    if view.returncode != 0:
        if not re.search(r"release not found|not found|404", view.stderr or "", re.I):
            raise Fail(1, f"could not look up release {tag}: {(view.stderr or '').strip()[:300]}")
        _gh("release", "create", tag, "--verify-tag", "--title", f"dkify {rec['version']}",
            "--notes-file", str(notes_path), str(record_path))
        emit({"tag": tag, "action": "created", "digest": rec["digest"]})
        return 0
    names = [a.get("name") for a in json.loads(view.stdout or "{}").get("assets", [])]
    if "image.json" in names:
        got = _gh("release", "download", tag, "--pattern", "image.json", "--output", "-")
        try:
            have = json.loads(got.stdout).get("digest")
        except ValueError:
            have = None
        if have == rec["digest"]:
            emit({"tag": tag, "action": "unchanged", "digest": rec["digest"]})
            return 0
        raise Fail(1, f"release {tag} already records {have}, not {rec['digest']}: a release never changes digest")
    _gh("release", "upload", tag, str(record_path))
    _gh("release", "edit", tag, "--notes-file", str(notes_path))
    emit({"tag": tag, "action": "completed", "digest": rec["digest"]})
    return 0


# ---------------------------------------------------------------------------------------------- reproduce

def cmd_reproduce(args: argparse.Namespace) -> int:
    m = TAG.match(args.tag)
    if not m:
        raise Fail(2, f"--tag {args.tag!r} is not vX.Y.Z")
    tag = m.group(1)
    commit = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}", check=False)
    if not commit:
        raise Fail(2, f"tag {tag} is not in this repository: fetch it (git fetch --tags) first")
    if args.expect:
        expected = _digest_arg(args.expect, "--expect")
    else:
        try:
            expected = resolve(f"{IMAGE}:{tag}")
        except Fail as exc:
            raise Fail(2, f"cannot resolve {IMAGE}:{tag}: {exc}") from exc
        if expected is None:
            raise Fail(2, f"{IMAGE}:{tag} does not exist in the registry: pass --expect DIGEST")
    ctx = resolve_context(commit, tag)
    with archived(ctx.commit) as tree:
        pins = pins_of(tree)
        out = tree.parent / "reproduce"
        out.mkdir()
        with builder(None, pins, args.cpuset) as name:
            got = build_image(ctx, tree, pins, ["linux/amd64", "linux/arm64"], "oci", out / "image.tar", name, True)
    equal = got == expected
    emit({"tag": tag, "commit": ctx.commit, "digest": got, "expected": expected, "equal": equal})
    if not equal:
        raise Fail(1, f"{tag} rebuilt to {got}, the release is {expected}")
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    remove_builder(args.builder)
    emit({"builder": args.builder, "removed": True})
    return 0


# ----------------------------------------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="release_image.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp: argparse.ArgumentParser, *, builder_opts: bool = True) -> None:
        sp.add_argument("--commit", default="HEAD", help="the commit to build (default HEAD)")
        sp.add_argument("--ref", help="the ref being built: refs/tags/vX.Y.Z, vX.Y.Z or a commit "
                                      "(default $GITHUB_REF, else the one v* tag at the commit)")
        if builder_opts:
            sp.add_argument("--cpuset", help="CPUs for the builder (docker --cpuset-cpus style, e.g. 0-1)")

    sp = sub.add_parser("context", help="what a build of a commit is: version, commit, epoch, pins")
    common(sp, builder_opts=False)
    sp.add_argument("--release", action="store_true", help="refuse (exit 2) unless the commit is a releasable tag")
    sp.set_defaults(fn=cmd_context)

    sp = sub.add_parser("build", help="one build: load into Docker, write an OCI tarball, or push by digest")
    common(sp)
    sp.add_argument("--platform", required=True, help="linux/amd64, linux/arm64 or both, comma separated")
    sp.add_argument("--load", metavar="NAME", help="load the image into the local Docker store as NAME")
    sp.add_argument("--oci", metavar="PATH", help="write an OCI layout tarball to PATH")
    sp.add_argument("--push-by-digest", action="store_true", help="push untagged to ghcr.io (needs docker login)")
    sp.add_argument("--builder", metavar="NAME", help="a builder you own: created if absent, never removed here")
    sp.add_argument("--no-cache", action="store_true", help="build without cache")
    sp.set_defaults(fn=cmd_build)

    sp = sub.add_parser("verify-reproducible", help="two cacheless builds in fresh builders must give one digest")
    common(sp)
    sp.add_argument("--platform", required=True, help="linux/amd64, linux/arm64 or both, comma separated")
    sp.add_argument("--keep-builder", metavar="NAME", help="keep the second builder as NAME (cleanup removes it)")
    sp.set_defaults(fn=cmd_verify_reproducible)

    sp = sub.add_parser("smoke", help="run the image: version, help, user, init and sync as two uids, wheel depot")
    sp.add_argument("--image", required=True, help="an image reference or a locally loaded name")
    sp.add_argument("--platform", required=True, help="linux/amd64 or linux/arm64")
    sp.add_argument("--version", required=True, help="the expected X.Y.Z")
    sp.add_argument("--commit", required=True, help="the expected 40-hex commit")
    sp.set_defaults(fn=cmd_smoke)

    sp = sub.add_parser("publish", help="push by digest, then tag; never moves an existing tag")
    common(sp, builder_opts=False)
    sp.add_argument("--expect", required=True, metavar="DIGEST", help="the reproduced index digest")
    sp.add_argument("--tag", action="append", default=[], metavar="T", help="a tag to add (repeatable)")
    sp.add_argument("--builder", metavar="NAME", help="a builder you own (its cache is reused)")
    sp.set_defaults(fn=cmd_publish)

    sp = sub.add_parser("platforms", help="the per-platform digests of a pushed index")
    sp.add_argument("--image", required=True, metavar="IMAGE@DIGEST", help="the index reference")
    sp.set_defaults(fn=cmd_platforms)

    sp = sub.add_parser("record", help="write the dk.release-image.v1 record and the release notes")
    sp.add_argument("--tag", required=True, help="vX.Y.Z")
    sp.add_argument("--commit", required=True, help="the 40-hex commit")
    sp.add_argument("--digest", required=True, help="the multi-platform index digest")
    sp.add_argument("--platform", action="append", default=[], metavar="P=D", help="linux/amd64=sha256:... (both)")
    sp.add_argument("--created", required=True, help="the commit time, YYYY-MM-DDTHH:MM:SSZ")
    sp.add_argument("--reproduced", required=True, metavar="Da,Db", help="the digests of the reproducibility builds")
    sp.add_argument("--run-url", required=True, help="the workflow run that published it")
    sp.add_argument("--provenance", help="URL of the provenance attestation")
    sp.add_argument("--sbom", action="append", default=[], metavar="P=URL", help="a platform's SBOM attestation URL")
    sp.add_argument("--out", required=True, help="where to write image.json")
    sp.add_argument("--notes", required=True, help="where to write the release notes")
    sp.add_argument("--summary", help="append the notes to this file (the job summary)")
    sp.set_defaults(fn=cmd_record)

    sp = sub.add_parser("github-release", help="the tag's GitHub Release: notes and image.json only")
    sp.add_argument("--record", required=True, metavar="image.json", help="the record written by `record`")
    sp.add_argument("--notes", required=True, metavar="notes.md", help="the release notes")
    sp.set_defaults(fn=cmd_github_release)

    sp = sub.add_parser("reproduce", help="rebuild a release tag once, without cache, and compare its digest")
    sp.add_argument("--tag", required=True, metavar="vX.Y.Z", help="the release tag (fetched locally)")
    sp.add_argument("--expect", metavar="DIGEST", help="the digest to match (default: the registry's tag)")
    sp.add_argument("--cpuset", help="CPUs for the builder (e.g. 0-1)")
    sp.set_defaults(fn=cmd_reproduce)

    sp = sub.add_parser("cleanup", help="remove a builder by its exact name")
    sp.add_argument("--builder", required=True, metavar="NAME", help="the builder to remove")
    sp.set_defaults(fn=cmd_cleanup)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except Fail as exc:
        log(f"release_image: {exc}")
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
