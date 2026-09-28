"""T049 — commit identity + trailers + [NOMDL] enforcement."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dkd.config import CommitIdentity
from dkd.git.commit import CommitMessageError, build_message, commit


def _identity() -> CommitIdentity:
    return CommitIdentity(
        author="Dkify by Data Kinetic <dkify@datakinetic.com>",
        trailer_lines=(
            "",
            "Buy the ticket. Take the ride.",
            "",
            "Co-Authored-By: Dkify <dkify@datakinetic.com>",
        ),
    )


def test_message_includes_run_id_task_ids_and_trailer() -> None:
    msg = build_message(
        subject="feat(x): do thing",
        body="body line 1\nbody line 2",
        run_id="2026-04-29T20-00-00Z-T001-7f3a2c1b",
        task_ids=["T001", "T002"],
        trailer_lines=_identity().trailer_lines,
        banned_model_names=["deepseek-pro", "glm-5.1"],
    )
    assert "Run-Id: 2026-04-29T20-00-00Z-T001-7f3a2c1b" in msg
    assert "Task-Ids: T001, T002" in msg
    assert "Buy the ticket. Take the ride." in msg
    assert "Co-Authored-By: Dkify <dkify@datakinetic.com>" in msg


def test_run_id_does_not_leak_alias() -> None:
    """[NOMDL] regression — run_id must not contain the alias substring."""
    from dkd.telemetry.schema import make_run_id

    rid = make_run_id("T012", "deepseek-pro")
    assert "deepseek" not in rid
    assert "pro" not in rid
    rid2 = make_run_id("T012", "qwen-coder-480b")
    assert "qwen" not in rid2
    assert "coder" not in rid2


def test_no_model_names_in_message_raises() -> None:
    with pytest.raises(CommitMessageError, match="NOMDL"):
        build_message(
            subject="feat: implementation by deepseek-pro",
            body="",
            run_id="r1",
            task_ids=["T001"],
            trailer_lines=_identity().trailer_lines,
            banned_model_names=["deepseek-pro"],
        )


def test_banned_trailers_are_stripped() -> None:
    msg = build_message(
        subject="feat: x",
        body="changes\n\nCo-Authored-By: Claude <claude@anthropic.com>\n🤖 Generated with magic",
        run_id="r1",
        task_ids=["T001"],
        trailer_lines=_identity().trailer_lines,
        banned_model_names=[],
    )
    assert "Claude" not in msg
    assert "🤖" not in msg
    # Co-Authored-By: Dkify must remain.
    assert "Co-Authored-By: Dkify" in msg


def test_real_commit_uses_canonical_author(tmp_path: Path) -> None:
    # Initialize a fresh repo, drop a file, and commit through our helper.
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=tmp_path,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"], cwd=tmp_path, check=True
    )
    (tmp_path / "f.txt").write_text("hi\n", encoding="utf-8")
    msg = build_message(
        subject="chore: add f",
        body="",
        run_id="rid",
        task_ids=["T001"],
        trailer_lines=_identity().trailer_lines,
        banned_model_names=[],
    )
    sha = commit(
        identity=_identity(), message=msg, repo_root=tmp_path, add_paths=["f.txt"]
    )
    assert len(sha) == 40
    out = subprocess.run(
        ["git", "log", "-1", "--format=%an|%ae|%s|%(trailers:key=Co-Authored-By)"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "Dkify by Data Kinetic" in out
    assert "dkify@datakinetic.com" in out
    assert "Co-Authored-By: Dkify <dkify@datakinetic.com>" in out


# --- 002-allocator: retry-suffix + Superseded-Run-Id (T256) ---


def test_retry_suffix_added_when_total_attempts_gt_one() -> None:
    msg = build_message(
        subject="feat(x): complete T042",
        body="",
        run_id="2026-05-01T11-00-00Z-T042-7d963f65",
        task_ids=["T042"],
        trailer_lines=_identity().trailer_lines,
        banned_model_names=[],
        escalation_attempt=2,
        total_attempts=2,
        prior_run_ids=["2026-05-01T10-58-00Z-T042-a1b2c3d4"],
    )
    # Subject suffix
    first_line = msg.split("\n", 1)[0]
    assert first_line.endswith("(retry 2/2)")
    # Body has Superseded-Run-Id trailer
    assert "Superseded-Run-Id: 2026-05-01T10-58-00Z-T042-a1b2c3d4" in msg
    # Successful attempt's run_id remains the Run-Id
    assert "Run-Id: 2026-05-01T11-00-00Z-T042-7d963f65" in msg


def test_no_retry_suffix_when_total_attempts_one() -> None:
    """Default behavior preserves 001 commit shape."""
    msg = build_message(
        subject="feat(x): complete T001",
        body="",
        run_id="rid",
        task_ids=["T001"],
        trailer_lines=_identity().trailer_lines,
        banned_model_names=[],
        # no escalation kwargs => defaults: 1/1, no priors
    )
    first_line = msg.split("\n", 1)[0]
    assert "retry" not in first_line
    assert "Superseded-Run-Id:" not in msg


def test_retry_message_contains_no_model_names() -> None:
    """[NOMDL] regression — even retry suffix + Superseded-Run-Id must not leak aliases."""
    aliases = ["deepseek-flash", "deepseek-pro", "qwen-coder-480b", "glm-5.1", "gpt-5.4"]
    msg = build_message(
        subject="feat(x): complete T042",
        body="some implementation details",
        run_id="2026-05-01T11-00-00Z-T042-7d963f65",
        task_ids=["T042"],
        trailer_lines=_identity().trailer_lines,
        banned_model_names=aliases,
        escalation_attempt=3,
        total_attempts=3,
        prior_run_ids=["abc-prior-1", "abc-prior-2"],
    )
    lower = msg.lower()
    for a in aliases:
        assert a.lower() not in lower


def test_retry_suffix_parser() -> None:
    """RETRY_SUFFIX_RE round-trips."""
    from dkd.git.commit import RETRY_SUFFIX_RE

    m = RETRY_SUFFIX_RE.search("feat(x): complete T042 (retry 3/5)")
    assert m is not None
    assert m.group("n") == "3"
    assert m.group("m") == "5"


def test_superseded_run_id_parser() -> None:
    from dkd.git.commit import SUPERSEDED_RUN_ID_RE

    body = (
        "feat: x\n\nbody\n\n"
        "Run-Id: rid-2\n"
        "Superseded-Run-Id: rid-1a\n"
        "Superseded-Run-Id: rid-1b\n"
        "Co-Authored-By: Dkify <dkify@datakinetic.com>\n"
    )
    matches = SUPERSEDED_RUN_ID_RE.findall(body)
    assert matches == ["rid-1a", "rid-1b"]
