"""The PR body `dkify land` writes is the repository's template, filled from records."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from dkify import prtemplate

HEADER = re.compile(r"<!--\n((?:[a-z_]+: .+\n)+)-->\n")
TEMPLATE = """<!--
lane: null
hot_paths: null
intent: null
stage: null
size: {"files":null,"additions":null,"deletions":null}
gate: {"head":null,"result":"pending","receipt":null}
risk: null
-->

## Outcome
one imperative sentence

## Why now
one sentence

## Acceptance
the criteria

## Evidence
the commands and results

## Size and leftovers
the counts

## Rollback
the reversal
"""


def _git(project: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _project(tmp_path: Path) -> tuple[Path, str, str]:
    project = tmp_path / "proj"
    (project / ".dk" / "intents").mkdir(parents=True)
    fdir = project / ".dk" / "specs" / "050-x"
    (fdir / "memory").mkdir(parents=True)
    (project / ".dk" / "runs").mkdir(parents=True)
    (project / ".dk" / "intents" / "050-x.md").write_text(
        '---\nid: "050"\ntitle: "A thing works"\nkind: "feature"\nstatus: "ready"\n'
        'appetite: "one PR"\nfeatures: ["050-x"]\n---\n\n# Intent\n',
        encoding="utf-8",
    )
    (fdir / "spec.md").write_text("# Feature specification: A thing works\n", encoding="utf-8")
    (fdir / "stage-status.md").write_text(
        "**Pipeline state**: in-progress\n**Current stage pointer**: Stage 1\n\n"
        "## Stage 1 — The thing \u2705\n\n**Exit gate**: the focused test is green\n",
        encoding="utf-8",
    )
    (project / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    (project / ".github").mkdir(parents=True)
    (project / ".github" / "pull_request_template.md").write_text(TEMPLATE, encoding="utf-8")
    _git(project, "init", "-q", "-b", "main")
    _git(project, "config", "user.email", "t@example.com")
    _git(project, "config", "user.name", "t")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "base")
    base = _git(project, "rev-parse", "HEAD")
    (project / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    (project / ".github" / "workflows").mkdir(parents=True)
    (project / ".github" / "workflows" / "x.yml").write_text("name: x\n", encoding="utf-8")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "head")
    head = _git(project, "rev-parse", "HEAD")
    return project, base, head


def _header(body: str) -> dict:
    raw = HEADER.match(body)
    assert raw is not None, body[:200]
    pairs = [line.split(": ", 1) for line in raw.group(1).splitlines()]
    assert len(pairs) == 7
    assert {k for k, _ in pairs} == {"lane", "hot_paths", "intent", "stage", "size", "gate", "risk"}
    return {k: json.loads(v) for k, v in pairs}


def test_a_green_attempt_on_this_head_fills_the_header(tmp_path: Path) -> None:
    project, base, head = _project(tmp_path)
    (project / ".dk" / "runs" / "tasks.jsonl").write_text(
        json.dumps({"feature": "050-x", "commit": head, "outcome": "done", "run_id": "r1"}) + "\n",
        encoding="utf-8",
    )
    body = prtemplate.render(project, project / ".dk" / "specs" / "050-x", base, head, 1)
    header = _header(body)
    assert header["intent"] == "050"
    assert header["stage"] == 1
    assert header["size"] == {"files": 2, "additions": 2, "deletions": 0}
    assert header["hot_paths"] == ["workflow"]
    assert header["gate"]["result"] == "pass"
    assert header["gate"]["receipt"] == ".dk/runs/tasks.jsonl#r1"
    assert "## Outcome" in body and "A thing works" in body
    assert "the focused test is green" in body


def test_no_attempt_for_this_head_is_unavailable_not_pass(tmp_path: Path) -> None:
    project, base, head = _project(tmp_path)
    (project / ".dk" / "runs" / "tasks.jsonl").write_text(
        json.dumps({"feature": "050-x", "commit": "0" * 40, "outcome": "done", "run_id": "r0"})
        + "\n",
        encoding="utf-8",
    )
    header = _header(prtemplate.render(project, project / ".dk" / "specs" / "050-x", base, head, 2))
    assert header["gate"] == {"head": head, "result": "unavailable", "receipt": None}
    assert header["intent"] == "050"


def test_no_records_still_parses(tmp_path: Path) -> None:
    project, base, head = _project(tmp_path)
    (project / ".dk" / "intents" / "050-x.md").unlink()
    header = _header(prtemplate.render(project, project / ".dk" / "specs" / "050-x", base, head, 1))
    assert header["intent"] is None
    assert header["gate"]["result"] == "unavailable"


def test_the_repositorys_own_template_governs_the_body(tmp_path: Path) -> None:
    project, base, head = _project(tmp_path)
    (project / ".github" / "pull_request_template.md").write_text(
        "<!--\nintent: null\nour_key: null\n-->\n\n## Why now\nours\n\n## Our own section\nours\n",
        encoding="utf-8",
    )
    body = prtemplate.render(project, project / ".dk" / "specs" / "050-x", base, head, 1)
    raw = HEADER.match(body)
    assert raw is not None, body[:200]
    pairs = dict(line.split(": ", 1) for line in raw.group(1).splitlines())
    assert list(pairs) == ["intent", "our_key"], "the file's keys, in the file's order"
    assert json.loads(pairs["intent"]) == "050"
    assert pairs["our_key"] == "null", "a key the renderer has no value for is null, never invented"
    assert "## Our own section" in body, "a heading the renderer does not fill keeps its place in the body"
    assert "unavailable: this renderer does not fill this section." in body
    assert "## Size and leftovers" not in body, "a section the template does not have is not invented"


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (None, "missing"),
        ("# no header block here\n\n## Outcome\nx\n", "headerless"),
        ("<!--\nlane: null\n-->\n\nno sections at all\n", "sectionless"),
    ],
)
def test_a_template_that_cannot_be_read_is_refused(tmp_path: Path, text: str | None, why: str) -> None:
    project, base, head = _project(tmp_path)
    path = project / ".github" / "pull_request_template.md"
    path.unlink() if text is None else path.write_text(text, encoding="utf-8")

    with pytest.raises(prtemplate.TemplateMissing) as caught:
        prtemplate.render(project, project / ".dk" / "specs" / "050-x", base, head, 1)

    assert ".github/pull_request_template.md" in str(caught.value), f"the {why} template is named in the refusal"
