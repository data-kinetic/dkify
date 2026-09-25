"""Running the checks a tag declares.

Results share a vocabulary with the distributor's verification gates — same `GateResult`
record, same ledger event — so a tag failure and a `pytest` failure appear as the same
kind of thing on the same dashboard, which is what they are.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dkify.tags.model import Enforcement, Tag, TagFile

Status = Literal["pass", "fail", "skip"]

#: Directories no tag check should ever walk. Reading a `.venv` or `node_modules` for a
#: credential-shaped string finds one in somebody else's package and reports it as this
#: project's defect.
_NEVER_WALK = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", "dist", "build", ".dk/runs", ".dk/telemetry",
}


@dataclass
class CheckResult:
    tag_id: str
    index: int
    kind: str
    status: Status
    message: str = ""
    files: list[str] = None  # type: ignore[assignment]
    severity: str = "error"

    def __post_init__(self) -> None:
        if self.files is None:
            self.files = []


def _walk(root: Path) -> list[str]:
    out: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if any(part in _NEVER_WALK for part in rel.split("/")):
            continue
        if rel.startswith(".dk/runs/") or rel.startswith(".dk/telemetry/"):
            continue
        out.append(rel)
    return sorted(out)


def in_scope(tag: Tag, files: list[str]) -> list[str]:
    return [f for f in files if tag.scope.matches(f)]


def run_check(
    tag: Tag, index: int, check: Enforcement, root: Path, files: list[str]
) -> CheckResult:
    common = {"tag_id": tag.id, "index": index, "kind": check.kind, "severity": tag.severity}

    if check.kind == "manual":
        # Reported as SKIP, never PASS. Migration debt has to be visible, or a tag that
        # nobody has written a check for looks green forever — which is the state this
        # whole module exists to end.
        return CheckResult(**common, status="skip", message=check.note or "no check written yet")

    if check.kind == "grep":
        try:
            pattern = re.compile(check.pattern)
        except re.error as exc:
            return CheckResult(**common, status="fail", message=f"bad pattern: {exc}")
        # Matched line by line. A line may opt out of ONE tag by naming it —
        # `# dk:allow NOLOG stdout is the contract` — so an exception is read where it
        # is made, and an allowance for one constraint cannot quietly cover another.
        # A blanket exclude would drop the whole file from the scope instead.
        allow = re.compile(rf"dk:allow\s+{re.escape(tag.id)}\b")
        hits: list[str] = []
        for rel in files:
            try:
                text = (root / rel).read_text(errors="ignore")
            except OSError:
                continue
            if any(pattern.search(line) and not allow.search(line)
                   for line in text.splitlines()):
                hits.append(rel)
        found = bool(hits)
        ok = (not found) if check.must == "absent" else found
        detail = check.message or (
            f"pattern found in {len(hits)} file(s)" if check.must == "absent"
            else "pattern found in no in-scope file"
        )
        return CheckResult(**common, status="pass" if ok else "fail",
                           message="" if ok else detail, files=hits[:20])

    if check.kind == "file_exists":
        exists = (root / check.path).exists()
        ok = exists if check.must == "present" else not exists
        return CheckResult(**common, status="pass" if ok else "fail",
                           message="" if ok else f"{check.path} "
                                                 f"{'is missing' if check.must == 'present' else 'should not exist'}")

    command = check.run if check.kind == "command" else f"pytest {check.selector}".strip()
    try:
        proc = subprocess.run(  # noqa: S602 — the command comes from the project's own config
            command, shell=True, cwd=str(root), capture_output=True, text=True,
            timeout=300, check=False,
        )
    except subprocess.TimeoutExpired:
        return CheckResult(**common, status="fail", message=f"TIMEOUT: {command}")
    ok = proc.returncode == check.must_exit
    tail = (proc.stdout or proc.stderr or "").strip().splitlines()
    return CheckResult(**common, status="pass" if ok else "fail",
                       message="" if ok else f"exit {proc.returncode}: {tail[-1] if tail else command}")


def run_tags(
    tagfile: TagFile,
    root: Path,
    *,
    only: list[str] | None = None,
    changed: list[str] | None = None,
    include_inactive: bool = False,
) -> list[CheckResult]:
    """Every active tag's checks.

    `changed` scopes to a set of paths — `git diff --name-only` in practice. That is what
    makes a per-edit hook viable: running every project-wide grep on each `Write` would
    make the hook slower than the edit.
    """
    files = changed if changed is not None else _walk(root)
    tags = tagfile.tags if include_inactive else tagfile.active_tags()
    if only:
        wanted = {t.strip("[]") for t in only}
        tags = [t for t in tags if t.id in wanted]

    results: list[CheckResult] = []
    for tag in tags:
        scoped = in_scope(tag, files)
        for i, check in enumerate(tag.enforce):
            # A file-scoped check with nothing in scope is a SKIP, not a pass. `--changed`
            # narrows the file set, and reporting "no in-scope files" as green would make
            # a hook that touched one unrelated file claim the whole tag verified.
            #
            # This applies to `command` and `pytest` checks exactly as it does to `grep`:
            # a plan-activated tag whose command targets files a later task has not
            # written yet (`pytest tests/test_x.py`, `mypy --strict`) must not BLOCK an
            # edit to something outside its scope. An unscoped tag (no `include` glob)
            # matches every file, so it keeps running as long as the change touches
            # anything at all — only a genuinely out-of-scope change is skipped.
            if check.kind in ("grep", "command", "pytest") and not scoped:
                results.append(CheckResult(
                    tag_id=tag.id, index=i, kind=check.kind, status="skip",
                    severity=tag.severity, message="no in-scope files in this change",
                ))
                continue
            results.append(run_check(tag, i, check, root, scoped))
    return results


def failures(results: list[CheckResult], severity: str = "error") -> list[CheckResult]:
    order = {"error": 0, "warn": 1, "info": 2}
    floor = order.get(severity, 0)
    return [r for r in results if r.status == "fail" and order.get(r.severity, 0) <= floor]
