"""`intent create` writes the next numbered file from the packaged template, and says where it came from."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from dkify import intent, render

REQUIRED_KEYS = ("id", "title", "kind", "status", "owner", "created", "updated", "version", "appetite", "features")


def project(tmp_path: Path) -> Path:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    return tmp_path


def git(*argv: str, cwd: Path) -> None:
    config = ["-c", "user.email=test@example.com", "-c", "user.name=Test"]
    subprocess.run(["git", *config, *argv], cwd=cwd, check=True, capture_output=True, text=True)


@pytest.mark.parametrize("kind", intent.KINDS)
def test_each_kind_keeps_its_own_appendix(tmp_path, kind):
    path = intent.create(project(tmp_path), kind=kind, source=None, slug="probe")
    text = path.read_text()
    meta, body = render.split_frontmatter(text)
    assert tuple(meta) == REQUIRED_KEYS
    assert meta["kind"] == kind and meta["status"] == "draft" and meta["features"] == []
    assert "<!--" not in text, "the template's drafting comments are guidance for a person, not part of the file"
    for name in intent.APPENDICES.values():
        assert (f"## {name}" in body) is (intent.APPENDICES.get(kind) == name)


def test_the_next_create_takes_the_next_number(tmp_path):
    root = project(tmp_path)
    first = intent.create(root, kind="feature", source=None, slug="one")
    second = intent.create(root, kind="feature", source=None, slug="two")
    assert first.name.startswith("001-") and second.name.startswith("002-")


def test_a_number_on_another_branch_is_skipped(tmp_path):
    root = project(tmp_path)
    git("init", "-q", cwd=root)
    (root / ".gitignore").write_text(".dk/runs/\n")
    git("add", "-A", cwd=root)
    git("commit", "-qm", "base", cwd=root)
    git("checkout", "-q", "-b", "other", cwd=root)
    (root / ".dk" / "intents").mkdir()
    (root / ".dk" / "intents" / "009-other.md").write_text("---\nid: \"009\"\n---\n")
    git("add", "-A", cwd=root)
    git("commit", "-qm", "nine", cwd=root)
    git("checkout", "-q", "-", cwd=root)
    assert intent.create(root, kind="feature", source=None, slug="next").name.startswith("010-")


def test_from_a_file_seeds_the_outcome_and_a_checked_fact(tmp_path):
    source = tmp_path / "issue.md"
    source.write_text("# The tracker export is broken\n\nIt drops the last page every time.\n")
    path = intent.create(project(tmp_path), kind="bugfix", source=str(source), slug="tracker")
    text = path.read_text()
    assert "It drops the last page every time." in text
    assert f"- `{source}` was read on" in text
    meta, _ = render.split_frontmatter(text)
    assert meta["title"] == "The tracker export is broken"


def test_a_slug_is_chosen_or_derived(tmp_path):
    root = project(tmp_path)
    assert intent.create(root, kind="feature", source=None, slug="Chosen Slug").name.endswith("chosen-slug.md")
    assert intent.create(root, kind="feature", source=None, slug=None).name.endswith("intent.md")


def test_create_never_overwrites(tmp_path, monkeypatch):
    root = project(tmp_path)
    intent.create(root, kind="feature", source=None, slug="same")
    monkeypatch.setattr(intent, "next_number", lambda project: 1)
    with pytest.raises(intent.IntentError, match="already exists"):
        intent.create(root, kind="feature", source=None, slug="same")


def test_the_cli_creates_in_a_project(tmp_path):
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home")}
    subprocess.run([sys.executable, "-m", "dkify", "init", "--agents", "claude"], cwd=tmp_path, env=env, check=True,
                   capture_output=True, text=True)
    done = subprocess.run([sys.executable, "-m", "dkify", "intent", "create", "--kind", "ops"], cwd=tmp_path,
                          env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert "001-" in done.stdout and "dkify intent check" in done.stdout
    assert list((tmp_path / ".dk" / "intents").glob("001-*.md"))


def test_a_created_file_carries_one_frontmatter_block(tmp_path):
    path = intent.create(project(tmp_path), kind="feature", source=None, slug="once")
    text = path.read_text()
    assert text.count("\n---\n") == 1, "the template's own frontmatter is a form, not part of the body"
    assert text.splitlines()[0] == "---" and text.count('id: "001"') == 1


def test_a_seeded_file_passes_the_facts_rule(tmp_path):
    source = tmp_path / "issue.md"
    source.write_text("# Broken export\n\nIt drops the last page.\n")
    doc = intent.Document(intent.create(project(tmp_path), kind="bugfix", source=str(source), slug="seeded"))
    assert intent.rule_facts(doc) is None, "the tool must not write a fact its own gate refuses"
    assert intent.rule_budget(doc) is None or doc.meta["appetite"] not in intent.APPETITE


def test_a_seed_is_marked_where_it_was_cut():
    from dkify.intent import SEED_WORDS, cut, first_paragraph

    long_paragraph = " ".join(f"word{i}" for i in range(SEED_WORDS + 40)) + ", and it goes on"
    seeded = first_paragraph(long_paragraph)
    assert seeded.endswith(" …"), seeded[-20:]
    assert len(seeded.split()) == SEED_WORDS + 1, "the marker is one more word, not a truncation"
    assert first_paragraph("Short enough to stand.") == "Short enough to stand."
    assert cut("x" * 500, 400).endswith(" …") and len(cut("x" * 500, 400)) == 402
    assert cut("short", 400) == "short"


def test_a_finding_seed_uses_the_incident_summary(tmp_path, monkeypatch):
    import json

    from dkify.intent import from_source

    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    store = tmp_path / "home" / "feedback"
    store.mkdir(parents=True)
    (store / "abc12345.json").write_text(json.dumps({
        "schema": "dk.dkify-incident.v1", "fp": "abc12345deadbeef", "kind": "exception",
        "command": "intent check", "frame": "dkify/render.py:split_frontmatter",
        "summary": "ParserError: while parsing a block mapping", "last": "2026-11-02T19:15:24Z"}))

    title, said = from_source("abc12345")
    assert title == "dkify incident abc12345deadbeef"
    assert "while parsing a block mapping" in said and "intent check" in said and "render.py" in said


def test_a_finding_seed_prefers_the_records_own_words(tmp_path, monkeypatch):
    import json

    from dkify.intent import from_source

    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    store = tmp_path / "home" / "feedback"
    store.mkdir(parents=True)
    (store / "ffff0000.json").write_text(json.dumps({
        "schema": "dk.dkify-incident.v1", "fp": "ffff000011112222", "kind": "report",
        "text": "the graph leg refuses a cycle twice", "summary": "ignored", "last": "2026-11-02T19:15:24Z"}))

    _, said = from_source("ffff0000")
    assert said == "the graph leg refuses a cycle twice"


def test_an_issue_body_is_seeded_like_a_file():
    """One paragraph, marked where it was cut: the issue path used to insert the whole body."""
    from dkify.intent import SEED_WORDS, seed_text

    body = "# not a heading for the seed\n\n" + " ".join(f"word{i}" for i in range(SEED_WORDS + 30)) + "\n\n" + "second paragraph"
    said = seed_text(body)
    assert said.endswith(" …"), said[-20:]
    assert "second paragraph" not in said


def test_a_bad_frontmatter_block_is_a_named_value_error():
    """#979: a malformed `---` block is named, not a raw PyYAML `ParserError` traceback."""
    with pytest.raises(ValueError, match="frontmatter is not valid YAML"):
        render.split_frontmatter("---\na: [\n---\nbody\n")
