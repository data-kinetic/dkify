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
            raise MeshForbidden("mesh destination differs from the selected credential profile")
        # DK-OS selects the org by slug (`X-DKOS-Org`), never by the Clerk id above. It is
        # resolved once, at `mesh init`, and stored — a project configured before #372
        # has only `org_id`, and is told the one command that fixes it.
        from dkify.dkos import SLUG_ENV, configured_slug

        org_slug = configured_slug(mesh)
        if not org_slug:
            raise MeshForbidden(
                "no DK-OS org slug for the hosted mesh — run `dkify mesh init --mode on-http` "
                f"(or set {SLUG_ENV})"
            )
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
