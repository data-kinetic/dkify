"""dkify land: a feature's last step — its leftovers become phase-labelled issues, its PR merges on green.

    dkify land issues [--feature F] [--dry-run]     one issue per leftover row, idempotent by marker
    dkify land pr     [--feature F] [--yes] [--timeout 45m]   push once, enqueue, wait by reading state

A leftover row comes from one of three records, read by line and never guessed:
- the feature's `checklists/pre-merge.md`: every unticked item except one that cites "CI replay" (the landing ticks
  it), and a ticked `N/A:` item whose reason names a deferral (an issue, an intent, a feature, a checklist or parked
  row, "deferred", "later");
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

from dkify import emit, prtemplate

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

    id: str                      # pre-merge:<item id> | pre-production:<#> | errata:<#> (errata:<stem>:<#> when several)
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
        if m["tick"] == " " and "ci replay" in body.lower():
            continue  # the landing's own item: `land pr` ticks it with the run id on merge (FR-009), it is no leftover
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
    # two dated errata files for one feature can both hold row 1: the id carries the file's stem
    # (`errata:<stem>:<n>`) so rows from different files never collide
    stem = Path(rel).stem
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
            out.append(Row(id=f"errata:{stem}:{n}", source=rel, line=line, title=item,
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
    from dkify import features, paths

    project = paths.require_project()
    try:
        fdir = features.resolve(project, args.feature)
        report = issues(project, fdir, dry_run=args.dry_run)
    except (features.FeatureError, LandError) as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if args.dry_run:
        for item in report["plan"]:
            emit.say(f"--- {item['action']} {item.get('number') and '#' + str(item['number']) or ''} [{item['label']}] "
                     f"{item.get('title') or ', '.join(item['rows'])}\n{item['body']}")
    emit.result(report, summary(report))
    return 0


def cmd_pr(args: argparse.Namespace) -> int:
    from dkify import features, paths, report

    project = paths.require_project()
    try:
        fdir = features.resolve(project, args.feature)
        landing = pr(project, fdir, yes=args.yes, timeout_s=report.parse_duration(args.timeout), dry_run=args.dry_run)
    except (features.FeatureError, LandError) as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except Refused as exc:
        emit.event("land.refused", str(exc), log=False, code=exc.code)
        return exc.code
    if landing.get("dry_run"):
        emit.result(landing, f"dry run: {landing['title']}\n\n{landing['body']}")
        return 0
    swept = landing.get("sweep") or {}
    outcome = (f"sweep: {swept['error']}" if swept.get("error") else f"sweep skipped: {swept['skipped']}" if swept.get("skipped")
               else f"sweep: {len(swept.get('changes') or [])} intent status change(s), {swept.get('board')} "
                    f"{'written' if swept.get('board_changed') else 'unchanged'}")
    emit.result(landing, f"merged: PR #{landing['pr']} as {landing['merge_sha'][:7]}; replay run {landing['run']}; "
                         f"merge-group run {landing['queue_run']}; {landing['ticked']} checklist item(s) ticked; {outcome}")
    return 0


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
    r.add_argument("--dry-run", action="store_true", help="print the title and the rendered body; push, open, ready and enqueue nothing")
    r.set_defaults(fn=cmd_pr)


# ----------------------------------------------------------------------------- issues

LABELS = {"pre-launch": ("D93F0B", "Must be done before stage is called pre-production"),
          "launch": ("FBCA04", "Done at launch, when stage follows the verdict end to end"),
          "post-launch": ("0E8A16", "After launch; a trigger or a later intent brings it back")}
MARKER = re.compile(r"<!-- dk-land:(?P<feature>[^:\s]+):(?P<row>[^\s]+) -->")
FOOTER = ("Every command that changes a cluster, host, zone or credential is run by the named person; nothing here is "
          "applied from CI. No secret value is ever pasted into this issue.")
ISSUE_FIELDS = "number,title,body,labels,state"


def marker(feature: str, row_id: str) -> str:
    return f"<!-- dk-land:{feature}:{row_id} -->"


def _gh(*args: str) -> object:
    from dkify import watch

    try:
        return watch.gh(*args)
    except watch.GhError as exc:
        raise LandError(f"gh: {exc}") from None


@dataclass
class Repo:
    name: str          # owner/repo
    branch: str        # default branch, for blob links

    def blob(self, rel: str) -> str:
        return f"https://github.com/{self.name}/blob/{self.branch}/{rel}"

    def issue(self, number: int) -> str:
        return f"https://github.com/{self.name}/issues/{number}"


def preflight() -> Repo:
    """`gh` authenticated and the checkout on a GitHub repository, or a LandError naming which is not."""
    try:
        _gh("auth", "status")
    except LandError as exc:
        raise LandError(f"gh is not authenticated ({exc}); run `gh auth login`") from None
    view = _gh("repo", "view", "--json", "nameWithOwner,defaultBranchRef")
    if not isinstance(view, dict) or not view.get("nameWithOwner"):
        raise LandError("no GitHub repository behind this checkout (`gh repo view` found none); set `origin` to one")
    branch = (view.get("defaultBranchRef") or {}).get("name") or "main"
    return Repo(str(view["nameWithOwner"]), str(branch))


def intent_for(project: Path, feature: str) -> tuple[str, str, str] | None:
    """(repo-relative path, version, owner) of the intent whose `features:` lists the feature."""
    from dkify import intent

    base = project / ".dk" / "intents"
    for path in sorted(base.glob("*.md")) if base.is_dir() else []:
        try:
            doc = intent.Document(path)
        except intent.IntentError:
            continue
        listed = doc.meta.get("features") or []
        if isinstance(listed, list) and feature in [str(f) for f in listed]:
            return path.relative_to(project).as_posix(), str(doc.meta.get("version") or ""), str(doc.meta.get("owner") or "")
    return None


def _where(row: Row) -> str:
    kind = row.id.split(":", 1)[0]
    key = row.id.rsplit(":", 1)[-1]  # an errata id carries the file stem: the row number is the last segment
    return f"item {key}" if kind == "pre-merge" else f"row {key}"


def _demote(text: str) -> str:
    return re.sub(r"^(#{1,4}) ", r"#\1 ", text, flags=re.M)


def render(feature: str, rows_: list[Row], repo: Repo, intent_ref: tuple[str, str, str] | None) -> tuple[str, str, str]:
    """(title, phase label, body) for the issue that tracks `rows_` (one row, or rows that share a link)."""
    first = rows_[0]
    title = f"{first.phase}: {first.title}"
    if len(title) > 120:
        title = title[:117].rsplit(" ", 1)[0] + "…"
    person = first.person or (intent_ref[2] if intent_ref else "") or "unassigned"
    refs: list[str] = []
    if intent_ref:
        path, version, _ = intent_ref
        refs.append(f"Intent [`{path}`]({repo.blob(path)})" + (f" v{version}" if version else ""))
    else:
        refs.append("Intent: none lists this feature")
    cites = list(dict.fromkeys(c for row in rows_ for c in row.cites))
    spec = f".dk/specs/{feature}/spec.md"
    refs.append(f"Spec [`{spec}`]({repo.blob(spec)})" + (" " + ", ".join(cites) if cites else ""))
    for row in rows_:
        refs.append(f"[`{row.source}`]({repo.blob(row.source)}) {_where(row)}")
    for row in rows_:
        for source in row.instruction_sources:
            path, _, section = source.partition(" ")
            refs.append(f"[`{path}`]({repo.blob(path)}) {section}")
        for gap in row.missing:
            refs.append(f"`{gap}` (not in the tree)")
    refs = list(dict.fromkeys(refs))

    def per_row(text_of) -> list[str]:
        if len(rows_) == 1:
            return [text_of(rows_[0])]
        return [f"**{row.id}** — {text_of(row)}" for row in rows_]

    def instructions(row: Row) -> str:
        if row.instructions and row.instruction_sources:
            quoted = "\n\n".join(f"From [`{s.partition(' ')[0]}`]({repo.blob(s.partition(' ')[0])}) {s.partition(' ')[2]}:"
                                 for s in row.instruction_sources)
            return quoted + "\n\n" + _demote(row.instructions)
        if row.instructions:
            return row.instructions
        return f"none recorded; see `{row.source}` {_where(row)}" + (
            f" (cited and not in the tree: {', '.join(row.missing)})" if row.missing else "")

    def success(row: Row) -> str:
        lines = [f"- [ ] {row.success}"] if row.success else []
        lines.append(f"- [ ] `{row.source}` {_where(row)} ticked with the date and the evidence")
        return "\n".join(lines)

    success_lines = per_row(success) if len(rows_) > 1 else [success(first)]
    body = [*(marker(feature, row.id) for row in rows_),
            f"**Phase**: `{first.phase}`   **Owner**: {person}   **From**: feature `{feature}`", "",
            "**References**: " + " · ".join(refs), "",
            "## Rationale", "", *per_row(lambda r: r.rationale or r.title), "",
            "## Instructions", "", *per_row(instructions), "",
            "## Success criteria", "", *success_lines, "",
            FOOTER]
    return title, first.phase, "\n".join(body) + "\n"


def _existing_phase(issue: dict) -> str | None:
    names = [lab.get("name") if isinstance(lab, dict) else str(lab) for lab in issue.get("labels") or []]
    return next((n for n in names if n in PHASES), None)


def _row_names_phase(row: Row) -> bool:
    return any(m["phase"] in PHASES for text in (row.title, row.rationale, row.tracked_in) for m in PHASE_TOKEN.finditer(text))


def _link_back(project: Path, row: Row, number: int, url: str) -> None:
    """The row's last cell (or the item's line) gains the issue link: write-temp-then-replace, one line changed."""
    import os

    path = project / row.source
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    line = lines[row.line - 1]
    body, newline = line.rstrip("\r\n"), line[len(line.rstrip("\r\n")):]
    if row.id.startswith("pre-merge:"):
        body = f"{body} — tracked in [#{number}]({url})"
    else:
        stripped = body.rstrip()
        trailing = body[len(stripped):]
        if stripped.endswith("|"):
            stripped = stripped[:-1].rstrip() + f" · [#{number}]({url}) |"
        else:
            stripped = stripped + f" · [#{number}]({url})"
        body = stripped + trailing
    lines[row.line - 1] = body + newline
    tmp = path.with_name(path.name + ".dkify-tmp")
    tmp.write_text("".join(lines), encoding="utf-8")
    os.replace(tmp, path)


def _restore_links(project: Path, report: dict, group: list[Row], number: int, repo: Repo, dry_run: bool) -> None:
    """Issue #41: every row in the group must carry `#<number>`; add the link back when a rerun finds it missing and
    report the row under `linked`, so a process that stopped between `issue create` and the link heals on the next run."""
    if dry_run:
        return
    for row in group:
        if row.link is None:
            _link_back(project, row, number, repo.issue(number))
            report["linked"].append(f"{row.source}:{row.line}")


def issues(project: Path, fdir: Path, *, dry_run: bool = False) -> dict:
    """One issue per leftover row (rows sharing a link share an issue), idempotent by the body marker."""
    feature = fdir.name
    repo = preflight()
    found = rows(project, fdir)
    todo = leftovers(found)
    skipped = [{"row": row.id, "owner": row.owned_by, "link": row.link} for row in found if row.owned_by]
    for row in found:
        if row.owned_by:
            emit.event("land.issue", f"{row.id}: owned by {row.owned_by}, no issue", row=row.id, status="skipped_owned",
                       owner=row.owned_by)
    listed = _gh("issue", "list", "--state", "all", "--search", f"dk-land:{feature} in:body", "--json", ISSUE_FIELDS,
                 "--limit", "500") or []
    # issue #39: with one errata file the pre-upgrade marker is `errata:<n>`; the id carries the file's stem now,
    # so read the old form too. With several errata files `errata:<n>` is ambiguous and the row's link adopts instead.
    errata_files = _errata_files(project, feature)
    sole_stem = Path(errata_files[0]).stem if len(errata_files) == 1 else None
    by_marker: dict[str, dict] = {}
    for issue in listed if isinstance(listed, list) else []:
        for m in MARKER.finditer(str(issue.get("body") or "")):
            if m["feature"] == feature:
                key = m["row"]
                if sole_stem and key.startswith("errata:") and key.count(":") == 1:
                    key = f"errata:{sole_stem}:{key.split(':', 1)[1]}"
                by_marker[key] = issue
    fetched: dict[int, dict] = {int(i["number"]): i for i in by_marker.values() if i.get("number") is not None}
    groups: dict[object, list[Row]] = {}
    for row in todo:
        issue = by_marker.get(row.id)
        if issue is None and row.link is not None:
            if row.link not in fetched:
                view = _gh("issue", "view", str(row.link), "--json", ISSUE_FIELDS)
                if isinstance(view, dict) and view.get("number") is not None:
                    fetched[row.link] = view
            issue = fetched.get(row.link)
        key = int(issue["number"]) if issue else ("new", row.id)
        groups.setdefault(key, []).append(row)
    if not dry_run:
        for name, (colour, description) in LABELS.items():
            _gh("label", "create", name, "--color", colour, "--description", description, "--force")
    intent_ref = intent_for(project, feature)
    report = {"feature": feature, "dry_run": dry_run, "created": [], "updated": [], "existing": [], "skipped_owned": skipped,
              "linked": [], "plan": []}
    for key, group in groups.items():
        title, phase, body = render(feature, group, repo, intent_ref)
        ids = [row.id for row in group]
        if isinstance(key, tuple):
            report["plan"].append({"rows": ids, "title": title, "label": phase, "body": body, "action": "create"})
            if dry_run:
                emit.event("land.issue", f"would create: {title} [{phase}]", rows=ids, status="would_create", title=title,
                           label=phase, body=body)
                continue
            url = str(_gh("issue", "create", "--title", title, "--label", phase, "--body", body) or "")
            number = int(m[1]) if (m := re.search(r"/issues/(\d+)", url)) else None
            report["created"].append({"rows": ids, "number": number, "title": title, "label": phase})
            emit.event("land.issue", f"created #{number}: {title} [{phase}]", rows=ids, status="created", number=number,
                       title=title, label=phase)
            if number is not None:
                for row in group:
                    _link_back(project, row, number, repo.issue(number))
                    report["linked"].append(f"{row.source}:{row.line}")
            continue
        issue = fetched[key]
        current = str(issue.get("body") or "")
        current_title = str(issue.get("title") or "")
        have, want = _existing_phase(issue), phase
        keep_label = have is not None and not any(_row_names_phase(row) for row in group)
        label_args: list[str] = []
        if not keep_label and have != want:
            label_args += ["--add-label", want] + (["--remove-label", have] if have else [])
        title_args = ["--title", title] if current_title != title else []
        if current == body and not label_args and not title_args:
            report["existing"].append({"rows": ids, "number": key})
            emit.event("land.issue", f"#{key} existing: {', '.join(ids)}", rows=ids, status="existing", number=key)
            _restore_links(project, report, group, key, repo, dry_run)
            continue
        adopted = not any(MARKER.search(current) and m["row"] in ids for m in MARKER.finditer(current))
        report["plan"].append({"rows": ids, "number": key, "label": phase, "body": body, "action": "update",
                               "adopted": adopted})
        if dry_run:
            emit.event("land.issue", f"would update #{key}: {', '.join(ids)}", rows=ids, status="would_update", number=key,
                       body=body)
            continue
        _gh("issue", "edit", str(key), *title_args, "--body", body, *label_args)
        report["updated"].append({"rows": ids, "number": key, "adopted": adopted, "label": have if keep_label else want})
        emit.event("land.issue", f"updated #{key}: {', '.join(ids)}" + (" (adopted by link)" if adopted else ""),
                   rows=ids, status="updated", number=key, adopted=adopted)
        _restore_links(project, report, group, key, repo, dry_run)
    return report


def summary(report: dict) -> str:
    return (f"{len(report['existing'])} existing, {len(report['created'])} created, {len(report['updated'])} updated, "
            f"{len(report['skipped_owned'])} owned elsewhere" + (" (dry run: nothing written)" if report["dry_run"] else ""))


# ----------------------------------------------------------------------------- pr

LAND_JSON = "memory/land.json"
LAND_SCHEMA = "dk.land.v1"
MAX_ATTEMPTS = 3
ACCEPTED, RED, CANCELLED, IN_PROGRESS, OTHER_SHA, NO_RUN = "accepted", "red", "cancelled", "in_progress", "other_sha", "no_run"
PR_FIELDS = "number,state,isDraft,headRefOid,headRefName,baseRefName,mergeCommit,mergeStateStatus,autoMergeRequest,reviewDecision,url"
RUN_FIELDS = "databaseId,headSha,headBranch,status,conclusion,event,name,url"


class Refused(Exception):
    """`land pr` stopped before it was done: the message says why; `code` is the exit code."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def _git(project: Path, *args: str, timeout: float = 120) -> tuple[int, str, str]:
    from dkify import proc

    code, out, err, timed_out = proc.run(["git", *args], cwd=project, timeout=timeout, watchdog=False)
    if timed_out:
        return 124, out.decode(errors="replace"), f"git {' '.join(args)} timed out after {timeout:.0f}s"
    return code, out.decode(errors="replace"), err.decode(errors="replace")


def load_state(fdir: Path) -> dict:
    from dkify import paths

    return paths.json_doc(fdir / LAND_JSON, LAND_SCHEMA) or {}


def save_state(fdir: Path, **fields: object) -> dict:
    import json
    import os
    import time

    state = {**load_state(fdir), **fields, "schema": LAND_SCHEMA, "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    path = fdir / LAND_JSON
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return state


def proof(runs: list, head: str, pr_number: int | None = None) -> tuple[str, dict | None]:
    """What the branch's `ci.yml` pull_request runs prove for `head`: ACCEPTED only for `completed`/`success` on
    that sha; RED, CANCELLED, IN_PROGRESS for the newest run on it; OTHER_SHA when every run is on another commit;
    NO_RUN when there is none. Never an exit code's word."""
    mine = [r for r in runs if isinstance(r, dict) and str(r.get("event") or "pull_request") == "pull_request"]
    on_head = [r for r in mine if str(r.get("headSha") or "") == head]
    if not on_head:
        return (OTHER_SHA if mine else NO_RUN), (mine[0] if mine else None)
    run = on_head[0]
    status, conclusion = str(run.get("status") or ""), str(run.get("conclusion") or "")
    if status == "completed" and conclusion == "success":
        return ACCEPTED, run
    if status == "completed" and conclusion == "cancelled":
        return CANCELLED, run
    if status != "completed":
        return IN_PROGRESS, run
    return RED, run


def scopes() -> set[str] | None:
    """The token's OAuth scopes from `gh api -i user`'s `X-Oauth-Scopes` header; None when the token has none
    to show (a fine-grained or app token)."""
    text = _gh("api", "-i", "user")
    for line in str(text or "").splitlines():
        name, _, value = line.partition(":")
        if name.strip().lower() == "x-oauth-scopes":
            return {s.strip() for s in value.split(",") if s.strip()}
    return None


def workflows_changed(project: Path, base: str) -> list[str]:
    code, out, _ = _git(project, "diff", "--name-only", f"origin/{base}...HEAD", "--", ".github/workflows/")
    if code != 0:
        code, out, _ = _git(project, "diff", "--name-only", "HEAD~1", "--", ".github/workflows/")
    return [line for line in out.split() if line] if code == 0 else []


def failing_gate(run_id: int) -> tuple[str | None, str | None]:
    """(job, step) that failed in the run, from `gh run view --json jobs`."""
    view = _gh("run", "view", str(run_id), "--json", "jobs")
    for job in (view or {}).get("jobs", []) if isinstance(view, dict) else []:
        if job.get("conclusion") in ("failure", "timed_out", "cancelled"):
            step = next((s.get("name") for s in job.get("steps") or [] if s.get("conclusion") in ("failure", "timed_out")), None)
            return str(job.get("name")), (str(step) if step else None)
    return None, None


def save_log(project: Path, feature: str, run_id: int) -> str | None:
    """`gh run view --log-failed` saved under .dk/runs/land/ so the skill can read the gate's output."""
    try:
        text = _gh("run", "view", str(run_id), "--log-failed")
    except LandError:
        return None
    path = project / ".dk" / "runs" / "land" / f"{feature}-{run_id}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(text or ""), encoding="utf-8")
    return path.relative_to(project).as_posix()


def tick_replay_items(fdir: Path, run_id: int, head: str, conclusion: str = "success") -> int:
    """Every unticked pre-merge item that cites "CI replay" is ticked with the run id and the head sha."""
    import os

    path = fdir / "checklists" / "pre-merge.md"
    if not path.is_file():
        return 0
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    count = 0
    for i, line in enumerate(lines):
        if line.startswith("- [ ]") and "ci replay" in line.lower():
            body = line.rstrip("\r\n")
            lines[i] = f"- [x]{body[5:]} — CI replay run {run_id} on {head[:7]} completed {conclusion}" + line[len(body):]
            count += 1
    if count:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text("".join(lines), encoding="utf-8")
        os.replace(tmp, path)
    return count


def record_landing(fdir: Path, pr_number: int, merge_sha: str, replay_run: int | None, queue_run: int | None,
                   head: str) -> str:
    """One line under `## Pointers` in memory/context.md (the section is added when missing); the line is returned."""
    import os
    import time

    path = fdir / "memory" / "context.md"
    line = (f"- Landing: PR #{pr_number} merged as `{merge_sha}` on {time.strftime('%Y-%m-%d')}; replay run "
            f"{replay_run or 'unknown'} on `{head[:7]}`; merge-group run {queue_run or 'none found'}")
    text = path.read_text(encoding="utf-8") if path.is_file() else f"# Feature memory: {fdir.name}\n"
    if line in text:
        return line
    if "## Pointers" in text:
        head_part, _, tail = text.partition("## Pointers")
        tail = tail.rstrip("\n") + "\n" + line + "\n"
        text = head_part + "## Pointers" + tail
    else:
        text = text.rstrip("\n") + "\n\n## Pointers\n\n" + line + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return line


def _pr_view(number: int) -> dict:
    view = _gh("pr", "view", str(number), "--json", PR_FIELDS)
    if not isinstance(view, dict):
        raise LandError(f"gh pr view {number}: unexpected output")
    return view


def _find_pr(branch: str, head: str) -> dict | None:
    """The branch's open PR, else the merged PR whose head is this very commit. A merged PR behind the head is
    an earlier landing of the branch: the commits since it need a PR of their own."""
    listed = _gh("pr", "list", "--head", branch, "--state", "all", "--json", "number,state,isDraft,url,headRefOid") or []
    if not isinstance(listed, list):
        return None
    for item in listed:
        if isinstance(item, dict) and item.get("state") == "OPEN":
            return item
    for item in listed:
        if isinstance(item, dict) and item.get("state") == "MERGED" and str(item.get("headRefOid") or "") == head:
            return item
    return None


def _queue_run(pr_number: int) -> dict | None:
    runs = _gh("run", "list", "--event", "merge_group", "--json", RUN_FIELDS, "--limit", "50") or []
    for run in runs if isinstance(runs, list) else []:
        if isinstance(run, dict) and f"/pr-{pr_number}-" in str(run.get("headBranch") or ""):
            return run
    return None


def _spec_title(fdir: Path) -> str:
    spec = fdir / "spec.md"
    if spec.is_file():
        for line in spec.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                return line[2:].split(":", 1)[-1].strip()
    return fdir.name


def _landed(project: Path, fdir: Path, view: dict, head: str, replay: dict | None) -> dict:
    number = int(view["number"])
    merge_sha = str((view.get("mergeCommit") or {}).get("oid") or "")
    queue = _queue_run(number)
    run_id = int(replay["databaseId"]) if replay and replay.get("databaseId") is not None else None
    queue_id = int(queue["databaseId"]) if queue and queue.get("databaseId") is not None else None
    ticked = tick_replay_items(fdir, run_id, head) if run_id else 0
    line = record_landing(fdir, number, merge_sha, run_id, queue_id, head)
    save_state(fdir, pr=number, head=head, state="merged", merged=merge_sha, run=run_id, queue_run=queue_id)
    emit.event("land.merged", f"#{number} merged as {merge_sha[:7]}; replay run {run_id}; merge-group run {queue_id}; "
               f"{ticked} checklist item(s) ticked", pr=number, merge_sha=merge_sha, run=run_id, queue_run=queue_id, ticked=ticked)
    swept = sweep_after_landing(project, feature=fdir.name)  # after the record is saved: whatever the sweep does, the landing stands
    return {"state": "merged", "pr": number, "head": head, "merge_sha": merge_sha, "run": run_id, "queue_run": queue_id,
            "ticked": ticked, "context_line": line, "sweep": swept}


def sweep_after_landing(project: Path, *, feature: str | None = None) -> dict:
    """Feature 023, FR-009: a merge moves intents, so the sweep runs and the board is rewritten in the same invocation.
    It runs after the landing record is saved and never undoes it: a failure is reported, not raised.
    When `feature` is named (e.g. from `land pr`), scopes writes to the intent(s) owning that feature."""
    if not (project / ".dk" / "intents").is_dir():
        return {"skipped": "no .dk/intents in this project"}
    try:
        from dkify import intent, intent_sweep

        default = intent_sweep.default_branch(project)  # the merge just made is on origin: fetch it so the sweep sees it
        if default and default.startswith("origin/"):
            _git(project, "fetch", "-q", "origin", default.split("/", 1)[1], timeout=120)
        only = None
        if feature:
            matched: set[str] = set()
            for p in sorted((project / ".dk" / "intents").glob("*.md")):
                if not intent.NUMBER.match(p.name):
                    continue
                try:
                    doc = intent.Document(p)
                except intent.IntentError:
                    continue
                raw = doc.meta.get("features")
                feats = [str(x) for x in raw] if isinstance(raw, list) else ([str(raw)] if raw else [])
                if feature in feats:
                    matched.add(p.name[:3])
            if matched:
                only = matched
        report = intent_sweep.sweep(project, dry_run=False, only=only)
        # In a linked worktree where STATUS.md is not already present, avoid creating an untracked shared board file.
        board_file = project / intent_sweep.BOARD
        if intent_sweep.is_linked_worktree(project) and not board_file.exists():
            path, changed = board_file, False
        else:
            path, changed = intent_sweep.write_board(project, intent_sweep.board(project, report))
        rel = path.relative_to(project).as_posix()
        changes = [{"intent": s.id, "from": s.status, "to": s.derived} for s in report.changes if s.applied]
        touched = [s.path.relative_to(project).as_posix() for s in report.changes if s.applied] + ([rel] if changed else [])
        emit.event("land.sweep", f"intents swept after the merge: {len(changes)} status change(s); {rel} "
                   f"{'written' if changed else 'unchanged'}"
                   + (f"; uncommitted in the checkout: {', '.join(touched)}" if touched else ""),
                   changes=changes, board=rel, board_changed=changed, uncommitted=touched)
        return {"changes": changes, "board": rel, "board_changed": changed, "uncommitted": touched}
    except Exception as exc:  # noqa: BLE001 — the sweep is the follow-up, never the landing's verdict
        emit.warn(f"the intent sweep after the merge failed: {exc}; the landing is recorded, run `dkify intent sweep` by hand")
        return {"error": str(exc)}


def _pr_body(project: Path, fdir: Path, base: str, head: str, attempt: int) -> str:
    """The PR body: the repository's own review template, filled from records.

    A repository with no template is refused rather than given a body it did not ask for — the review contract is
    the repository's, and a body nobody can check is worse than a stopped landing.
    """
    try:
        return prtemplate.render(project, fdir, base, head, attempt)
    except prtemplate.TemplateMissing as exc:
        raise Refused(str(exc), 2) from exc


def pr(project: Path, fdir: Path, *, yes: bool, timeout_s: float | None, interval: float = 30.0,
       dry_run: bool = False) -> dict:
    """Push once, open or ready the PR, enqueue, wait by reading state, then read the PR and its run back before
    saying anything. Raises Refused (exit 1 or 2) when it stops; returns the landing when it merged."""
    from dkify import paths, watch

    feature = fdir.name
    repo = preflight()
    branch = paths.current_branch(project)
    if not branch:
        raise Refused("not on a branch (detached HEAD); check the feature branch out first", 2)
    code, out, err = _git(project, "rev-parse", "HEAD")
    if code != 0:
        raise Refused(f"git rev-parse HEAD failed: {err.strip()}", 2)
    head = out.strip()
    state = load_state(fdir)
    found = _find_pr(branch, head)
    view = _pr_view(int(found["number"])) if found else None
    if view and view.get("state") == "MERGED":
        runs = _gh("run", "list", "--branch", branch, "--json", RUN_FIELDS, "--limit", "30") or []
        verdict, run = proof(runs if isinstance(runs, list) else [], str(view.get("headRefOid") or head))
        return _landed(project, fdir, view, str(view.get("headRefOid") or head), run if verdict == ACCEPTED else None)
    if state.get("state") == "waiting" and state.get("head") and state.get("head") != head:
        raise Refused(f"a wait is in progress on {str(state['head'])[:7]} (PR #{state.get('pr')}, run {state.get('run')}); "
                      f"a push of {head[:7]} now would supersede the run being watched. Let it finish, or remove "
                      f"{fdir.relative_to(project).as_posix()}/{LAND_JSON} if that wait is dead")
    if state.get("state") == "red" and int(state.get("attempt") or 0) >= MAX_ATTEMPTS:
        logs = ", ".join(str(p) for p in state.get("logs") or []) or "none saved"
        raise Refused(f"hand over: {MAX_ATTEMPTS} red attempts on PR #{state.get('pr')} (logs: {logs}); a person decides next")
    base = str((view or {}).get("baseRefName") or repo.branch)
    changed = workflows_changed(project, base)
    # the remote ref is read fresh: a stale one says "pushed" about a branch another checkout has moved (#38)
    _git(project, "fetch", "-q", "origin", branch, timeout=120)
    code, remote_sha, _ = _git(project, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}")
    remote_sha = remote_sha.strip() if code == 0 else ""
    needs_push = remote_sha != head
    # issue #38: an open PR is accepted only when its head is this checkout's head. A stale local remote ref can say
    # "pushed" while the PR carries another checkout's commit; both shas are named and nothing is enqueued. A PR
    # merely behind this head is fine — the push below brings it up to head.
    if view and view.get("state") == "OPEN":
        pr_head = str(view.get("headRefOid") or "")
        if pr_head and pr_head != head:
            behind = _git(project, "merge-base", "--is-ancestor", pr_head, head)[0] == 0
            if not behind or not needs_push:
                raise Refused(f"the open PR #{view['number']} is at {pr_head[:7]}, not this checkout's head {head[:7]}: "
                              f"another checkout moved the branch; pull or rebase onto it first, then run again. "
                              f"Nothing was pushed or enqueued", 2)
    if remote_sha and needs_push:
        behind, _, _ = _git(project, "merge-base", "--is-ancestor", remote_sha, head)
        if behind != 0:
            at = f" (PR #{view['number']} is at {str(view.get('headRefOid') or '')[:7]})" if view else ""
            raise Refused(f"origin/{branch} is at {remote_sha[:7]}, which is not behind this HEAD ({head[:7]}): another checkout "
                          f"pushed the branch{at}; pull or rebase onto it first, then run again. Nothing was pushed or enqueued", 2)
    if needs_push and changed:
        have = scopes()
        if have is None or "workflow" not in have:
            raise Refused(f"the branch changes {', '.join(changed)} and the token lacks the `workflow` scope "
                          f"(have: {', '.join(sorted(have)) if have else 'none shown'}); `gh auth refresh -h github.com -s workflow`, "
                          "or push with an account that has it, then run again", 2)
    prior = int(state.get("attempt") or 0)
    if state.get("state") == "merged" and str(state.get("head") or "") != head:
        prior = 0  # the counter belongs to one PR: a branch that goes on after its merge is a new landing
    attempt = prior + (1 if state.get("state") in (None, "", "red", "superseded") or needs_push else 0)
    attempt = max(attempt, 1)
    plan = [f"push {branch} ({head[:7]}) to origin" if needs_push else f"origin/{branch} is already at {head[:7]}",
            f"PR #{view['number']}" + (" (draft → ready)" if view.get("isDraft") else "") if view else f"open a PR {branch} → {base}",
            f"enqueue with the repository's merge method (attempt {attempt} of {MAX_ATTEMPTS})",
            f"wait until it merges (timeout {timeout_s or 'none'} s), then read the PR and its run back"]
    emit.event("land.plan", "plan: " + "; ".join(plan), plan=plan, attempt=attempt, head=head)
    title = f"{feature}: {_spec_title(fdir)}"[:120]
    # #987: a repository without a review template is refused *before* the push, not after it: the branch was moved
    # and nothing could be opened, which left a landing half-done for a reason that was knowable up front.
    body = _pr_body(project, fdir, base, head, attempt) if (view is None or dry_run) else None
    if dry_run:
        return {"dry_run": True, "title": title, "body": body,
                "base": base, "head": head, "attempt": attempt, "needs_push": needs_push,
                "pr": (view or {}).get("number")}
    if not yes:
        import sys

        if not sys.stdin.isatty():
            raise Refused("enqueueing needs the person's word: pass --yes (stdin is not a terminal, so there is nobody to ask)", 2)
        answer = input("Push, open and enqueue this PR? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            raise Refused("not confirmed; nothing pushed", 1)
    if needs_push:
        code, out, err = _git(project, "push", "-u", "origin", branch, timeout=300)
        if code != 0:
            raise Refused(f"git push -u origin {branch} failed (exit {code}): {err.strip()[-800:]}")
        emit.event("land.push", f"pushed {branch} at {head[:7]}", branch=branch, head=head)
    if view is None:
        url = str(_gh("pr", "create", "--base", base, "--head", branch, "--title", title, "--body", body or "") or "")
        number = int(m[1]) if (m := re.search(r"/pull/(\d+)", url)) else None
        if number is None:
            raise Refused(f"gh pr create did not name the new PR (got {url!r})")
        emit.event("land.pr", f"opened #{number}: {title}", pr=number, url=url, status="created")
        view = _pr_view(number)
    number = int(view["number"])
    if view.get("isDraft"):
        _gh("pr", "ready", str(number))
        emit.event("land.pr", f"#{number} marked ready", pr=number, status="ready")
    if str(view.get("reviewDecision") or "") in ("REVIEW_REQUIRED", "CHANGES_REQUESTED"):
        decision = str(view.get("reviewDecision"))
        save_state(fdir, pr=number, head=head, attempt=attempt, state="review_required", run=None)
        raise Refused(f"review required on #{number} ({decision}): a person approves; `land pr` never approves or bypasses")
    direct = False
    if not view.get("autoMergeRequest"):
        try:
            _gh("pr", "merge", str(number), "--merge", "--auto")
            emit.event("land.enqueued", f"#{number}: auto-merge requested (merge commit)", pr=number, method="auto")
        except LandError as exc:
            text = str(exc).lower()
            if "auto-merge" in text or "automerge" in text or "not allowed" in text or "disabled" in text:
                direct = True
                emit.event("land.enqueued", f"#{number}: auto-merge is not allowed here; it is merged once the checks are green",
                           pr=number, method="direct")
            else:
                raise
    else:
        emit.event("land.enqueued", f"#{number}: auto-merge already requested", pr=number, method="auto")
    save_state(fdir, pr=number, head=head, attempt=attempt, state="waiting", run=None, merged=None)
    code = watch.watch_pr(project, str(number), "clean" if direct else "merged", interval, timeout_s)
    if direct and code in (watch.OK, watch.FINDINGS):
        _gh("pr", "merge", str(number), "--merge")
        emit.event("land.enqueued", f"#{number}: merge requested (checks green)", pr=number, method="direct")
        code = watch.watch_pr(project, str(number), "merged", interval, timeout_s)
    # the read-back: the PR and the run on this head, whatever the watcher's code said
    view = _pr_view(number)
    runs = _gh("run", "list", "--branch", branch, "--json", RUN_FIELDS, "--limit", "30") or []
    verdict, run = proof(runs if isinstance(runs, list) else [], head)
    run_id = int(run["databaseId"]) if run and run.get("databaseId") is not None else None
    emit.event("land.proof", f"replay on {head[:7]}: {verdict}" + (f" (run {run_id})" if run_id else ""), head=head,
               verdict=verdict, run=run_id)
    if view.get("state") == "MERGED":
        return _landed(project, fdir, view, head, run if verdict == ACCEPTED else None)
    if code == watch.TIMEOUT:
        save_state(fdir, pr=number, head=head, attempt=attempt, state="waiting", run=run_id)
        # #973: "accepted replay" and a CLEAN base read as success. A timeout means the queue has not merged the PR;
        # say what it is doing instead, and never let a replay stand in for a merge.
        where = str(view.get("mergeStateStatus") or "unknown").upper()
        group = [r for r in (runs if isinstance(runs, list) else []) if r.get("event") == "merge_group"]
        raise Refused(f"timed out waiting for #{number} to merge: the queue has not merged it. "
                      f"PR is {view.get('state') or 'open'} with mergeStateStatus {where}; "
                      + (f"merge-group run {group[0].get('status')} on this head" if group else "no merge-group run on this head")
                      + f". The replay on {head[:7]} is {verdict}, which is not a merge. "
                      "Run `dkify land pr` again to resume", 4)
    if verdict == RED:
        job, step = failing_gate(run_id) if run_id else (None, None)
        log = save_log(project, feature, run_id) if run_id else None
        logs = [*(state.get("logs") or []), *([log] if log else [])]
        save_state(fdir, pr=number, head=head, attempt=attempt, state="red", run=run_id, gate=step or job, log=log, logs=logs)
        emit.event("land.red", f"#{number} red: run {run_id} on {head[:7]} failed at {step or job or 'an unnamed job'}; log {log}",
                   pr=number, run=run_id, gate=step or job, log=log, attempt=attempt)
        raise Refused(f"red: run {run_id} on {head[:7]} failed at {step or job or 'an unnamed job'} (log: {log or 'not saved'}); "
                      f"attempt {attempt} of {MAX_ATTEMPTS}. Nothing is retried: fix, re-verify locally, push once, run again")
    save_state(fdir, pr=number, head=head, attempt=attempt, state="superseded" if verdict == CANCELLED else "not_proven", run=run_id)
    detail = {CANCELLED: f"run {run_id} was cancelled (superseded by a later push)", IN_PROGRESS: f"run {run_id} is still running",
              OTHER_SHA: f"the newest run is on {str((run or {}).get('headSha') or '')[:7]}, not this head",
              NO_RUN: "no pull_request run of ci.yml exists for this branch"}.get(verdict, verdict)
    raise Refused(f"not proven: #{number} is {view.get('state')} and the replay on {head[:7]} is not a green run on this head — {detail}")
