"""Who commits, and what they sign it with — read from the project, not from here.

`.dk/memory/attribution.md` calls itself "the canonical rule … every agent honors it …
edit freely, changes take effect immediately". Until this module it was parsed by nothing:
the identity it documents was hardcoded seventeen times across eight modules in three
different git mechanisms, so editing the file changed exactly nothing (D301, D303).

WHAT THIS MODULE IS NOT. It does not decide the attribution text (NG-203) and it never
reads, writes or relocates a credential (D307/NG-201). Identity is not authorisation.

THE DEFAULT IS BYTE-FOR-BYTE TODAY'S BEHAVIOUR. An absent file must change nothing at all,
because the alternative is a project whose commits silently re-attribute the day this
lands. A malformed file also falls back — but loudly, as a doctor finding carrying the
parse error (FR-208), because a rule nobody can read failing silently is how the original
defect happened.

[NOLOG] — this module handles names and email addresses that are published in commits by
design. It handles no secrets, and must never be extended to.
"""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass
from pathlib import Path

#: Reproduces the strings that were hardcoded before this module existed. Changing these
#: changes behaviour for every project that has no `attribution.md`, which is why the test
#: pins them against the literals they replaced rather than against themselves.
DEFAULT_IDENTITY = "Dkify by Data Kinetic <dkify@datakinetic.com>"
DEFAULT_TRAILER = (
    "Buy the ticket. Take the ride.\n\nCo-Authored-By: Dkify <dkify@datakinetic.com>"
)
#: As prose, exactly as `attribution.md` lists them. Compiled by `_compile`.
DEFAULT_BANNED = (
    "Co-Authored-By: Claude ...",
    "Co-Authored-By: GPT ...",
    "Co-Authored-By: Gemini ...",
    "Co-Authored-By: Qwen ...",
    "Co-Authored-By: Codex ...",
    "Co-Authored-By: Copilot ...",
    "🤖 Generated with <any tool>",
    "Written by <any agent>",
)

RULE_FILE = Path(".dk") / "memory" / "attribution.md"

_IDENTITY_RE = re.compile(r"\*\*Author identity\*\*[^`]*`([^`]+)`")
_TRAILER_RE = re.compile(r"\*\*Trailer block\*\*.*?```\w*\n(.*?)```", re.S)
_BANNED_SECTION_RE = re.compile(r"###\s*\d*\.?\s*Banned phrases\s*\n(.*?)(?=\n##|\Z)", re.S)
_BULLET_RE = re.compile(r"^\s*[-*]\s+`([^`]+)`", re.M)


class AttributionError(ValueError):
    """`attribution.md` exists but does not say what it claims to say."""


@dataclass(frozen=True)
class Attribution:
    identity: str
    trailer: str
    banned: tuple[str, ...]
    #: Where it came from, so a caller can say "default" rather than implying the file
    #: was read. `doctor` needs the distinction; so does anyone debugging a wrong author.
    source: str
    #: Set only when a present file could not be parsed. The caller still gets a usable
    #: Attribution — the defaults — and the error travels with it instead of vanishing.
    error: str | None = None


def _compile(phrase: str) -> re.Pattern[str]:
    """One banned phrase, as prose, into a matcher.

    THE PROSE IS THE SOURCE, so the placeholders in it have to mean something. `...` and
    `<any tool>` are how a human writes "and whatever follows"; they are not literals to
    match. Everything else is escaped, so a phrase containing `.` or `(` cannot quietly
    become a wildcard.

    CASE-INSENSITIVE, and that is not politeness. `attribution.md` bans
    `Co-Authored-By: Claude …`; GitHub writes `Co-authored-by: Claude …` when it
    synthesises a co-author during a squash merge. A case-sensitive ban misses the exact
    string that actually lands on `main` — verified against commit `1a46420`, where
    `grep -c "Co-Authored-By: Claude"` returns 0 while the line is plainly present.
    """
    placeholder = re.compile(r"<[^>]*>|\.\.\.")
    # RSTRIP EACH PART before joining. `Co-Authored-By: GPT ...` has a space before the
    # placeholder because that is how the sentence reads, not because a space must follow
    # `GPT` — and requiring one lets `Co-Authored-By: gpt-4 <…>` walk straight through the
    # ban. A placeholder means "and whatever follows", which includes a hyphen and
    # includes nothing at all. Found by the test that fed it a real model name.
    parts = [re.escape(p.rstrip()) for p in placeholder.split(phrase)]
    return re.compile(".*".join(parts).rstrip(), re.IGNORECASE)


def _parse(text: str) -> tuple[str, str, tuple[str, ...]]:
    identity = _IDENTITY_RE.search(text)
    if not identity:
        raise AttributionError("no `**Author identity**` line with a backticked value")

    trailer = _TRAILER_RE.search(text)
    if not trailer:
        raise AttributionError("no fenced trailer block after `**Trailer block**`")

    section = _BANNED_SECTION_RE.search(text)
    banned = tuple(_BULLET_RE.findall(section.group(1))) if section else ()

    # DEDENT, because the block this matches lives inside a bullet in the TL;DR and is
    # indented two spaces. Without this the trailer carries that indentation into every
    # commit message — and the default would silently stop matching what shipped before.
    body = textwrap.dedent(trailer.group(1)).strip()
    return identity.group(1).strip(), body, banned


def load(project_root: Path | str = ".") -> Attribution:
    """The project's rule, or the packaged default, always with a usable answer.

    Three outcomes, kept distinct because they mean different things to `doctor`:
    the file is absent (normal, silent), present and readable (the point of the feature),
    or present and malformed (defaults, plus an error that must be reported).
    """
    path = Path(project_root) / RULE_FILE
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError):
        return Attribution(DEFAULT_IDENTITY, DEFAULT_TRAILER, DEFAULT_BANNED, "default")

    try:
        identity, trailer, banned = _parse(text)
    except AttributionError as exc:
        return Attribution(
            DEFAULT_IDENTITY, DEFAULT_TRAILER, DEFAULT_BANNED, "default",
            error=f"{path}: {exc}",
        )
    return Attribution(identity, trailer, banned or DEFAULT_BANNED, str(path))


def identity(project_root: Path | str = ".") -> str:
    """`Name <email>` for `git commit --author=`."""
    return load(project_root).identity


def trailer(project_root: Path | str = ".") -> str:
    """The block that ends a commit message or PR body."""
    return load(project_root).trailer


def name_email(project_root: Path | str = ".") -> tuple[str, str]:
    """`identity()` split for the two places git wants the halves separately.

    `GIT_AUTHOR_NAME`/`GIT_AUTHOR_EMAIL` and `git config user.name`/`user.email` take a
    name and an address, not an RFC-5322 string. Splitting here rather than at each call
    site means the parse exists once and every caller agrees about what `<>` means.

    A value with no angle brackets is returned as a name with an empty address rather than
    being rejected: `identity()` comes from a file a human edits, and a half-written
    identity should degrade to something git can still be handed, not raise in the middle
    of a commit.
    """
    value = identity(project_root)
    match = re.fullmatch(r"\s*(?P<name>.*?)\s*<(?P<email>[^>]*)>\s*", value)
    return (match.group("name"), match.group("email")) if match else (value.strip(), "")


def banned_phrases(project_root: Path | str = ".") -> tuple[re.Pattern[str], ...]:
    """Compiled matchers, not strings — see `_compile` for why the case matters."""
    return tuple(_compile(p) for p in load(project_root).banned)
