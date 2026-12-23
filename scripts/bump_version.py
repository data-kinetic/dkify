#!/usr/bin/env python3
"""Bump dkify's version, on request only: `uv run scripts/bump_version.py minor --pr`.

The version is pyproject.toml's, mirrored in src/dkify/__init__.py so `dkify --version` answers
without reading package metadata (its 60 ms budget); a test holds the two equal. This writes the
new version to both, refreshes uv.lock, and adds a CHANGELOG.md section listing what landed on main
since the last v* tag. With --pr it commits on chore/release-vX.Y.Z and opens the PR, so CI runs
on it like any other PR. When it merges, .github/workflows/tag-version.yml tags main vX.Y.Z.

A release produces the container image ghcr.io/data-kinetic/dkify (pinned by digest, with provenance and an
SBOM), plus image.json and notes in the workflow summary and 90-day record artifact: tag-version.yml starts
release-image on the new tag (containers/dkify/README.md has the owner's steps). A GitHub Release is cut from the same
tag, with the package's changelog section as its notes and the image digest named in them (the owner lifted the
2026-10-05 and 2026-10-21 freeze on 2026-11-16; v3.22.0 was the first), and wheel release assets stay unpublished
while package-release is disabled. Install a tagged version with DKIFY_REF=vX.Y.Z.

    scripts/bump_version.py patch|minor|major|X.Y.Z [--dry-run] [--pr]
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
TABLE = re.compile(r"(?m)^\[([^\]]+)\]\s*$")
VERSION_LINE = re.compile(r'(?m)^version = "([^"]+)"')
DUNDER = re.compile(r'(?m)^(__version__ = ")([^"]+)(")')
SKIP = re.compile(r"^(Merge |chore\(release\): v\d+\.\d+\.\d+$)")
MERGE_PR = re.compile(r"^Merge pull request #(\d+) from \S+$")
MERGE_TITLED = re.compile(r"^Merge #(\d+): (.*)$")
UNRELEASED = re.compile(r"## Unreleased\n+(.*?)(?=^## |\Z)", re.S | re.M)
AUTHOR = {"GIT_AUTHOR_NAME": "Dkify by Data Kinetic", "GIT_AUTHOR_EMAIL": "dkify@datakinetic.com",
          "GIT_COMMITTER_NAME": "Dkify by Data Kinetic", "GIT_COMMITTER_EMAIL": "dkify@datakinetic.com"}
TRAILER = "Buy the ticket. Take the ride.\n\nCo-Authored-By: Dkify <dkify@datakinetic.com>"


def regenerate_standalone_lock(root: Path) -> None:
    """Refresh the uv.lock the standalone repo ships.

    Inside the monorepo uv resolves against the workspace root and leaves packages/py/dkify/uv.lock
    stale, so the split tree fails `uv lock --check` on arrival. Lock a copy outside the workspace and
    copy the result back; the publish workflow checks the file that ships, not the workspace lock.
    """
    with tempfile.TemporaryDirectory(prefix="dkify-lock-") as tmp:
        dest = Path(tmp) / "dkify"
        shutil.copytree(root, dest, ignore=shutil.ignore_patterns(
            ".venv", "uv.lock", "__pycache__", "*.pyc", ".git", ".pytest_cache", "dist", "build"))
        subprocess.run(["uv", "lock", "--quiet"], cwd=dest, check=True)
        shutil.copy2(dest / "uv.lock", root / "uv.lock")


def next_version(current: str, part: str) -> str:
    """`part` is patch, minor, major or an exact X.Y.Z, which must be newer than `current`."""
    m = VERSION.match(current)
    if not m:
        raise ValueError(f"current version {current!r} is not X.Y.Z")
    major, minor, patch = map(int, m.groups())
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    exact = VERSION.match(part)
    if not exact:
        raise ValueError(f"{part!r} is not patch, minor, major or X.Y.Z")
    if tuple(map(int, exact.groups())) <= (major, minor, patch):
        raise ValueError(f"{part} is not newer than {current}")
    return part


def _project_table(pyproject: str) -> tuple[int, int]:
    """Start and end offsets of the [project] table's body."""
    tables = list(TABLE.finditer(pyproject))
    for i, t in enumerate(tables):
        if t.group(1).strip() == "project":
            return t.end(), tables[i + 1].start() if i + 1 < len(tables) else len(pyproject)
    raise ValueError("no [project] table in pyproject.toml")


def read_version(pyproject: str) -> str:
    start, end = _project_table(pyproject)
    m = VERSION_LINE.search(pyproject, start, end)
    if not m:
        raise ValueError("no version under [project] in pyproject.toml")
    return m.group(1)


def write_version(pyproject: str, version: str) -> str:
    start, end = _project_table(pyproject)
    m = VERSION_LINE.search(pyproject, start, end)
    if not m:
        raise ValueError("no version under [project] in pyproject.toml")
    return pyproject[:m.start(1)] + version + pyproject[m.end(1):]


def write_dunder(init: str, version: str) -> str:
    if not DUNDER.search(init):
        raise ValueError("no __version__ in src/dkify/__init__.py")
    return DUNDER.sub(lambda m: m.group(1) + version + m.group(3), init, count=1)


def git(*args: str, cwd: Path = ROOT, env: dict | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, **(env or {})}).stdout


def landed_since_last_tag(cwd: Path = ROOT) -> list[str]:
    """One entry per first-parent change since the newest reachable v* tag; none when there is no tag.

    The monorepo carries no v* tags (its releases are tagged in the standalone dkify tree), so the curated
    `## Unreleased` section is the release. Returning nothing here is what keeps the whole history out of it.
    """
    try:
        since = git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", cwd=cwd).strip()
    except subprocess.CalledProcessError:
        return []
    entries: list[str] = []
    for sha in git("log", "--first-parent", "--format=%H", f"{since}..HEAD", cwd=cwd).splitlines():
        subject = git("log", "-1", "--format=%s", sha, cwd=cwd).strip()
        if pr := MERGE_PR.match(subject):
            title = pr_title(cwd, sha)
            if title:
                suffix = f" (#{pr.group(1)})"
                entries.append(title if title.endswith(suffix) else title + suffix)
            continue
        if titled := MERGE_TITLED.match(subject):
            entries.append(f"{titled.group(2)} (#{titled.group(1)})")
        elif subject and not SKIP.match(subject):
            entries.append(subject)
    return entries


def pr_title(cwd: Path, merge_sha: str) -> str | None:
    """The merge's last non-merge commit subject: what the merged pull request actually did."""
    try:
        subjects = git("log", "--no-merges", "--format=%s", f"{merge_sha}^1..{merge_sha}", cwd=cwd).splitlines()
    except subprocess.CalledProcessError:
        return None
    subjects = [s for s in subjects if s and not SKIP.match(s)]
    return subjects[-1] if subjects else None


def changelog_section(version: str, entries: list[str], day: datetime.date) -> str:
    lines = [f"## {version} ({day.isoformat()})", ""]
    lines += [f"- {e}" for e in entries] or ["- No changes recorded."]
    return "\n".join(lines) + "\n"


def release_section(existing: str, section: str) -> tuple[str, str]:
    """The new version section, then the body that follows it (newest first under one header).

    Curated `## Unreleased` notes open the release. When those notes are the whole release, the generated
    `- No changes recorded.` placeholder is dropped rather than contradicting them.
    """
    body = existing.split("\n", 1)[1].lstrip("\n") if existing.startswith("# Changelog") else existing
    body = re.sub(r"^One section per version tag.*\n\n?", "", body)
    unreleased = UNRELEASED.match(body)
    if unreleased and unreleased.group(1).strip():
        title, entries = section.split("\n\n", 1)
        notes, tail = unreleased.group(1).strip(), entries.strip()
        if tail == "- No changes recorded.":
            tail = ""
        new = f"{title}\n\n{notes}" + (f"\n\n{tail}" if tail else "") + "\n"
        return new, body[unreleased.end():]
    return section, body


def prepend_changelog(existing: str, section: str) -> str:
    head = "# Changelog\n\nOne section per version tag (`scripts/bump_version.py`). Newest first.\n"
    new, body = release_section(existing, section)
    return f"{head}\n{new}" + (f"\n{body}" if body.strip() else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("part", help="patch, minor, major, or an exact X.Y.Z")
    ap.add_argument("--dry-run", action="store_true", help="print the new version and changelog; write nothing")
    ap.add_argument("--pr", action="store_true", help="commit on chore/release-vX.Y.Z, push, and open the PR")
    args = ap.parse_args(argv)

    pyproject_path, changelog_path = ROOT / "pyproject.toml", ROOT / "CHANGELOG.md"
    init_path = ROOT / "src" / "dkify" / "__init__.py"
    pyproject = pyproject_path.read_text()
    current = read_version(pyproject)
    try:
        new = next_version(current, args.part)
    except ValueError as exc:
        print(f"bump_version: {exc}", file=sys.stderr)
        return 2
    entries = landed_since_last_tag()
    section = changelog_section(new, entries, datetime.date.today())
    existing = changelog_path.read_text() if changelog_path.exists() else ""
    release, _ = release_section(existing, section)
    print(f"dkify {current} -> {new}\n\n{release}")
    if not entries:
        print("bump_version: no v* tag is reachable, so no entries are generated; the curated Unreleased notes "
              "are the release.", file=sys.stderr)
    if args.dry_run:
        return 0
    if args.pr and git("status", "--porcelain").strip():
        print("bump_version: the working tree is not clean; commit or stash first", file=sys.stderr)
        return 2

    pyproject_path.write_text(write_version(pyproject, new))
    init_path.write_text(write_dunder(init_path.read_text(), new))
    changelog_path.write_text(prepend_changelog(existing, section))
    subprocess.run(["uv", "lock", "--quiet"], cwd=ROOT, check=True)
    regenerate_standalone_lock(ROOT)
    if not args.pr:
        print("Wrote pyproject.toml, src/dkify/__init__.py, uv.lock and CHANGELOG.md. Review, then commit, or re-run with --pr.")
        return 0

    branch = f"chore/release-v{new}"
    git("switch", "-c", branch)
    git("add", "pyproject.toml", "uv.lock", "CHANGELOG.md", "src/dkify/__init__.py")
    git("commit", "-q", "-m", f"chore(release): v{new}\n\n{section}\n{TRAILER}", env=AUTHOR)
    git("push", "-q", "-u", "origin", branch)
    subprocess.run(["gh", "pr", "create", "--base", "main", "--head", branch, "--title", f"chore(release): v{new}",
                    "--body", f"Version bump requested: {current} → **{new}**. When this merges, "
                    f"`tag-version.yml` tags `main` as `v{new}`; the GitHub Release is cut from that tag afterwards "
                    f"(tag only, no wheel assets).\n\n{section}"],
                   cwd=ROOT, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
