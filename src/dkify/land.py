"""dkify land: a feature's last step — its leftovers become phase-labelled issues, its PR merges on green.

    dkify land issues [--feature F] [--dry-run]     one issue per leftover row, idempotent by marker
    dkify land pr     [--feature F] [--yes] [--timeout 45m]   push once, enqueue, wait by reading state

A leftover row comes from one of three records, read by line and never guessed:
- the feature's `checklists/pre-merge.md`: every unticked item, and a ticked `N/A:` item whose reason names a
  deferral (an issue, an intent, a feature, a checklist or parked row, "deferred", "later");
- `common/pre-production-checklist.md`: the rows that are the feature's (the row's Step or `Why it waits` names the
  feature; else the file's preamble does) and are not done;
- every `common/errata/*.md` whose preamble names the feature: the rows whose State is not closed or decided.

A row whose owner or "tracked in" names an intent or another feature is owner-elsewhere: reported, never filed.
Instructions are quoted from the runbook section the row cites, else from the row itself, never invented; a cited
runbook that is not in the tree is reported as a gap.

Exit codes: 0 done or merged, 1 red or refused with a reason, 2 usage or precondition, 4 the wait timed out.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

from dkify import emit

PHASES = ("pre-launch", "launch", "post-launch")
PRE_PRODUCTION = "common/pre-production-checklist.md"
ERRATA_DIR = "common/errata"
PHASE_TOKEN = re.compile(r"\b(?P<phase>[a-z]+-launch|launch)\b")
ISSUE_LINK = re.compile(r"#(?P<n>\d+)\b")
CITE = re.compile(r"\b(?P<cite>FR-\d{3}|SC-\d{3}|US\d+)\b")
INTENT_REF = re.compile(r"intent\s+`?(?P<n>\d{3})\b|\.dk/intents/(?P<m>\d{3})-")
FEATURE_REF = re.compile(r"(?<![\w.])(?P<slug>(?P<n>\d{3})-[a-z][a-z0-9-]*)")
FEATURE_NUMBER = re.compile(r"\b(?:feature|intent)\s+`?(?P<n>\d{3})\b")
RUNBOOK_PATH = re.compile(r"(?P<path>common/runbooks/[\w./-]+\.md)")
SECTION_CITE = re.compile(r"(?P<path>[\w./-]+\.md)[`)\]]*\s*§\s*(?P<n>\d+)|(?P<short>(?:runbook\s+)?§\s*(?P<k>\d+))")
NA_DEFERRAL = re.compile(r"deferred|later|follow-up|#\d+|\bintent\b|(?<![\w.])\d{3}-[a-z]|checklist|parked", re.I)
CHECK_ITEM = re.compile(r"^- \[(?P<tick>[ xX])\]\s+(?P<text>.+?)\s*$")
ITEM_ID = re.compile(r"^(?P<id>FR-\d{3}|SC-\d{3}|US\d+|T\d{3})\b")
DONE_STATES = ("closed", "decided", "done")


class LandError(Exception):
    pass


@dataclass
class Row:
    """One leftover: where it is, what it says, and what the issue for it needs."""

    id: str                      # pre-merge:<item id> | pre-production:<#> | errata:<#>
    source: str                  # repo-relative file
    line: int                    # 1-based line of the row in that file
    title: str
    phase: str                   # one of PHASES
    person: str
    rationale: str
    instructions: str            # quoted runbook section(s) or the row's own procedure; "" when none recorded
    success: str
    tracked_in: str
    instruction_sources: list[str] = field(default_factory=list)   # "common/runbooks/x.md §8"
    missing: list[str] = field(default_factory=list)               # cited sections not in the tree
    owned_by: str | None = None                                    # "intent 018" | "007-alchemy"
    link: int | None = None                                        # the issue the row already links
    cites: list[str] = field(default_factory=list)                 # FR-/SC-/US tokens in the row

    def as_dict(self) -> dict:
        return dict(self.__dict__)


# ----------------------------------------------------------------------------- reading


def _read(project: Path, rel: str) -> str | None:
    """The file's text; None when it does not exist; LandError when it exists and cannot be read."""
    path = project / rel
    if not path.exists():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LandError(f"cannot read {rel}: {exc.strerror or exc}") from None


def _cells(line: str) -> list[str]:
    """A table line's cells, split on `|` outside backticks, outer pipes dropped."""
    cells, current, code = [], [], False
    for ch in line.strip():
        if ch == "`":
            code = not code
        if ch == "|" and not code:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    cells.append("".join(current).strip())
    if cells and cells[0] == "":
        cells = cells[1:]
    if cells and cells[-1] == "":
        cells = cells[:-1]
    return cells


def _tables(text: str) -> list[tuple[list[str], list[tuple[int, list[str]]]]]:
    """Every markdown table: (header cells, [(line number, cells)]) — a header line, a `|---|` line, the rows."""
    lines = text.splitlines()
    out: list[tuple[list[str], list[tuple[int, list[str]]]]] = []
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = _cells(lines[i])
            rows: list[tuple[int, list[str]]] = []
            j = i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                rows.append((j + 1, _cells(lines[j])))
                j += 1
            out.append((header, rows))
            i = j
        else:
            i += 1
    return out


def _preamble(text: str) -> str:
    """The text above the first table."""
    head = []
    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            break
        head.append(line)
    return "\n".join(head)


def _number(feature: str) -> str:
    return feature.split("-", 1)[0]


def _names_feature(text: str, feature: str) -> bool:
    number = _number(feature)
    return feature in text or any(m["n"] == number for m in FEATURE_NUMBER.finditer(text)) \
        or any(m["n"] == number for m in FEATURE_REF.finditer(text))


def _names_other_feature(text: str, feature: str) -> bool:
    number = _number(feature)
    return any(m["n"] != number for m in FEATURE_NUMBER.finditer(text)) \
        or any(m["n"] != number for m in FEATURE_REF.finditer(text))


def _phase(texts: list[str], where: str) -> str:
    found = [m["phase"] for text in texts for m in PHASE_TOKEN.finditer(text)]
    for token in found:
        if token not in PHASES:
            raise LandError(f"{where}: phase `{token}` is not one of {', '.join(PHASES)}")
    return found[0] if found else PHASES[0]


def _owner_ref(text: str, feature: str, *, at_start: bool = False) -> str | None:
    """`intent NNN` or `NNN-slug` named in `text` (another feature, never this one); at_start: only as its first words."""
    number = _number(feature)
    best: tuple[int, str] | None = None
    for m in INTENT_REF.finditer(text):
        n = m["n"] or m["m"]
        if n != number and (best is None or m.start() < best[0]):
            best = (m.start(), f"intent {n}")
    for m in FEATURE_REF.finditer(text):
        if m["n"] != number and (best is None or m.start() < best[0]):
            best = (m.start(), m["slug"])
    if best is None:
        return None
    if at_start and text[:best[0]].strip(" `*"):
        return None
    return best[1]


def _link(text: str) -> int | None:
    found = ISSUE_LINK.findall(text)
    return int(found[-1]) if found else None


def _cites(*texts: str) -> list[str]:
    seen: list[str] = []
    for text in texts:
        for m in CITE.finditer(text):
            if m["cite"] not in seen:
                seen.append(m["cite"])
    return seen


def _section(text: str, number: str) -> str | None:
    """`## <number>. Title` and its body, up to the next `## `."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.match(rf"^##\s+§?{number}(?:[.\s]|$)", line)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[start:end]).strip()


def _document_runbook(text: str) -> str | None:
    """The runbook a short `§N` cite means: the preamble's, else the one runbook the whole file names."""
    named = [m["path"] for m in RUNBOOK_PATH.finditer(_preamble(text))] or [m["path"] for m in RUNBOOK_PATH.finditer(text)]
    distinct = list(dict.fromkeys(named))
    return distinct[0] if len(distinct) == 1 else None


def _instructions(project: Path, cite_text: str, fallback: str, document: str) -> tuple[str, list[str], list[str]]:
    """(quoted text, sources, missing) for the sections `cite_text` cites; `fallback` when it cites none."""
    quoted, sources, missing = [], [], []
    default = _document_runbook(document)
    for m in SECTION_CITE.finditer(cite_text):
        if m["path"]:
            path, n = m["path"], m["n"]
        else:
            n = m["k"]
            path = default
            if path is None:
                missing.append(f"§{n} (no runbook named in the file)")
                continue
        key = f"{path} §{n}"
        text = _read(project, path)
        section = _section(text, n) if text is not None else None
        if section is None:
            if key not in missing:
                missing.append(key)
            continue
        if key not in sources:
            sources.append(key)
            quoted.append(section)
    if quoted:
        return "\n\n".join(quoted), sources, missing
    return (fallback.strip() if not missing else ""), sources, missing


# ----------------------------------------------------------------------------- the three readers


def _pre_merge(project: Path, fdir: Path) -> list[Row]:
    rel = f"{fdir.relative_to(project).as_posix()}/checklists/pre-merge.md"
    text = _read(project, rel)
    if text is None:
        return []
    feature = fdir.name
    out: list[Row] = []
    for number, line in enumerate(text.splitlines(), 1):
        m = CHECK_ITEM.match(line)
        if not m:
            continue
        body = m["text"]
        if m["tick"] != " ":
            _, sep, reason = body.partition("N/A:")
            if not sep or not NA_DEFERRAL.search(reason):
                continue
        title, _, rest = body.partition(" — ")
        rationale = rest.strip() or body
        ident = ITEM_ID.match(title)
        key = ident["id"] if ident else re.sub(r"[^a-z0-9]+", "-", " ".join(title.split()[:3]).lower()).strip("-")
        where = f"{rel}:{number} item {key}"
        out.append(Row(id=f"pre-merge:{key}", source=rel, line=number, title=title.strip(), phase=_phase([body], where),
                       person="", rationale=rationale, instructions="", success="", tracked_in="",
                       owned_by=_owner_ref(rationale, feature), link=_link(rationale), cites=_cites(title, rationale)))
    return out


def _column(header: list[str], *names: str) -> int | None:
    lowered = [h.strip("*` ").lower() for h in header]
    for name in names:
        if name in lowered:
            return lowered.index(name)
    return None


def _pre_production(project: Path, feature: str) -> list[Row]:
    text = _read(project, PRE_PRODUCTION)
    if text is None:
        return []
    mine_by_preamble = _names_feature(_preamble(text), feature)
    out: list[Row] = []
    for header, rows in _tables(text):
        cols = {name: _column(header, *names) for name, names in (
            ("n", ("#",)), ("step", ("step", "item")), ("why", ("why it waits", "why")), ("person", ("person", "owner")),
            ("procedure", ("procedure", "instructions")), ("done", ("done when", "closes when")), ("status", ("status", "tracked in")))}
        if cols["n"] is None or cols["step"] is None:
            continue

        def cell(cells: list[str], name: str) -> str:
            index = cols[name]
            return cells[index] if index is not None and index < len(cells) else ""

        for line, cells in rows:
            n = cell(cells, "n")
            if not n.isdigit():
                continue
            step, why, status = cell(cells, "step"), cell(cells, "why"), cell(cells, "status")
            if _names_other_feature(step + " " + why, feature) and not _names_feature(step + " " + why, feature):
                continue
            if not (_names_feature(step + " " + why, feature) or mine_by_preamble):
                continue
            if status.strip("* ").lower().startswith(DONE_STATES):
                continue
            where = f"{PRE_PRODUCTION}:{line} row {n}"
            person, procedure = cell(cells, "person"), cell(cells, "procedure")
            instructions, sources, missing = _instructions(project, procedure, procedure, text)
            out.append(Row(id=f"pre-production:{n}", source=PRE_PRODUCTION, line=line, title=step,
                           phase=_phase([step, why, status], where), person=person, rationale=why,
                           instructions=instructions, success=cell(cells, "done"), tracked_in=status,
                           instruction_sources=sources, missing=missing,
                           owned_by=_owner_ref(person, feature, at_start=True) or _owner_ref(status, feature),
                           link=_link(status), cites=_cites(step, why)))
    return out


def _errata_files(project: Path, feature: str) -> list[str]:
    base = project / ERRATA_DIR
    if not base.is_dir():
        return []
    found = []
    for path in sorted(base.glob("*.md")):
        rel = path.relative_to(project).as_posix()
        text = _read(project, rel)
        if text is not None and _names_feature(_preamble(text), feature):
            found.append(rel)
    return found


def _errata(project: Path, rel: str, feature: str) -> list[Row]:
    text = _read(project, rel) or ""
    out: list[Row] = []
    for header, rows in _tables(text):
        cols = {name: _column(header, *names) for name, names in (
            ("n", ("#",)), ("item", ("item",)), ("state", ("state",)), ("owner", ("owner", "person")),
            ("evidence", ("evidence", "why")), ("closes", ("closes when", "done when")), ("tracked", ("tracked in", "status")))}
        if cols["n"] is None or cols["item"] is None or cols["state"] is None:
            continue

        def cell(cells: list[str], name: str) -> str:
            index = cols[name]
            return cells[index] if index is not None and index < len(cells) else ""

        for line, cells in rows:
            n = cell(cells, "n")
            if not n.isdigit():
                continue
            state = cell(cells, "state").strip("* ").lower()
            if state.startswith(DONE_STATES):
                continue
            item = cell(cells, "item")
            if _names_other_feature(item, feature) and not _names_feature(item, feature):
                continue
            owner, tracked = cell(cells, "owner"), cell(cells, "tracked")
            where = f"{rel}:{line} row {n}"
            instructions, sources, missing = _instructions(project, tracked, "", text)
            out.append(Row(id=f"errata:{n}", source=rel, line=line, title=item,
                           phase=_phase([item, cell(cells, "state"), tracked], where), person=owner,
                           rationale=cell(cells, "evidence"), instructions=instructions, success=cell(cells, "closes"),
                           tracked_in=tracked, instruction_sources=sources, missing=missing,
                           owned_by=_owner_ref(owner, feature, at_start=True) or _owner_ref(tracked, feature),
                           link=_link(tracked), cites=_cites(item, cell(cells, "evidence"))))
    return out


def rows(project: Path, fdir: Path) -> list[Row]:
    """Every leftover row of the feature at `fdir`, owner-elsewhere rows included (marked), in file order."""
    feature = fdir.name
    found = _pre_merge(project, fdir) + _pre_production(project, feature)
    for rel in _errata_files(project, feature):
        found += _errata(project, rel, feature)
    return found


def leftovers(found: list[Row]) -> list[Row]:
    return [row for row in found if row.owned_by is None]


# ----------------------------------------------------------------------------- command


def cmd_issues(args: argparse.Namespace) -> int:
    emit.event("error", "`land issues` is not built yet (feature 021-land-step, T003)", log=False)
    return 2


def cmd_pr(args: argparse.Namespace) -> int:
    emit.event("error", "`land pr` is not built yet (feature 021-land-step, T004)", log=False)
    return 2


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("land", help="a feature's last step: leftovers to labelled issues, then merge on green",
                       description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ls = p.add_subparsers(dest="land_command", metavar="<verb>", required=True)

    r = ls.add_parser("issues", help="one GitHub issue per leftover row (pre-merge, pre-production, errata); idempotent by marker")
    r.add_argument("--feature", help="feature name, number or slug (default: the current branch's feature)")
    r.add_argument("--dry-run", action="store_true", help="print every title, label and body; create and edit nothing")
    r.set_defaults(fn=cmd_issues)

    r = ls.add_parser("pr", help="push once, open or ready the PR, enqueue, wait by reading state; exit 0 merged, 1 red or refused, 4 timeout")
    r.add_argument("--feature", help="feature name, number or slug (default: the current branch's feature)")
    r.add_argument("--yes", action="store_true", help="the person's word: enqueue without asking")
    r.add_argument("--timeout", default="45m", help="give up waiting after this long (e.g. 45m, 2h; 0 = never); exit 4")
    r.set_defaults(fn=cmd_pr)
