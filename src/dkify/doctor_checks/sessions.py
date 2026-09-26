"""Live machine session checks, separate from project findings. [NOLOG]"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dkify.doctor import Finding
from dkify.namespace import Registry as NamespaceRegistry, registry_path
from dkify import sessions as sessions_mod


@dataclass
class SessionCtx:
    registry: object | None
    fleet: list | None
    closed: set[str] | None
    reg: object | None = None
    live: list | None = None
    stop: bool = False


def registry_check(ctx: SessionCtx) -> list[Finding]:
    findings: list[Finding] = []
    try:
        reg = ctx.registry if ctx.registry is not None else NamespaceRegistry.load()
    except RuntimeError as exc:
        ctx.stop = True
        return [
            Finding(
                "warn",
                "DK050",
                "the namespace registry cannot be read",
                str(exc),
                f"fix or remove {registry_path()}",
            )
        ]
    live = ctx.fleet if ctx.fleet is not None else sessions_mod.live_sessions()
    ctx.reg, ctx.live = reg, live
    if not live:
        ctx.stop = True
        return findings
    if not reg.exists:
        findings.append(
            Finding(
                "info",
                "DK050",
                f"{len(live)} agent session(s) running with no namespace registry",
                "Session names cannot be reconciled against anything, so a name is only as "
                "good as the attention of whoever typed it. The registry is the closed "
                "vocabulary that holds a project token steady across its repos.",
                f"create {registry_path()} — see .dk/plans/"
                "2026-09-19-agent-naming-and-namespace-registry.md section 4.2",
            )
        )
        ctx.stop = True
    return findings


def names(ctx: SessionCtx) -> list[Finding]:
    findings: list[Finding] = []
    live = ctx.live or []
    reg = ctx.reg
    # ---- DK051 names the registry does not recognise ------------------------
    # Rule 8: address by name, reconcile by ref. The ref is what identifies the session in
    # the finding, because the name is the thing under suspicion.
    unregistered: list[str] = []
    for session in live:
        parsed = session.parsed
        if parsed is None:
            unregistered.append(
                f"[{session.ref}] {session.name!r} — not <org>/[<program>/]"
                "<project>/<focus>"
            )
            continue
        problems = parsed.violations()
        if problems:
            unregistered.append(f"[{session.ref}] {session.name} — {problems[0]}")
        elif not reg.knows(parsed.coordinates):
            unregistered.append(
                f"[{session.ref}] {session.name} — {parsed.coordinates.prefix} is not a "
                "registered project"
            )
    if unregistered:
        findings.append(
            Finding(
                "warn",
                "DK051",
                f"{len(unregistered)} live session name(s) the registry does not recognise",
                "; ".join(unregistered),
                "rename the session to a registered org/project, or add the project to "
                f"{registry_path()}",
            )
        )
    return findings


def worktrees(ctx: SessionCtx) -> list[Finding]:
    findings: list[Finding] = []
    live = ctx.live or []
    # ---- DK052 one session per working tree ---------------------------------
    # Plan 6.4's cap is per TREE, not per project: two sessions on `carbon-stack` were fine
    # once they held separate worktrees; one tree with two sessions was not. On 2026-09-19
    # that pair collided twice before negotiating worktrees between themselves.
    by_tree: dict[Path, list] = {}
    for session in live:
        tree = session.working_tree
        if tree is not None:
            by_tree.setdefault(tree, []).append(session)
    for tree, sharing in sorted(by_tree.items()):
        if len(sharing) > 1:
            who = ", ".join(f"[{s.ref}] {s.name}" for s in sharing)
            findings.append(
                Finding(
                    "warn",
                    "DK052",
                    f"{len(sharing)} live sessions share the working tree {tree}",
                    f"{who}. Two agents editing one tree collide over HEAD, the index and "
                    "the stash. The cap is one session per working tree, not per project — "
                    "several sessions on one project are fine once each holds its own tree.",
                    f"git -C {tree} worktree add ../{tree.name}-<agent> -b <branch> origin/main",
                )
            )
    return findings


def finished(ctx: SessionCtx) -> list[Finding]:
    findings: list[Finding] = []
    live = ctx.live or []
    closed = ctx.closed
    # ---- DK053 finished sessions still holding a roster slot ----------------
    # Plan 6.8, as amended: a background session stops itself, but an interactive one cannot
    # — the human owns the terminal — so it lingers.
    #
    # Keyed on `done` WITHOUT a following `close`. Those are two events precisely so this
    # check can exist: `done` is the session's own report that its criteria are met (6.8
    # tells it to report), and `close` is the SessionEnd hook observing that it really ended.
    # Keying on `close` instead would make this dead code — the lingering case is a human who
    # walked away, so SessionEnd never runs.
    #
    # Not a criticism of the session. It may simply mean the human widened the mandate after
    # the report, in which case the answer is a fresh `done` later, not a close now.
    done = closed if closed is not None else sessions_mod.finished_refs()
    lingering = [s for s in live if s.ref in done]
    if lingering:
        who = ", ".join(
            f"[{s.ref}] {s.name}" + (" (interactive)" if s.interactive else "")
            for s in lingering
        )
        findings.append(
            Finding(
                "warn",
                "DK053",
                f"{len(lingering)} session(s) reported done but are still on the roster",
                f"{who}. Each recorded `done` in the lineage ledger and has not ended. A "
                "finished session that stays alive is what makes a roster unreadable, and "
                "unrelated work arriving at one is a spawn, always. If the mandate genuinely "
                "widened, that is a widened focus and a later `done`, not a close.",
                "claude stop <id>   # or attach and close it if it still holds a worktree",
            )
        )
    return findings


SESSION_CHECKS = (registry_check, names, worktrees, finished)


def session_findings(
    registry=None, fleet: list | None = None, closed: set[str] | None = None
) -> list[Finding]:
    """Reconcile the live roster; these checks are not part of project collect()."""
    ctx = SessionCtx(registry, fleet, closed)
    findings: list[Finding] = []
    for check in SESSION_CHECKS:
        findings.extend(check(ctx))
        if ctx.stop:
            break
    return findings
