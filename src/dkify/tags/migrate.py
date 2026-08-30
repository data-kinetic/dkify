"""Migrating the markdown table into `.dk/tags.yaml`, and rendering it back for humans.

The prose `Enforcement` cell becomes a `manual` check with the prose preserved as a note.
`manual` reports SKIP, never PASS — so the migration debt is COUNTABLE rather than
invisible, and `dkify tag check --lint` says how much of it is left.

Silently promoting "Grep log statements for key patterns" to a passing tag would be the
same lie the column already told, only now with a green tick beside it.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from dkify.tags.model import TAGS_REL, TagFile

_ROW = re.compile(r"^\|\s*`?\[(?P<id>[A-Z0-9]{2,8})\]`?\s*\|(?P<rest>.*)\|\s*$")


def parse_markdown_tags(text: str) -> list[dict]:
    """Rows of the Active and Available tables, with which table they came from."""
    out: list[dict] = []
    active = False
    category = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            heading = stripped[3:].strip().lower()
            active = heading.startswith("active")
            category = ""
            continue
        if stripped.startswith("### "):
            category = stripped[4:].strip().lower()
            continue
        m = _ROW.match(stripped)
        if not m:
            continue
        cells = [c.strip() for c in m.group("rest").split("|")]
        out.append({
            "id": m.group("id"),
            "title": cells[0] if cells else "",
            "enforcement": cells[1] if len(cells) > 1 else "",
            "active": active,
            "category": category,
        })
    return out


def migrate(project_root: Path, *, dry_run: bool = False) -> tuple[TagFile, int, list[str]]:
    """Build `.dk/tags.yaml` from `.dk/memory/tags.md`. Returns (tags, manual_count, notes)."""
    md = Path(project_root) / ".dk" / "memory" / "tags.md"
    if not md.exists():
        return TagFile(), 0, ["no .dk/memory/tags.md to migrate"]

    rows = parse_markdown_tags(md.read_text())
    if not rows:
        return TagFile(), 0, ["no tag rows found in .dk/memory/tags.md"]

    payload: dict = {"version": 1, "tags": [], "budgets": []}
    manual = 0
    notes: list[str] = []

    existing_path = Path(project_root) / TAGS_REL
    if existing_path.exists():
        try:
            current = yaml.safe_load(existing_path.read_text()) or {}
            payload["budgets"] = current.get("budgets") or []
            known = {str(t.get("id", "")).strip("[]"): t for t in (current.get("tags") or [])}
        except yaml.YAMLError:
            known = {}
    else:
        known = {}

    for row in rows:
        tag_id = row["id"]
        if tag_id in known:
            # Already migrated and possibly hand-improved since. Never overwrite it.
            payload["tags"].append(known[tag_id])
            notes.append(f"{tag_id}: already in tags.yaml, left alone")
            continue
        manual += 1
        payload["tags"].append({
            "id": tag_id,
            "title": row["title"],
            "category": row["category"],
            "severity": "error" if row["active"] else "warn",
            "active": row["active"],
            "enforce": [{
                "kind": "manual",
                "note": row["enforcement"] or "no enforcement was recorded",
            }],
            "guidance": row["enforcement"],
        })

    if not dry_run:
        existing_path.parent.mkdir(parents=True, exist_ok=True)
        existing_path.write_text(
            "# Migrated from .dk/memory/tags.md by `dkify tag migrate`.\n"
            "#\n"
            "# Every check below is `kind: manual` — a placeholder carrying the prose that\n"
            "# used to sit in the Enforcement column. Manual checks report SKIP, never PASS,\n"
            "# so this debt is countable: `dkify tag check --lint` says how much is left.\n"
            "#\n"
            "# Replace each one with a grep, a command, or a pytest selector. A tag whose\n"
            "# enforcement is a sentence is a guideline; guidelines belong in the\n"
            "# constitution.\n\n"
            + yaml.dump(payload, default_flow_style=False, sort_keys=False, allow_unicode=True)
        )

    from dkify.tags.model import validate

    tagfile, problems = validate(payload)
    notes.extend(problems)
    return tagfile, manual, notes


BEGIN = "<!-- dk:generated:begin — edited by dkify; your notes outside this block are preserved -->"
END = "<!-- dk:generated:end -->"


def render_markdown(tagfile: TagFile) -> str:
    """The human view of `tags.yaml`.

    Generated, and marker-spliced like every other co-owned file — so a team's own notes
    around it survive, and the table can never drift from the checks that actually run.
    """
    lines = [BEGIN, "", "# Principle Tags", ""]
    lines.append(
        "Generated from `.dk/tags.yaml`. Edit that file — this one is rewritten. "
        "`dkify tag check` runs what these rows claim."
    )
    lines.append("")

    active = tagfile.active_tags()
    lines.append("## Active Tags")
    lines.append("")
    if active:
        lines.append("| Tag | Principle | Enforcement | Severity |")
        lines.append("|-----|-----------|-------------|----------|")
        for tag in active:
            checks = "; ".join(
                (c.run or c.selector or c.path or (f"grep: {c.must}") if c.runnable
                 else f"_manual — {c.note}_")
                for c in tag.enforce
            ) or "_none_"
            lines.append(f"| `[{tag.id}]` | {tag.title} | {checks} | {tag.severity} |")
    else:
        lines.append("*None active. Activate one in `.dk/tags.yaml` by setting `active: true`.*")

    available = [t for t in tagfile.tags if not t.active]
    if available:
        lines += ["", "## Available Tags", "",
                  "| Tag | Principle |", "|-----|-----------|"]
        for tag in available:
            lines.append(f"| `[{tag.id}]` | {tag.title} |")

    budgets = [b for b in tagfile.budgets if b.active]
    if budgets:
        lines += ["", "## Efficiency budgets", "",
                  "What the harness spends, rather than how the code looks. "
                  "`hard` is refused at the point of spending; `scored` is measured "
                  "afterwards from the run transcript.", "",
                  "| Budget | Constraint | Enforcement |", "|--------|------------|-------------|"]
        for b in budgets:
            detail = ", ".join(f"{k}: {v}" for k, v in (b.limits or {}).items()) or (
                ", ".join(f"{k} {v}" for k, v in (b.routing or {}).items())
            )
            lines.append(f"| `[{b.id}]` | {detail} | {b.enforcement} |")

    lines += ["", END, ""]
    return "\n".join(lines)
