"""Render a pull request body from the repository's template and the records behind it.

One renderer, used by `dkify land`; the swarm's draft-PR writer follows it in this feature. Every value
comes from a record: a field the renderer cannot derive is written as `null` or `unavailable`, never
guessed. The header is the seven-key machine block the review runbook documents; the six sections are
the template's own.

Adopted from `data-kinetic/dk`, branch `039-land-pr-template`, commit `06b83789`, path
`packages/py/dkify/src/dkify/prtemplate.py` (feature `040-land-pr-template`, intent 039). The only change
on adoption is this paragraph.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

HEADER_KEYS = ("lane", "hot_paths", "intent", "stage", "size", "gate", "risk")
HOT = (
    (re.compile(r"(^|/)(pnpm-lock\.yaml|uv\.lock|Cargo\.lock)$|(^|/)[^/]+\.lock$"), "lockfile"),
    (re.compile(r"^\.github/workflows/"), "workflow"),
    (re.compile(r"(^|/)Dockerfile$|(^|/)k8s/|(^|/)compose\.ya?ml$"), "image"),
)
STAGE_POINTER = re.compile(r"^\*\*Current stage pointer\*\*:\s*Stage\s+(\d+)", re.M)
EXIT_GATE = re.compile(r"^\*\*Exit gate\*\*:\s*(.+)$", re.M)


def _git(project: Path, *args: str) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(project), *args], capture_output=True, text=True, timeout=120
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def _frontmatter(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    out: dict[str, object] = {}
    for line in text[3:end].splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            continue
        value = value.strip().strip('"')
        if value.startswith("["):
            try:
                out[key.strip()] = json.loads(value.replace("'", '"'))
            except json.JSONDecodeError:
                out[key.strip()] = []
        elif value:
            out[key.strip()] = value
    return out


def _spec_title(fdir: Path) -> str:
    spec = fdir / "spec.md"
    if spec.is_file():
        for line in spec.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                return line[2:].split(":", 1)[-1].strip()
    return fdir.name


def _stage(fdir: Path) -> int | None:
    status = fdir / "stage-status.md"
    if not status.is_file():
        return None
    hit = STAGE_POINTER.search(status.read_text(encoding="utf-8"))
    return int(hit.group(1)) if hit else None


def _acceptance(fdir: Path, stage: int | None) -> str:
    status = fdir / "stage-status.md"
    if not status.is_file():
        return ""
    text = status.read_text(encoding="utf-8")
    if stage is not None:
        start = text.find(f"## Stage {stage} ")
        if start >= 0:
            hit = EXIT_GATE.search(text, start)
            return hit.group(1).strip() if hit else ""
    hit = EXIT_GATE.search(text)
    return hit.group(1).strip() if hit else ""


def _intent_for(project: Path, feature: str) -> dict[str, object]:
    for path in sorted((project / ".dk" / "intents").glob("*.md")):
        meta = _frontmatter(path)
        features = meta.get("features")
        if isinstance(features, list) and feature in features:
            return {"id": str(meta.get("id") or ""), "title": str(meta.get("title") or "")}
    return {}


def _size(project: Path, base: str, head: str) -> dict[str, int] | None:
    if not base or not head:
        return None
    rows = _git(project, "diff", "--numstat", f"{base}...{head}").splitlines()
    if not rows:
        return None
    add = delete = 0
    for row in rows:
        parts = row.split("\t")
        if len(parts) < 3:
            continue
        add += int(parts[0]) if parts[0].isdigit() else 0
        delete += int(parts[1]) if parts[1].isdigit() else 0
    return {"files": len(rows), "additions": add, "deletions": delete}


def _hot_paths(project: Path, base: str, head: str) -> list[str] | None:
    if not base or not head:
        return None
    files = [
        r.split("\t")[-1]
        for r in _git(project, "diff", "--name-only", f"{base}...{head}").splitlines()
    ]
    if not files:
        return None
    hits = sorted({label for f in files for pattern, label in HOT if pattern.search(f)})
    return hits


def _attempt(project: Path, feature: str, head: str) -> dict[str, object] | None:
    log = project / ".dk" / "runs" / "tasks.jsonl"
    if not log.is_file():
        return None
    best: dict[str, object] | None = None
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("feature") == feature and row.get("commit") == head:
            best = row
    return best


def render(project: Path, fdir: Path, base: str, head: str, attempt: int = 1) -> str:
    feature = fdir.name
    intent = _intent_for(project, feature)
    stage = _stage(fdir)
    size = _size(project, base, head)
    hot = _hot_paths(project, base, head)
    row = _attempt(project, feature, head)
    if row is None:
        gate = {"head": head, "result": "unavailable", "receipt": None}
    else:
        ok = row.get("outcome") == "done"
        run_id = str(row.get("run_id") or "")
        gate = {
            "head": head,
            "result": "pass" if ok else "fail",
            "receipt": f".dk/runs/tasks.jsonl#{run_id}" if run_id else None,
        }
    header = {
        "lane": None,
        "hot_paths": hot,
        "intent": intent.get("id") or None,
        "stage": stage,
        "size": size,
        "gate": gate,
        "risk": None,
    }
    lines = ["<!--"]
    for key in HEADER_KEYS:
        value = header[key]
        lines.append(f"{key}: {'null' if value is None else json.dumps(value)}")
    lines.append("-->")
    evidence = [f"Head `{head}`; attempt {attempt}."]
    if row is None:
        evidence.append("No `task verify` attempt for this head, so the gate is `unavailable`.")
    else:
        evidence.append(
            f"Attempt for this head: `{row.get('outcome')}`, run `{row.get('run_id')}`."
        )
    evidence.append("Replay and queue proof follow; the result is in the PR checks.")
    acceptance = (
        _acceptance(fdir, stage)
        or "Not stated in `stage-status.md`; the stage's own exit gate governs."
    )
    body = [
        *lines,
        "",
        "## Outcome",
        _spec_title(fdir),
        "",
        "## Why now",
        f"Intent {intent.get('id')}: {intent.get('title')}"
        if intent
        else "No intent links this feature yet.",
        "",
        "## Acceptance",
        acceptance,
        "",
        "## Evidence",
        *[f"- {item}" for item in evidence],
        "",
        "## Size and leftovers",
        (
            f"{size['files']} files; +{size['additions']}/-{size['deletions']}; "
            f"changed lines = {size['additions'] + size['deletions']}."
            if size
            else "Size unavailable (no diff against the base)."
        ),
        "Leftovers: none recorded by this renderer; `/dk-land` files any it knows.",
        "",
        "## Rollback",
        "Revert the merge commit once landed; before that, close the PR.",
    ]
    return "\n".join(body) + "\n"
