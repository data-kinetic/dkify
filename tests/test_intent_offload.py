"""`dkify intent offload`: one checked intent is posted, printed and watched; `intent status <id>` reads it back.

No test reaches the network and none needs a checkout: `api.client` is replaced by a recorder that answers, or raises,
as told, and the intent is delivered with an explicit `--repo` and `--base`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from dkify import api, cli

DOCUMENT = """---
id: "900"
title: "Offload one intent"
kind: "feature"
status: "draft"
owner: "Test"
created: "2026-11-12"
updated: "2026-11-12"
version: "1.0.0"
appetite: "one PR"
features: []
---

# Intent: offload one intent

## Outcome

One intent reaches the API and answers with an id.

## Current state (verified)

- dkify has no HTTP client (`grep -r urllib packages/py/dkify/src`).

## Workstreams

### W1. The client (P1)

- **Problem:** there is no way to hand an intent to the API.
- **Do:** post the file and print the id.
- **Don't:** do not invent a second intent format.
- **Done when:** `dkify intent offload <file>` prints the id.
- **Risk:** low.
"""


class Recorder:
    """The client the command sees: records every call, answers in order, raises the exceptions it is given."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.calls: list[tuple] = []

    def get(self, path):
        self.calls.append(("GET", path))
        return self._next()

    def post(self, path, body=None, idempotency_key=None):
        self.calls.append(("POST", path, body, idempotency_key))
        return self._next()

    def _next(self):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def install(monkeypatch, *answers) -> Recorder:
    recorder = Recorder(*answers)
    monkeypatch.setattr(api, "client", lambda url=None: recorder)
    return recorder


def write(tmp_path: Path, text: str = DOCUMENT) -> Path:
    path = tmp_path / "900-offload.md"
    path.write_text(text, encoding="utf-8")
    return path


def offload(*argv: str) -> int:
    return cli.main(["intent", "offload", *argv])


DELIVER = ("--repo", "data-kinetic/dk", "--base", "a" * 40)


# ----------------------------------------------------------------------------- offload


def test_a_checked_intent_is_posted_verbatim_and_printed(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    recorder = install(monkeypatch, {"id": "0f9c-uuid", "state": "accepted"})
    assert offload(str(path), *DELIVER) == 0
    out = capsys.readouterr().out
    assert "0f9c-uuid" in out and "dkify intent status 0f9c-uuid" in out
    method, target, body, key = recorder.calls[0]
    assert (method, target) == ("POST", "/v1/intents")
    assert body == {"repository": "data-kinetic/dk", "base": "a" * 40, "body": path.read_text(encoding="utf-8")}
    assert key == hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_same_file_answers_the_same_idempotency_key(tmp_path, monkeypatch) -> None:
    path = write(tmp_path)
    recorder = install(monkeypatch, {"id": "a"}, {"id": "a"})
    assert offload(str(path), *DELIVER) == 0
    assert offload(str(path), *DELIVER) == 0
    assert recorder.calls[0][3] == recorder.calls[1][3]


def test_an_intent_the_gate_refuses_is_never_sent(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path, DOCUMENT.replace("## Workstreams", "## Nothing here"))

    def refuse(url=None):
        raise AssertionError("a refused intent must not reach the network")

    monkeypatch.setattr(api, "client", refuse)
    assert offload(str(path), *DELIVER) == 1
    out = capsys.readouterr().out
    assert "intent.workstreams" in out and "900-offload.md" in out


def test_an_intent_that_cannot_be_read_is_a_usage_error(tmp_path, capsys) -> None:
    missing = tmp_path / "999-nothing.md"
    assert offload(str(missing), *DELIVER) == 2
    assert "cannot read" in capsys.readouterr().out


def test_a_stale_profile_is_refreshed_and_the_post_retried_once(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    stale = api.ApiError(409, "stale_profile", "The declaration is stale.", {"repositoryId": "repo-1"})
    recorder = install(monkeypatch, stale, {"profile": {}}, {"id": "abc-123", "state": "accepted"})
    assert offload(str(path), *DELIVER) == 0
    assert "abc-123" in capsys.readouterr().out
    posts = [call for call in recorder.calls if call[0] == "POST"]
    assert [call[1] for call in posts] == ["/v1/intents", "/v1/repositories/repo-1/profile", "/v1/intents"]
    assert posts[0][3] == posts[2][3] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert posts[1][3] == hashlib.sha256(b"profile:repo-1:data-kinetic/dk").hexdigest()


def test_a_profile_refresh_uses_the_same_idempotency_key_every_time() -> None:
    from dkify import intent

    class Recorder:
        def __init__(self) -> None:
            self.calls = []

        def post(self, path, body, idempotency_key=None):
            self.calls.append((path, body, idempotency_key))
            return {}

    recorder = Recorder()
    intent.refresh(recorder, "data-kinetic/dk", {"repositoryId": "repo-1"}, None)
    intent.refresh(recorder, "data-kinetic/dk", {"repositoryId": "repo-1"}, None)
    keys = [call[2] for call in recorder.calls]
    expected = hashlib.sha256(b"profile:repo-1:data-kinetic/dk").hexdigest()
    assert keys == [expected, expected]


def test_a_second_stale_profile_is_reported_not_retried(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    stale = lambda: api.ApiError(409, "stale_profile", "The declaration is stale.", {"repositoryId": "repo-1"})  # noqa: E731
    recorder = install(monkeypatch, stale(), {"profile": {}}, stale())
    assert offload(str(path), *DELIVER) == 1
    assert "stale_profile" in capsys.readouterr().out
    assert len([call for call in recorder.calls if call[1] == "/v1/intents"]) == 2


def test_a_stale_profile_with_nothing_to_refresh_asks_a_person(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    stale = api.ApiError(409, "stale_profile", "The declaration is stale.")
    install(monkeypatch, stale, {"repositories": []})
    assert offload(str(path), *DELIVER) == 2
    out = capsys.readouterr().out
    assert "dkify onboard --repo data-kinetic/dk" in out


def test_a_refusal_is_surfaced_with_its_code_and_details(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    refusal = api.ApiError(422, "invalid_app_declaration", "The declaration is not valid.", {"path": ".dk/app.toml"})
    install(monkeypatch, refusal)
    assert offload(str(path), *DELIVER) == 1
    out = capsys.readouterr().out
    assert "invalid_app_declaration" in out and ".dk/app.toml" in out


def test_an_unreachable_api_is_a_usage_error(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    install(monkeypatch, api.ApiUnreachable("cannot reach https://api.example.test: refused"))
    assert offload(str(path), *DELIVER) == 2
    assert "cannot reach" in capsys.readouterr().out


def test_a_missing_intent_route_says_what_is_missing(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    install(monkeypatch, api.ApiError(404, "not_found", "The resource was not found."))
    assert offload(str(path), *DELIVER) == 1
    out = capsys.readouterr().out
    assert "does not have this feature yet" in out and "intent routes" in out


def test_an_unonboarded_repository_names_the_onboard_command(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    install(monkeypatch, api.ApiError(404, "repository_not_onboarded", "The repository is not onboarded."))
    assert offload(str(path), *DELIVER) == 1
    assert "dkify onboard --repo data-kinetic/dk" in capsys.readouterr().out


def test_an_existing_intent_is_not_reported_as_a_missing_route(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    install(monkeypatch, api.ApiError(404, "intent_not_found", "No intent with that identity."))
    assert offload(str(path), *DELIVER) == 1
    out = capsys.readouterr().out
    assert "no intent with that identity exists" in out and "predates" not in out


def test_the_offload_answer_does_not_invent_a_created_field(tmp_path, monkeypatch, capsys) -> None:
    path = write(tmp_path)
    install(monkeypatch, {"id": "abc-1", "state": "accepted", "created": "2026-11-12T00:00:00Z"})
    assert cli.main(["--json", "intent", "offload", str(path), *DELIVER]) == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert "created" not in payload


def test_no_repository_to_deliver_against_is_a_usage_error(tmp_path, capsys) -> None:
    path = write(tmp_path)
    assert offload(str(path)) == 2  # no --repo, and the test runs outside any checkout
    assert "--repo owner/name" in capsys.readouterr().out


# ----------------------------------------------------------------------------- status


def test_status_prints_the_state_the_pr_number_and_the_latest_event(monkeypatch, capsys) -> None:
    recorder = install(monkeypatch, {"id": "abc", "state": "pr_open", "prNumber": 42},
                       {"events": [{"seq": 1, "kind": "accepted", "at": "2026-11-12T00:00:00Z"},
                                   {"seq": 2, "kind": "pr_open", "at": "2026-11-12T01:00:00Z"}]})
    assert cli.main(["intent", "status", "abc"]) == 0
    out = capsys.readouterr().out
    assert "state=pr_open" in out and "pr_number=42" in out and "2026-11-12T01:00:00Z pr_open" in out
    assert [call[1] for call in recorder.calls] == ["/v1/intents/abc", "/v1/intents/abc/events"]


def test_status_json_carries_the_same_fields(monkeypatch, capsys) -> None:
    install(monkeypatch, {"state": "merge_ready", "pr_number": 7}, {"events": []})
    assert cli.main(["--json", "intent", "status", "abc"]) == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["state"] == "merge_ready" and payload["pr_number"] == 7 and payload["latest"] is None


def test_status_without_a_deployed_events_route_still_prints_the_state(monkeypatch, capsys) -> None:
    install(monkeypatch, {"state": "accepted"}, api.ApiError(404, "not_found", "The resource was not found."))
    assert cli.main(["intent", "status", "abc"]) == 0
    out = capsys.readouterr().out
    assert "state=accepted" in out and "latest event: (none)" in out


def test_a_missing_intent_or_route_names_both_possibilities(monkeypatch, capsys) -> None:
    install(monkeypatch, api.ApiError(404, "not_found", "The resource was not found."))
    assert cli.main(["intent", "status", "abc"]) == 1
    out = capsys.readouterr().out
    assert "no intent abc" in out and "does not have this feature yet" in out


def test_status_prefers_the_deployed_pr_number_key(monkeypatch, capsys) -> None:
    install(monkeypatch, {"state": "pr_open", "prNumber": 9, "pr_number": 1}, {"events": []})
    assert cli.main(["intent", "status", "abc"]) == 0
    assert "pr_number=9" in capsys.readouterr().out


def test_an_id_that_is_not_one_is_refused_before_any_request(monkeypatch, capsys) -> None:
    def refuse(url=None):
        raise AssertionError("an invalid id must not reach the network")

    monkeypatch.setattr(api, "client", refuse)
    assert cli.main(["intent", "status", "not/an/id"]) == 2
    assert "is not an intent id" in capsys.readouterr().out


def test_status_without_an_id_is_still_the_board(monkeypatch, capsys) -> None:
    def refuse(url=None):
        raise AssertionError("the board is derived from the tree and the refs: no request may be made")

    monkeypatch.setattr(api, "client", refuse)
    assert cli.main(["intent", "status"]) == 2  # no project here, which is the board's own first refusal
    assert "not a dkify project" in capsys.readouterr().out
    assert cli.main(["intent", "status", "--write"]) == 2  # the board's flag is still parsed and still the board
    assert "not a dkify project" in capsys.readouterr().out


def test_resolve_branch_and_preview_without_writes(tmp_path, monkeypatch, capsys):
    path = write(tmp_path)
    row = {"fullName": "data-kinetic/dk", "id": "repo1", "defaultBranch": "main"}
    detail = {**row, "headSha": "a" * 40, "stale": False, "profile": {"commitSha": "a" * 40}}
    args = (str(path), "--repo", row["fullName"], "--base", "main")
    client = install(monkeypatch, [row], detail)
    assert offload(*args, "--dry-run") == 0
    assert [call[0] for call in client.calls] == ["GET", "GET"]
    assert DOCUMENT not in capsys.readouterr().out
    client = install(monkeypatch, [row], detail, {"id": "intent1"})
    assert offload(*args) == 0
    assert client.calls[-1][2]["base"] == "a" * 40
    for stale in ({"stale": True}, {"headSha": None}, {"fullName": "other/repo"}, {"defaultBranch": "dev"}):
        client = install(monkeypatch, [row], {**detail, **stale})
        assert offload(*args) == 2
        assert all(call[0] == "GET" for call in client.calls)
