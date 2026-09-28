"""The live DK-OS staging run-sync recorder (US-13, FR-039). [NOLOG]

`scripts/record-dkos-run-sync-live.py` records (a) accepted, (b) replayed and (c)
`idempotency_key_reused` against DK-OS staging with a human-held credential. These tests
pin what it does without one: it refuses anything but staging, and — driven against the
loopback DK-OS (`tests/dkos_run_sync_stub.py`) — it records the three cases through the
real client, redacted.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from dkify import __version__
from tests.dkos_run_sync_stub import CLERK_ORG, SLUG, TOKEN, DkosRunSync

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/record-dkos-run-sync-live.py"
REPOSITORY = "00000000-0000-4000-8000-000000000201"
WORKSPACE = "00000000-0000-4000-8000-000000000202"


@pytest.fixture(scope="module")
def live():
    spec = importlib.util.spec_from_file_location("record_dkos_run_sync_live", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("base", [
    None, "", "https://api.datakinetic.com", "http://api.staging.datakinetic.com",
    "https://api.staging.datakinetic.com.evil.example", "https://evil.example/api.staging.datakinetic.com",
    "https://user@api.staging.datakinetic.com", "https://api.staging.datakinetic.com:8443",
    "https://api.staging.datakinetic.com/v1", "http://127.0.0.1:8080",
])
def test_it_refuses_anything_but_staging(live, base):
    with pytest.raises(live.Refused, match="staging"):
        live.staging_base(base)


@pytest.mark.parametrize("base", ["https://api.staging.datakinetic.com", "https://api.staging.datakinetic.com/",
                                  " https://API.staging.datakinetic.com:443 "])
def test_staging_is_accepted(live, base):
    assert live.staging_base(base) == "https://api.staging.datakinetic.com"


def test_main_refuses_before_it_reads_a_credential(live, monkeypatch, tmp_path):
    monkeypatch.setenv("DK_API_BASE", "https://api.datakinetic.com")
    from dkify import auth

    monkeypatch.setattr(auth, "bound_credential", lambda **_: pytest.fail("read a credential"))
    with pytest.raises(live.Refused, match="not DK-OS staging"):
        live.main(["--image", "main-b68f3b2", "--checkout", str(tmp_path)])
    assert not list(tmp_path.iterdir())


def test_main_refuses_a_checkout_enrolled_elsewhere(live, monkeypatch, tmp_path):
    monkeypatch.setenv("DK_API_BASE", "https://api.staging.datakinetic.com")
    import dkify.enrollment

    monkeypatch.setattr(dkify.enrollment, "load_binding",
                        lambda _root: {"api_base": "https://api.datakinetic.com", "profile": "default"})
    with pytest.raises(live.Refused, match="enrolled with"):
        live.main(["--image", "main-b68f3b2", "--checkout", str(tmp_path)])


def _record(live, monkeypatch, tmp_path):
    from dkify import operational_sync as s

    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(s.auth, "bound_credential", lambda **kw: type("C", (), {"token": TOKEN, **kw})())
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    with DkosRunSync() as server:
        binding = {"repository_id": REPOSITORY, "workspace_id": WORKSPACE, "org_id": CLERK_ORG,
                   "api_base": server.base, "profile": "default", "org_slug": SLUG, "run_sync": "dk.run.sync.v1",
                   "state": "registered"}
        recording = live.record(binding, TOKEN, image="main-b68f3b2", today="2026-09-28", scratch=scratch)
    assert s.load_binding is not None and s.load_binding.__module__ == "dkify.enrollment"
    return recording


def test_it_records_accepted_replayed_and_conflicted_through_the_real_client(live, monkeypatch, tmp_path):
    recording = _record(live, monkeypatch, tmp_path)
    # Recorded against loopback, so the host is the only thing a staging recording would add.
    assert live.problems(recording) == ["recorded against '127.0.0.1', not api.staging.datakinetic.com"]
    assert live.problems({**recording, "recorded": {**recording["recorded"],
                                                    "host": "api.staging.datakinetic.com"}}) == []
    assert recording["recorded"]["dkos_image"] == "main-b68f3b2"
    assert recording["recorded"]["dkify_version"] == __version__
    assert recording["coverage"]["capabilities_status"] == 404
    assert "bare-run" in recording["coverage"]["note"]
    a, b, c = recording["interactions"]
    assert [i["case"] for i in (a, b, c)] == ["a", "b", "c"]
    # (a) confirms the slug once, then stores; the session body is not recorded.
    assert [e["request"]["path"] for e in a["exchanges"]] == ["/v1/session", "/v1/run-sync"]
    assert a["exchanges"][0]["response"]["body"] == live.SESSION_BODY
    assert a["handled"]["accepted"] == 1
    # (b) is (a)'s request, byte for byte, replayed.
    assert [e["request"] for e in b["exchanges"]] == [a["exchanges"][1]["request"]]
    assert b["exchanges"][0]["response"]["body"]["replayed"] is True
    # (c) is held, and named.
    run_id = a["exchanges"][1]["request"]["body"]["run"]["run_id"]
    assert c["handled"]["held"] == [{"run_id": run_id, "state": "conflicted", "reason": "idempotency_key_reused"}]
    assert c["handled"]["conflicted"] == 1


def test_the_recording_is_redacted(live, monkeypatch, tmp_path):
    recording = _record(live, monkeypatch, tmp_path)
    text = json.dumps(recording)
    assert TOKEN not in text and "user_1" not in text
    posts = [e for i in recording["interactions"] for e in i["exchanges"]]
    assert {e["request"]["headers"]["Authorization"] for e in posts} == {"Bearer <REDACTED>"}
    assert {e["request"]["headers"]["User-Agent"] for e in posts} == {"dkify/<version>"}
    for exchange in (e for e in posts if e["request"]["body"]):
        assert exchange["request"]["body"]["mutation_id"] == "<mutation:1>"
        assert exchange["request"]["headers"]["Idempotency-Key"] == "<mutation:1>"


def test_it_refuses_a_recording_that_holds_the_token(live, monkeypatch, tmp_path):
    monkeypatch.setattr(live, "SESSION_BODY", TOKEN)
    with pytest.raises(live.Refused, match="bearer token reached the recording"):
        _record(live, monkeypatch, tmp_path)


def test_problems_names_what_is_missing(live, monkeypatch, tmp_path):
    recording = _record(live, monkeypatch, tmp_path)
    recording["recorded"] = {**recording["recorded"], "host": "api.staging.datakinetic.com", "dkos_image": ""}
    _, b, c = recording["interactions"]
    b["exchanges"][0]["response"]["body"]["replayed"] = False
    c["handled"]["held"] = []
    assert live.problems(recording) == [
        "recorded.dkos_image is missing",
        "(b) answered " + str(b["exchanges"][0]["response"]) + ", not 200 with replayed: true",
        (f"(c)'s report does not hold {c['exchanges'][0]['request']['body']['run']['run_id']} as conflicted "
         "with idempotency_key_reused"),
    ]


def test_the_readme_row_names_date_image_and_version(live, monkeypatch, tmp_path):
    recording = _record(live, monkeypatch, tmp_path)
    readme = live.README.read_text()
    row = live.readme_row(recording, "live-staging-2026-09-28.json")
    assert row.startswith("| 2026-09-28 | `live-staging-2026-09-28.json` | `main-b68f3b2` | " + __version__)
    once = live.add_readme_row(readme, row, "live-staging-2026-09-28.json")
    assert once.count(row) == 1 and once.replace(row + "\n", "") == readme
    # Re-recording the same file replaces its row rather than adding a second.
    again = live.add_readme_row(once, row.replace("main-b68f3b2", "main-c0ffee1"), "live-staging-2026-09-28.json")
    assert again.count("live-staging-2026-09-28.json") == 1 and "main-c0ffee1" in again
