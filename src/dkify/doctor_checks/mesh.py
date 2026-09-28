"""Project doctor checks. [NOLOG]"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import DoctorCtx


from dkify.doctor import (
    Finding,
)


def mesh(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    config = ctx.config
    project_name = ctx.project_name
    mesh_cfg_raw = config.get("mesh") or {}
    findings: list[Finding] = []
    # ---- DK040-044 mesh -----------------------------------------------------
    #
    # THE MESH DOES NOT TRAVEL WITH THE CLONE. It lives at ~/.dk-mesh (override DK_MESH_DIR),
    # outside the repository, which is the point — it is shared across every dkified project on
    # the machine. The consequence is that `mesh.mode` is committed and the mesh itself is not,
    # so a second machine has the mode set to `on-local` and no mesh at all. Nothing fails
    # loudly: `dk-mesh` reads an empty tree and reports nothing to coordinate, which is
    # indistinguishable from a quiet week. This is precisely the class of thing `doctor` exists
    # for and it was the one coordination primitive it said nothing about.
    if mesh_cfg_raw.get("mode", "off") != "off":
        # ONE READER, THE BACKEND. This block used to call the 0.6.x module-level helpers,
        # which pre-date `MeshBackend` and only ever understood a filesystem mesh — so on
        # `on-http` they read an empty `~/.dk-mesh` and reported a healthy hosted mesh as
        # completely unenrolled. Worse, `list_projects` aged a status by its FILE MTIME, and
        # `on-git` clones the mesh: git stamps every file at checkout, so DK042 fired for
        # every peer at once on a fresh machine and stopped meaning anything.
        from dkify.mesh import mesh_config, mesh_root
        from dkify.mesh.backends import MeshError, resolve_backend
        from dkify.mesh.records import age_days as mesh_age_days
        from dkify.mesh.records import is_stale as mesh_is_stale
        from dkify.mesh.records import utc_now as mesh_now

        m = mesh_config(
            project_root
        )  # defaults every key, including the ones added later
        root = mesh_root()
        tag = m["tag"]

        try:
            backend = resolve_backend(
                config, mesh_root=root, project=project_name, project_root=project_root
            )
            health = backend.health()
        except MeshError as exc:
            backend, health = None, str(exc)

        if backend is None or health != "ok":
            # `on-http` has nothing to initialise once its org slug is stored — its
            # unreachability is then a credential or a network, and pointing at `mesh init`
            # would send the user to the wrong place.
            if m["mode"] == "on-http":
                # No DK-OS slug (a Carbon-era config), or one bound to another org than the
                # credential's (#372): the refusal itself names `mesh init`.
                fix = (f"dkify mesh init --mode on-http --tag {tag}" if "mesh init" in health
                       else "dkify auth login   # then: dkify mesh check")
            else:
                fix = f"dkify mesh init --mode {m['mode']}"
                if m["mode"] == "on-gh-custom" and m["remote"]:
                    fix += f" --remote {m['remote']}"
                fix += " && dkify mesh enroll"
            findings.append(
                Finding(
                    "error",
                    "DK040",
                    f"mesh.mode is '{m['mode']}' but the mesh is not reachable — {health}",
                    "The mesh lives outside the repository, so it does not arrive with a clone. "
                    "Every mesh read returns nothing and every write has nowhere to go — "
                    "`/dk-mesh` reports no peers, no handoffs and no decisions, which reads as "
                    "'nothing is happening' rather than 'you are not connected to anything'. "
                    "On an on-gh-* mode this also means the coordinator has never been cloned "
                    "here.",
                    fix,
                )
            )
        else:
            now = mesh_now()
            try:
                enrolled_projects = backend.list_projects(tag)
                statuses = {
                    p.name: backend.get_status(p.name, tag) for p in enrolled_projects
                }
                open_handoffs = backend.list_handoffs(
                    tag, state="open", project=project_name
                )
            except MeshError as exc:
                enrolled_projects, statuses, open_handoffs = [], {}, []
                findings.append(
                    Finding(
                        "warn",
                        "DK040",
                        f"the mesh at tag '{tag}' could not be read",
                        str(exc),
                        "dkify mesh check",
                    )
                )
            enrolled = {p.name: p for p in enrolled_projects}
            ours = enrolled.get(project_name)
            our_status = statuses.get(project_name)

            def _stale(p) -> bool:
                return mesh_is_stale(p, statuses.get(p.name), m["stale_days"], now)

            def _age(p) -> int:
                st = statuses.get(p.name)
                last = (
                    (st.updated_at if st else None) or p.last_seen_at or p.enrolled_at
                )
                return mesh_age_days(last, now)

            # Both of the next two are suppressed under read_only: a project that deliberately
            # participates without publishing is not failing to publish. See `_require_writable`
            # in mesh/backends/local.py for why read-only is a flag orthogonal to mode.
            if not m["read_only"] and (ours is None or our_status is None):
                missing_bits = []
                if ours is None:
                    missing_bits.append(f"not registered in the mesh under tag '{tag}'")
                if our_status is None:
                    missing_bits.append("has never published a status")
                findings.append(
                    Finding(
                        "warn",
                        "DK041",
                        f"this project is not visible in the mesh (tag '{tag}')",
                        f"{'; '.join(missing_bits)}. It reads peer state perfectly well, so "
                        "nothing looks broken from here — but no peer can see this project's "
                        "stage, and a handoff addressed to it lands in a mesh where nobody is "
                        "listening under that name.",
                        "dkify mesh enroll && dkify mesh publish",
                    )
                )
            elif not m["read_only"] and ours is not None and _stale(ours):
                findings.append(
                    Finding(
                        "warn",
                        "DK042",
                        f"this project's mesh status is {_age(ours)} days old",
                        f"mesh.stale_days is {m['stale_days']}. Peers reading this project's "
                        "status are being told about a branch and a stage that may have moved "
                        "on — a stale status is worse than none, because it is still believed.",
                        "dkify mesh publish",
                    )
                )

            stale_peers = [
                p for p in enrolled_projects if p.name != project_name and _stale(p)
            ]
            if stale_peers:
                findings.append(
                    Finding(
                        "info",
                        "DK042",
                        f"{len(stale_peers)} peer status(es) in tag '{tag}' are stale",
                        ", ".join(f"{p.name} ({_age(p)}d)" for p in stale_peers[:8])
                        + (" …" if len(stale_peers) > 8 else "")
                        + f" — older than mesh.stale_days={m['stale_days']}. Not this "
                        "checkout's problem to fix, but it is the reason the mesh looks quiet.",
                        f"dkify mesh status --tag {tag}",
                    )
                )

            # DK043 — EXPIRED handoffs, which is the whole distinction. An open handoff nobody
            # answered six weeks ago still blocks whoever filed it, and it is indistinguishable
            # in `open/` from the one filed this morning. Expiry is derived at read time and
            # nothing is ever stamped or moved (see records.MeshHandoff.is_expired): the request stays
            # exactly where it is, it is only reported differently.
            expired = [
                h for h in open_handoffs if h.is_expired(m["handoff_expiry_days"], now)
            ]
            if expired:
                first = expired[0].id
                findings.append(
                    Finding(
                        "warn",
                        "DK043",
                        f"{len(expired)} open handoff(s) involving this project have expired",
                        "; ".join(h.label(now) for h in expired[:4])
                        + (" …" if len(expired) > 4 else ""),
                        f'dkify mesh close {first} --reason "…"   '
                        '# or: dkify mesh respond <handoff-id> -m "…"',
                    )
                )

        if m["read_only"]:
            # Information, not a problem. Read-only is a deliberate way station — land on a new
            # machine, read the mesh to orient, enroll when ready — and reporting a chosen state
            # as a fault is how people learn to ignore a diagnostic.
            findings.append(
                Finding(
                    "info",
                    "DK044",
                    "this project participates in the mesh read-only",
                    "mesh.read_only is set: peer status, handoffs and decisions are readable, "
                    "and every write (publish, handoff, respond, close, decision, the push half "
                    "of sync) is refused. Intended, if you meant it — nothing this project does "
                    "is visible to anyone else until it enrolls.",
                    "dkify mesh enroll   # when you are ready to publish",
                )
            )

    # DK056 — an enrollment made with Carbon (#372). Its binding has no DK-OS org slug, so
    # every run's fleet registration is skipped (and says so) until it is enrolled again.
    from dkify.enrollment import peek_binding

    binding = peek_binding(project_root)
    if binding and not binding.get("org_slug"):
        findings.append(
            Finding(
                "warn",
                "DK056",
                "this checkout was enrolled with Carbon, not DK-OS",
                "DK-OS superseded Carbon as the control plane. This enrollment has no DK-OS "
                "org slug, so fleet sessions are not registered for it and its run receipts "
                "stay pending. Enrolling again registers it with DK-OS.",
                f"dkify mesh init --mode on-http --tag {binding.get('tag') or 'dk'} && dkify mesh enroll",
            )
        )
    return findings
