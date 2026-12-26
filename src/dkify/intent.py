"""`dkify intent`: one door in, and a gate that refuses a brief too big to plan.

An intent is a markdown file: a frontmatter block the schema describes, and a fixed body a planner reads. `create`
renders the packaged template into the next free number; `check` reads the file and names the first thing that is
wrong, with the line and the fix; `split` proposes children when it is too big; `submit` is the moment it stops being
a draft.

The rules are one **ordered list** (`RULES`), because "the first violation" is a property of order and the whole gate
is that property. Nothing here writes a file: `check` is a reader, and the verbs that write (`create`, `split --apply`,
`submit`) say so in their own names.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
import re

from dkify import emit, paths, render, usage

KINDS = ("feature", "bugfix", "refactor", "ops", "spike", "improve")
#: appetite -> the body word budget it allows (D-20261102-intent-budgets)
APPETITE = {"one PR": 600, "one stage": 1500, "two stages": 3000, "three stages": 3000}
REQUIRED = ("id", "title", "kind", "status", "owner", "created", "updated", "version", "appetite", "features")
#: the appendix each kind keeps; `feature` and `improve` carry none at this template version
APPENDICES = {
    "bugfix": "Behaviour (kind: bugfix)",
    "refactor": "Unchanged behaviour (kind: refactor)",
    "ops": "Log (kind: ops)",
    "spike": "Question and exit (kind: spike)",
}
#: headings a kind used before this template version; accepted so an existing brief does not fail on an upgrade
LEGACY_APPENDICES = {"ops": "Environments and access (kind: ops)"}
FIELDS = ("Problem", "Do", "Don't", "Done when", "Risk")
NUMBER = re.compile(r"^(\d{3,})-[a-z0-9]")
FIELD = re.compile(r"^\s*-\s+\*\*(?P<name>[^*]+):\*\*\s*(?P<rest>.*)$")
WORKSTREAM = re.compile(r"^### W(?P<n>\d+)\. (?P<title>.+?)(?: \((?P<pri>P\d)\))?\s*$")
COMMENT = re.compile(r"<!--.*?-->", re.S)
#: a fact cites a path or a command (a backticked token with a `/` or a space), an `[src: …]`, or a trailing
#: parenthetical — a bare backticked word mid-sentence is prose, not a source
CITATION = re.compile(r"`[^`]*(?:/| )[^`]*`|\[src:[^\]]+\]|\([^)]*\)[.;]?\s*$")


@dataclass(frozen=True)
class Violation:
    """What `check` says first: the rule, where it fired, and the fix the reader should make."""

    code: str
    line: int
    message: str
    fix: str

    def as_dict(self) -> dict:
        return {"code": self.code, "line": self.line, "message": self.message, "fix": self.fix}


class IntentError(Exception):
    """A precondition that is not the document's fault: unreadable, unknown kind, no git, no gh."""


def schema() -> dict:
    """The shipped `dk.intent.v1` schema, the same bytes as the hub's copy (D-20261102-intent-schema-two-copies)."""
    return paths.data("dk.intent.v1")


class Document:
    """One intent file read once: frontmatter, body, and every `##` section with the line it starts on."""

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            self._load(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise IntentError(f"cannot read {path}: {exc.strerror or exc}") from None

    @classmethod
    def from_text(cls, path: Path, text: str) -> "Document":
        """A document the caller already holds in memory: a child judged before it is written, a test fixture."""
        document = cls.__new__(cls)
        document.path = path
        document._load(text)
        return document

    def _load(self, text: str) -> None:
        self.text = text
        try:
            self.meta, self.body = render.split_frontmatter(self.text)
        except Exception:  # noqa: BLE001 — a `---` block that will not parse is rule 1's case, never a crash
            self.meta, self.body = {}, self.text
        self.lines = self.text.splitlines()
        self.sections = self._sections()
        self.body_words = len(COMMENT.sub("", self.body).split())

    def _sections(self) -> dict[str, tuple[int, list[str]]]:
        """Heading text -> (line number of the heading, the lines under it). Appendix headings keep their suffix."""
        found: dict[str, tuple[int, list[str]]] = {}
        current: str | None = None
        start = 0
        for number, line in enumerate(self.lines, 1):
            if line.startswith("## "):
                if current is not None:
                    found[current] = (start, self.lines[start:number - 1])
                current, start = line[3:].strip(), number
        if current is not None:
            found[current] = (start, self.lines[start:])
        return found

    def section(self, name: str) -> tuple[int, list[str]] | None:
        return self.sections.get(name)

    def appendix_present(self) -> bool:
        """Does the body carry the appendix its kind owns? (A kind that owns none answers True.)"""
        kind = str(self.meta.get("kind") or "")
        name = APPENDICES.get(kind)
        if name is None:
            return True
        return name in self.sections or LEGACY_APPENDICES.get(kind) in self.sections

    def stray_appendix(self) -> str | None:
        """The first appendix section a kind that owns none is carrying, if any."""
        if APPENDICES.get(str(self.meta.get("kind") or "")) is not None:
            return None
        known = (*APPENDICES.values(), *LEGACY_APPENDICES.values())
        return next((name for name in known if name in self.sections), None)

    def line_of(self, needle: str) -> int:
        for number, line in enumerate(self.lines, 1):
            if needle in line:
                return number
        return 1

    def workstreams(self) -> list[tuple[int, str, str, bool, list[str]]]:
        """(line, number, title, priority given?, block lines) for every `### W<n>.` block under `## Workstreams`."""
        section = self.section("Workstreams")
        if section is None:
            return []
        heading_line, body = section
        out: list[tuple[int, str, str, bool, list[str]]] = []
        current: tuple[int, str, str, bool, list[str]] | None = None
        for offset, line in enumerate(body):
            found = WORKSTREAM.match(line)
            if found:
                if current is not None:
                    out.append(current)
                current = (heading_line + offset + 1, found["n"], found["title"], found["pri"] is not None, [])
            elif current is not None:
                current[4].append(line)
        if current is not None:
            out.append(current)
        return out

    def fields(self, block: list[str]) -> dict[str, str]:
        """Field name -> its text, with the continuation lines an author wrapped onto the next one."""
        found: dict[str, list[str]] = {}
        current: str | None = None
        for line in block:
            match = FIELD.match(line)
            if match:
                current = match["name"].strip()
                found[current] = [match["rest"].strip()]
            elif current is not None and line.strip():
                found[current].append(line.strip())
        return {name: " ".join(text).strip() for name, text in found.items()}


def checkable(done: str) -> bool:
    """A `Done when` names something a machine or a person can decide.

    Four accepted forms: a command in backticks, a test, a named person, or a measured threshold (a comparator with a
    number, or a count with a unit) — the last one because calibration intent 002 states its acceptance as
    "median ≤ 6 min and first-pass ≥ 90 %", which is checkable and is the data this rule exists to keep.
    """
    if re.search(r"`[^`]*(?:[ /])[^`]*`", done):  # a command in backticks
        return True
    if re.search(r"\btest|pytest|vitest|assert", done, re.I):
        return True
    if re.search(r"[<>≤≥=]\s*\d|\d+\s*(?:ms|s\b|min|minutes|words|verbs|%|MB|GB)", done):
        return True
    return bool(re.search(r"\b(?:Nick|the owner|the person|a person)\b", done))


# ----------------------------------------------------------------------------- the rules, in order


def rule_frontmatter(doc: Document) -> Violation | None:
    if not doc.text.startswith("---\n") or not doc.meta:
        return Violation("intent.frontmatter", 1, f"{doc.path.name} has no readable frontmatter block",
                         "start the file with `---`, the keys, and a closing `---` (the packaged template does)")
    return None


def rule_keys(doc: Document) -> Violation | None:
    for key in REQUIRED:
        value = doc.meta.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            return Violation("intent.keys", doc.line_of(f"{key}:") if f"{key}:" in doc.text else 1,
                             f"frontmatter has no {key!r}", f"add `{key}:` — the packaged template shows its shape")
    return None


def rule_kind(doc: Document) -> Violation | None:
    kind = str(doc.meta.get("kind") or "")
    if kind not in KINDS:
        return Violation("intent.kind", doc.line_of("kind:"), f"kind {kind!r} is not one of {list(KINDS)}",
                         f"set `kind:` to one of {list(KINDS)}")
    expected = APPENDICES.get(kind)
    if expected and not doc.appendix_present():
        return Violation("intent.kind", doc.line_of("kind:"), f"kind {kind!r} needs its appendix",
                         f"add the `## {expected}` section from the packaged template")
    stray = doc.stray_appendix()
    if stray is not None:
        return Violation("intent.kind", doc.line_of(f"## {stray}"), f"kind {kind!r} carries no appendix",
                         "delete the appendix section, or set the kind that owns it")
    return None


def rule_appetite(doc: Document) -> Violation | None:
    value = str(doc.meta.get("appetite") or "")
    if value in APPETITE:
        return None
    largest = max(APPETITE.values())
    over = (f"; the body is {doc.body_words:,} words and the largest appetite allows {largest:,}"
            if doc.body_words > largest else "")
    return Violation("intent.appetite", doc.line_of("appetite:"), f"appetite {value!r} is not one of {list(APPETITE)}{over}",
                     f"set `appetite:` to one of {list(APPETITE)}, or split the work until one fits")


def rule_budget(doc: Document) -> Violation | None:
    budget = APPETITE.get(str(doc.meta.get("appetite") or ""))
    if budget is None or doc.body_words <= budget:
        return None
    section_counts = sorted(
        ((name, len(COMMENT.sub("", "\n".join(lines)).split())) for name, (_, lines) in doc.sections.items()),
        key=lambda item: (-item[1], item[0]),
    )
    top = [f"{name} ({count:,}w)" for name, count in section_counts[:3] if count > 0]
    heaviest = f" [heaviest: {', '.join(top)}]" if top else ""
    fitting = sorted(((limit, name) for name, limit in APPETITE.items() if limit >= doc.body_words), key=lambda x: x[0])
    if fitting:
        next_limit, next_appetite = fitting[0]
        suggestion = f"cut {doc.body_words - budget:,} words, or set `appetite: \"{next_appetite}\"` (allows {next_limit:,} words)"
    else:
        suggestion = f"cut {doc.body_words - budget:,} words, or raise the appetite and split the work"
    return Violation("intent.budget", doc.line_of("appetite:"),
                     f"{doc.meta['appetite']} allows {budget:,} words; the body is {doc.body_words:,}{heaviest}",
                     suggestion)


def rule_workstreams(doc: Document) -> Violation | None:
    blocks = doc.workstreams()
    if not blocks:
        if str(doc.meta.get("kind") or "") == "ops":
            return None  # a day's Log is the plan; a workstream block is optional
        return Violation("intent.workstreams", doc.line_of("## Workstreams"), "no workstreams",
                         "add one `### W1. <title> (P1)` block, with Problem, Do, Don't, Done when and Risk")
    if len(blocks) > 5:
        line = blocks[5][0]
        return Violation("intent.workstreams", line, f"{len(blocks)} workstreams; an intent carries at most five",
                         "move the rest to their own intent, or run `dkify intent split`")
    for line, number, _title, has_priority, _ in blocks:
        if not has_priority:
            return Violation("intent.workstreams", line, f"workstream W{number} names no priority",
                             "end its title with `(P1)`, `(P2)` or `(P3)`")
    return None


def rule_fields(doc: Document) -> Violation | None:
    for line, number, _title, _pri, block in doc.workstreams():
        present = doc.fields(block)
        for name in FIELDS:
            if not present.get(name):
                return Violation("intent.workstream.fields", line, f"workstream W{number} has no {name!r}",
                                 f"add `- **{name}:**` to W{number}")
    return None


def rule_done(doc: Document) -> Violation | None:
    for line, number, _title, _pri, block in doc.workstreams():
        done = doc.fields(block).get("Done when", "")
        if done and not checkable(done):
            return Violation("intent.workstream.done", line,
                             f"workstream W{number}'s Done when names nothing checkable",
                             "name a command in backticks, a test, or a person who signs off")
    return None


def questions(doc: Document) -> list[tuple[int, list[str]]]:
    """(line, its lines) for every numbered open question, continuations folded in."""
    section = doc.section("Open questions")
    if section is None:
        return []
    heading_line, body = section
    found: list[tuple[int, list[str]]] = []
    for offset, line in enumerate(body):
        if re.match(r"^\d+\. ", line):
            found.append((heading_line + offset + 1, [line]))
        elif found and line.strip():
            found[-1][1].append(line)
    return found


def rule_questions(doc: Document) -> Violation | None:
    found = questions(doc)
    if len(found) > 3:
        return Violation("intent.questions", found[3][0], f"{len(found)} open questions; at most three",
                         "answer the rest with a default, or split the intent")
    for line, text in found:
        if "Default:" not in " ".join(text):
            return Violation("intent.questions", line, "an open question carries no default",
                             "add `Default: <the answer if nobody decides>` to it")
    return None


def rule_facts(doc: Document) -> Violation | None:
    section = doc.section("Current state (verified)")
    if section is None:
        return Violation("intent.facts", doc.line_of("## Current state"), "no `## Current state (verified)` section",
                         "add it: what is true now, each fact with how it was checked")
    heading_line, body = section
    for offset, line in enumerate(body):
        if not line.startswith("- "):
            continue
        text, following = line, offset + 1
        while following < len(body) and body[following].startswith("  "):  # a fact wrapped onto the next line
            text += " " + body[following].strip()
            following += 1
        if not CITATION.search(text):
            return Violation("intent.facts", heading_line + offset + 1, "a Current state fact says how it was checked "
                             "nowhere", "end it with a backticked command, an `[src: …]` citation, or a `(reason)`")
    return None


def rule_schema(doc: Document) -> Violation | None:
    problems = usage.problems(doc.meta, schema())
    if not problems:
        return None
    where, message = problems[0]
    key = where.strip("/").split("/")[0] or "frontmatter"
    return Violation("intent.schema", doc.line_of(f"{key}:"), f"{key}: {message}",
                     f"fix {key} to the shape `dk.intent.v1` describes (schemas/dk.intent.v1.json)")


RULES = (
    ("intent.frontmatter", rule_frontmatter),
    ("intent.keys", rule_keys),
    ("intent.kind", rule_kind),
    ("intent.appetite", rule_appetite),
    ("intent.budget", rule_budget),
    ("intent.workstreams", rule_workstreams),
    ("intent.workstream.fields", rule_fields),
    ("intent.workstream.done", rule_done),
    ("intent.questions", rule_questions),
    ("intent.facts", rule_facts),
    ("intent.schema", rule_schema),
)


def first_violation(doc: Document) -> Violation | None:
    """The first thing wrong, in the order `RULES` fixes."""
    for _, rule in RULES:
        found = rule(doc)
        if found is not None:
            return found
    return None


# ----------------------------------------------------------------------------- the number rule


def numbers(project: Path) -> int | None:
    """The highest intent number this clone can see, or None when there is nothing to scan.

    Mirrors `features.taken_numbers`: the branch names here, the `.dk/intents` tree of every ref this clone has, and
    the live `origin` branch names — with a warning when origin cannot be listed or a branch is not fetched.
    """
    tree = project / ".dk" / "intents"
    seen = [path.name for path in tree.glob("*.md")] if tree.is_dir() else []
    if paths.git_root(project) is None:  # a project without git still has a tree, and its numbers are real
        found = [int(match[1]) for name in seen if (match := NUMBER.match(name))]
        return max(found) if found else None
    refs = (paths.git(project, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes") or "").split()
    names = [ref.split("/", 2)[-1] for ref in refs]
    remote = paths.git(project, "ls-remote", "--heads", "origin", timeout=10)
    if remote is None and (paths.git(project, "remote") or "").strip():
        emit.warn("could not list origin's branches; the intent number was checked against this clone only")
    for line in (remote or "").splitlines():
        sha, _, ref = line.partition("\t")
        branch = ref.removeprefix("refs/heads/")
        names.append(branch)
        if paths.git(project, "cat-file", "-e", f"{sha}^{{commit}}") is None:
            emit.warn(f"origin's branch {branch} is not fetched; its intents could not be read for the number")
        else:
            refs.append(sha)
    for ref in dict.fromkeys(refs):
        seen += (paths.git(project, "ls-tree", "--name-only", f"{ref}:.dk/intents") or "").split()
    for other in other_worktrees(project):  # #976: an intent sat untracked in a sibling worktree and was reallocated
        tree_there = other / ".dk" / "intents"
        if tree_there.is_dir():
            seen += [path.name for path in tree_there.glob("*.md")]
    found = [int(match[1]) for name in [*seen, *names] if (match := NUMBER.match(name))]
    return max(found) if found else None


def other_worktrees(project: Path) -> list[Path]:
    """Every worktree of this clone except `project` itself: a sibling's uncommitted intent still owns its number."""
    listed = paths.git(project, "worktree", "list", "--porcelain")
    here = project.resolve()
    out: list[Path] = []
    for line in (listed or "").splitlines():
        if not line.startswith("worktree "):
            continue
        path = Path(line[len("worktree "):].strip())
        if path.resolve() != here:
            out.append(path)
    return out


def next_number(project: Path) -> int:
    """One past the highest number anywhere this clone can see — never a hole, never a number already taken."""
    highest = numbers(project)
    return 1 if highest is None else highest + 1

# ----------------------------------------------------------------------------- create


APPETITE_PROMPT = "<the budget, not an estimate: one PR, one stage, two stages or three stages>"
TITLE_PROMPT = "<the outcome in a few words>"
FINDING = re.compile(r"^(?:dkfp)?(?P<fp>[0-9a-f]{8,})$")


def template() -> str:
    """The packaged template, comments stripped: one source of shape, so a template change reaches every kind at once."""
    found = paths.resolve("templates/intent.md", None)
    if found is None:
        raise IntentError("the packaged intent template is missing: reinstall dkify (`dkify setup`)")
    return COMMENT.sub("", found[1].read_text(encoding="utf-8"))


def slugify(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")


def frontmatter(fields: dict) -> str:
    """A YAML frontmatter block written by hand: JSON scalars are YAML scalars, and the order is the template's."""
    lines = ["---"]
    for key, value in fields.items():
        if isinstance(value, list):
            lines.append(f"{key}: [{', '.join(json.dumps(str(v)) for v in value)}]")
        else:
            lines.append(f"{key}: {json.dumps(str(value))}")
    return "\n".join([*lines, "---"]) + "\n"


def body_for(kind: str) -> str:
    """The template's body with every appendix but the kind's removed (a kind that owns none keeps none)."""
    _, body = render.split_frontmatter(template())  # the template's frontmatter is a form, not content
    kept: list[str] = []
    dropping = False
    for line in body.splitlines():
        if line.startswith("## "):
            title = line[3:].strip()
            dropping = title in APPENDICES.values() and title != APPENDICES.get(kind)
            if dropping:
                continue
        if not dropping:
            kept.append(line)
    return "\n".join(kept).strip() + "\n"


def seed_text(text: str) -> str:
    """The one paragraph a seed takes, whichever source it came from: an issue body and a file behave the same."""
    return first_paragraph(COMMENT.sub("", text))


def incident_text(record: dict) -> str:
    """What a record says, for a seed: its own words when it has them, else the summary plus where it happened."""
    said = str(record.get("text") or record.get("message") or "").strip()
    if said:
        return said
    where = " in ".join(f"`{part}`" for part in (record.get("command"), record.get("frame")) if part)
    return " ".join(filter(None, [str(record.get("summary") or "").strip(), f"(from {where})" if where else ""]))


def from_source(source: str) -> tuple[str, str]:
    """(title, the first paragraph) from an issue URL, a file, or a recorded finding."""
    if source.startswith(("http://", "https://")):
        done = _relay(["gh", "issue", "view", source, "--json", "title,body"], f"gh could not read {source}")
        try:
            document = json.loads(done)
        except ValueError:
            raise IntentError(f"gh returned no issue for {source}") from None
        return str(document.get("title") or ""), seed_text(str(document.get("body") or ""))
    finding = FINDING.match(source.rsplit("/", 1)[-1].removesuffix(".json"))
    if finding:
        from dkify import feedback

        for record in feedback.incidents():
            if str(record.get("fp", "")).startswith(finding["fp"]):
                return f"dkify incident {record['fp']}", incident_text(record)
        raise IntentError(f"no recorded finding starts with {finding['fp']!r} (`dkify feedback list`)")
    path = Path(source).expanduser()
    if not path.is_file():
        raise IntentError(f"--from {source}: not an issue URL, a file, or a finding id")
    text = path.read_text(encoding="utf-8")
    heading = next((line[2:] for line in text.splitlines() if line.startswith("# ")), path.stem)
    return heading.strip(), seed_text(text)


SEED_WORDS = 60
SEED_CHARS = 400


def cut(text: str, limit: int, *, words: bool = False) -> str:
    """The text cut to the limit, saying where it was cut: a seed that stops mid-sentence must not look like a typo."""
    if words and len(text.split()) > limit:
        return " ".join(text.split()[:limit]).rstrip(",;: ") + " …"
    if not words and len(text) > limit:
        return text[:limit].rstrip(",;: ") + " …"
    return text


def first_paragraph(text: str) -> str:
    """The first run of prose: enough to seed an Outcome without copying a document, marked where it was cut."""
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    prose = next((block for block in blocks if not block.startswith(("#", "---", "|", "-"))), "")
    return cut(" ".join(prose.split()), SEED_WORDS, words=True)


def _relay(argv: list[str], failure: str) -> str:
    import subprocess

    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        raise IntentError(f"{failure}: {argv[0]} is not available") from None
    if done.returncode:
        raise IntentError(f"{failure}: {(done.stderr or done.stdout).strip().splitlines()[-1:] or 'no output'}")
    return done.stdout


def seed(source: str) -> tuple[str, str]:
    """(title, an Outcome and a Current-state bullet seeded from the source, each marked with where it came from)."""
    title, prose = from_source(source)
    said = prose or f"the text of {source}"
    outcome = f"{said}\n\n**Seed:** this came from `{source}`; replace it with the outcome in your words."
    facts = (f"- `{source}` was read on {today()}: {cut(said, SEED_CHARS)}\n"
             f"- the words above are the source's, not a check: re-check each before planning (`dkify intent check`)")
    return title, f"{outcome}\n\n## SEED_FACTS\n{facts}"


def today() -> str:
    import time

    return time.strftime("%Y-%m-%d")


def owner(project: Path) -> str:
    name = (paths.git(project, "config", "user.name") or "").strip()
    return name or "unknown owner"


def repository(project: Path) -> str | None:
    url = (paths.git(project, "remote", "get-url", "origin") or "").strip()
    return url or None


def create(project: Path, *, kind: str, source: str | None, slug: str | None) -> Path:
    """Write the next numbered intent from the template: the number first, then the file it names."""
    if kind not in KINDS:
        raise IntentError(f"--kind {kind!r} is not one of {list(KINDS)}")
    number = next_number(project)
    title = TITLE_PROMPT
    outcome = None
    if source:
        title, outcome = seed(source)
    name = slugify(slug or "") or (slugify(title) if title != TITLE_PROMPT else "") or "intent"
    directory = project / ".dk" / "intents"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{number:03d}-{name}.md"
    fields = {"id": f"{number:03d}", "title": title, "kind": kind, "status": "draft", "owner": owner(project),
              "created": today(), "updated": today(), "version": "1.0.0", "appetite": APPETITE_PROMPT, "features": []}
    if remote := repository(project):
        fields["repository"] = remote
    body = body_for(kind)
    if outcome:
        head, _, rest = outcome.partition("\n\n## SEED_FACTS\n")
        body = body.replace("## Outcome\n", f"## Outcome\n\n{head}\n", 1)
        body = body.replace("## Current state (verified)\n\n", f"## Current state (verified)\n\n{rest}\n", 1)
    text = frontmatter(fields) + "\n" + body
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError:
        raise IntentError(f"{path.name} already exists; nothing was written") from None
    return path


def run_create(args) -> int:
    from dkify import emit

    project = paths.find_project()
    if project is None:
        emit.event("error", "not a dkify project: run `dkify init` here first", log=False)
        return 2
    try:
        path = create(project, kind=args.kind, source=args.source, slug=args.slug)
    except IntentError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    emit.result({"intent": path.stem, "path": str(path), "kind": args.kind},
                f"{path.relative_to(project)} written. Next: fill in the Outcome, the appetite and the workstreams, "
                f"then `dkify intent check {path.stem}`")
    return 0


def register(sub) -> None:
    """`dkify intent`: one group; `create` here, `check`/`split`/`submit`/`offload` below, the board and `sweep` in
    intent_sweep, and `status <id>` over the API."""
    parser = sub.add_parser("intent", help="create, check, split and submit intents: the door in, and the shape gate")
    actions = parser.add_subparsers(dest="action", metavar="<intent>")
    new = actions.add_parser("create", help="write the next numbered intent from the packaged template")
    new.add_argument("--kind", default="feature", choices=KINDS, help="which appendix the brief keeps")
    new.add_argument("--from", dest="source", default=None, metavar="SRC",
                     help="seed from an issue URL, a file, or a recorded finding id")
    new.add_argument("--slug", default=None, metavar="SLUG", help="the file's slug, when the title is not one")
    new.set_defaults(fn=run_create)
    check = actions.add_parser("check", help="the shape gate: the first thing wrong, with its line and its fix")
    check.add_argument("target", nargs="?", default=None, metavar="TARGET",
                       help="a path, or a number in .dk/intents/ (default: the highest intent that is not superseded)")
    check.add_argument("--prereview", action="store_true",
                       help="also require a tracked ready intent, preserved human choices and evidence for each score")
    check.set_defaults(fn=run_check)
    split = actions.add_parser("split", help="propose one child intent per shippable group; write them only with --apply")
    split.add_argument("target", metavar="NNN", help="the intent to cut: a path, or its number")
    split.add_argument("--apply", action="store_true", help="write the children and supersede the parent")
    split.set_defaults(fn=run_split)
    submit = actions.add_parser("submit", help="check it, set it ready, and commit it as one record")
    submit.add_argument("target", metavar="NNN", help="the intent to submit: a path, or its number")
    submit.set_defaults(fn=run_submit)
    offload = actions.add_parser("offload", help="hand a checked intent to the DK API: print its id and the command "
                                                "that watches it")
    offload.add_argument("target", metavar="FILE", help="the intent to deliver: it must pass `dkify intent check` first")
    offload.add_argument("--repo", metavar="OWNER/NAME", help="the repository (default: this checkout's `origin`)")
    offload.add_argument("--base", metavar="BRANCH_OR_SHA",
                         help="the branch to deliver against (default: origin's default branch, else this checkout's)")
    offload.add_argument("--dry-run", action="store_true", help="check the profile and show the request without posting")
    offload.set_defaults(fn=run_offload)
    sweep = actions.add_parser("sweep", help="derive every intent's status from the tree and the refs, and rewrite "
                                             "status: and updated: to match (exit 1 while anything changes unless --exit-zero)")
    sweep.add_argument("--dry-run", action="store_true", help="print every change with its evidence and write nothing")
    sweep.add_argument("--write-board", action="store_true",
                       help="also render .dk/intents/STATUS.md from this sweep (ignored with --dry-run)")
    sweep.add_argument("--exit-zero", action="store_true",
                       help="exit 0 even when intents changed (safe for `&&` chains)")
    sweep.add_argument("--only", action="append", metavar="NNN",
                       help="limit writes to this intent number (repeatable; in a linked worktree, defaults to the branch's own intent)")
    sweep.add_argument("--all", action="store_true",
                       help="update every intent even inside a linked git worktree")
    sweep.add_argument("--github", action="store_true",
                       help="also prove a PR-delivered intent: an intent with no feature and no branch whose named "
                            "pull requests are all merged derives complete (reads gh; off by default)")
    sweep.set_defaults(fn=run_sweep)
    status = actions.add_parser("status", help="the board: every intent's state, the reserved numbers, the blockers and where "
                                               "to resume (JSON; --write renders .dk/intents/STATUS.md); with an ID, that "
                                               "intent as the API holds it")
    status.add_argument("id", nargs="?", default=None, metavar="ID",
                        help="a remote intent id: print its state, pr_number and latest event instead of the board")
    status.add_argument("--write", action="store_true", help="render the board between the markers of .dk/intents/STATUS.md")
    status.set_defaults(fn=run_status)


def run_sweep(args) -> int:
    from dkify import intent_sweep

    return intent_sweep.cmd_sweep(args)


def run_status(args) -> int:
    from dkify import intent_sweep

    if getattr(args, "id", None):  # an id reads that intent from the API; no id is the board, exactly as before
        return status(args.id)
    return intent_sweep.cmd_status(args)


def run_offload(args) -> int:
    return offload(args.target, args.repo, args.base, dry_run=args.dry_run)


def closed(doc: Document) -> str | None:
    """Why this intent cannot start new work: it is `complete` or `superseded` (FR-009 of feature 023), else None."""
    status = str(doc.meta.get("status") or "")
    if status not in ("complete", "superseded"):
        return None
    feats = doc.meta.get("features")
    done = f" (feature {', '.join(str(f) for f in feats)})" if isinstance(feats, list) and feats else ""
    return (f"{doc.path.name} is {status}{done}: it takes no new feature. Start a new intent (`dkify intent create`), "
            "or a person sets it back by hand")


# ----------------------------------------------------------------------------- check


def resolve(project: Path, target: str | None) -> Path:
    """The file a target names: a path, a number, or — with no target — the highest intent that is not superseded."""
    if target:
        candidate = Path(target).expanduser()
        if candidate.is_file():
            return candidate
        if target.isdigit():
            matches = sorted((project / ".dk" / "intents").glob(f"{int(target):03d}-*.md"))
            if len(matches) == 1:
                return matches[0]
            raise IntentError(f"no intent {target} in .dk/intents/")
        raise IntentError(f"{target} is neither a file nor an intent number")
    directory = project / ".dk" / "intents"
    candidates = []
    for path in sorted(directory.glob("*.md")):
        try:
            meta, _ = render.split_frontmatter(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 — a broken intent cannot be the default; name it to see why
            continue
        if str(meta.get("status") or "") != "superseded":
            candidates.append((int(match[1]) if (match := NUMBER.match(path.name)) else 0, path))
    if not candidates:
        raise IntentError("no intent to check: .dk/intents/ holds nothing to read")
    return max(candidates)[1]


def result_for(doc: Document) -> dict:
    """What `--json` reports: the identity of the document and the first thing wrong, if anything."""
    found = first_violation(doc)
    return {"intent": doc.path.stem, "kind": doc.meta.get("kind"), "appetite": doc.meta.get("appetite"),
            "words": doc.body_words, "workstreams": len(doc.workstreams()), "questions": len(questions(doc)),
            "violation": found.as_dict() if found else None}


def _prereview(project: Path, doc: Document) -> Violation | None:
    """Compare a local score proposal with HEAD. This is a review of the diff, not author attribution."""
    def refuse(message: str) -> Violation:
        return Violation("intent.prereview", 1, message,
                         "preserve HEAD, fill only missing scores and append three evidence lines under ## Pre-review")

    directory = project / ".dk" / "intents"
    if (doc.path.is_symlink() or doc.path.resolve().parent != directory.resolve()
            or not NUMBER.match(doc.path.name)):
        return refuse("the proposal must be a local numbered intent")
    original = paths.git(project, "show", f"HEAD:./.dk/intents/{doc.path.name}")
    if not original:
        return refuse("the committed intent is unavailable")
    base = Document.from_text(doc.path, original)
    if (base.meta.get("status") != "ready" or base.meta.get("features") or first_violation(base)):
        return refuse("HEAD must contain a shape-clean ready intent without a feature")
    from dkify import intent_sweep

    try:
        if intent_sweep.spec_links(project).get(doc.path.name):
            return refuse("an existing specification already names this intent")
    except OSError:
        return refuse("cannot verify the specification links")
    if doc.meta.get("now") != base.meta.get("now"):
        return refuse("only a person may change now")

    fields = ("complexity", "value", "impact")
    header = doc.text.partition("\n---\n")[0].splitlines()
    for name in fields:
        if name not in doc.meta:
            return refuse(f"missing score {name}")
        if name not in base.meta:
            additions = [line for line in header if line.startswith(f"{name}:")]
            if len(additions) != 1:
                return refuse(f"expected one new {name} field")
            header.remove(additions[0])
    if header != original.partition("\n---\n")[0].splitlines() or any(doc.meta.get(k) != v for k, v in base.meta.items()):
        return refuse("the proposal changes existing fields or adds unrelated metadata")

    heading = "## Pre-review"
    if base.section("Pre-review") or doc.body.splitlines().count(heading) != 1:
        return refuse("append one new pre-review section to an unreviewed intent")
    body, _, notes = doc.body.rpartition("\n" + heading + "\n")
    if body.rstrip() != base.body.rstrip():
        return refuse("the original brief must be preserved")
    lines = [line for line in notes.splitlines() if line.strip()]
    if len(lines) != len(fields) or any(not re.fullmatch(rf"- {name} — \S.*", line)
                                        for name, line in zip(fields, lines)):
        return refuse("expected one evidence line per field in complexity, value, impact order")
    return None


def run_check(args) -> int:
    from dkify import emit

    project = paths.find_project()
    if project is None:
        emit.event("error", "not a dkify project: run `dkify init` here first", log=False)
        return 2
    try:
        doc = Document(resolve(project, args.target))
    except IntentError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    report = result_for(doc)
    if getattr(args, "prereview", False) and report["violation"] is None and (issue := _prereview(project, doc)):
        report["violation"] = issue.as_dict()
    if report["violation"] is None:
        emit.result(report, f"{report['intent']}: {report['kind']}, {report['appetite']}, {report['words']:,} words, "
                            f"{report['workstreams']} workstream(s) — pass")
        return 0
    found = report["violation"]
    emit.result(report, f"{found['code']}: {found['message']}\n  {doc.path.name}:{found['line']} — {found['fix']}")
    return 1

# ----------------------------------------------------------------------------- split


SHARD = 3  # workstreams per child; three keeps a child inside `one stage`'s 1,500 words in practice


def needs_split(doc: Document) -> str | None:
    """Why this intent should be cut, or None when it fits: the same reasons `check` refuses, plus mixed risk."""
    appetite = str(doc.meta.get("appetite") or "")
    if appetite and appetite not in APPETITE:
        return f"appetite {appetite!r} is outside the allowed tiers ({', '.join(APPETITE)})"
    if doc.body_words > APPETITE.get(appetite, max(APPETITE.values())):
        return "the body is over its appetite"
    blocks = doc.workstreams()
    if len(blocks) > 5:
        return f"{len(blocks)} workstreams; an intent carries at most five"
    named = {risk_class(doc.fields(block).get("Risk", "")) for *_, block in blocks}
    named.discard("unknown")  # "it might break" names no class: it cannot be a reason to split
    if len(named) > 1:
        return "the workstreams carry different risk classes"
    return None


def risk_class(text: str) -> str:
    """The first word of a Risk field: `medium: …` is a medium risk, and the sentence after it is the reason."""
    first = (text.strip().lower().split(" ")[0].rstrip(":,") if text.strip() else "")
    return first if first in ("low", "medium", "high") else "unknown"


def split_plan(doc: Document) -> list[dict]:
    """One child per shippable group: workstreams of the same risk class, at most SHARD per child, in order."""
    groups: list[dict] = []
    for line, number, title, _pri, block in doc.workstreams():
        risk = risk_class(doc.fields(block).get("Risk", ""))
        if not groups or groups[-1]["risk"] != risk or len(groups[-1]["workstreams"]) >= SHARD:
            groups.append({"risk": risk, "workstreams": [], "titles": []})
        groups[-1]["workstreams"].append((line, block))
        groups[-1]["titles"].append((number, title))
    return groups


def priorities(parent: Document) -> dict[str, str]:
    """Workstream number -> `(P1)`/`(P2)`/`(P3)` from its heading, so a shard never flattens a P2 to P1."""
    section = parent.section("Workstreams")
    out: dict[str, str] = {}
    for line in (section[1] if section else []):
        found = WORKSTREAM.match(line)
        if found:
            out[found["n"]] = f"({found['pri'] or 'P1'})"
    return out


def appendix_of(parent: Document) -> str | None:
    """The parent's kind appendix, verbatim: a child of a bugfix is a bugfix, and the gate says so."""
    name = APPENDICES.get(str(parent.meta.get("kind") or ""))
    found = parent.section(name) if name else None
    return f"## {name}\n" + "\n".join(found[1]).strip() if found else None


def child_title(parent: Document, group: dict) -> str:
    first = group["titles"][0][1]
    return f"{first} (from `{parent.path.stem}`)"


def child_body(parent: Document, group: dict, *, index: int, total: int) -> str:
    """A child keeps the parent's context and takes its own workstreams: one thing to plan, not a copy of everything."""
    pri = priorities(parent)
    shard = "\n\n".join(f"### W{n}. {title} {pri.get(n, '(P1)')}\n" + "\n".join(block).strip()
                          for (n, title), (_line, block) in zip(group["titles"], group["workstreams"]))
    parts = [f"# Intent: {child_title(parent, group)}"]
    for name in ("Outcome", "Users and situation", "Current state (verified)"):
        found = parent.section(name)
        if found:
            parts.append(f"## {name}\n" + "\n".join(found[1]).strip())
    parts[0] += (f"\n\nThis is shard {index} of {total} of `{parent.path.stem}`: it carries that intent's context and "
                 f"its own workstreams.")
    parts.append("## Workstreams\n\n" + shard)
    for name in ("Constraints", "Out of scope", "Known answers", "Decisions only a person makes", "Verification"):
        found = parent.section(name)
        if found:
            parts.append(f"## {name}\n" + "\n".join(found[1]).strip())
    carried = questions(parent)[:3]
    if carried:
        parts.append("## Open questions\n\n" + "\n".join(" ".join(text) for _line, text in carried))
    return "\n\n".join(parts) + "\n"


def render_child(parent: Document, group: dict, *, number: int, index: int, total: int,
                 dependency: str | None) -> tuple[Path, str]:
    """(path, text) for one child, unwritten: the caller judges it before anything reaches the disk."""
    title = child_title(parent, group)
    name = slugify(title) or "shard"
    fields = {**{k: parent.meta.get(k) for k in REQUIRED if k not in ("id", "title", "status", "features")},
              "id": f"{number:03d}", "title": title, "status": "draft", "appetite": "one stage", "features": []}
    if dependency:
        fields["depends_on"] = [dependency]
    appendix = appendix_of(parent)
    text = frontmatter(fields) + "\n" + child_body(parent, group, index=index, total=total)
    if appendix:
        text += "\n" + appendix + "\n"
    return parent.path.parent / f"{number:03d}-{name}.md", text


def apply_split(parent: Document, groups: list[dict]) -> list[Path]:
    """Write the children, then mark the parent superseded — but only once every child passes its own gate.

    The failure this forbids: children of a `bugfix` parent lost the kind appendix, so `--apply` left a superseded
    parent and shards that `check` refused, with no way back. A child that would be red means nothing is written.
    """
    if not groups:
        raise IntentError(f"{parent.path.stem} has no workstreams to group: nothing a split can make of it")
    base = next_number(parent.path.parent.parent.parent)
    planned: list[tuple[Path, str]] = []
    dependency = None
    for index, group in enumerate(groups, 1):
        path, text = render_child(parent, group, number=base + index - 1, index=index, total=len(groups),
                                  dependency=dependency)
        planned.append((path, text))
        dependency = path.stem
    for path, text in planned:
        found = first_violation(Document.from_text(path, text))
        if found is not None:
            raise IntentError(f"{path.name} would fail the gate: {found.code}: {found.message} "
                              f"(line {found.line}) — {found.fix}; nothing was written")
    for path, _ in planned:  # every destination first: a collision on the second must not leave the first written
        if path.exists():
            raise IntentError(f"{path.name} already exists; nothing was written")
    for path, text in planned:
        path.write_text(text)
    written = [path for path, _ in planned]
    text = parent.text
    meta_line = f"superseded_by: {json.dumps(written[0].stem)}"
    if "\nsuperseded_by:" in text:
        text = re.sub(r"^superseded_by:.*$", meta_line, text, flags=re.M)
    else:
        text = re.sub(r'^(status: .*)$', f'\\1\n{meta_line}', text, count=1, flags=re.M)
    text = re.sub(r"^status: .*$", 'status: "superseded"', text, count=1, flags=re.M)
    parent.path.write_text(text)
    return written


def run_split(args) -> int:
    from dkify import emit

    project = paths.find_project()
    if project is None:
        emit.event("error", "not a dkify project: run `dkify init` here first", log=False)
        return 2
    try:
        doc = Document(resolve(project, args.target))
    except IntentError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if str(doc.meta.get("status") or "") == "superseded":
        emit.event("error", f"{doc.path.stem} is already superseded by {doc.meta.get('superseded_by') or 'a child'}; "
                            "nothing was written", log=False)
        return 2
    reason = needs_split(doc)
    if reason is None:
        emit.event("error", f"{doc.path.stem} needs no split: it fits its appetite and one risk class", log=False)
        return 2
    groups = split_plan(doc)
    if not groups:
        emit.event("error", f"{doc.path.stem} has no workstreams to group ({reason}); run `dkify intent check` for the "
                            "violation to fix; nothing was written", log=False)
        return 2
    if args.apply:
        written = apply_split(doc, groups)
        emit.result({"parent": doc.path.stem, "children": [path.stem for path in written], "reason": reason},
                    f"{doc.path.stem} superseded by {len(written)} children:\n"
                    + "\n".join(f"  {path.stem}" for path in written))
        return 0
    emit.result({"parent": doc.path.stem, "reason": reason,
                 "children": [{"title": child_title(doc, group), "workstreams": [n for n, _ in group["titles"]]}
                              for group in groups]},
                f"{doc.path.stem} should be {len(groups)} intents ({reason}); nothing was written.\n"
                + "\n".join(f"  {i}. {child_title(doc, group)} — W{[n for n, _ in group['titles']]} "
                             f"(risk {group['risk']})" for i, group in enumerate(groups, 1))
                + f"\nApply with: dkify intent split {doc.meta.get('id') or doc.path.stem} --apply")
    return 0

# ----------------------------------------------------------------------------- submit


def _git(project: Path, *argv: str) -> str:
    """Run one git command the way the rest of dkify does: `proc.run` gives it a process group, so a hook it starts
    cannot outlive the call, and a timeout ends the group rather than leaving orphans behind."""
    from dkify import proc

    code, out, err, _ = proc.run(["git", *argv], cwd=project, timeout=120)
    if code:
        said = (err or out).decode(errors="replace").strip().splitlines()
        raise IntentError(f"git {argv[0]} failed: {said[-1] if said else 'no output'}")
    return out.decode(errors="replace")


def set_status(doc: Document, status: str) -> None:
    """Rewrite the one frontmatter line: the rest of the file is the person's, and this verb edits nothing else.
    Preserves symlinks by writing through to the resolved target."""
    target = doc.path.resolve() if doc.path.is_symlink() else doc.path
    text = re.sub(r"^status: .*$", f'status: "{status}"', target.read_text(encoding="utf-8"), count=1, flags=re.M)
    tmp = target.with_name(f".{target.name}.dkify-tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(target)


def run_submit(args) -> int:
    from dkify import emit

    project = paths.find_project()
    if project is None:
        emit.event("error", "not a dkify project: run `dkify init` here first", log=False)
        return 2
    if paths.git_root(project) is None:
        emit.event("error", "submit commits the intent, and this directory is not a git repository", log=False)
        return 2
    try:
        doc = Document(resolve(project, args.target))
    except IntentError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    try:
        relative = str(doc.path.resolve().relative_to(project.resolve()))
    except ValueError:  # a target outside the project is not an intent this checkout may commit (#971)
        emit.event("error", f"submit: {doc.path} resolves outside the project {project}; the intent must live "
                            "under .dk/intents/", log=False)
        return 2
    found = first_violation(doc)
    if found is not None:
        emit.event("intent.violation", f"{found.code}: {found.message}\n  {doc.path.name}:{found.line} — {found.fix}")
        return 1
    name = (paths.git(project, "config", "user.name") or "").strip()
    email = (paths.git(project, "config", "user.email") or "").strip()
    if not name or not email:
        emit.event("error", "git has no user.name/user.email in this repository, so the commit cannot be made: set them "
                            "(`git config user.name \"…\"`, `git config user.email \"…\"`) — nothing was committed",
                   log=False)
        return 2
    original = doc.path.read_text(encoding="utf-8")
    try:
        set_status(doc, "ready")
        if not _git(project, "status", "--porcelain", "--", relative).strip():
            emit.result({"intent": doc.path.stem, "path": str(doc.path), "status": "ready", "commit": None},
                        f"{doc.path.stem} is already ready and committed. Next: /dk-auto {doc.path}")
            return 0
        _git(project, "add", "--", relative)
        _git(project, "commit", "-q", "-m", f"docs({doc.path.stem}): submit the intent", "--", relative)
    except (IntentError, ValueError) as exc:
        if doc.path.read_text(encoding="utf-8") != original:
            doc.path.write_text(original)  # a commit that failed must not leave the intent `ready`
            try:
                _git(project, "reset", "-q", "--", relative)
            except IntentError:
                pass
        emit.event("error", str(exc), log=False)
        return 2
    emit.result({"intent": doc.path.stem, "path": str(doc.path), "status": "ready", "commit": _git(project, "rev-parse", "--short", "HEAD").strip()},
                f"{doc.path.stem} is ready and committed. Next: /dk-auto {doc.path}")
    return 0

# ----------------------------------------------------------------------------- offload and remote status

INTENT_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def default_base(project: Path) -> str:
    """The branch an intent is delivered against: origin's default branch, else the checked-out one, else `main`."""
    head = (paths.git(project, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD") or "").strip()
    return (head.rsplit("/", 1)[-1] if head else "") or paths.current_branch(project) or "main"


def refresh(client, repository_name: str, details: dict, project: Path | None) -> None:
    """Re-read the repository's declaration after a `stale_profile` refusal, so the retry delivers against what the
    file declares now: the profile route when the repository is identifiable, a re-registration otherwise. A
    repository that cannot be identified is a person's decision, never a guess."""
    from dkify import onboard

    identifier = str(details.get("repositoryId") or details.get("repository_id") or "")
    installation = details.get("installationId") or details.get("installation_id")
    if not identifier:  # the refusal named no id: the list route carries it, and the installation with it
        listed = client.get("/v1/repositories")
        rows = listed.get("repositories") if isinstance(listed, dict) else listed
        match = next((row for row in rows or [] if isinstance(row, dict)
                      and str(row.get("fullName") or "").lower() == repository_name.lower()), None)
        if match:
            identifier = str(match.get("id") or "")
            installation = match.get("installationId", installation)
    if identifier:
        # Stable per repository: a retried refresh is the same operation and must replay the first answer.
        key = hashlib.sha256(f"profile:{identifier}:{repository_name}".encode()).hexdigest()
        client.post(f"/v1/repositories/{identifier}/profile", {}, idempotency_key=key)
        return
    if installation:
        try:
            data = onboard.declaration(project)[1] if project is not None else b""
        except onboard.OnboardError:
            data = b""
        onboard.register(client, repository_name, int(installation), data)
        return
    raise IntentError(f"{repository_name} has no current declaration that can be re-read: run "
                      f"`dkify onboard --repo {repository_name}` and deliver the intent again")


def post_intent(client, body: dict, key: str, project: Path | None):
    """One POST, and exactly one retry when the API refuses the intent as `stale_profile`: a second such refusal is
    reported, never retried again."""
    from dkify import api

    try:
        return client.post("/v1/intents", body, idempotency_key=key)
    except api.ApiError as exc:
        if exc.code != "stale_profile":
            raise
        refresh(client, str(body["repository"]), exc.details, project)
        return client.post("/v1/intents", body, idempotency_key=key)


def resolve_base(client, repository: str, requested: str) -> str:
    """Resolve a branch only through this tenant's current, profiled default branch."""
    listed = client.get("/v1/repositories")
    rows = listed.get("repositories") if isinstance(listed, dict) else listed
    matches = [row for row in rows or [] if isinstance(row, dict)
               and str(row.get("fullName")).casefold() == repository.casefold()]
    if len(matches) != 1 or not INTENT_ID.fullmatch(str(matches[0].get("id") or "")):
        raise IntentError(f"cannot identify {repository}: run dkify onboard --repo {repository}")
    row = client.get(f"/v1/repositories/{matches[0]['id']}")
    if not isinstance(row, dict) or str(row.get("fullName")).casefold() != repository.casefold():
        raise IntentError("repository detail does not match the requested repository")
    head = row.get("headSha")
    profile = row.get("profile")
    if (not isinstance(head, str) or not re.fullmatch("[a-f0-9]{40}", head)
            or not isinstance(profile, dict) or head != profile.get("commitSha")
            or row.get("stale") is not False or requested not in (head, row.get("defaultBranch"))):
        raise IntentError("base is not the current profiled default head: check the branch and refresh the profile")
    return head


def offload(path, repo: str | None = None, base: str | None = None, *, dry_run: bool = False) -> int:
    """Deliver one intent: the module's own check first (so a refused file never reaches the network), then the file's
    bytes with the repository and the base, then the id and the command that watches it."""
    from dkify import api, onboard

    try:
        doc = Document(Path(path).expanduser())
    except IntentError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    report = result_for(doc)
    found = report["violation"]
    if found is not None:
        emit.result(report, f"{found['code']}: {found['message']}\n  {doc.path.name}:{found['line']} — {found['fix']}")
        return 1
    project = paths.find_project()
    repository_name = repo or (onboard.repository(project) if project is not None else None)
    if not repository_name:
        emit.event("error", "no repository to deliver against: pass `--repo owner/name`", log=False)
        return 2
    if base is None:
        if project is None:
            emit.event("error", "no base branch to deliver against: pass `--base <branch>` outside a checkout", log=False)
            return 2
        base = default_base(project)
    key = hashlib.sha256(doc.text.encode("utf-8")).hexdigest()
    try:
        client = api.client()
        if dry_run or not re.fullmatch("[a-f0-9]{40}", base):
            base = resolve_base(client, repository_name, base)
        if dry_run:
            emit.result({"dry_run": True, "repository": repository_name, "base": base, "sha256": key,
                         "dispatch": "unconfirmed"}, f"{repository_name} at {base} — no request posted")
            return 0
        body = {"repository": repository_name, "base": base, "body": doc.text}
        answer = post_intent(client, body, key, project)
        if isinstance(answer, dict) and (answer.get("base", base) != base or
                str(answer.get("repository", repository_name)).casefold() != repository_name.casefold()):
            raise IntentError("existing intent belongs to a different base or repository")
    except api.ApiConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiUnreachable as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except IntentError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiError as exc:
        note = ""
        undeployed = api.is_not_deployed(exc, "the intent routes (POST /v1/intents)")
        if undeployed:
            note = f" — {undeployed}"
        elif exc.status == 404:
            note = (f" — the repository is not onboarded: run `dkify onboard --repo {repository_name}`"
                    if exc.code == "repository_not_onboarded"
                    else " — no intent with that identity exists"
                    if exc.code == "intent_not_found"
                    else "")
        emit.event("error", f"{exc.describe()}{note}", log=False)
        return 1
    answer = answer if isinstance(answer, dict) else {}
    intent_id = str(answer.get("id") or answer.get("intentId") or "")
    if not intent_id:
        emit.event("error", "the API accepted the intent but answered no id: read it back with `GET /v1/intents`",
                   log=False)
        return 1
    payload = {"id": intent_id, "state": answer.get("state"), "repository": repository_name, "base": base,
               "sha256": key}
    emit.result(payload, f"{intent_id} — {repository_name} at {base}\n  watch it: dkify intent status {intent_id}")
    return 0


def latest_event(client, intent_id: str) -> dict | None:
    """The append-only trail's last row, or None while `GET /v1/intents/:id/events` is not deployed (404)."""
    from dkify import api

    try:
        answer = client.get(f"/v1/intents/{intent_id}/events")
    except api.ApiError as exc:
        if exc.status == 404:
            return None
        raise
    rows = answer.get("events") if isinstance(answer, dict) else answer
    rows = [row for row in rows or [] if isinstance(row, dict)]
    return max(rows, key=lambda row: row.get("seq") or 0) if rows else None


def status(intent_id: str) -> int:
    """What the API holds for one intent: its state, its `pr_number` and the latest event."""
    from dkify import api

    if not INTENT_ID.fullmatch(intent_id):
        emit.event("error", f"{intent_id!r} is not an intent id", log=False)
        return 2
    try:
        client = api.client()
        detail = client.get(f"/v1/intents/{intent_id}")
    except api.ApiConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiUnreachable as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiError as exc:
        undeployed = api.is_not_deployed(exc, "the intent routes (GET /v1/intents/:id)")
        if undeployed:
            emit.event("error", f"no intent {intent_id}: it does not exist, or {undeployed}", log=False)
        else:
            emit.event("error", exc.describe(), log=False)
        return 1
    detail = detail if isinstance(detail, dict) else {}
    try:
        latest = latest_event(client, intent_id)  # a second read: its refusal must not hide the state above
    except (api.ApiError, api.ApiUnreachable) as exc:
        latest = None
        emit.warn(f"the intent's event trail is not readable: {exc}")
    state = detail.get("state") or "?"
    number = detail.get("prNumber", detail.get("pr_number"))
    payload = {"id": intent_id, "state": state, "pr_number": number, "latest": latest, "intent": detail}
    lines = [f"{intent_id}  state={state}  pr_number={number if number is not None else '-'}"]
    lines.append(f"latest event: {latest.get('at') or '?'} {latest.get('kind') or '?'}"
                 if latest else "latest event: (none)")
    emit.result(payload, "\n".join(lines))
    return 0
