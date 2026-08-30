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


def _dedupe(rows: list[dict]) -> list[dict]:
    """One row per tag id, in first-seen order.

    A real `tags.md` lists the same tag more than once — the Active table at the top, then
    again under a pack's own section, then again in a summary. Every occurrence used to
    become its own entry in `tags.yaml`, and `validate` then rejected the file it had just
    been handed with "declared more than once", six times over.

    ACTIVE WINS. A tag listed as active anywhere in the document is active: the Available
    table is where a tag waits to be turned on, so an entry in both means it was turned on.
    Everything else comes from the first row that carried it, since the earliest table is
    the project's own and the later ones are usually a pack repeating itself.
    """
    merged: dict[str, dict] = {}
    for row in rows:
        seen = merged.get(row["id"])
        if seen is None:
            merged[row["id"]] = dict(row)
            continue
        seen["active"] = seen["active"] or row["active"]
        for key in ("title", "enforcement", "category"):
            if not seen.get(key):
                seen[key] = row.get(key, "")
    return list(merged.values())


def migrate(
    project_root: Path, *, dry_run: bool = False, adopt_active: bool = False
) -> tuple[TagFile, int, list[str]]:
    """Build `.dk/tags.yaml` from `.dk/memory/tags.md`. Returns (tags, manual_count, notes).

    `adopt_active` carries the markdown table's ACTIVE/AVAILABLE split onto tags that are
    already in `tags.yaml`. Off by default, and it must be: normally `tags.md` is generated
    FROM `tags.yaml`, so letting the derived file drive activation would let a stale render
    silently switch checks back on.

    `dkify migrate --from dk-cli` is the one case where the direction is genuinely reversed.
    A 0.6.x project has no `tags.yaml` at all — the markdown table IS the only record of
    which constraints that project declared. Seeding the shipped catalogue over it without
    carrying the activation across would hand the project a file in which every one of its
    own rules is switched off, and say nothing about it.
    """
    md = Path(project_root) / ".dk" / "memory" / "tags.md"
    if not md.exists():
        return TagFile(), 0, ["no .dk/memory/tags.md to migrate"]

    rows = _dedupe(parse_markdown_tags(md.read_text()))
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
            # Already migrated and possibly hand-improved since. Never overwrite the CHECK —
            # a real grep or pytest selector always beats the prose it replaced.
            entry = dict(known[tag_id])
            if adopt_active and bool(entry.get("active")) != row["active"]:
                entry["active"] = row["active"]
                payload["tags"].append(entry)
                notes.append(
                    f"{tag_id}: kept the shipped check, "
                    f"{'activated' if row['active'] else 'deactivated'} to match tags.md"
                )
                continue
            payload["tags"].append(entry)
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


def enforcement_summary(tag) -> str:
    """What a tag's checks actually are, in one cell.

    Shared with the generated agent-context block, so the table an agent reads and the
    table a human reads cannot describe the same tag differently.
    """
    return "; ".join(
        (c.run or c.selector or c.path or (f"grep: {c.must}") if c.runnable
         else f"_manual — {c.note}_")
        for c in tag.enforce
    ) or "_none_"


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
            lines.append(
                f"| `[{tag.id}]` | {tag.title} | {enforcement_summary(tag)} | {tag.severity} |"
            )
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
