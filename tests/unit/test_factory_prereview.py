"""Intent 881. The agent may fill missing scores with evidence and may never set urgency."""

from __future__ import annotations

from argparse import Namespace
from pathlib import Path

import pytest
from dkify import intent
from test_intent_sweep import build, git, intents

SCORES = "complexity: M\nvalue: 3\nimpact: 1\n"
NOTES = """
## Pre-review

- complexity — Two workstreams touch the CLI and tests.
- value — The request covers everyone submitting a local intent.
- impact — No launch dependency is named.
"""


def fixture(tmp_path: Path, monkeypatch, urgency: str = "") -> tuple[Path, str]:
    root = build(tmp_path)
    (root / ".dk/config.toml").touch()
    path = intents(root)["021"]
    original = path.read_text().replace('status: "draft"', 'status: "ready"')
    original = original.replace("features: []", urgency + "features: []")
    path.write_text(original)
    git(root, "add", str(path))
    git(root, "commit", "-qm", "human baseline")
    monkeypatch.chdir(root)
    return path, original.replace("features: []", SCORES + "features: []").rstrip() + "\n" + NOTES


def check(path: Path, *, prereview: bool = True) -> int:
    return intent.run_check(Namespace(target=str(path), prereview=prereview))


@pytest.mark.parametrize("urgency", ["", "now: true\n", "now: false\n"])
def test_preserve_a_persons_choice(tmp_path: Path, monkeypatch, urgency: str) -> None:
    path, proposal = fixture(tmp_path, monkeypatch, urgency)
    path.write_text(proposal)
    assert check(path) == 0
    assert path.read_text() == proposal


@pytest.mark.parametrize(("before", "after"), [
    ("", "now: true\n"), ("", "now: false\n"), ("now: true\n", ""), ("now: false\n", "now: true\n"),
])
def test_urgency_is_human_only(tmp_path: Path, monkeypatch, before: str, after: str) -> None:
    path, proposal = fixture(tmp_path, monkeypatch, before)
    path.write_text(proposal.replace(before + SCORES, after + SCORES))
    assert check(path, prereview=False) == 0
    assert check(path) == 1


@pytest.mark.parametrize(("before", "after"), [
    ("- value — The request covers everyone submitting a local intent.", "- value — "),
    ("## Outcome", "## Outcome\n\nDifferent scope."),
    ("value: 3\n", ""),
    ("impact: 1", "impact: 4"),
    ("owner: \"Operator\"", "owner: \"Other\""),
])
def test_refuse_incomplete_or_unrelated_edits(tmp_path: Path, monkeypatch, before: str, after: str) -> None:
    path, proposal = fixture(tmp_path, monkeypatch)
    assert before in proposal
    path.write_text(proposal.replace(before, after))
    assert check(path) == 1


def test_no_untracked_baseline(tmp_path: Path, monkeypatch) -> None:
    path, proposal = fixture(tmp_path, monkeypatch)
    elsewhere = path.with_name("1001-other.md")
    elsewhere.write_text(proposal.replace('id: "021"', 'id: "1001"'))
    assert check(elsewhere) == 1


def test_an_existing_score_is_preserved(tmp_path: Path, monkeypatch) -> None:
    path, proposal = fixture(tmp_path, monkeypatch, "impact: 2\n")
    proposal = proposal.replace(SCORES, SCORES.replace("impact: 1\n", ""))
    path.write_text(proposal)
    assert check(path) == 0
    path.write_text(proposal.replace("impact: 2", "impact: 1"))
    assert check(path) == 1


@pytest.mark.parametrize(("before", "after"), [
    ('status: "ready"', 'status: "draft"'),
    ("features: []", 'features: ["021-started"]'),
    ("impact: 1", "impact: 3\nimpact: 1"),
])
def test_ineligible_or_duplicate_input(tmp_path: Path, monkeypatch, before: str, after: str) -> None:
    path, proposal = fixture(tmp_path, monkeypatch)
    if before in path.read_text():
        path.write_text(path.read_text().replace(before, after))
        git(path.parent, "add", str(path))
        git(path.parent, "commit", "-qm", "ineligible baseline")
    path.write_text(proposal.replace(before, after))
    assert check(path) == 1


def test_nested_project_uses_its_own_committed_intent(tmp_path: Path, monkeypatch) -> None:
    path, proposal = fixture(tmp_path, monkeypatch)
    root = path.parents[2]
    nested = root / "packages" / "nested"
    candidate = nested / ".dk" / "intents" / path.name
    candidate.parent.mkdir(parents=True)
    (nested / ".dk/config.toml").touch()
    candidate.write_text(path.read_text().replace("features: []", "now: false\nfeatures: []"))
    git(root, "add", str(candidate))
    git(root, "commit", "-qm", "nested baseline")
    monkeypatch.chdir(nested)
    candidate.write_text(proposal.replace(SCORES, "now: false\n" + SCORES))
    assert check(candidate) == 0
    candidate.write_text(proposal)
    assert check(candidate) == 1


def test_linked_spec_prevents_review_even_with_empty_feature_list(tmp_path: Path, monkeypatch) -> None:
    path, proposal = fixture(tmp_path, monkeypatch)
    root = path.parents[2]
    folder = root / ".dk/specs/099-review-started"
    folder.mkdir()
    spec = folder / "spec.md"
    spec.write_text(f"# Feature\n\n**Input**: `.dk/intents/{path.name}`\n")
    git(root, "add", str(spec))
    git(root, "commit", "-qm", "start planning")
    path.write_text(proposal)
    assert check(path, prereview=False) == 0
    assert check(path) == 1
