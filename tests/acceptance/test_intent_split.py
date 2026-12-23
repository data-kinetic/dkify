"""`dkify intent split`: propose, then `--apply`, in a scratch project.

The proposal writes nothing — that is the person's decision — and the children it writes have to pass `check`
themselves, with `depends_on` set and the parent marked superseded.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

INTENT = '''---
id: "001"
title: "Six things get done together"
kind: "feature"
status: "draft"
owner: "Test"
created: "2026-11-02"
updated: "2026-11-02"
version: "1.0.0"
appetite: "one stage"
features: []
---

# Intent: six things get done together

## Outcome

Six things are done.

## Users and situation

Someone wants them.

## Current state (verified)

- nothing exists yet (`ls`, 2026-11-02)

## Workstreams

{workstreams}

## Constraints

- none

## Out of scope

- everything else

## Known answers

- the answer

## Decisions only a person makes

| Decision | Who | When |

## Verification

- `dkify intent check 001` exits 0

## Open questions

1. Which first? Default: the first.
'''


def workstream(n: int, risk: str = "low") -> str:
    return (f"### W{n}. Do thing {n} (P1)\n\n- **Problem:** thing {n} is not done\n- **Do:** do thing {n}\n"
            f"- **Don't:** skip it\n- **Done when:** `dkify intent check 001` exits 0\n- **Risk:** {risk}\n")


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".dk" / "intents").mkdir(parents=True)
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    path = tmp_path / ".dk" / "intents" / "001-six.md"
    path.write_text(INTENT.format(workstreams="\n".join(workstream(n) for n in range(1, 7))))
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home")}

    def run(*argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "dkify", *argv], cwd=tmp_path, env=env, capture_output=True,
                              text=True, timeout=120)

    return tmp_path, run


def test_a_proposal_writes_nothing(project):
    root, run = project
    before = sorted(p.name for p in (root / ".dk" / "intents").iterdir())
    done = run("intent", "split", "001")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing was written" in done.stdout and "--apply" in done.stdout
    assert sorted(p.name for p in (root / ".dk" / "intents").iterdir()) == before


def test_apply_writes_children_that_pass_and_supersede_the_parent(project):
    root, run = project
    done = run("intent", "split", "001", "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    names = sorted(p.name for p in (root / ".dk" / "intents").iterdir())
    children = [name for name in names if not name.startswith("001-")]
    assert len(children) == 2, names  # six workstreams, three per child
    for name in children:
        checked = run("intent", "check", str(root / ".dk" / "intents" / name))
        assert checked.returncode == 0, name + checked.stdout + checked.stderr
    parent = (root / ".dk" / "intents" / "001-six.md").read_text()
    assert 'status: "superseded"' in parent
    assert f"superseded_by: " in parent and children[0].removesuffix(".md") in parent
    second = (root / ".dk" / "intents" / children[1]).read_text()
    assert "depends_on:" in second and children[0].removesuffix(".md") in second


def test_an_intent_that_fits_is_not_split(project):
    root, run = project
    path = root / ".dk" / "intents" / "001-six.md"
    path.write_text(path.read_text().replace(workstream(6), "").replace(workstream(5), "").replace(workstream(4), ""))
    done = run("intent", "split", "001")
    assert done.returncode == 2 and "needs no split" in done.stdout


def test_workstreams_of_different_risk_land_in_different_children(project):
    root, run = project
    path = root / ".dk" / "intents" / "001-six.md"
    # three low-risk workstreams and one high-risk one: five workstreams fit the count, the risk classes do not
    text = path.read_text()
    for n in (5, 6):
        text = text.replace(workstream(n), "")
    text = text.replace(workstream(4), workstream(4, risk="high: it touches production"))
    path.write_text(text)
    done = run("intent", "split", "001", "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    children = sorted(p for p in (root / ".dk" / "intents").glob("*.md") if not p.name.startswith("001-"))
    assert len(children) == 2
    high = [p for p in children if "thing 4" in p.read_text()]
    assert len(high) == 1, "the high-risk workstream is alone in its child"


def test_the_printed_apply_command_runs(project):
    """The proposal's own next step is a command a person can run: a stem is not a target `resolve` accepts."""
    root, run = project
    done = run("intent", "split", "001")
    assert done.returncode == 0, done.stdout + done.stderr
    target = re.search(r"Apply with: dkify intent split (\S+) --apply", done.stdout)
    assert target, done.stdout
    applied = run("intent", "split", target.group(1), "--apply")
    assert applied.returncode == 0, applied.stdout + applied.stderr


def test_a_bugfix_parent_writes_children_that_pass_the_gate(project):
    """A child of a bugfix is a bugfix: without the kind appendix every shard is red after the parent is superseded."""
    root, run = project
    path = root / ".dk" / "intents" / "001-six.md"
    text = path.read_text().replace('kind: "feature"', 'kind: "bugfix"')
    text += ("\n## Behaviour (kind: bugfix)\n\n- **Current:** it is broken\n- **Expected:** it is fixed\n"
             "- **Unchanged:** everything else\n")
    path.write_text(text)

    done = run("intent", "split", "001", "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    children = [p for p in (root / ".dk" / "intents").glob("*.md") if not p.name.startswith("001-")]
    assert children, "the split wrote no children"
    for child in children:
        assert "## Behaviour (kind: bugfix)" in child.read_text(), f"{child.name} lost the kind appendix"
        checked = run("intent", "check", str(child))
        assert checked.returncode == 0, child.name + checked.stdout + checked.stderr


def test_an_over_budget_intent_with_no_workstreams_is_refused_not_crashed(project):
    """The judge's `IndexError`: a plan with no groups wrote nothing and superseded nothing."""
    root, run = project
    path = root / ".dk" / "intents" / "001-six.md"
    text = path.read_text()
    for n in range(1, 7):
        text = text.replace(workstream(n), "")
    text = text.replace("- everything else", "- everything else\n- " + "filler words here " * 900)
    path.write_text(text)
    before = sorted(p.name for p in (root / ".dk" / "intents").iterdir())

    done = run("intent", "split", "001", "--apply")
    assert done.returncode == 2 and "no workstreams to group" in done.stdout, done.stdout + done.stderr
    assert sorted(p.name for p in (root / ".dk" / "intents").iterdir()) == before


def test_a_superseded_parent_is_refused(project):
    """A second `--apply` used to write a duplicate pair and repoint `superseded_by`."""
    root, run = project
    assert run("intent", "split", "001", "--apply").returncode == 0
    before = sorted(p.name for p in (root / ".dk" / "intents").iterdir())

    again = run("intent", "split", "001", "--apply")
    assert again.returncode == 2 and "already superseded" in again.stdout, again.stdout + again.stderr
    assert sorted(p.name for p in (root / ".dk" / "intents").iterdir()) == before


def test_a_shard_keeps_its_workstream_priority(project):
    root, run = project
    path = root / ".dk" / "intents" / "001-six.md"
    path.write_text(path.read_text().replace("### W1. Do thing 1 (P1)", "### W1. Do thing 1 (P2)"))
    assert run("intent", "split", "001", "--apply").returncode == 0
    children = [p for p in (root / ".dk" / "intents").glob("*.md") if not p.name.startswith("001-")]
    first = next(p for p in children if "thing 1" in p.read_text())
    assert "(P2)" in first.read_text(), first.read_text()[:400]


def test_an_unnamed_risk_is_not_a_risk_class(project):
    """`Risk: it might break` names no class, so it must not be a reason to split a five-workstream intent."""
    root, run = project
    path = root / ".dk" / "intents" / "001-six.md"
    text = path.read_text().replace(workstream(6), "")
    text = text.replace(workstream(2), workstream(2, risk="it might break something"))
    path.write_text(text)

    done = run("intent", "split", "001")
    assert done.returncode == 2 and "needs no split" in done.stdout, done.stdout + done.stderr


def test_a_taken_destination_writes_no_earlier_child(tmp_path, monkeypatch):
    """The collision is on the second child: the first must not be left on disk, and the parent stays as it was."""
    from dkify import intent

    directory = tmp_path / ".dk" / "intents"
    directory.mkdir(parents=True)
    parent = directory / "001-six.md"
    parent.write_text(INTENT.format(workstreams="\n".join(workstream(n) for n in range(1, 7))))
    doc = intent.Document(parent)
    groups = intent.split_plan(doc)
    assert len(groups) == 2

    base = 50
    monkeypatch.setattr(intent, "next_number", lambda project: base)
    name = lambda group: intent.slugify(intent.child_title(doc, group)) or "shard"  # noqa: E731
    second = directory / f"{base + 1:03d}-{name(groups[1])}.md"
    second.write_text("occupied\n")

    with pytest.raises(intent.IntentError, match="already exists"):
        intent.apply_split(doc, groups)

    assert not (directory / f"{base:03d}-{name(groups[0])}.md").exists(), "the first child must not be written"
    assert 'status: "draft"' in parent.read_text(), "the parent must not be superseded"
