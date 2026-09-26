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

#: `attribution:` in `.dk/config.yaml` (#434). `dkify` is everything this module describes;
#: `none` means dkify adds no authorship rule at all — no author, no trailer, no ban list —
#: because the repository already has a policy of its own. A missing or unknown value is
#: `dkify`: that is what every project created before the key existed was doing.
MODES = ("dkify", "none")
DEFAULT_MODE = "dkify"

#: What `.dk/memory/attribution.md` says under `attribution: none`. The generated context
#: block says the same thing, and principles §6 only points at the file, so no copy can
#: contradict another.
NONE_POLICY = (
    "This project sets `attribution: none` in `.dk/config.yaml`, so dkify adds no author "
    "identity, trailer or banned-phrase rule to commits or PRs. Commits dkify makes use this "
    "repository's own git identity and carry no trailer. Agents follow this repository's own "
    "authorship policy (its AGENTS.md, CONTRIBUTING and CI checks). "
    "`dkify config set attribution dkify` switches the Dkify rule on."
)
NONE_RULE_FILE = (
    "# Attribution\n\n"
    "> Canonical rule for commit and PR authorship on this project. Every agent honors it.\n\n"
    "**Attribution: none** — follow this repository's own authorship policy.\n\n"
    f"{NONE_POLICY}\n"
)

_IDENTITY_RE = re.compile(r"\*\*Author identity\*\*[^`]*`([^`]+)`")
_TRAILER_RE = re.compile(r"\*\*Trailer block\*\*.*?```\w*\n(.*?)```", re.S)
_BANNED_SECTION_RE = re.compile(r"###\s*\d*\.?\s*Banned phrases\s*\n(.*?)(?=\n##|\Z)", re.S)
_BULLET_RE = re.compile(r"^\s*[-*]\s+`([^`]+)`", re.M)


class AttributionError(ValueError):
    """`attribution.md` exists but does not say what it claims to say."""


def _git_identity(project_root: Path | str) -> str | None:
    """`Name <email>` as git resolves it for this repo, or None when it has none.

    Under `attribution: none` the author of a commit dkify makes is the repository's own
    identity, not Dkify's. The Dkify default remains the fallback only because some commits
    (dkd's preserved attempts, bookkeeping on a bare CI runner) must have an author.
    """
    import subprocess

    def get(key: str) -> str:
        try:
            out = subprocess.run(["git", "config", "--get", key], cwd=project_root,
                                 capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.SubprocessError):
            return ""
        return out.stdout.strip() if out.returncode == 0 else ""

    name, email = get("user.name"), get("user.email")
    return f"{name} <{email}>" if name and email else None


def mode(project_root: Path | str = ".") -> str:
    """`dkify` or `none`, from `.dk/config.yaml`; anything else reads as `dkify`."""
    from dkify.config import read_config

    value = read_config(Path(project_root)).get("attribution", DEFAULT_MODE)
    return value if value in MODES else DEFAULT_MODE


def render_rule_file(template: bytes, rule_mode: str) -> bytes:
    """`.dk/memory/attribution.md` as dkify writes it for this mode."""
    return NONE_RULE_FILE.encode() if rule_mode == "none" else template


# ---------- principles §6: a pointer, not a second copy of the rule ----------
#
# §6 used to RESTATE the Dkify rule. `principles.md` is seeded — the project's once it lands
# — so a restatement could never follow `attribution:` when it changed: `config set
# attribution none` left §6 demanding the Dkify trailer. §6 now points at `attribution.md`,
# the one file that is re-rendered for the mode. `upgrade` swaps an old §6 for the pointer
# only when it is byte for byte a §6 dkify shipped; a §6 somebody wrote is theirs.

_SECTION_RE = re.compile(r"### \d+\. Attribution\n.*?(?=\n### |\n## |\Z)", re.DOTALL)

#: sha256 of every §6 dkify has written, trailing whitespace stripped. MAINTENANCE RULE:
#: when the template's §6 changes, add the old hash here and never remove one;
#: `test_every_shipped_principles_section_is_known` fails until the current one is listed.
KNOWN_PRINCIPLES_SECTIONS: dict[str, str] = {
    # 187e1448 (v1.0) … 27380a3: the Dkify rule, restated in full.
    "42c9728e573122c8222776cf36ac1149a30fb23cb636772c44ce797b9e911692": "dkify rule",
    # #436 before review: the `attribution: none` restatement.
    "eb23b1db3b904fc9c9db6ff536b1aa5aa47f276f1079ada4729848fb8df926cc": "none rule",
    # Now: the pointer.
    "fcbcbe30f14d03dd4e2ba5dd71ffdb3b2259abc5d8f42ab5470fd4c7ae504c3d": "pointer",
}


def _section_hash(section: str) -> str:
    import hashlib

    return hashlib.sha256(section.rstrip().encode()).hexdigest()


def principles_section(text: str) -> str | None:
    """`principles.md`'s Attribution section, or None if it has none."""
    match = _SECTION_RE.search(text)
    return match.group(0) if match else None


def migrate_principles(project_root: Path | str, template: Path, *, dry: bool) -> tuple[bool, str | None]:
    """Point an old dkify §6 at `attribution.md`. Returns (changed, warning).

    Replaced only when the section on disk is one dkify shipped (`KNOWN_PRINCIPLES_SECTIONS`)
    and differs from the template's. A §6 anyone edited is left alone and named in the
    warning, because it may now say something `attribution.md` does not.
    """
    path = Path(project_root) / ".dk" / "memory" / "principles.md"
    try:
        text = path.read_text()
        want = principles_section(template.read_text())
    except (OSError, UnicodeDecodeError):
        return False, None
    have = principles_section(text)
    if have is None or want is None or have.rstrip() == want.rstrip():
        return False, None
    if _section_hash(have) not in KNOWN_PRINCIPLES_SECTIONS:
        return False, (
            f"{path.relative_to(project_root).as_posix()}: the Attribution section was edited, "
            f"so upgrade left it. The rule lives in .dk/memory/attribution.md; replace the "
            f"section with the pointer in a fresh `dkify init` so the two cannot disagree."
        )
    if not dry:
        path.write_text(text.replace(have.rstrip(), want.rstrip(), 1))
    return True, None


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
    #: `dkify` or `none` (#434). Under `none` the trailer is empty, nothing is banned, and
    #: `identity` is the repo's own git identity (Dkify's only when git has none).
    mode: str = DEFAULT_MODE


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
    if mode(project_root) == "none":
        return Attribution(_git_identity(project_root) or DEFAULT_IDENTITY, "", (),
                           "config: attribution none", mode="none")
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
