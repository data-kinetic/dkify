"""The `dk.run.v3` golden vectors: what dkify's v3 projection emits, byte for byte. [FROZN] [NOLOG] [PRIVY]

`fixtures/contracts/dk-run-v3/v1.json` is recorded once here and vendored by DK-OS and
Rocksteady (017, FR-042). This test builds each valid vector as a ledger `Run`, projects
it with `project_sync_run(run, version=3)`, and fails when the RFC 8785 bytes or the
digest differ from the file — so the file changes only when the wire does. Every stored
`run` validates against `schemas/dk.run.v3.json` with `jsonschema` alone, and every
`invalid[]` document is rejected by both `jsonschema` and dkify's own `_validate`.

Regenerate after an intended wire change:

    DKIFY_REGENERATE_CONTRACT_FIXTURES=1 .dk/.venv/bin/pytest tests/test_dk_run_v3_vectors.py

Nothing path-shaped reaches the file: the records carry a worktree, touched files and a
`result` that the projection must drop, and the last test proves it did.
"""
from __future__ import annotations

import copy
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import jsonschema
import pytest

from dkify.ledger.schema import GateResult, Run, TokenUsage
from dkify.run_sync import _validate, canonical_bytes, content_hash, project_sync_run, run_projection_schema

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/contracts/dk-run-v3/v1.json"
SCHEMA = json.loads((ROOT / "schemas/dk.run.v3.json").read_text())
REGENERATE = "DKIFY_REGENERATE_CONTRACT_FIXTURES"
STARTED = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
ENDED = datetime(2026, 10, 6, 12, 9, tzinfo=UTC)


def _run(run_id: str, task_id: str, **over) -> Run:
    """A finished task run. The worktree, touched files and `result` are local-only: the
    projection keeps a count of the files and drops the rest. [PRIVY]"""
    base = dict(run_id=run_id, command="dk-implement", kind="task", feature="017-run-v3-context-mode",
                task_id=task_id, started_at=STARTED, ended_at=ENDED, outcome="done", turns=12,
                files_touched=["src/dkify/run_sync.py", "tests/test_run_sync.py"],
                gates=[GateResult(name="pytest", command="pytest -q", exit_code=0, elapsed_ms=4200,
                                  stdout_tail="12 passed")],
                worktree="/home/someone/repo/.dk/runs/x/worktrees/T001",
                result={"ok": True, "summary": "see /home/someone/repo/notes.md"})
    return Run(**{**base, **over})


def valid_runs() -> list[tuple[str, Run]]:
    """The four records FR-042 names, in the order the file holds them."""
    return [
        # (a) Made before 017: no cache counts, no compactions, no extensions, no profile.
        # v3 projects them as unknown — null counts and null compactions, never [].
        ("pre-v3", _run("2026-10-06T12-00-00Z-dk-implement-c857d0000a01", "T001",
                        agent="claude", model_alias="sonnet", model_id="claude-sonnet-5-5",
                        tokens=TokenUsage(prompt=1800, completion=420, thinking=60),
                        cost_actual_usd=0.21)),
        # (b) Claude with every new field: two compactions, the first with its re-reads
        # measured, the second unmeasured; one extension; a profile.
        ("claude-every-field", _run(
            "2026-10-06T12-00-00Z-dk-implement-c857d0000b02", "T002",
            agent="claude", model_alias="sonnet", model_id="claude-sonnet-5-5",
            tokens=TokenUsage(prompt=2400, completion=900, thinking=310, cache_read=184000,
                              cache_write=12500),
            cost_actual_usd=0.88, commit_sha="0123456789abcdef0123456789abcdef01234567",
            compactions=[
                {"at": "2026-10-06T12:03:00+00:00", "trigger": "auto", "tokens_before": 167000,
                 "tokens_after": 21000, "rereads_after": 2},
                {"at": "2026-10-06T12:07:30+00:00", "trigger": "manual", "tokens_before": 98000,
                 "tokens_after": 18500, "rereads_after": None},
            ],
            extensions=[{"name": "context-mode", "version": "1.0.169", "patch_sha": "a1b2c3d"}],
            agent_profile="main")),
        # (c) Not Claude: the adapter cannot see the prompt cache, so both counts are null.
        ("non-claude-null-cache", _run(
            "2026-10-06T12-00-00Z-dk-implement-c857d0000c03", "T003",
            agent="codex", model_alias="gpt", model_id="gpt-5.4",
            tokens=TokenUsage(prompt=5100, completion=1300, thinking=None))),
        # (d) Observed none: the recorder ran and saw no compaction, which is [] — not null.
        ("observed-none", _run(
            "2026-10-06T12-00-00Z-dk-implement-c857d0000d04", "T004",
            agent="claude", model_alias="haiku", model_id="claude-haiku-4-5-20251001",
            tokens=TokenUsage(prompt=700, completion=150, thinking=0, cache_read=30000,
                              cache_write=0),
            compactions=[], extensions=[], agent_profile=None)),
    ]


def _without(doc: dict, *path: str | int) -> dict:
    doc = copy.deepcopy(doc)
    target = doc
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    return doc


def _with(doc: dict, value, *path: str | int) -> dict:
    doc = copy.deepcopy(doc)
    target = doc
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return doc


def invalid_documents(base: dict) -> list[dict]:
    """Documents `schemas/dk.run.v3.json` must reject, each one defect away from `base`
    (the projected Claude vector)."""
    return [
        {"name": "missing-compactions", "reason": "compactions is required (null when unknown)",
         "run": _without(base, "compactions")},
        {"name": "missing-extensions", "reason": "extensions is required ([] when none loaded)",
         "run": _without(base, "extensions")},
        {"name": "missing-agent_profile", "reason": "agent_profile is required (null when none)",
         "run": _without(base, "agent_profile")},
        {"name": "sixth-tokens-key", "reason": "tokens has exactly five keys",
         "run": _with(base, 7, "tokens", "reasoning")},
        {"name": "bool-count", "reason": "a count is an integer, never a boolean",
         "run": _with(base, True, "tokens", "cache_read")},
        {"name": "negative-count", "reason": "a count is never negative",
         "run": _with(base, -1, "compactions", 0, "tokens_before")},
        {"name": "trigger-outside-enum", "reason": "trigger is auto or manual",
         "run": _with(base, "scheduled", "compactions", 0, "trigger")},
        {"name": "compaction-without-tokens_before",
         "reason": "a compaction entry requires tokens_before (null when unknown)",
         "run": _without(base, "compactions", 0, "tokens_before")},
        {"name": "extension-without-patch_sha",
         "reason": "an extension requires patch_sha (null when unpatched)",
         "run": _without(base, "extensions", 0, "patch_sha")},
    ]


def build() -> dict:
    valid = []
    for name, run in valid_runs():
        projected = project_sync_run(run, version=3)
        valid.append({"name": name, "run": projected,
                      "canonical": canonical_bytes(projected).decode("utf-8"),
                      "sha256": content_hash(projected)})
    return {
        "schema": "dk.run-v3-vectors.v1",
        "producer": {"name": "dkify", "implementation": "dkify.run_sync.project_sync_run(run, version=3)",
                     "canonicalization": "RFC 8785", "digest": "sha256: of the canonical bytes"},
        "runSchema": "dk.run.v3",
        "valid": valid,
        "invalid": invalid_documents(valid[1]["run"]),
    }


@pytest.fixture(scope="module")
def stored() -> dict:
    if os.environ.get(REGENERATE) == "1":
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n")
    return json.loads(FIXTURE.read_text())


def test_the_file_is_what_the_projection_builds(stored):
    """Drift in either direction fails: a new vector, a changed reason, a changed byte."""
    assert stored == build(), f"regenerate with {REGENERATE}=1 after an intended wire change"


@pytest.mark.parametrize("index", range(4))
def test_each_valid_vector_matches_its_bytes_and_digest(stored, index):
    name, run = valid_runs()[index]
    vector = stored["valid"][index]
    assert vector["name"] == name
    projected = project_sync_run(run, version=3)
    # Bytes and digest in one comparison, so a drift reports both.
    assert {"canonical": canonical_bytes(projected).decode("utf-8"), "sha256": content_hash(projected)} \
        == {"canonical": vector["canonical"], "sha256": vector["sha256"]}
    # What a consumer checks without dkify: the stored run, canonicalized, is the stored bytes.
    assert canonical_bytes(vector["run"]) == vector["canonical"].encode("utf-8")


def test_the_vectors_cover_what_fr_042_names(stored):
    runs = {v["name"]: v["run"] for v in stored["valid"]}
    pre = runs["pre-v3"]
    assert pre["tokens"]["cache_read"] is None and pre["tokens"]["cache_write"] is None
    assert pre["compactions"] is None and pre["extensions"] == [] and pre["agent_profile"] is None
    claude = runs["claude-every-field"]
    assert len(claude["compactions"]) == 2
    assert [c["rereads_after"] for c in claude["compactions"]] == [2, None]
    assert claude["extensions"] and claude["agent_profile"] is not None
    assert None not in claude["tokens"].values()
    other = runs["non-claude-null-cache"]
    assert other["agent"] != "claude"
    assert other["tokens"]["cache_read"] is None and other["tokens"]["cache_write"] is None
    assert runs["observed-none"]["compactions"] == []


def test_a_pre_v3_record_without_the_keys_projects_to_the_same_bytes(stored):
    """(a) as it actually sits in an old ledger: no cache keys in `tokens`, and no
    `compactions`/`extensions`/`agent_profile` at all."""
    legacy = valid_runs()[0][1].to_dict()
    for key in ("compactions", "extensions", "agent_profile"):
        del legacy[key]
    for key in ("cache_read", "cache_write"):
        del legacy["tokens"][key]
    assert canonical_bytes(project_sync_run(legacy, version=3)) == stored["valid"][0]["canonical"].encode()


def test_every_stored_run_validates_against_the_schema_file_alone(stored):
    """A consumer that vendors `schemas/dk.run.v3.json` needs no dkify to check a vector."""
    validator = jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker())
    for vector in stored["valid"]:
        assert not list(validator.iter_errors(vector["run"])), vector["name"]


@pytest.mark.parametrize("index", range(9))
def test_every_invalid_document_is_rejected_by_both_validators(stored, index):
    case = stored["invalid"][index]
    validator = jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker())
    assert list(validator.iter_errors(case["run"])), f"jsonschema accepted {case['name']}"
    assert _validate(case["run"], run_projection_schema(3)), f"_validate accepted {case['name']}"


def _strings(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def test_nothing_in_the_file_is_path_shaped(stored):
    """[PRIVY] [NOLOG]: the records carry an absolute worktree, touched files and a
    `result` naming a path; none of it is on the wire, so none of it is in the file."""
    shaped = [s for s in _strings(stored) if "/" in s or "\\" in s or s.startswith("~")]
    assert shaped == []
