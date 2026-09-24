"""Build and execute the canonical Dkify commit (no model names, no push, no signoff drift).

[NOMDL] [ATTRB] enforced here. [NOPSH] enforced by `dkd.verify.safety` (static check).
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterable
from pathlib import Path

from dkd.config import CommitIdentity
from dkd.envscrub import project_env

# Trailers we strip if any tool inserts them. The substitution is case-insensitive.
_BANNED_TRAILER_PATTERNS = [
    re.compile(r"(?im)^\s*Co-Authored-By:\s*(Claude|GPT|ChatGPT|Gemini|Qwen|Codex|Copilot)\b.*$"),
    re.compile(r"(?im)^\s*🤖\s*Generated with .*$"),
    re.compile(r"(?im)^\s*Written by\s+(Claude|GPT|Gemini|Qwen|Codex|Copilot)\b.*$"),
]

# 002-allocator: regexes for parsing the retry-suffix + Superseded-Run-Id trailer.
# These are exposed for tests/audit-tools; runtime code uses build_message instead.
RETRY_SUFFIX_RE = re.compile(r"\(retry\s+(?P<n>\d+)/(?P<m>\d+)\)\s*$")
SUPERSEDED_RUN_ID_RE = re.compile(
    r"(?im)^\s*Superseded-Run-Id:\s*(?P<run_id>[A-Za-z0-9._:\-]+)\s*$"
)


class CommitMessageError(ValueError):
    pass


def _strip_banned_trailers(text: str) -> str:
    out = text
    for pat in _BANNED_TRAILER_PATTERNS:
        out = pat.sub("", out)
    return out


def assert_no_model_names(text: str, banned: Iterable[str]) -> None:
    """Raise if any banned alias/id substring appears in the commit message."""
    for needle in banned:
        if not needle:
            continue
        if needle.lower() in text.lower():
            raise CommitMessageError(
                f"[NOMDL] commit message contains banned model name: {needle!r}"
            )


def build_message(
    *,
    subject: str,
    body: str,
    run_id: str,
    task_ids: Iterable[str],
    trailer_lines: Iterable[str],
    banned_model_names: Iterable[str],
    escalation_attempt: int = 1,
    total_attempts: int = 1,
    prior_run_ids: Iterable[str] = (),
) -> str:
    """Build a Dkify commit message.

    002-allocator additions (FR-022):
    - When `total_attempts > 1`, append ` (retry N/M)` to the subject.
    - For each entry in `prior_run_ids`, append a `Superseded-Run-Id: <id>`
      trailer line so audit trail is reachable from `git log` alone.

    The default values (escalation_attempt=1, total_attempts=1, prior_run_ids=())
    preserve 001 behavior for non-escalated commits.
    """
    if "\n" in subject:
        raise CommitMessageError("commit subject must be a single line")
    body_clean = _strip_banned_trailers(body).rstrip()
    task_id_csv = ", ".join(task_ids)
    prior_ids_list = list(prior_run_ids)

    final_subject = subject
    if total_attempts > 1:
        final_subject = f"{subject} (retry {escalation_attempt}/{total_attempts})"

    parts: list[str] = [final_subject, ""]
    if body_clean:
        parts.append(body_clean)
        parts.append("")
    parts.append(f"Run-Id: {run_id}")
    if task_id_csv:
        parts.append(f"Task-Ids: {task_id_csv}")
    for prior_id in prior_ids_list:
        parts.append(f"Superseded-Run-Id: {prior_id}")
    # `trailer_lines` is intended to begin with a blank-line separator; we honor as-given.
    for line in trailer_lines:
        parts.append(line)
    message = "\n".join(parts).rstrip() + "\n"
    assert_no_model_names(message, banned_model_names)
    return message


def commit(
    *,
    identity: CommitIdentity,
    message: str,
    repo_root: Path,
    add_paths: Iterable[str] | None = None,
) -> str:
    """Run `git add` (if paths given) and `git commit --author=...`. Returns commit SHA."""
    if add_paths:
        subprocess.run(  # noqa: S603
            ["git", "add", "--", *add_paths],
            cwd=repo_root,
            check=True,
            capture_output=True,
            text=True,
            env=project_env(),
        )
    proc = subprocess.run(  # noqa: S603
        ["git", "commit", "--author", identity.author, "-m", message],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
        env=project_env(),  # pre-commit/commit-msg hooks run the project's tools
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git commit failed (exit {proc.returncode}): {proc.stderr.strip()}"
        )
    sha_proc = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
        env=project_env(),
    )
    return sha_proc.stdout.strip()
