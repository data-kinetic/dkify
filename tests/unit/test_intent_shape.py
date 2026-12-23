"""Every intent shape rule fires, in order, on a document that is otherwise valid.

One test per rule: the calibration intents in the hub decide what "valid" means, and each test changes one thing so
the rule it names is the *first* violation — which is the contract this gate is.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dkify import intent, paths, usage

HUB = Path(__file__).resolve().parents[5] / ".dk" / "intents"  # packages/py/dkify/tests/unit -> the hub
needs_hub = pytest.mark.skipif(not HUB.is_dir(), reason="the calibration intents live in the hub, not in a standalone install")

GOOD = """---
id: "001"
title: "A small thing gets done"
kind: "feature"
status: "draft"
owner: "Nick King / Data Kinetic"
created: "2026-11-02"
updated: "2026-11-02"
version: "1.0.0"
appetite: "one PR"
features: []
---

# Intent: a small thing gets done

## Outcome

It is done.

## Users and situation

Someone wants it.

## Current state (verified)

- nothing exists yet (`ls`, 2026-11-02)

## Workstreams

### W1. Do the thing (P1)

- **Problem:** it is not done
- **Do:** do it
- **Don't:** do the other thing
- **Done when:** `dkify intent check` exits 0
- **Risk:** low

## Constraints

- none

## Out of scope

- everything else

## Known answers

- the answer

## Decisions only a person makes

| Decision | Who | When |

## Verification

- `dkify intent check` exits 0

## Open questions

1. Which thing? It matters. Default: the small one.
"""


def document(tmp_path: Path, text: str = GOOD) -> intent.Document:
    path = tmp_path / "001-small.md"
    path.write_text(text)
    return intent.Document(path)


def violation(tmp_path: Path, text: str = GOOD) -> intent.Violation:
    found = intent.first_violation(document(tmp_path, text))
    assert found is not None, "expected a violation"
    return found


def test_a_good_intent_passes(tmp_path):
    assert intent.first_violation(document(tmp_path)) is None


def test_the_frontmatter_must_be_there(tmp_path):
    found = violation(tmp_path, GOOD.split("\n---\n", 1)[1])
    assert found.code == "intent.frontmatter"


def test_a_missing_required_key_is_named(tmp_path):
    found = violation(tmp_path, GOOD.replace('owner: "Nick King / Data Kinetic"\n', ""))
    assert found.code == "intent.keys" and "owner" in found.message


def test_an_unknown_kind_is_refused(tmp_path):
    found = violation(tmp_path, GOOD.replace('kind: "feature"', 'kind: "epic"'))
    assert found.code == "intent.kind"


def test_a_kind_keeps_only_its_own_appendix(tmp_path):
    found = violation(tmp_path, GOOD.replace("## Out of scope", "## Behaviour (kind: bugfix)\n\n- the bug\n\n## Out of scope"))
    assert found.code == "intent.kind" and "carries no appendix" in found.message


def test_a_bugfix_needs_its_appendix(tmp_path):
    found = violation(tmp_path, GOOD.replace('kind: "feature"', 'kind: "bugfix"'))
    assert found.code == "intent.kind" and "Behaviour (kind: bugfix)" in found.fix


def test_an_appetite_outside_the_set_is_refused_with_the_overrun(tmp_path):
    found = violation(tmp_path, GOOD.replace('appetite: "one PR"', 'appetite: "a sprint"'))
    assert found.code == "intent.appetite" and "one PR" in found.message


def test_a_body_over_its_budget_is_refused_with_both_numbers(tmp_path):
    padding = "\n".join(f"word{i}" for i in range(700))
    found = violation(tmp_path, GOOD.replace("It is done.", f"It is done.\n\n{padding}"))
    assert found.code == "intent.budget"
    assert "allows 600 words" in found.message
    assert "is 814" in found.message  # the measured count, not the padding's intent


def test_a_body_exactly_at_the_budget_passes(tmp_path):
    filler = " ".join(f"w{i}" for i in range(600 - document(tmp_path).body_words))
    assert intent.first_violation(document(tmp_path, GOOD.replace("It is done.", f"It is done. {filler}"))) is None


def test_no_workstream_is_refused(tmp_path):
    text = GOOD.split("## Workstreams")[0] + "## Constraints" + GOOD.split("## Constraints")[1]
    assert violation(tmp_path, text).code == "intent.workstreams"


def test_six_workstreams_are_refused_at_the_sixth(tmp_path):
    extra = "".join(f"\n### W{n}. Extra {n} (P2)\n\n- **Problem:** p\n- **Do:** d\n- **Don't:** x\n"
                    f"- **Done when:** `true`\n- **Risk:** low\n" for n in range(2, 7))
    text = GOOD.replace("- **Risk:** low\n", "- **Risk:** low\n" + extra, 1)
    found = violation(tmp_path, text)
    assert found.code == "intent.workstreams" and "five" in found.message


def test_a_workstream_without_a_priority_is_refused(tmp_path):
    found = violation(tmp_path, GOOD.replace("### W1. Do the thing (P1)", "### W1. Do the thing"))
    assert found.code == "intent.workstreams" and "priority" in found.message


@pytest.mark.parametrize("field", ["Problem", "Do", "Don't", "Done when", "Risk"])
def test_each_workstream_field_is_required(tmp_path, field):
    text = "\n".join(line for line in GOOD.splitlines() if not line.startswith(f"- **{field}:**"))
    found = violation(tmp_path, text + "\n")
    assert found.code == "intent.workstream.fields" and field in found.message


def test_a_done_when_that_names_nothing_checkable_is_refused(tmp_path):
    found = violation(tmp_path, GOOD.replace("- **Done when:** `dkify intent check` exits 0", "- **Done when:** it is fine"))
    assert found.code == "intent.workstream.done"


@pytest.mark.parametrize("done", [
    "`dkify task verify T001` is green",
    "tests/unit/test_x.py passes",
    "a replay median ≤ 6 min over ten pulls",
    "Nick signs off the split",
])
def test_four_forms_of_checkable_done_when_are_accepted(done):
    assert intent.checkable(done)


@pytest.mark.parametrize("done", ["it is fine", "we will see", "good enough"])
def test_vague_done_when_is_refused(done):
    assert not intent.checkable(done)


def test_a_fourth_open_question_is_refused(tmp_path):
    text = GOOD + "2. Second? Default: b.\n3. Third? Default: c.\n4. Fourth? Default: d.\n"
    found = violation(tmp_path, text)
    assert found.code == "intent.questions" and "three" in found.message


def test_a_question_without_a_default_is_refused(tmp_path):
    found = violation(tmp_path, GOOD.replace("Default: the small one.", ""))

    assert found.code == "intent.questions"


def test_a_backtick_that_names_no_source_does_not_cite(tmp_path):
    found = violation(tmp_path, GOOD.replace("- nothing exists yet (`ls`, 2026-11-02)",
                                             "- we ran `ls` mid-sentence and saw it"))
    assert found.code == "intent.facts"


@pytest.mark.parametrize("fact", [
    "- the run took 5 min (`dkify run log --tail`)",
    "- it lives in `.dk/specs/004/plan.md` for now",
    "- CI is green (gh run list, 2 Nov)",
    "- a claim [src: src/dkify/intent.py @ a0c8e28]",
])
def test_four_forms_of_citation_are_accepted(tmp_path, fact):
    assert intent.CITATION.search(fact)


def test_an_unchecked_current_state_fact_is_refused(tmp_path):
    found = violation(tmp_path, GOOD.replace("- nothing exists yet (`ls`, 2026-11-02)", "- nothing exists yet"))
    assert found.code == "intent.facts" and found.line > 0


def test_the_frontmatter_must_satisfy_the_schema(tmp_path):
    found = violation(tmp_path, GOOD.replace('id: "001"', 'id: "1"'))
    assert found.code == "intent.schema" and "id" in found.message


def test_the_shipped_schema_is_valid_and_validates_the_fixture(tmp_path):
    shipped = intent.schema()
    usage._check_schema(shipped, "")
    assert usage.problems(document(tmp_path).meta, shipped) == []


@needs_hub
def test_the_packaged_schema_matches_the_hub_copy():
    canonical = HUB.parents[1] / "schemas" / "dk.intent.v1.json"
    if not canonical.is_file():
        pytest.skip("the hub's schemas/ is not part of this install")
    assert json.loads(canonical.read_text()) == intent.schema()


@needs_hub
def test_the_calibration_intents_are_judged_as_the_intent_says():
    failures = {}
    for name in ("002-platform-baseline", "003-dkify-320-clean-break", "004-dkify-intent"):
        found = intent.first_violation(intent.Document(HUB / f"{name}.md"))
        if found is not None:
            failures[name] = (found.code, found.message)
    assert failures == {}
    one = intent.first_violation(intent.Document(HUB / "001-governed-coding-delivery-monorepo.md"))
    assert one is not None and one.code == "intent.appetite"


def test_words_exclude_the_frontmatter_and_comments(tmp_path):
    padded = GOOD.replace("It is done.", "It is done.\n\n<!-- " + "hidden " * 300 + "-->\n\nreal")
    assert intent.Document(_write(tmp_path, padded)).body_words == document(tmp_path, GOOD).body_words + 1


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "002-padded.md"
    path.write_text(text)
    return path
