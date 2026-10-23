"""The release image's inputs are all pinned (FR-006, FR-007, FR-010, FR-012, SC-007).

Each rule is a function over text, so the same rule runs on the real file (it must find nothing) and on a copy with
one planted violation (it must find that). A rule that never fires on a plant would be green because it is absent.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IMAGE = ROOT / "containers" / "dkify"
DIGEST = r"@sha256:[0-9a-f]{64}"
LABELS = (
    "source", "revision", "version", "created", "title", "description", "licenses", "url", "documentation",
)


def _logical_lines(text: str) -> list[str]:
    """Dockerfile instructions with line continuations joined and comments dropped."""
    out: list[str] = []
    buf = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not buf and (not line or line.startswith("#")):
            continue
        if line.startswith("#"):
            continue
        if line.endswith("\\"):
            buf += line[:-1] + " "
            continue
        out.append(buf + line)
        buf = ""
    if buf:
        out.append(buf)
    return out


def _stages(text: str) -> list[list[str]]:
    stages: list[list[str]] = []
    for line in _logical_lines(text):
        if line.upper().startswith("FROM "):
            stages.append([line])
        elif stages:
            stages[-1].append(line)
    return stages


def dockerfile_problems(text: str, uv_version: str) -> list[str]:
    problems: list[str] = []
    first = text.splitlines()[0] if text else ""
    if not re.fullmatch(rf"# syntax=docker/dockerfile:\d+\.\d+\.\d+{DIGEST}", first):
        problems.append("the syntax line is not a pinned frontend image")
    lines = _logical_lines(text)
    aliases = {m.group(1) for ln in lines if (m := re.search(r" AS (\w+)$", ln, re.I))}
    for line in lines:
        m = re.match(r"ARG (\w*_IMAGE)=(\S+)$", line)
        if m and not re.search(DIGEST + "$", m.group(2)):
            problems.append(f"{m.group(1)} is not pinned by digest")
        m = re.match(r"FROM (\S+)", line, re.I)
        if m and not m.group(1).startswith("${") and m.group(1) not in aliases and not re.search(DIGEST + "$", m.group(1)):
            problems.append(f"FROM {m.group(1)} is not pinned by digest")
    uv = [ln for ln in lines if ln.startswith("ARG UV_IMAGE=")]
    if not uv or f"/uv:{uv_version}@" not in uv[0]:
        problems.append(f"UV_IMAGE is not uv {uv_version} (.github/uv-version.toml)")
    snap = [ln for ln in lines if ln.startswith("ARG DEBIAN_SNAPSHOT=")]
    if not snap or not re.fullmatch(r"ARG DEBIAN_SNAPSHOT=\d{8}T\d{6}Z", snap[0]):
        problems.append("DEBIAN_SNAPSHOT is not a dated snapshot")
    for line in lines:
        for m in re.finditer(r"apt-get(?! --snapshot \"\$DEBIAN_SNAPSHOT\")\s+(update|install)", line):
            problems.append(f"apt-get {m.group(1)} without --snapshot")
        for command in line.split(";"):
            if 'apt-get --snapshot "$DEBIAN_SNAPSHOT" update' in command and "-o Acquire::Check-Valid-Until=false" not in command:
                problems.append("the fixed snapshot update still expires with Valid-Until")
        if re.search(r"--allow-unauthenticated|AllowInsecureRepositories|AllowUnauthenticated|trusted=yes|Check-Date=false", line, re.I):
            problems.append("apt authentication or all date checks are disabled")
        if re.search(r"sources\.list|\bdeb (https?|\[)|deb\.debian\.org|apt-key|add-apt-repository", line):
            problems.append("a live apt source is configured")
    for stage in _stages(text):
        body = "\n".join(stage)
        if re.search(r"\b(apt-get|useradd|pip install|uv build)\b", body) and "ARG SOURCE_DATE_EPOCH" not in body:
            problems.append(f"stage `{stage[0]}` installs without ARG SOURCE_DATE_EPOCH")
    if not any("uv build" in ln and "--require-hashes" in ln and "--build-constraint" in ln for ln in lines):
        problems.append("uv build is not run with --build-constraint and --require-hashes")
    for ln in lines:
        if "pip install" in ln:
            for part in ln.split(";"):
                if "pip install" in part and "--require-hashes" not in part and "--no-index" not in part:
                    problems.append("a pip install is neither hash-checked nor offline")
    users = [ln.split(None, 1)[1] for ln in lines if ln.startswith("USER ")]
    if not users or users[-1].split(":")[0] in ("0", "root"):
        problems.append("the image runs as root")
    joined = "\n".join(lines)
    for key in LABELS:
        if f"org.opencontainers.image.{key}=" not in joined:
            problems.append(f"label org.opencontainers.image.{key} is missing")
    return problems


def dockerignore_problems(text: str) -> list[str]:
    rules = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    problems = []
    if not rules or rules[0] != "*":
        problems.append("the dockerignore is not an allowlist (first rule must be `*`)")
    if "src/dkify/_build.json" not in rules:
        problems.append("src/dkify/_build.json is not excluded")
    return problems


def constraints_problems(text: str) -> list[str]:
    """Every requirement is `name==version` carrying at least one sha256 hash."""
    body = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    entries = re.split(r"\n(?=\S)", body.strip())
    problems = []
    if not entries or entries == [""]:
        return ["no requirements"]
    for entry in entries:
        head = entry.split()[0]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][^\s]*", head):
            problems.append(f"{head} is not pinned with ==")
        if not re.search(r"--hash=sha256:[0-9a-f]{64}", entry):
            problems.append(f"{head} has no hash")
    return problems


def builder_problems(text: str) -> list[str]:
    data = tomllib.loads(text)
    problems = []
    for key in ("buildkit", "binfmt"):
        if not re.search(DIGEST + "$", str(data.get(key, ""))):
            problems.append(f"{key} is not pinned by digest")
    return problems


@pytest.fixture(scope="module")
def uv_version() -> str:
    cfg = tomllib.loads((ROOT / ".github" / "uv-version.toml").read_text())
    return cfg["required-version"].lstrip("=")


@pytest.fixture(scope="module")
def dockerfile() -> str:
    return (IMAGE / "Dockerfile").read_text()


def test_the_real_definition_has_no_problems(dockerfile: str, uv_version: str) -> None:
    assert dockerfile_problems(dockerfile, uv_version) == []
    assert dockerignore_problems((IMAGE / "Dockerfile.dockerignore").read_text()) == []
    assert constraints_problems((IMAGE / "build-constraints.txt").read_text()) == []
    assert builder_problems((IMAGE / "builder.toml").read_text()) == []


def _plant(text: str, old: str, new: str) -> str:
    assert old in text, f"the plant target {old!r} is not in the file"
    return text.replace(old, new, 1)


DOCKERFILE_PLANTS = {
    "unpinned frontend": (r"# syntax=docker/dockerfile:1.27.1@sha256:[0-9a-f]{64}", "# syntax=docker/dockerfile:1", "pinned frontend"),
    "unpinned base": (r"@sha256:a2b82f3c[0-9a-f]{56}", "", "PYTHON_IMAGE is not pinned"),
    "unpinned FROM": ("FROM ${UV_IMAGE} AS uv", "FROM ghcr.io/astral-sh/uv:latest AS uv", "FROM ghcr.io/astral-sh/uv:latest"),
    "other uv": ("uv:0.12.23@", "uv:0.12.22@", "UV_IMAGE is not uv"),
    "live apt update": ('apt-get --snapshot "$DEBIAN_SNAPSHOT" update', "apt-get update", "without --snapshot"),
    "expiring snapshot": (" -o Acquire::Check-Valid-Until=false", "", "still expires"),
    "unauthenticated packages": ("--no-install-recommends git", "--allow-unauthenticated --no-install-recommends git", "authentication"),
    "all date checks disabled": ("Acquire::Check-Valid-Until=false", "Acquire::Check-Date=false", "all date checks"),
    "live apt source": ("git config --system", "echo 'deb http://deb.debian.org/debian trixie main' > /etc/apt/sources.list; git config --system", "live apt source"),
    "undated snapshot": ("DEBIAN_SNAPSHOT=20261015T000000Z", "DEBIAN_SNAPSHOT=latest", "dated snapshot"),
    "no epoch in os stage": ("ARG DEBIAN_SNAPSHOT=20261015T000000Z\n# useradd writes the shadow date from SOURCE_DATE_EPOCH, so the stage must declare it.\nARG SOURCE_DATE_EPOCH\n", "ARG DEBIAN_SNAPSHOT=20261015T000000Z\n", "without ARG SOURCE_DATE_EPOCH"),
    "unhashed build": ("--build-constraint containers/dkify/build-constraints.txt --require-hashes", "--build-constraint containers/dkify/build-constraints.txt", "uv build is not run"),
    "unhashed pip": ("--no-deps --require-hashes -r /tmp/requirements.txt", "--no-deps -r /tmp/requirements.txt", "neither hash-checked"),
    "root user": ("USER 10001:10001", "USER root", "runs as root"),
    "missing label": ('org.opencontainers.image.licenses="Apache-2.0 AND MIT-0" \\\n', "", "licenses is missing"),
}


@pytest.mark.parametrize("name", sorted(DOCKERFILE_PLANTS))
def test_each_dockerfile_rule_fails_on_a_plant(name: str, dockerfile: str, uv_version: str) -> None:
    old, new, expect = DOCKERFILE_PLANTS[name]
    if old.startswith("#") or old.startswith("@"):
        mutated = re.sub(old, new, dockerfile, count=1)
        assert mutated != dockerfile
    else:
        mutated = _plant(dockerfile, old, new)
    problems = dockerfile_problems(mutated, uv_version)
    assert any(expect in p for p in problems), problems


def test_a_dockerignore_that_is_not_an_allowlist_fails() -> None:
    text = (IMAGE / "Dockerfile.dockerignore").read_text()
    assert dockerignore_problems(text.replace("\n*\n", "\n.git\n", 1))
    assert dockerignore_problems(text.replace("src/dkify/_build.json\n", ""))


def test_an_unhashed_or_unpinned_build_constraint_fails() -> None:
    text = (IMAGE / "build-constraints.txt").read_text()
    no_hash = re.sub(r" \\\n\s+--hash=sha256:[0-9a-f]{64}", "", text)
    assert any("no hash" in p for p in constraints_problems(no_hash))
    loose = re.sub(r"^hatchling==1\.32\.4", "hatchling>=1.32", text, count=1, flags=re.M)
    assert loose != text
    assert any("not pinned" in p for p in constraints_problems(loose))


def test_an_unpinned_builder_input_fails() -> None:
    text = (IMAGE / "builder.toml").read_text()
    assert builder_problems(re.sub(DIGEST, "", text, count=1))
