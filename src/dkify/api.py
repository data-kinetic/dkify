"""The DK API client: `urllib` only, one error envelope, and the one file a credential is written to.

`dkify onboard`, `dkify intent offload|status` and `dkify api …` speak to the os-api through this module. The base URL
and the key come from `DK_API_URL`/`DK_API_KEY` or from `~/.config/dkify/api.json`, a 0600 file in a 0700 directory
that `dkify api connect` writes and `dkify api clear` removes. The key travels in the `Authorization` header and
nowhere else: it is not in a URL, an error message, a repr or a log line, and a redirect is refused so it cannot cross
an origin.

Errors are `dk.error.v1`: `{"error": {"code", "message", "details"}}`. A refusal raises `ApiError` carrying the status
and all three fields; a transport failure raises `ApiUnreachable`. A route that is not deployed answers 404, which is an
ordinary `ApiError` whose code is `not_found` — the caller says what may be missing.

Tags: [NOLOG] [TYPED]
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from dkify import __version__

URL_ENV = "DK_API_URL"
KEY_ENV = "DK_API_KEY"
DEFAULT_TIMEOUT = 30.0
#: ~/.config is the platform's own convention; the directory and the file are the credential's only home
CONFIG_DIR = Path(".config") / "dkify"
CONFIG_NAME = "api.json"

_OPENER: urllib.request.OpenerDirector | None = None


class ApiError(Exception):
    """The API refused the request: `dk.error.v1`'s code, message and details, with the HTTP status that carried it."""

    def __init__(self, status: int, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}

    def describe(self) -> str:
        """One line for a person: the code and its message, with details when the server sent any (bounded
        identifiers by contract, never request content or a credential)."""
        detail = f" ({json.dumps(self.details, sort_keys=True)})" if self.details else ""
        return f"{self.code}: {self.message}{detail}"

    def as_dict(self) -> dict:
        return {"status": self.status, "code": self.code, "message": self.message, "details": self.details}


class ApiUnreachable(Exception):
    """No response: DNS, connection, TLS or a timeout. Nothing was accepted, and retrying the same request is safe."""


class ApiConfigError(Exception):
    """The credential is missing or unusable: a usage error, not a refusal and not a transport failure."""


# ----------------------------------------------------------------------------- the credential file


def config_dir() -> Path:
    return Path.home() / CONFIG_DIR


def config_path() -> Path:
    return config_dir() / CONFIG_NAME


def load_config() -> dict:
    """The stored `{"url", "key"}`, or {} when nothing is stored. A file that will not parse is an error naming the fix:
    a broken credential must never read as "not configured"."""
    path = config_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ApiConfigError(f"cannot read {path}: {exc.strerror or exc}") from None
    try:
        stored = json.loads(text)
    except ValueError:
        raise ApiConfigError(f"{path} is not JSON: run `dkify api connect --url … --key …` again") from None
    if not isinstance(stored, dict):
        raise ApiConfigError(f"{path} is not a JSON object: run `dkify api connect --url … --key …` again")
    return {name: value for name, value in stored.items() if name in ("url", "key") and isinstance(value, str)}


def save_config(url: str, key: str) -> Path:
    """Write the credential file 0600 inside a 0700 directory — the only place a key is ever written. The write is
    temp-then-replace, so a reader never sees half a credential."""
    path = config_path()
    directory = path.parent
    temporary = directory / f".{path.name}.tmp"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(0o700)
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump({"url": url, "key": key}, handle)
                handle.write("\n")
            os.chmod(temporary, 0o600)  # O_CREAT's mode is masked by the umask; the file is exactly 0600
            os.replace(temporary, path)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise ApiConfigError(f"cannot write {path}: {exc.strerror or exc}") from None
    return path


def clear_config() -> bool:
    """Remove the credential file; True when there was one. The environment is the caller's, not this module's."""
    path = config_path()
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise ApiConfigError(f"cannot remove {path}: {exc.strerror or exc}") from None
    return True


def configured(url: str | None = None) -> tuple[str | None, str | None]:
    """(base URL, key): the argument, then the environment, then the stored file."""
    stored = load_config()
    return (url or os.environ.get(URL_ENV) or stored.get("url"),
            os.environ.get(KEY_ENV) or stored.get("key"))


def client(url: str | None = None) -> ApiClient:
    """The configured client. A missing URL or key is a usage error, not a transport error."""
    base, key = configured(url)
    if not base:
        raise ApiConfigError(f"no API URL: set {URL_ENV}, pass --url, or run `dkify api connect --url … --key …`")
    if not key:
        raise ApiConfigError(f"no API key: set {KEY_ENV}, or run `dkify api connect --url … --key …`")
    if not base.startswith(("http://", "https://")):
        raise ApiConfigError(f"the API URL must be absolute http(s), not {base!r}")
    return ApiClient(base, key)


# ----------------------------------------------------------------------------- the client


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry `Authorization` to another origin, so it is refused (as the mini-factory client does)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        raise ApiError(code, "unexpected_redirect", "the API redirected; a credential never crosses origins")


def opener() -> urllib.request.OpenerDirector:
    """TLS-verified HTTP with redirects refused, built once. Tests replace this function to run without a network."""
    global _OPENER
    if _OPENER is None:
        _OPENER = urllib.request.build_opener(_NoRedirect())
    return _OPENER


class ApiClient:
    """One origin, one credential: `get` and `post`, and nothing printed. `post` sends `Idempotency-Key` when given."""

    def __init__(self, base_url: str, key: str, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.base_url = base_url.rstrip("/")
        self.key = key
        self.timeout = timeout

    def __repr__(self) -> str:  # a key in a traceback or a debugger view is a leaked key
        return f"ApiClient({self.base_url!r}, key={'set' if self.key else 'unset'})"

    def get(self, path: str) -> Any:
        return self._call("GET", path)

    def post(self, path: str, body: Any = None, idempotency_key: str | None = None) -> Any:
        return self._call("POST", path, body=body, idempotency_key=idempotency_key)

    def _call(self, method: str, path: str, body: Any = None,
              idempotency_key: str | None = None) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Accept": "application/json", "Authorization": f"Bearer {self.key}",
                   "User-Agent": f"dkify/{__version__}"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with opener().open(request, timeout=self.timeout) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as exc:  # every non-2xx a server answers, and every refused redirect
            raise self._refusal(path, exc.code, exc.read()) from None
        except (urllib.error.URLError, OSError) as exc:  # DNS, refused connection, TLS, timeout
            raise ApiUnreachable(f"cannot reach {self.base_url}: {getattr(exc, 'reason', exc)}") from None
        if status >= 300:  # a transport that answers in band rather than raising
            raise self._refusal(path, status, raw)
        return _document(path, status, raw)

    def _refusal(self, path: str, status: int, raw: bytes) -> ApiError:
        envelope = _json_or_none(raw)
        error = envelope.get("error") if isinstance(envelope, dict) else None
        if not isinstance(error, dict) or not isinstance(error.get("code"), str):
            return ApiError(status, f"http_{status}", f"{path} answered {status} without a dk.error.v1 envelope")
        details = error.get("details") if isinstance(error.get("details"), dict) else {}
        return ApiError(status, error["code"], str(error.get("message") or f"{path} refused {status}"), details)


def _json_or_none(raw: bytes) -> Any:
    if not raw.strip():
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def _document(path: str, status: int, raw: bytes) -> Any:
    if not raw.strip():
        return {}
    document = _json_or_none(raw)
    if document is None:
        raise ApiError(status, "invalid_response", f"{path} answered with a body that is not JSON")
    return document
