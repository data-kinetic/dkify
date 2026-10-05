"""`scrub_run()` — the total-whitelist projection (US-4 / FR-005/006 / SC-004/010).

The whitelist test is built from a **real** run record — the real `Run`
constructor's `to_dict()` output, with a client path and a credential-shaped
string planted in the fields that must never leave the machine — never a
hand-written passthrough dict. That is the whole point: a fixture written to
match the projection proves nothing, because it can only contain what the
author already decided was safe (`tests/test_schemas.py` documents the two
defects that only ever showed up against real constructor output).

Also pinned here, because the projection is the load-bearing privacy choke
point for everything downstream (preview, export, audit):

  * all four `result_channel` values (`file | sentinel | artifacts | none`)
    project cleanly — no crash, no skip, no degradation (FR-006, SC-010)
  * determinism — the same record always produces the same payload (NFR-001)
  * the rebuilt `result` carries `{ok, outcome}` only — reviewer text and the
    free-form summary/artifacts never pass through
  * the projected surface is exactly
    `contracts/dk.run.v1-telemetry.md`'s table, by construction and by assert
  * the git remote's identity is only ever `remote_hash` — never the raw URL,
    and never a payload field; it rides in the outbox meta sidecar and the
    span attributes (US-4, `remote.py`)
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry.project import scrub_run
from dkify.telemetry.remote import remote_hash, repo_remote

#: The exact key surface `contracts/dk.run.v1-telemetry.md` whitelists, plus
#: `schema` (the discriminator). Anything else must fail the assert below.
PROJECTED_SURFACE = frozenset(
    {
        "schema",
        "run_id",
        "command",
        "kind",
        "parent_run_id",
        "agent",
        "model_alias",
        "model_id",
        "feature",
        "task_id",
        "started_at",
        "ended_at",
        "outcome",
        "result_channel",
        "tokens",
        "turns",
        "cost_estimate_usd",
        "cost_actual_usd",
        "cost_is_stale",
        "commit_sha",
        "files_touched",
        "gates",
        "result",
        "worktree",
        "session_token",
        "error",
    }
)


def _real_run(**overrides) -> Run:
    """A real record in the ledger's own shape, with the planted secrets.

    `files_touched`/`worktree` carry an absolute client path; `session_token`
    carries a credential-shaped string in an Anthropic key's exact format; the
    gate tails and `result` carry content that must never leave either.
    """
    client_path = "/Users/nick/Code/acme-private/client/src/main.py"
    credential = "sk-ant-mf3k9x2m-AbCdEf1234567890AbCdEf1234567890AbCdEf"
    base = {
        "run_id": "2026-09-05T10-00-00Z-dk-plan-abc123",
        "command": "dk-plan",
        "kind": "command",
        "parent_run_id": None,
        "agent": "goose",
        "model_alias": "impl-mid",
        "model_id": "claude-sonnet-4-5",
        "feature": "001-phase7-telemetry",
        "task_id": "T004",
        "started_at": utc_now(),
        "ended_at": utc_now(),
        "outcome": "done",
        "tokens": TokenUsage(prompt=100, completion=200, thinking=50),
        "turns": 3,
        "cost_estimate_usd": 0.42,
        "cost_actual_usd": None,
        "cost_is_stale": False,
        "files_touched": [client_path, "/Users/nick/Code/acme-private/README.md"],
        "gates": [
            GateResult(
                name="pytest",
                command="pytest -x -q",
                exit_code=0,
                elapsed_ms=1200,
                stdout_tail="collected 1376 items ... passed\n" + client_path,
                stderr_tail="warning: " + credential,
            )
        ],
        "commit_sha": "c2d37db79438",
        "result_channel": "file",
        "result": {
            "ok": True,
            "outcome": "done",
            "summary": "plan written; reviewer said: ship it",
            "artifacts": [".dk/specs/001-phase7-telemetry/plan.md"],
        },
        "worktree": client_path,
        "session_token": credential,
        "budget_usd": 10.0,
        "escalation_attempt": 1,
        "superseded_by": "2026-09-05T12-00-00Z-dk-plan-def456",
        "error": f"failed after touching {client_path} with {credential}",
    }
    base.update(overrides)
    return Run(**base)


def _dump(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True)


# --- the whitelist, from a real record (SC-004, [PRIVY], [NOLOG]) ------------


def test_whitelist_real_run_record():
    """Neither the client path nor the credential appears ANYWHERE in the payload.

    The record is real constructor output with the sensitive values planted in
    every field that could carry them — `files_touched`, `worktree`, `error`,
    `session_token`, the gate tails, and the free-form `result` dict.
    """
    client_path = "/Users/nick/Code/acme-private/client/src/main.py"
    credential = "sk-ant-mf3k9x2m-AbCdEf1234567890AbCdEf1234567890AbCdEf"

    payload = scrub_run(_real_run())
    text = _dump(payload)

    assert client_path not in text
    assert credential not in text
    assert "/Users/nick" not in text  # absolute path, hence username, never leaves
    assert "reviewer said" not in text

    # The scrub results themselves, field by field.
    assert payload["files_touched"] == []
    assert payload["worktree"] is None
    assert payload["session_token"] is None
    assert payload["error"] is None
    assert all(g["stdout_tail"] == "" and g["stderr_tail"] == "" for g in payload["gates"])
    assert payload["result"] == {"ok": True, "outcome": "done"}

    # The whitelist is total: exactly the projected surface, no more.
    assert set(payload) == PROJECTED_SURFACE


def test_projected_surface_is_exactly_the_contract_table():
    """`scrub_run` emits nothing the contract does not name.

    Ledger fields deliberately outside the table — `budget_usd`,
    `escalation_attempt`, `superseded_by` — must be dropped, not carried.
    """
    payload = scrub_run(_real_run())
    assert set(payload) == PROJECTED_SURFACE
    for dropped in ("budget_usd", "escalation_attempt", "superseded_by"):
        assert dropped not in payload

    # The two nested shapes are projected surfaces in their own right.
    assert set(payload["gates"][0]) == {
        "name",
        "command",
        "exit_code",
        "elapsed_ms",
        "stdout_tail",
        "stderr_tail",
    }
    assert set(payload["tokens"]) == {"prompt", "completion", "thinking"}
    assert set(payload["result"]) == {"ok", "outcome"}


# --- telemetry v1 stays v1 when the record carries v3 fields (FR-016) ---------
#
# [PRIVY] [NOLOG] [FROZN] — the record grew `cache_read`/`cache_write`, `compactions`,
# `extensions`, `agent_profile` and new `result` keys; the v1 scrub must not move a byte.


def _v3_run(**overrides) -> Run:
    """`_real_run()` carrying every field this feature added, each holding something
    that must never leave: a client path, a count of paths, an extension's identity."""
    client_path = "/Users/nick/Code/acme-private/client/src/main.py"
    fields = {
        # Fixed, so a planted count cannot collide with a clock reading in the leak test.
        "started_at": datetime(2026, 9, 5, 10, 0, tzinfo=timezone.utc),
        "ended_at": datetime(2026, 9, 5, 10, 45, tzinfo=timezone.utc),
        "tokens": TokenUsage(
            prompt=100, completion=200, thinking=50, cache_read=48_213, cache_write=7_391
        ),
        "compactions": [
            {
                "at": "2026-09-05T10:30:00+00:00",
                "trigger": "auto",
                "tokens_before": 167_017,
                "tokens_after": 31_337,
                "rereads_after": 913,
            }
        ],
        "extensions": [
            {"name": "context-mode", "version": "1.0.169", "patch_sha": "e5f9c2a7b1d3"}
        ],
        "agent_profile": "profile-" + client_path,
        "result": {
            "ok": True,
            "outcome": "done",
            "summary": "plan written; reviewer said: ship it",
            "usage_source": "modelUsage",
            "usage_basis": "session-cumulative",
            "compaction": {"attempts": 4, "completed": 1, "source": "transcript"},
            "context_mode": {"requested": True, "loaded": True},
            "context_mode_off": {"reason": "dispatched execution at " + client_path},
        },
    }
    fields.update(overrides)
    return _real_run(**fields)


def _stripped(run: Run) -> dict:
    """The same record as it was before this feature: none of the new fields."""
    record = run.to_dict()
    for key in ("compactions", "extensions", "agent_profile"):
        record.pop(key, None)
    for key in ("cache_read", "cache_write"):
        record["tokens"].pop(key, None)
    for key in ("usage_source", "usage_basis", "compaction", "context_mode", "context_mode_off"):
        record["result"].pop(key, None)
    return record


def test_v3_fields_scrub_to_the_v1_bytes():
    """A real record with every new field scrubs to exactly the bytes of the same record
    without them — the same surface, the same three token counts, nothing added."""
    run = _v3_run()
    record = run.to_dict()
    assert record["tokens"]["cache_read"] == 48_213  # the fields really are on the record
    assert record["compactions"] and record["extensions"] and record["agent_profile"]

    payload = scrub_run(run)
    assert _dump(payload) == _dump(scrub_run(_stripped(run)))
    assert _dump(payload) == _dump(scrub_run(record))  # Run and dict forms agree too
    assert set(payload) == PROJECTED_SURFACE
    assert payload["tokens"] == {"prompt": 100, "completion": 200, "thinking": 50}
    assert payload["result"] == {"ok": True, "outcome": "done"}


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({}, id="every-field"),
        pytest.param({"compactions": None}, id="compactions-unobservable"),
        pytest.param({"compactions": [], "extensions": []}, id="observed-none"),
        pytest.param(
            {"tokens": TokenUsage(prompt=None, completion=None, thinking=None)},
            id="unreadable-counts",
        ),
    ],
)
def test_v3_field_variants_never_move_the_v1_bytes(overrides: dict):
    run = _v3_run(**overrides)
    assert _dump(scrub_run(run)) == _dump(scrub_run(_stripped(run)))


def test_no_path_count_or_extension_detail_leaks():
    """Nothing the new fields carry appears anywhere in the v1 payload: not the path,
    not a count of paths (`rereads_after`), not a cache count, not the extension."""
    text = _dump(scrub_run(_v3_run()))
    for leaked in (
        "/Users/nick",
        "profile-",
        "context-mode",
        "context_mode",
        "1.0.169",
        "e5f9c2a7b1d3",
        "modelUsage",
        "session-cumulative",
        "transcript",
        "dispatched execution",
        "48213",
        "7391",
        "167017",
        "31337",
        "913",
        "cache_read",
        "cache_write",
        "compaction",
        "extensions",
        "agent_profile",
        "rereads_after",
        "usage_source",
        "usage_basis",
    ):
        assert leaked not in text, leaked


# --- the four result channels (FR-006, SC-010) -------------------------------


@pytest.mark.parametrize("channel", ["file", "sentinel", "artifacts", "none"])
def test_every_result_channel_projects_cleanly(channel: str):
    """No channel is special-cased: none crashes, none is skipped, none degrades.

    `none`/`sentinel` are the goose runs that never wrote `dk.result.v1` — the
    projection must not invent a channel or refuse the record for it (US-9).
    """
    payload = scrub_run(_real_run(result_channel=channel))
    assert payload["result_channel"] == channel
    assert payload["schema"] == "dk.run.v1"
    assert payload["run_id"] == "2026-09-05T10-00-00Z-dk-plan-abc123"


def test_none_and_sentinel_project_to_the_full_surface():
    """SC-010: the same shape as `file`, with nothing missing."""
    payload = scrub_run(_real_run(result_channel="none"))
    assert set(payload) == PROJECTED_SURFACE


# --- the rebuilds ------------------------------------------------------------


def test_gate_fields_survive_but_tails_do_not():
    """Gate identity/verdict project; the printed tails never do."""
    payload = scrub_run(_real_run())
    gate = payload["gates"][0]
    assert gate["name"] == "pytest"
    assert gate["command"] == "pytest -x -q"
    assert gate["exit_code"] == 0
    assert gate["elapsed_ms"] == 1200
    assert gate["stdout_tail"] == ""
    assert gate["stderr_tail"] == ""


def test_tokens_are_exactly_three_counts():
    """A stray derived key (`total`) cannot ride along on a loaded record."""
    run = _real_run()
    record = run.to_dict()
    record["tokens"]["total"] = 999  # a property, not a stored field
    payload = scrub_run(record)
    assert payload["tokens"] == {"prompt": 100, "completion": 200, "thinking": 50}


def test_ok_derives_from_the_outcome():
    """`ok` is the boolean verdict of record — `done` is the only true one."""
    assert scrub_run(_real_run(outcome="done"))["result"] == {"ok": True, "outcome": "done"}
    assert scrub_run(_real_run(outcome="blocked"))["result"] == {
        "ok": False,
        "outcome": "blocked",
    }
    assert scrub_run(_real_run(outcome="no_result"))["result"] == {
        "ok": False,
        "outcome": "no_result",
    }


# --- determinism and input forms (NFR-001) -----------------------------------


def test_deterministic_same_record_same_payload():
    run = _real_run()
    payload_a = scrub_run(run)
    payload_b = scrub_run(run)
    assert payload_a == payload_b
    assert _dump(payload_a) == _dump(payload_b)


def test_run_and_dict_forms_agree():
    """The `Run` and the dict it deserializes to must project identically."""
    run = _real_run()
    assert scrub_run(run) == scrub_run(run.to_dict())


# --- remote identity (US-4 / [PRIVY] / [NOLOG]) ------------------------------


def _git_repo(path: Path, *, origin: str | None = None) -> Path:
    """A real, empty git repo at `path`, with `origin` set when given.

    Real `git init` rather than a hand-written `.git/config`: the lookup under
    test is a git command, so the fixture should be whatever git itself calls
    a repo, not a shape we invented.
    """
    subprocess.run(["git", "init", "-q", str(path)], check=True, capture_output=True)
    if origin is not None:
        subprocess.run(
            ["git", "remote", "add", "origin", origin],
            cwd=str(path), check=True, capture_output=True,
        )
    return path


def test_remote_hash_is_deterministic_and_canonically_prefixed():
    """NFR-001: the same URL always hashes the same, in the wire form."""
    url = "https://github.com/data-kinetic/dkify.git"
    first = remote_hash(url)
    second = remote_hash(url)
    assert first == second
    assert first.startswith("sha256:")          # the value both contracts show
    digest = first.removeprefix("sha256:")
    assert len(digest) == 64
    assert all(c in "0123456789abcdef" for c in digest)


def test_remote_hash_never_contains_the_raw_url():
    """The digest is one-way: no URL form, credential, or username shows up."""
    urls = [
        "https://github.com/data-kinetic/dkify.git",
        "git@github.com:data-kinetic/dkify.git",
        "ssh://git@github.com/data-kinetic/private.git",
        "https://user:sk-ant-token123@github.com/data-kinetic/private.git",
    ]
    for url in urls:
        digest = remote_hash(url)
        assert url not in digest
        assert digest != url

    # [NOLOG] a credential embedded in a remote URL leaks only its digest.
    credential = "sk-ant-token123"
    assert credential not in remote_hash(f"https://user:{credential}@github.com/o/r.git")


def test_distinct_remotes_hash_distinctly():
    """Different configured remotes hash differently — exactly as configured."""
    hashes = {
        remote_hash("https://github.com/data-kinetic/dkify.git"),
        remote_hash("git@github.com:data-kinetic/dkify.git"),
        remote_hash("https://github.com/other-org/other.git"),
    }
    assert len(hashes) == 3

    # The hash is over the URL string as read, not a canonicalization of it:
    # https vs ssh are different configured remotes, hence different hashes —
    # recorded here so nobody later "fixes" this into URL normalization.
    assert remote_hash("https://github.com/o/r.git") != remote_hash("https://github.com/o/r")


def test_remote_hash_never_a_payload_field():
    """`remote_hash` rides in the outbox sidecar and span attributes, never the
    payload — the projection has no key for it, by contract."""
    payload = scrub_run(_real_run())
    assert "remote_hash" not in payload
    assert "remote_hash" not in PROJECTED_SURFACE


def test_repo_remote_reads_the_origin_url(tmp_path):
    url = "https://github.com/data-kinetic/dkify.git"
    repo = _git_repo(tmp_path / "repo", origin=url)
    assert repo_remote(repo) == url


def test_repo_remote_read_is_read_only(tmp_path):
    """The lookup is git-read only: nothing on disk changes while it runs."""
    url = "git@github.com:data-kinetic/dkify.git"
    repo = _git_repo(tmp_path / "repo", origin=url)
    config_before = (repo / ".git" / "config").read_bytes()

    # `git config --get`, not `git remote get-url`: this line is a PRECONDITION
    # ("the fixture held what we set"), and `get-url` answers a different question —
    # it applies the reader's `insteadOf` rewrites, so under one it reports a URL the
    # repository does not contain and this assertion fails over the environment
    # rather than over the fixture.
    probe = subprocess.run(
        ["git", "-C", str(repo), "config", "--get", "remote.origin.url"],
        capture_output=True, text=True, check=False,
    )
    assert probe.stdout.strip() == url  # the fixture held what we set
    assert repo_remote(repo) == url
    assert (repo / ".git" / "config").read_bytes() == config_before


def test_repo_remote_without_git_is_none(tmp_path):
    plain_dir = tmp_path / "plain-dir"
    plain_dir.mkdir()
    assert repo_remote(plain_dir) is None


def test_repo_remote_without_origin_is_none(tmp_path):
    repo = _git_repo(tmp_path / "repo")
    assert repo_remote(repo) is None


def test_repo_remote_missing_path_is_none(tmp_path):
    assert repo_remote(tmp_path / "does-not-exist") is None


def test_the_remote_identity_ignores_the_readers_url_rewrites(tmp_path, monkeypatch):
    """A repo's identity is a property of the repo, not of who is reading it.

    `git remote get-url` applies `url.<base>.insteadOf`, which is a local preference:
    a corporate mirror, or a proxy rewriting `git@github.com:` to `https://github.com/`
    so a credential helper works. `repo_remote` used it, so under such a rule two
    people on the SAME repository reported DIFFERENT `remote_hash` values — the only
    repository identity that egresses — and telemetry for one repo split in two with
    nothing to say why.

    Driven through git's own `GIT_CONFIG_*` env vars, which is exactly how the
    container this was found in injects its rewrite.
    """
    url = "git@github.com:data-kinetic/dkify.git"
    repo = _git_repo(tmp_path / "repo", origin=url)

    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "url.https://github.com/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "git@github.com:")

    # The rewrite is real and active: this is what `get-url` would have returned.
    rewritten = subprocess.run(
        ["git", "-C", str(repo), "remote", "get-url", "origin"],
        capture_output=True, text=True, check=False,
    ).stdout.strip()
    assert rewritten == "https://github.com/data-kinetic/dkify.git", (
        "precondition: the rewrite applies to `git remote get-url`"
    )

    assert repo_remote(repo) == url, "identity must not follow the reader's config"
    assert remote_hash(repo_remote(repo)) == remote_hash(url)
