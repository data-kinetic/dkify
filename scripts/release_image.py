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
        input_text: str | None = None) -> subprocess.CompletedProcess:
    """Run a child; stdout is captured, stderr is inherited (progress). A missing tool is exit 2."""
    try:
        proc = subprocess.run(cmd, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, input=input_text,
                              check=False)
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
