"""Does this repository already forbid the trailer dkify would add? (#434)

`dkify init` asks this once, before it writes anything, to choose `attribution: dkify` or
`none`. The answer is a location (`path:line`) or None.

BIASED THE SAFE WAY, BUT NOT TRIGGER-HAPPY. A false negative keeps today's behaviour, and
`--attribution none` fixes it. A false positive quietly switches off a project's
attribution, so each rule below needs two things to agree before it reports a conflict.

PROSE: `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING*` (`.md`/`.rst`/`.txt`, any case) and the
pull-request template, at the root, in `.github/` and in `docs/`. The text is split into
sentences and list items. One of those units conflicts when it holds both:

  * a PROHIBITION: never, do not, don't, must not, may not, shall not, not permitted,
    not allowed, prohibited, forbidden, disallowed, banned, rejected. A bare "no" does not
    count ("no exceptions", "no force-pushes"). The one exception is "no" directly before
    a co-author term ("No Co-authored-by trailers").
  * a GENERAL trailer term: `Co-authored-by` or co-author(ship) in general, an AI, tool,
    bot or agent attribution, trailer or signature, or "Generated with" used for AI or tool
    attribution ("🤖 Generated with", "generated with an AI tool"). "Files generated with
    protoc" is not attribution.

A list item also takes the prohibition from its lead-in ("The following are not allowed:"
followed by "- Co-authored-by trailers", or a "Banned trailers" heading).

A ban on ONE named tool's trailer ("Never add Co-Authored-By: Claude") is not a conflict,
because dkify bans those trailers too. A ban on AI, tool or bot co-authors in general, or on
every `Co-authored-by`, is a conflict. dkify's own generated block is blanked first. It
keeps its line count, so the line number reported for the repo's own text stays correct.

CONFIG AND CHECKS:
  * commitlint (`commitlint.config.*`, `.commitlintrc*`, or `commitlint` in
    `package.json`): `never` near `co-authored-by`. That is a rule rejecting the trailer; an
    `always` rule requires it and is not a ban.
  * git hooks (`.husky/*`, `lefthook.y*ml`) and GitHub workflows (`.github/workflows/*.y*ml`,
    top level only, which is all GitHub runs): a line mentioning `co-authored-by` that FAILS
    ON ITS PRESENCE — `grep -q … && exit 1`, `if grep …; then … exit 1`, `grep -v`, a bare
    `! grep …`, or a prohibition word on the line. A check that fails on its ABSENCE
    (`grep -q … || exit 1`, `! grep … && exit 1`, `if ! grep`, "must include", "missing")
    requires the trailer, which dkify's satisfies, so it is not a conflict. Neither is a line
    that WRITES one (`git commit`, `--trailer`, `interpret-trailers`), nor an ambiguous one.
    Each line is classified from that line ALONE — never from the lines after it, where a
    later step's `required` or `|| exit 1` would decide a line it has nothing to do with.

KNOWN LIMITS: the detector does not follow a workflow or hook into a script it calls
(`run: ./scripts/check-trailers.sh`), and it does not read a multi-line block: an `if grep …;
then` whose `exit 1` is on a later line is ambiguous and not counted. It cannot see server-side hooks or rulesets, and it does
not read prose outside the files named above. Any of those is a false negative, and
`--attribution none` covers it.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_DIRS = ("", ".github", "docs")
_TOOLS = r"(?:claude|chatgpt|gpt|gemini|qwen|codex|copilot|cursor|devin|aider)"

_PROHIBIT_RE = re.compile(
    r"\b(?:never|do not|don't|must not|mustn't|may not|shall not|should not|"
    r"not (?:be )?(?:permitted|allowed|accepted)|prohibit(?:ed|s)?|forbid(?:den|s)?|"
    r"disallow(?:ed|s)?|ban(?:ned|s)?|reject(?:ed|s)?)\b"
    r"|\bno\s+(?:(?:ai|tool|bot|agent|llm)[- ])?co-?author",
    re.IGNORECASE,
)
#: One named tool's trailer — dkify bans these too, so a ban on them agrees with dkify.
_SPECIFIC_RE = re.compile(
    rf"(?:co-?authored-by:?\s*|(?:🤖\s*)?generated (?:with|by)\s+)`?{_TOOLS}\w*"
    rf"(?:\s*(?:/|,|\bor\b|\band\b)\s*{_TOOLS}\w*)*",
    re.IGNORECASE,
)
_GENERAL_RE = re.compile(
    r"co-?authored-by|\bco-?author(?:s|ship|ed|ing)?\b"
    r"|\b(?:ai|tool|bot|agent|llm|assistant)s?\b[^.\n]{0,40}"
    r"\b(?:attribution|trailer|signature|co-?author)"
    r"|\b(?:attribution|trailer|signature)s?\b[^.\n]{0,20}\b(?:for|from|of|by)\s+"
    r"(?:an?\s+|any\s+)?(?:ai|tools?|bots?|agents?|llms?)\b"
    r"|🤖\s*generated with|generated (?:with|by)\s+(?:an?\s+|any\s+)?(?:ai|llm|tool|agent|<)",
    re.IGNORECASE,
)
_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?")
_HEADING_RE = re.compile(r"^\s*#{1,6}\s")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+")
_GENERATED_BLOCK_RE = re.compile(
    r"<!--\s*dk:generated:begin\b.*?<!--\s*dk:generated:end\s*-->", re.DOTALL
)

_COAUTHOR_RE = re.compile(r"co-?authored-by", re.IGNORECASE)
_COMMITLINT_BAN_RE = re.compile(
    r"never['\"]?\s*,\s*\[?\s*['\"]co-?authored-by", re.IGNORECASE
)
_WRITE_RE = re.compile(r"git\s+commit|--trailer|interpret-trailers", re.IGNORECASE)
#: A test for the trailer: `grep`/`rg`, or bash's `=~`.
_TEST = r"(?:\b(?:grep|rg)\b|=~)"
_FAIL = r"(?:exit\s+[1-9]|false\b)"
#: Fails when the trailer is ABSENT — a check that REQUIRES it. dkify's trailer satisfies
#: it, so it is no reason for `none`. Checked first: it wins over anything below.
_REQUIRES_RE = re.compile(
    rf"\|\|\s*(?:\{{[^}}]*)?{_FAIL}"                       # grep -q … || exit 1
    rf"|\bif\s+!"                                            # if ! grep …; then exit 1
    rf"|!\s[^;&]*{_TEST}[^;]*&&\s*(?:\{{[^}}]*)?{_FAIL}"      # ! grep … && exit 1
    r"|must (?:include|contain|have|carry)|\brequired?\b|\bmissing\b",
    re.IGNORECASE,
)
#: Fails when the trailer is PRESENT — a ban.
_REJECTS_RE = re.compile(
    rf"{_TEST}[^;|&]*&&\s*(?:\{{[^}}]*)?{_FAIL}"             # grep -q … && exit 1
    rf"|\bif\s+[^;]*{_TEST}[^;]*;\s*then\b.*?{_FAIL}"       # if grep …; then exit 1 (one line)
    r"|\bgrep\s+(?:-\w*v\w*|--invert-match)\b"              # grep -v: drop the line
    rf"|(?:^|[\s\"'`:])!\s[^&;]*{_TEST}(?![^;]*(?:&&|\|\|))", # a bare `! grep …`
    re.IGNORECASE,
)


def _read(path: Path) -> str:
    try:
        return path.read_text()
    except (OSError, UnicodeDecodeError):
        return ""


def _blank_generated(text: str) -> str:
    """dkify's own block, emptied line for line so later line numbers stay true."""
    return _GENERATED_BLOCK_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def _bans(unit: str, lead_in: str = "") -> bool:
    general = _GENERAL_RE.search(_SPECIFIC_RE.sub(" ", unit))
    return bool(general) and bool(_PROHIBIT_RE.search(unit) or _PROHIBIT_RE.search(lead_in))


def _prose_conflict(text: str) -> int | None:
    """The 1-based line of the first unit that bans co-author/tool trailers, or None."""
    lines = _blank_generated(text).splitlines()
    lead_in = ""
    para: list[tuple[int, str]] = []

    def flush() -> int | None:
        if not para:
            return None
        joined, starts, pos = "", [], 0
        for n, line in para:
            starts.append((pos, n))
            joined += line.strip() + " "
            pos = len(joined)
        para.clear()
        offset = 0
        for sentence in _SENTENCE_END_RE.split(joined):
            if sentence and _bans(sentence):
                return max(n for start, n in starts if start <= offset)
            offset += len(sentence) + 1
        return None

    i = 0
    while i < len(lines):
        line = lines[i]
        if _LIST_RE.match(line):
            if (hit := flush()) is not None:
                return hit
            item, first = [line], i + 1
            while i + 1 < len(lines) and lines[i + 1].strip() and not _LIST_RE.match(lines[i + 1]) \
                    and lines[i + 1].startswith((" ", "\t")):
                i += 1
                item.append(lines[i])
            if _bans(" ".join(s.strip() for s in item), lead_in):
                return first
        elif not line.strip():
            if (hit := flush()) is not None:
                return hit
        elif _HEADING_RE.match(line):
            if (hit := flush()) is not None:
                return hit
            if _bans(line):
                return i + 1
            lead_in = line
        else:
            para.append((i + 1, line))
            # A paragraph ending in ":" introduces the list below it; any other resets it.
            lead_in = " ".join(t for _, t in para) if line.rstrip().endswith(":") else ""
        i += 1
    return flush()


def _policy_docs(root: Path) -> list[Path]:
    out: list[Path] = []
    for sub in _DIRS:
        base = root / sub if sub else root
        if not base.is_dir():
            continue
        found = sorted(p for p in base.iterdir() if p.is_file())
        for name in ("agents.md", "claude.md"):
            out += [p for p in found if p.name.lower() == name]
        out += [p for p in found if p.name.lower().startswith("contributing")
                and p.suffix.lower() in (".md", ".rst", ".txt", "")]
        out += [p for p in found if p.name.lower() == "pull_request_template.md"]
    return out


def _commitlint(root: Path) -> str | None:
    configs = sorted({*root.glob("commitlint.config.*"), *root.glob(".commitlintrc*")})
    for path in configs:
        if path.is_file() and _COMMITLINT_BAN_RE.search(_read(path)):
            return path.relative_to(root).as_posix()
    try:
        pkg = json.loads(_read(root / "package.json") or "{}")
    except ValueError:
        return None
    rules = pkg.get("commitlint") if isinstance(pkg, dict) else None
    if rules and _COMMITLINT_BAN_RE.search(json.dumps(rules)):
        return "package.json (commitlint)"
    return None


def _checks(root: Path) -> str | None:
    paths: list[Path] = []
    husky = root / ".husky"
    if husky.is_dir():
        paths += sorted(p for p in husky.iterdir() if p.is_file())
    paths += sorted(p for p in root.glob("lefthook.y*ml") if p.is_file())
    paths += sorted(p for p in root.glob(".lefthook.y*ml") if p.is_file())
    wf = root / ".github" / "workflows"
    if wf.is_dir():
        paths += sorted(p for p in wf.iterdir()
                        if p.is_file() and p.suffix in (".yml", ".yaml"))
    for path in paths:
        for n, line in enumerate(_read(path).splitlines(), 1):
            if _COAUTHOR_RE.search(line) and _rejects_trailer(line):
                return f"{path.relative_to(root).as_posix()}:{n}"
    return None


def _rejects_trailer(line: str) -> bool:
    """Does this ONE hook or workflow line fail when a commit CARRIES `Co-authored-by`?

    Only a check that fails on the trailer's presence is a ban. One that fails on its
    absence requires it — and dkify's trailer satisfies that — so it is not a conflict. A
    line that writes the trailer is neither, and anything ambiguous does not count: a
    false `none` would strip the trailer a required-trailer check then fails on (#436).
    Nothing outside the line is read (see KNOWN LIMITS for the multi-line `if`).
    """
    if _WRITE_RE.search(line) or _REQUIRES_RE.search(line):
        return False
    if _REJECTS_RE.search(line):
        return True
    # An explicit prohibition on the same line: `echo "Co-authored-by is not allowed"`.
    return bool(re.search(_TEST, line)) and bool(_PROHIBIT_RE.search(line))


def detect_conflict(project_root: Path | str = ".") -> str | None:
    """Where the repo forbids co-author/tool trailers (`path:line` or `path`), or None."""
    root = Path(project_root)
    for path in _policy_docs(root):
        line = _prose_conflict(_read(path))
        if line is not None:
            return f"{path.relative_to(root).as_posix()}:{line}"
    return _commitlint(root) or _checks(root)
