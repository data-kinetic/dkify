"""`dkify.api`: the `dk.error.v1` envelope, the idempotency header, and the one file a key is ever written to.

Nothing here reaches the network: `api.opener` is replaced, and the requests the client built are inspected directly.
Every test that stores a credential points `HOME` at a temp directory, so the real `~/.config/dkify` is never touched.
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pytest

from dkify import api, cli

URL = "https://api.example.test"
KEY = "test-key-not-a-credential"


class Answer:
    """What `urllib`'s response object gives the client: a status and a body."""

    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "Answer":
        return self

    def __exit__(self, *exc_info) -> bool:
        return False


class Fake:
    """Stands in for the opener: records every request and answers, or raises, as told."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.requests: list[urllib.request.Request] = []

    def open(self, request, timeout=None):  # noqa: ANN001 — the shape `urllib` calls
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def install(monkeypatch, *answers) -> Fake:
    fake = Fake(*answers)
    monkeypatch.setattr(api, "opener", lambda: fake)
    return fake


def envelope(code: str, message: str = "refused", details: dict | None = None) -> bytes:
    body = {"error": {"code": code, "message": message, **({"details": details} if details else {})}}
    return json.dumps(body).encode()


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A private HOME: the credential file lives under it, and the environment names nothing."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv(api.URL_ENV, raising=False)
    monkeypatch.delenv(api.KEY_ENV, raising=False)
    return tmp_path


# ----------------------------------------------------------------------------- the envelope


def test_an_error_answer_is_read_as_the_envelope(monkeypatch) -> None:
    install(monkeypatch, Answer(422, envelope("invalid_app_declaration", "The declaration is not valid.",
                                              {"path": ".dk/app.toml"})))
    with pytest.raises(api.ApiError) as caught:
        api.ApiClient(URL, KEY, org="org_123").get("/v1/repositories")
    assert (caught.value.status, caught.value.code) == (422, "invalid_app_declaration")
    assert caught.value.details == {"path": ".dk/app.toml"}
    assert caught.value.describe().startswith("invalid_app_declaration: The declaration is not valid.")


def test_a_refusal_urllib_raises_is_the_same_envelope(monkeypatch) -> None:
    failure = urllib.error.HTTPError(f"{URL}/v1/intents", 409, "Conflict", {},
                                     io.BytesIO(envelope("stale_profile", "The declaration is stale.")))
    install(monkeypatch, failure)
    with pytest.raises(api.ApiError) as caught:
        api.ApiClient(URL, KEY, org="org_123").post("/v1/intents", {"body": "x"}, idempotency_key="k")
    assert (caught.value.status, caught.value.code) == (409, "stale_profile")


def test_a_body_that_is_not_the_envelope_still_names_its_status(monkeypatch) -> None:
    install(monkeypatch, Answer(502, b"<html>bad gateway</html>"))
    with pytest.raises(api.ApiError) as caught:
        api.ApiClient(URL, KEY, org="org_123").get("/v1/repositories")
    assert caught.value.status == 502 and caught.value.code == "http_502"


def test_a_2xx_body_that_is_not_json_is_a_refusal_not_a_crash(monkeypatch) -> None:
    install(monkeypatch, Answer(200, b"not json"))
    with pytest.raises(api.ApiError) as caught:
        api.ApiClient(URL, KEY, org="org_123").get("/v1/repositories")
    assert caught.value.code == "invalid_response"


def test_a_transport_failure_is_unreachable_and_names_no_credential(monkeypatch) -> None:
    install(monkeypatch, urllib.error.URLError("connection refused"))
    with pytest.raises(api.ApiUnreachable) as caught:
        api.ApiClient(URL, KEY, org="org_123").get("/v1/repositories")
    assert "cannot reach" in str(caught.value)
    assert KEY not in str(caught.value)


# ----------------------------------------------------------------------------- the requests


def test_the_post_carries_the_bearer_and_the_idempotency_key(monkeypatch) -> None:
    fake = install(monkeypatch, Answer(201, b'{"id": "abc"}'))
    answer = api.ApiClient(URL, KEY, org="org_123").post("/v1/intents",
                                          {"repository": "owner/name", "base": "main", "body": "\u2026"},
                                          idempotency_key="deadbeef")
    assert answer == {"id": "abc"}
    request = fake.requests[0]
    assert request.get_method() == "POST"
    assert request.full_url == f"{URL}/v1/intents"
    assert request.get_header("Authorization") == f"Bearer {KEY}"
    assert request.get_header("Idempotency-key") == "deadbeef"
    assert request.get_header("Content-type") == "application/json"
    assert json.loads(request.data) == {"repository": "owner/name", "base": "main", "body": "\u2026"}


def test_a_get_carries_no_idempotency_key_and_no_body(monkeypatch) -> None:
    fake = install(monkeypatch, Answer(200, b"[]"))
    assert api.ApiClient(URL, KEY, org="org_123").get("/v1/repositories") == []
    request = fake.requests[0]
    assert request.get_method() == "GET" and request.data is None
    assert request.get_header("Idempotency-key") is None


def test_a_redirect_is_refused_so_a_credential_never_crosses_origins() -> None:
    with pytest.raises(api.ApiError) as caught:
        api._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example.test/")
    assert caught.value.code == "unexpected_redirect" and "redirect" in caught.value.message


# ----------------------------------------------------------------------------- the credential file


def test_the_key_lives_in_a_0600_file_in_a_0700_directory(home, capsys) -> None:
    path = api.save_config(URL, KEY)
    assert path == home / ".config" / "dkify" / "api.json"
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert json.loads(path.read_text()) == {"url": URL, "key": KEY}
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", ""), "storing a credential prints nothing"
    assert api.load_config() == {"url": URL, "key": KEY}
    assert api.clear_config() is True and not path.exists()
    assert api.clear_config() is False


def test_the_client_never_puts_the_key_in_a_repr_or_a_refusal(home, monkeypatch) -> None:
    api.save_config(URL, KEY, "org_123")
    client = api.client()
    assert client.base_url == URL
    assert KEY not in repr(client) and "key=set" in repr(client)
    install(monkeypatch, Answer(401, envelope("unauthenticated", "A valid credential is required.")))
    with pytest.raises(api.ApiError) as caught:
        client.get("/v1/repositories")
    assert KEY not in str(caught.value) and KEY not in caught.value.describe()


def test_the_environment_outranks_the_file(home, monkeypatch) -> None:
    api.save_config("https://stored.example.test", "stored-key")
    assert api.configured() == ("https://stored.example.test", "stored-key")
    monkeypatch.setenv(api.URL_ENV, URL)
    monkeypatch.setenv(api.KEY_ENV, KEY)
    monkeypatch.setenv(api.ORG_ENV, "org_123")
    assert api.configured() == (URL, KEY)
    assert api.client().base_url == URL


def test_a_missing_credential_is_a_usage_error_not_a_refusal(home) -> None:
    with pytest.raises(api.ApiConfigError) as caught:
        api.client()
    assert api.URL_ENV in str(caught.value) and "dkify api connect" in str(caught.value)


def test_a_missing_org_is_a_usage_error(home, monkeypatch) -> None:
    api.save_config(URL, KEY)
    with pytest.raises(api.ApiConfigError) as caught:
        api.client()
    assert api.ORG_ENV in str(caught.value) and "dkify api connect" in str(caught.value)


def test_a_missing_org_is_refused_before_any_request(monkeypatch) -> None:
    fake = install(monkeypatch, Answer(200, b"{}"))
    with pytest.raises(api.ApiConfigError) as caught:
        api.ApiClient(URL, KEY).get("/v1/orgs")
    assert api.ORG_ENV in str(caught.value)
    assert fake.requests == []


def test_a_corrupt_file_names_its_fix(home) -> None:
    path = api.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("not json")
    with pytest.raises(api.ApiConfigError) as caught:
        api.load_config()
    assert str(path) in str(caught.value) and "dkify api connect" in str(caught.value)


# ----------------------------------------------------------------------------- the command


def test_api_connect_stores_the_key_and_prints_only_where(home, capsys) -> None:
    assert cli.main(["api", "connect", "--url", URL, "--key", KEY]) == 0
    out = capsys.readouterr().out
    assert str(home / ".config" / "dkify" / "api.json") in out and KEY not in out
    assert api.load_config() == {"url": URL, "key": KEY}


def test_api_status_names_the_sources_and_never_the_key(home, monkeypatch, capsys) -> None:
    api.save_config(URL, KEY)
    assert cli.main(["--json", "api", "status"]) == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["url"] == URL and payload["url_source"] == "file"
    assert payload["key"] == "set" and payload["key_source"] == "file"
    assert payload["config_mode"] == "0o600"
    monkeypatch.setenv(api.URL_ENV, "https://env.example.test")
    monkeypatch.setenv(api.KEY_ENV, KEY)
    assert cli.main(["api", "status"]) == 0
    out = capsys.readouterr().out
    assert "https://env.example.test" in out and "environment" in out and KEY not in out


def test_api_status_without_a_credential_says_so(home, capsys) -> None:
    assert cli.main(["api", "status"]) == 1
    out = capsys.readouterr().out
    assert "(none)" in out and KEY not in out


def test_api_clear_removes_the_file_and_says_when_there_was_none(home, capsys) -> None:
    api.save_config(URL, KEY)
    assert cli.main(["api", "clear"]) == 0
    assert "removed" in capsys.readouterr().out and not api.config_path().exists()
    assert cli.main(["api", "clear"]) == 0
    assert "nothing stored" in capsys.readouterr().out


def test_an_org_is_sent_on_every_request(monkeypatch) -> None:
    fake = install(monkeypatch, Answer(200, b"{}"))
    api.ApiClient(URL, KEY, org="org_123").get("/v1/orgs")
    headers = fake.requests[0].headers
    assert headers["X-dk-org"] == "org_123"
    assert headers["X-dk-org-id"] == "org_123"


def test_a_world_readable_credential_file_is_refused(home) -> None:
    path = api.save_config(URL, KEY, "org_123")
    path.chmod(0o644)
    with pytest.raises(api.ApiConfigError, match="readable by others"):
        api.load_config()


def test_connect_stores_the_org(home, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(home))
    args = cli.build_parser().parse_args(["api", "connect", "--url", URL, "--key", KEY, "--org", "org_123"])
    assert args.fn(args) == 0
    assert api.load_config()["org"] == "org_123"
