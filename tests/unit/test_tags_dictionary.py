"""The packaged tag dictionary (8 tags in 3.9, PLATFORM_PIN for #792): every tag validates and `tag check --self-test`
proves control 0 / violation 1 (FR-022)."""

from __future__ import annotations

import time

import pytest

from dkify import paths, tags

IDS = sorted(["MEMHY", "NOLOG", "SECRT", "NSHLL", "TYPED", "ZVAL", "IDMPT", "IMMUT", "PLATFORM_PIN"])


def test_the_catalog_is_the_tag_dictionary():
    assert sorted(tags.catalog()) == IDS


@pytest.mark.parametrize("tag_id", IDS)
def test_every_dictionary_tag_validates_and_has_fixtures(tag_id):
    tag, problems = tags.validate(tag_id, tags.catalog()[tag_id])
    assert problems == [] and tag["enforce"] and tag.get("fix")
    for kind in ("control", "violation"):
        assert any((paths.PACKAGE_SHARE / "data" / "tag-tests" / tag_id / kind).rglob("*")), (tag_id, kind)


@pytest.mark.timing  # a wall-clock budget: CI runs it in the serial lane, not alongside -n auto workers
def test_self_test_passes_for_every_tag_within_two_seconds():
    started = time.perf_counter()
    rows = tags.self_test()
    assert time.perf_counter() - started < 2
    assert [r["id"] for r in rows] == IDS
    assert [(r["id"], r["control"], r["violation"]) for r in rows] == [(i, 0, 1) for i in IDS]


def test_self_test_can_fail_when_a_rule_stops_catching_its_violation(monkeypatch):
    shipped = tags.catalog()
    broken = {**shipped, "NSHLL": {**shipped["NSHLL"], "enforce": [{"grep": "never_matches_zzz", "must": "absent"}]}}
    monkeypatch.setattr(tags, "catalog", lambda: broken)
    rows = tags.self_test(["NSHLL"])
    assert rows[0]["control"] == 0 and rows[0]["violation"] == 0 and not rows[0]["violation_ok"]


def test_cmd_self_test_exit_codes(monkeypatch, capsys):
    import argparse

    args = argparse.Namespace(tag=["SECRT"])
    assert tags.cmd_self_test(args) == 0
    shipped = tags.catalog()
    monkeypatch.setattr(tags, "catalog", lambda: {"SECRT": {**shipped["SECRT"], "enforce": [{"grep": "zzz_never", "must": "absent"}]}})
    assert tags.cmd_self_test(args) == 1
