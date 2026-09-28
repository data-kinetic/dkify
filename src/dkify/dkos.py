"""DK-OS v1 — the control plane that superseded Carbon (#372). [NOLOG]

Two things change against Carbon, and nothing else does: every path is under `/v1/`, and
the org is not in the path. DK-OS selects the org by the `X-DKOS-Org: <slug>` header, and
the slug is NOT the Clerk org id a credential carries (`org_…`). `GET /v1/session`
answers every membership with both, which is how a client holding only the Clerk id finds
its slug — the one lookup here that is allowed to go without the header.

The contract is `apps/api/openapi.json` in `data-kinetic/dk-os`; its `api-v1.md` wins
where docs disagree. The bearer token is only ever put in a header, never in a message.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import time
import urllib.request

from dkify import __version__

ORG_HEADER = "X-DKOS-Org"
#: Overrides `mesh.org_slug`, as `DK_ORG_ID` and `DK_API_BASE` override the stored profile.
SLUG_ENV = "DK_ORG_SLUG"
#: The DK-OS edge, like Carbon's and Clerk's, refuses Python's default urllib User-Agent.
USER_AGENT = f"dkify/{__version__}"
TIMEOUT_S = 10

_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


class OrgSlugError(ValueError):
    """No org slug could be determined. The message is one line and names the remedy."""


def valid_slug(value: object) -> bool:
    """A header-safe slug. DK-OS decides whether it names an org; this only refuses junk."""
    return isinstance(value, str) and bool(_SLUG.fullmatch(value))


def url(api_base: str, path: str) -> str:
    return f"{api_base.rstrip('/')}/v1/{path.lstrip('/')}"


#: An error body is read only to learn DK-OS's flat `{error, reason}`; it is never large.
ERROR_BODY_LIMIT = 64 * 1024


def request(api_base: str, token: str, method: str, path: str, *, org_slug: str | None = None,
            body=None, idempotency_key: str | None = None, canonical: bool = False) -> tuple[int, object]:
    """One JSON call. `(status, body)`; `(0, None)` when the network or the JSON failed.

    An HTTP error returns its status with DK-OS's error body (`{"error": ..., ...}`) when
    it is JSON, else None — so a caller can tell `idempotency_key_reused` from another 409.
    `canonical` sends the RFC 8785 bytes, which is what a `content_hash` describes.
    """
    if org_slug is not None and not valid_slug(org_slug):
        raise OrgSlugError(f"invalid DK-OS org slug {org_slug!r}")
    if body is None:
        payload = None
    elif canonical:
        from dkify.run_sync import canonical_bytes

        payload = canonical_bytes(body)
    else:
        payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    req = urllib.request.Request(url(api_base, path), data=payload, method=method)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Accept", "application/json")
    req.add_unredirected_header("Authorization", f"Bearer {token}")
    if org_slug:
        req.add_header(ORG_HEADER, org_slug)
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    if idempotency_key:
        req.add_header("Idempotency-Key", idempotency_key)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as response:
            text = response.read().decode()
            return response.status, json.loads(text) if text.strip() else None
    except urllib.error.HTTPError as exc:
        return exc.code, _error_body(exc)
    except (OSError, ValueError):
        return 0, None


def _error_body(exc: urllib.error.HTTPError) -> dict | None:
    try:
        text = exc.read(ERROR_BODY_LIMIT).decode()
        value = json.loads(text) if text.strip() else None
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def bound_request(profile: str, org_id: str, api_base: str, org_slug: str, method: str, path: str,
                  *, body=None) -> tuple[int, object]:
    """`request` with the profile's credential, held to its org and endpoint.

    Writes carry a content-derived `Idempotency-Key` (`sha256:<64 hex>`, a form DK-OS
    accepts), so a retried registration is the same registration.
    """
    from dkify import auth
    from dkify.run_sync import content_hash

    credential = auth.bound_credential(profile=profile, org_id=org_id, api_base=api_base)
    key = content_hash(body) if body is not None else None
    return request(api_base, credential.token, method, path, org_slug=org_slug, body=body,
                   idempotency_key=key)


def configured_slug(mesh: dict | None) -> str:
    """The slug this project talks to: `DK_ORG_SLUG`, else `mesh.org_slug`, else ""."""
    return str(os.environ.get(SLUG_ENV) or (mesh or {}).get("org_slug") or "")


def is_org_api_key(credential) -> bool:
    """An org API key (`dkos_<prefix>_<secret>`, or saved by `auth login --token`) rather
    than a Clerk session or OAuth token. Only a key needs `X-DKOS-Org` on `/v1/session`."""
    return getattr(credential, "source", "") == "api-key" or str(getattr(credential, "token", "")).startswith("dkos_")


def known_slug(project_root=None) -> str:
    """`DK_ORG_SLUG`, else this directory's `mesh.org_slug`, else "". Never raises."""
    from pathlib import Path

    try:
        from dkify.config import read_config

        mesh = read_config(Path(project_root or Path.cwd())).get("mesh")
    except Exception:  # noqa: BLE001 — no project here is the normal case for `auth`
        mesh = None
    return configured_slug(mesh if isinstance(mesh, dict) else None)


def _org(value) -> dict | None:
    return value if isinstance(value, dict) and valid_slug(value.get("slug")) else None


def _key_remedy() -> str:
    return (f"an org API key is verified only inside its own org — set {SLUG_ENV} "
            "(or run `dkify mesh init --mode on-http --org-slug <slug>`)")


#: Confirmations this process has already had from DK-OS, so a command that resolves the
#: backend more than once pays for `GET /v1/session` once. Only positive answers are kept,
#: each until its expiry, so a long-lived process (an MCP server, `store serve`) confirms
#: again after a membership or slug changes server-side. The token is held as a digest,
#: never as itself. [NOLOG]
CONFIRMATION_TTL_S = 15 * 60
_CONFIRMED: dict[tuple[str, str, str, str], float] = {}
_clock = time.monotonic


def resolve_org_slug(api_base: str, token: str, *, clerk_org_id: str,
                     explicit: str | None = None, api_key: bool = False) -> str:
    """The DK-OS slug for this credential's org — only ever one DK-OS confirmed.

    FAIL CLOSED. dkify never stores, and never sends a request under, a slug DK-OS has
    not confirmed for the credential's org. With `explicit`, that slug is sent as
    `X-DKOS-Org` and must come back as `GET /v1/session`'s `selected_org`, belonging to
    `clerk_org_id`. Without it, the session is read with no header: a Clerk session or
    OAuth token gets `selected_org: null` and every membership, and the slug is the one
    whose `clerk_org_id` is the credential's org. An org API key is refused (401) without
    the header, so it needs `explicit`. Anything else — unreachable, a timeout, a reset, a
    malformed or non-JSON answer — is an `OrgSlugError`, not a slug.
    """
    import hashlib

    remedy = f"pass --org-slug <slug> or set {SLUG_ENV}"
    if explicit:
        if not valid_slug(explicit):
            raise OrgSlugError(f"invalid DK-OS org slug {explicit!r} — {remedy}")
        memo = (api_base.rstrip("/"), clerk_org_id, explicit, hashlib.sha256(token.encode()).hexdigest())
        if _CONFIRMED.get(memo, 0.0) > _clock():
            return explicit
        _CONFIRMED.pop(memo, None)
        status, body = request(api_base, token, "GET", "session", org_slug=explicit)
        if status == 0:
            raise OrgSlugError(f"could not confirm org slug {explicit!r} with DK-OS (no usable answer "
                               "from GET /v1/session) — retry when DK-OS is reachable")
        selected = _org(body.get("selected_org")) if status == 200 and isinstance(body, dict) else None
        if selected is None or selected["slug"] != explicit:
            raise OrgSlugError(f"DK-OS did not accept org slug {explicit!r} for this credential "
                               f"(HTTP {status}) — check the slug, or `dkify auth login`")
        if clerk_org_id and selected.get("clerk_org_id") != clerk_org_id:
            raise OrgSlugError(f"org slug {explicit!r} is not the credential's organization "
                               f"({clerk_org_id}) — {remedy}, or log in to that org")
        _CONFIRMED[memo] = _clock() + CONFIRMATION_TTL_S
        return explicit
    status, body = request(api_base, token, "GET", "session")
    if status == 401 and api_key:
        raise OrgSlugError(f"DK-OS could not look up the org slug for this credential — {_key_remedy()}")
    if status != 200 or not isinstance(body, dict) or not isinstance(body.get("memberships"), list):
        reason = "no usable answer — retry when DK-OS is reachable" if status == 0 else f"HTTP {status}"
        raise OrgSlugError(f"could not read the DK-OS session to find the org slug ({reason}) — {remedy}")
    selected = _org(body.get("selected_org"))
    if selected is not None:
        if clerk_org_id and selected.get("clerk_org_id") != clerk_org_id:
            raise OrgSlugError(f"DK-OS selected org {selected['slug']!r}, which is not the credential's "
                               f"organization ({clerk_org_id}) — {remedy}")
        return selected["slug"]
    if not clerk_org_id:
        raise OrgSlugError(f"the credential names no organization to look up — {remedy}")
    slugs = {org["slug"] for member in body["memberships"] if isinstance(member, dict)
             for org in [_org(member.get("org"))] if org and org.get("clerk_org_id") == clerk_org_id}
    if len(slugs) != 1:
        raise OrgSlugError(f"DK-OS lists no single membership for organization {clerk_org_id} — {remedy}")
    return slugs.pop()


def credential_health(api_base: str, token: str, *, org_slug: str | None = None,
                      api_key: bool = False) -> str:
    """"ok", or why not — the `auth login`/`auth status --check` probe.

    `GET /v1/session` needs no org for a Clerk session or OAuth token. An org API key is
    verified only inside its own org, so the slug (`org_slug`, else `DK_ORG_SLUG`) is sent
    whenever it is known; a key that has none gets a 401, which names that remedy rather
    than calling the key rejected.
    """
    org_slug = org_slug or os.environ.get(SLUG_ENV) or None
    try:
        status, body = request(api_base, token, "GET", "session", org_slug=org_slug)
    except OrgSlugError as exc:
        return f"auth: {exc}"
    if status == 200 and isinstance(body, dict) and isinstance(body.get("principal"), dict):
        return "ok"
    if status == 401 and api_key and not org_slug:
        return f"auth: GET /v1/session: 401 — {_key_remedy()}"
    if status == 401:
        return "auth: GET /v1/session: 401 — credential rejected; use dkify auth login"
    if status == 403:
        return "auth: GET /v1/session: 403 — refused for this organization"
    if status == 0:
        return f"unreachable: {api_base}: network request failed"
    return f"unreachable: GET /v1/session: HTTP {status}"
