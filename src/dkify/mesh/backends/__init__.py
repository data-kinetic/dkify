"""Backend selection — one place that names the modes, mirroring `agents.INTEGRATIONS`.

`mesh.mode` answers *where the mesh lives*; `read_only` answers *may we write to it*.
Those stayed separate deliberately: folding read-only into the mode enum would double it
and break every `mode == "on-local"` comparison in the codebase.
"""

from __future__ import annotations

from pathlib import Path

from dkify.mesh.backends.base import (
    MeshBackend,
    MeshConflict,
    MeshError,
    MeshForbidden,
    MeshNotFound,
    MeshReadOnly,
    MeshUnavailable,
    MeshUnsupported,
    SyncReport,
)
from dkify.mesh.backends.git import GitBackend
from dkify.mesh.backends.http import HttpBackend
from dkify.mesh.backends.local import LocalBackend

#: `on-gh-default` and `on-gh-custom` are 0.6.x names kept as aliases. They only ever
#: differed in where the remote came from, which is a config question, not a mode.
MODE_ALIASES = {"on-gh-default": "on-git", "on-gh-custom": "on-git"}
VALID_MODES = ("off", "on-local", "on-git", "on-http", "on-sqlite")


def normalize_mode(mode: str) -> str:
    return MODE_ALIASES.get(mode, mode)


_REBIND = "run `dkify mesh init --mode on-http` to bind this project to the credential's org"


def _org_slug(mesh: dict, credential, api_base: str) -> str:
    """The `X-DKOS-Org` slug, held to the credential's org (#372).

    DK-OS selects the org by slug and the credential carries the Clerk org id; nothing on
    the wire ties the two together. So `mesh init` stores the pair — `org_slug` next to the
    `org_id` it was resolved for — and a slug is only used while that org is still the
    credential's. Otherwise a second `auth login --org` would send org B's token with org
    A's slug, and every write would land in A under a binding, queue and cache that say B.
    """
    import os

    from dkify import dkos

    stored = str(mesh.get("org_slug") or "")
    if stored and not mesh.get("org_id"):
        raise MeshForbidden(f"mesh.org_slug {stored!r} has no recorded organization — {_REBIND}")
    # `mesh.org_id` equals `credential.org_id` here: resolve_backend refused otherwise.
    override = os.environ.get(dkos.SLUG_ENV) or ""
    if override and override != stored:
        # An override was not confirmed for this org by `mesh init`; confirm it now, or
        # refuse. Fail closed: a DK-OS that cannot answer does not vouch for it, and the
        # write that follows would go out under an org nobody confirmed. A positive answer
        # is remembered for the rest of the process.
        try:
            dkos.resolve_org_slug(api_base, credential.token, clerk_org_id=credential.org_id,
                                  explicit=override, api_key=dkos.is_org_api_key(credential))
        except dkos.OrgSlugError as exc:
            raise MeshForbidden(f"{dkos.SLUG_ENV}: {exc}") from None
    slug = override or stored
    if not slug:
        raise MeshForbidden(
            "no DK-OS org slug for the hosted mesh — run `dkify mesh init --mode on-http` "
            f"(or set {dkos.SLUG_ENV})"
        )
    return slug


def resolve_backend(config: dict, *, mesh_root: Path, project: str = "",
                    project_root: Path | None = None):
    """The backend a project's config asks for.

    Raises for `off` rather than returning a null backend: a command that runs against a
    disabled mesh and silently does nothing is worse than one that says it is disabled.
    """
    mesh = config.get("mesh") or {}
    mode = normalize_mode(str(mesh.get("mode", "off")))
    writable = not bool(mesh.get("read_only", False))

    if mode == "off":
        raise MeshReadOnly("mesh.mode is 'off' — `dkify mesh init --mode on-local` to enable it")
    if mode == "on-local":
        return LocalBackend(mesh_root, writable=writable)
    if mode == "on-git":
        return GitBackend(mesh_root, writable=writable, project=project,
                          project_root=project_root)
    if mode == "on-sqlite":
        from dkify.mesh.backends.sqlite import SqliteBackend

        return SqliteBackend(Path(project_root or Path.cwd()), writable=writable)
    if mode == "on-http":
        from dkify import auth

        # `active_credential`, not `load`: this is the one place a hosted-mesh backend is
        # constructed, so renewing here covers every read and write with one hook
        # (FR-004/SC-005). Refreshing BEFORE construction rather than giving HttpBackend a
        # token callable — the backend holds a plain string, and nothing in this codebase
        # keeps one past a token lifetime (`store/http.py` resolves per request).
        profile = str(mesh.get("profile") or "default")
        credential = auth.active_credential(profile)
        if credential is None:
            raise MeshForbidden(
                "mesh.mode is 'on-http' but there is no credential — `dkify auth login`, "
                "or set DK_API_TOKEN"
            )
        org_id = str(mesh.get("org_id") or credential.org_id)
        if not org_id:
            raise MeshForbidden(
                "no organization to talk to — set `mesh.org_id` in .dk/config.yaml, "
                "or DK_ORG_ID"
            )
        api_base = str(mesh.get("api_base") or credential.api_base).rstrip("/")
        if credential.org_id != org_id or credential.api_base.rstrip("/") != api_base:
            raise MeshForbidden("mesh destination differs from the selected credential profile — "
                                f"{_REBIND}")
        org_slug = _org_slug(mesh, credential, api_base)
        return HttpBackend(
            api_base=api_base,
            profile=profile,
            org_id=org_id,
            org_slug=org_slug,
            token=credential.token,
            writable=writable,
            offline=str(mesh.get("offline", "queue")),
        )
    raise MeshError(f"unknown mesh.mode {mode!r}; valid: {', '.join(VALID_MODES)}")


__all__ = [
    "MODE_ALIASES",
    "VALID_MODES",
    "GitBackend",
    "HttpBackend",
    "LocalBackend",
    "MeshBackend",
    "MeshConflict",
    "MeshError",
    "MeshForbidden",
    "MeshNotFound",
    "MeshReadOnly",
    "MeshUnavailable",
    "MeshUnsupported",
    "SyncReport",
    "normalize_mode",
    "resolve_backend",
]
