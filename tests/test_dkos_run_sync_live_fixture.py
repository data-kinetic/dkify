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
import re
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


# The committed recording (T046). Checked offline on every run; until T075 commits one, the
# check SKIPS with its reason named. A skip is not a pass: the live half of the DKOSPLAT-75
# exit gate stays an unchecked box until this test runs instead.

FIXTURES = SCRIPT.parents[1] / "fixtures/contracts/dkos-run-sync"
NOT_RECORDED = ("no committed DK-OS staging recording (fixtures/contracts/dkos-run-sync/live-staging-*.json): T075 "
                "is open — someone holding a dkos:runs:write staging credential runs "
                "scripts/record-dkos-run-sync-live.py and commits its output. This skip is not a pass; the live "
                "half of the DKOSPLAT-75 exit gate stays unchecked")
BEARER = re.compile(r"Bearer\s+(?!<REDACTED>)\S+")
MUTATION = re.compile(r"<mutation:\d+>")


def committed_recordings(directory: Path = FIXTURES) -> list[Path]:
    """The recordings a test should check. `*.failed.json` is kept for review, never evidence."""
    return sorted(p for p in directory.glob("live-staging-*.json") if not p.name.endswith(".failed.json"))


def check_recording(live, path: Path, readme: str) -> None:
    """Everything the offline test asserts about one committed recording."""
    text = path.read_text()
    recording = json.loads(text)
    # Shape, host, (a)/(b)/(c) and the held list, by the recorder's own validator.
    assert live.problems(recording) == []
    recorded = recording["recorded"]
    assert (recorded["host"], recorded["api_base"]) == (live.STAGING_HOST, live.STAGING_BASE)
    assert [i["case"] for i in recording["interactions"]] == list(live.CASES)

    def post(case):
        [exchange] = [e for i in recording["interactions"] if i["case"] == case
                      for e in i["exchanges"] if e["request"]["method"] == "POST"]
        assert exchange["request"]["path"] == "/v1/run-sync"
        return exchange

    a, b, c = (post(case) for case in live.CASES)
    # (b): (a)'s bytes again, answered as a replay.
    assert b["request"] == a["request"]
    assert b["response"]["status"] == 200 and b["response"]["body"]["replayed"] is True
    # (c): (a)'s key with the next attempt's bytes, refused and held.
    assert c["request"]["headers"]["Idempotency-Key"] == a["request"]["headers"]["Idempotency-Key"]
    assert c["request"]["body"]["run"]["attempt"] == a["request"]["body"]["run"].get("attempt", 1) + 1
    assert (c["response"]["status"], c["response"]["body"]["reason"]) == (409, "idempotency_key_reused")
    run_id = c["request"]["body"]["run"]["run_id"]
    [held] = [i["handled"]["held"] for i in recording["interactions"] if i["case"] == "c"]
    assert {"run_id": run_id, "state": "conflicted", "reason": "idempotency_key_reused"} in held
    # Redaction [NOLOG]: no bearer, no raw mutation id, no principal.
    assert not BEARER.search(text), "a bearer token is in the recording"
    for exchange in (e for i in recording["interactions"] for e in i["exchanges"]):
        request = exchange["request"]
        assert request["headers"]["Authorization"] == "Bearer <REDACTED>"
        assert request["headers"]["User-Agent"] == "dkify/<version>"
        if "Idempotency-Key" in request["headers"]:
            assert MUTATION.fullmatch(request["headers"]["Idempotency-Key"])
        if request["body"]:
            assert MUTATION.fullmatch(request["body"]["mutation_id"])
        if request["path"].rstrip("/").endswith("/v1/session"):
            assert exchange["response"]["body"] == live.SESSION_BODY
    # FR-039: the README row names its date, the DK-OS image and the dkify version.
    assert live.readme_row(recording, path.name) in readme


@pytest.mark.parametrize("path", committed_recordings() or [None], ids=lambda p: p.name if p else "not-recorded")
def test_the_committed_staging_recording(live, path):
    if path is None:
        pytest.skip(NOT_RECORDED)
    check_recording(live, path, live.README.read_text())


def test_only_kept_recordings_are_checked(tmp_path):
    (tmp_path / "live-staging-2026-10-01.failed.json").write_text("{}")
    (tmp_path / "v1.json").write_text("{}")
    assert committed_recordings(tmp_path) == []
    (tmp_path / "live-staging-2026-10-02.json").write_text("{}")
    assert [p.name for p in committed_recordings(tmp_path)] == ["live-staging-2026-10-02.json"]


def _staging_recording(live, monkeypatch, tmp_path):
    """A loopback recording with the host a staging one would carry, written as a committed file."""
    recording = _record(live, monkeypatch, tmp_path)
    recording["recorded"] = {**recording["recorded"], "host": live.STAGING_HOST, "api_base": live.STAGING_BASE}
    return recording


def _write(tmp_path, recording) -> Path:
    path = tmp_path / "live-staging-2026-09-28.json"
    path.write_text(json.dumps(recording, indent=2) + "\n")
    return path


def test_the_offline_check_accepts_a_good_recording(live, monkeypatch, tmp_path):
    recording = _staging_recording(live, monkeypatch, tmp_path)
    path = _write(tmp_path, recording)
    readme = live.add_readme_row(live.README.read_text(), live.readme_row(recording, path.name), path.name)
    check_recording(live, path, readme)


def _loopback_host(r):
    r["recorded"]["host"] = "127.0.0.1"


def _not_replayed(r):
    r["interactions"][1]["exchanges"][0]["response"]["body"]["replayed"] = False


def _not_held(r):
    r["interactions"][2]["handled"]["held"] = []


def _bearer(r):
    r["interactions"][0]["setup"] += f" (Bearer {TOKEN})"


def _raw_key(r):
    for i in r["interactions"]:
        for e in i["exchanges"]:
            if "Idempotency-Key" in e["request"]["headers"]:
                e["request"]["headers"]["Idempotency-Key"] = "0" * 64


def _principal(r):
    r["interactions"][0]["exchanges"][0]["response"]["body"] = {"user_id": "user_1"}


@pytest.mark.parametrize("damage", [_loopback_host, _not_replayed, _not_held, _bearer, _raw_key, _principal])
def test_the_offline_check_rejects_a_bad_recording(live, monkeypatch, tmp_path, damage):
    recording = _staging_recording(live, monkeypatch, tmp_path)
    readme = live.add_readme_row(live.README.read_text(),
                                 live.readme_row(recording, "live-staging-2026-09-28.json"),
                                 "live-staging-2026-09-28.json")
    damage(recording)
    with pytest.raises(AssertionError):
        check_recording(live, _write(tmp_path, recording), readme)


def test_the_offline_check_requires_the_readme_row(live, monkeypatch, tmp_path):
    path = _write(tmp_path, _staging_recording(live, monkeypatch, tmp_path))
    with pytest.raises(AssertionError):
        check_recording(live, path, live.README.read_text())
