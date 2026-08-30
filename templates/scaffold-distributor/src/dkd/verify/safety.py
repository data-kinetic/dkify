"""Static safety checks: [NOPSH] and [NOMDL] enforcement on the dispatcher itself
and on commit messages.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

# Match `git push` separated by anything that isn't a letter/digit — catches both
# shell strings ("git push origin") and argv-list forms ("'git', 'push', ...").
_GIT_PUSH_RE = re.compile(r"\bgit\b[^A-Za-z0-9]+\bpush\b")


class SafetyViolation(RuntimeError):
    pass


def assert_no_git_push_in_source(src_dir: Path) -> None:
    """[NOPSH] — dispatcher source must not contain `git push`. Strings inside
    the sandbox denylist *patterns* are exempt because they are explicitly
    looking for the pattern, not invoking it.
    """
    src_dir = src_dir.resolve()
    offenders: list[str] = []
    for path in src_dir.rglob("*.py"):
        # Skip safety.py itself and tests; this rule is about runtime code.
        if path.name == "safety.py":
            continue
        text = path.read_text(encoding="utf-8")
        # Strip patterns that are intentionally regex-quoting `git push` for the denylist.
        # Heuristic: lines containing both `r"` (raw string) and the pattern are exempt.
        scrubbed_lines: list[str] = []
        for line in text.splitlines():
            if 'denylist' in line.lower() or ('r"' in line and "push" in line):
                continue
            scrubbed_lines.append(line)
        scrubbed = "\n".join(scrubbed_lines)
        if _GIT_PUSH_RE.search(scrubbed):
            offenders.append(str(path.relative_to(src_dir)))
    if offenders:
        raise SafetyViolation(
            "[NOPSH] git push found in dispatcher source: " + ", ".join(offenders)
        )


def assert_no_model_names(text: str, banned: Iterable[str]) -> None:
    """[NOMDL] — given text must contain no banned model alias/id substring."""
    lowered = text.lower()
    for needle in banned:
        if needle and needle.lower() in lowered:
            raise SafetyViolation(
                f"[NOMDL] text contains banned model name: {needle!r}"
            )
