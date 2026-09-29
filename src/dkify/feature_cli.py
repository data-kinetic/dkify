"""`dkify feature`: publish task sequences to Carbon, and judge stage closure. [NOLOG]

`publish`/`sync` send certified task sequences to the matching Carbon project.
`evidence`/`verify` are 030 Stage 2 (contracts/feature-cli.md): record a stage's
`**Closed by**:` line, and derive each stage's closure from its ✅ and that evidence.
"""
from pathlib import Path
import subprocess
import sys

import typer
from rich.markup import escape

from dkify import auth, task_sync
from dkify.credential_store import CredentialStoreError
from dkify.output import emit_json

feature_app = typer.Typer(help="Publish feature task sequences; record and verify stage evidence.",
                          no_args_is_help=True)
from dkify.output import console
from dkify import output


@feature_app.command("publish")
def publish(feature: str, repository: str = typer.Option(None, "--repository"),
            project: str = typer.Option(None, "--project"), org: str = typer.Option(None, "--org"),
            api_base: str = typer.Option(None, "--api-base"),
            profile: str = typer.Option(None, "--profile"),
            dry_run: bool = typer.Option(False, "--dry-run")) -> None:
    """Prepare once against the current publication, then deliver with a retained If-Match base."""
    from dkify.pipeline.refinement import RefinementRequired
    try:
        from dkify.enrollment import destination
        bound = destination(Path.cwd(), repository=repository, project=project, org=org, api_base=api_base, profile=profile)
        repository, project, org, api_base, profile = (bound[k] for k in ("repository_id", "project_id", "org_id", "api_base", "profile"))
        if not repository or not project:
            raise ValueError("Enroll with a project or supply --repository and --project")
        payload = task_sync.build_payload(Path.cwd(), feature=feature, repository_id=repository, project_id=project)
        if dry_run:
            emit_json(data=payload)
            return
        queued = task_sync.prepare(Path.cwd(), payload, profile=profile, org_id=org, api_base=api_base)
        report = task_sync.sync(Path.cwd(), profile=profile, org_id=org, api_base=api_base)
        emit_json(data={"publication_id": queued["id"], **report})
        if report["conflicted"]:
            console.print("Review the current remote publication and commit a new source revision before publishing again.")
            raise typer.Exit(1)
    except (CredentialStoreError, RefinementRequired, ValueError, subprocess.CalledProcessError) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)


@feature_app.command("sync")
def sync(org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base"),
         profile: str = typer.Option(None, "--profile")) -> None:
    """Replay prepared publications without changing their source or comparison base."""
    try:
        from dkify.enrollment import destination
        bound = destination(Path.cwd(), org=org, api_base=api_base, profile=profile)
        org, api_base, profile = (bound[k] for k in ("org_id", "api_base", "profile"))
        report = task_sync.sync(Path.cwd(), profile=profile, org_id=org, api_base=api_base)
    except (CredentialStoreError, ValueError) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    emit_json(data=report)
    if report["conflicted"]:
        raise typer.Exit(1)


# ── Stage closure from recorded evidence (030 Stage 2, contracts/feature-cli.md) ─────────

#: Closure → presentation. `verified` and `open` are not failures of any kind.
_CLOSURE_STYLE = {"verified": "green", "open": "dim", "claimed": "yellow",
                  "unverifiable": "red", "contradicted": "red"}
#: The closures `--strict` fails on (FR-023).
_STRICT_FAIL = ("claimed", "unverifiable", "contradicted")


def _resolve_feature(root: Path, feature: str | None, verb: str) -> tuple[str, Path]:
    """The feature this verb judges, and its directory. Exit 2 rather than judge a guess:
    `latest` and `none` resolutions ask for F, and an unknown F names what exists."""
    from dkify.mcp.tools import feature_context

    ctx = feature_context(root, feature)
    if ctx["source"] in ("requested", "branch", "only"):
        return ctx["feature"], root / ".dk" / "specs" / ctx["feature"]
    if ctx["source"] == "unknown":
        why = f"no spec directory named {feature!r} under .dk/specs"
    elif ctx["source"] == "latest":
        why = "no feature branch and more than one spec directory — this would be a guess"
    else:
        why = "no spec directory under .dk/specs"
    known = ", ".join(ctx["available"]) or "none"
    output.error(f"{why}. Name the feature: dkify feature {verb} <F> (available: {known})",
                 console=console, soft_wrap=True)
    raise typer.Exit(2)


def _fetch_remedy(branch: str | None) -> str | None:
    """`git fetch origin <evidence-branch>`, the remedy an `unverifiable` stage prints;
    None outside a git repository (`branch` is None), where fetching cannot help."""
    if branch is None:
        return None
    return f"git fetch origin {branch.removeprefix('origin/')}"


@feature_app.command("verify")
def verify(feature: str = typer.Argument(None, help="Feature slug; defaults to the one the branch names."),
           strict: bool = typer.Option(False, "--strict",
                                       help="Exit 1 on any claimed, unverifiable or contradicted stage."),
           as_json: bool = typer.Option(False, "--json", help="Emit dk.stage-status.v2 on stdout."),
           branch: str = typer.Option(None, "--branch",
                                      help="Judge evidence against this ref (overrides "
                                           "stage_evidence.branch; default origin/HEAD, "
                                           "else main).")) -> None:
    """Derive every stage's closure from its ✅ mark and its `**Closed by**:` evidence."""
    from dkify.pipeline.stage import STAGE_STATUS, read_stage_status

    root = Path.cwd()
    name, feature_dir = _resolve_feature(root, feature, "verify")
    status = read_stage_status(feature_dir)
    if not status.exists or not status.stages:
        what = "no" if not status.exists else "no `## Stage N —` heading in"
        output.error(f"{what} {feature_dir / STAGE_STATUS} — run `/dk-stage` to write it",
                     console=console, soft_wrap=True)
        raise typer.Exit(2)

    doc = status.to_dict_v2(name, root, branch)
    failing = [s for s in doc["stages"] if s["closure"] in _STRICT_FAIL]
    remedy = _fetch_remedy(doc["default_branch"])

    def describe(s: dict) -> str:
        reason = s["closure_reason"]
        if s["closure"] == "unverifiable" and remedy:
            reason = f"{reason} ({remedy})" if reason else remedy
        return f"Stage {s['id']} — {s['title']}: {s['closure']}" + (f" [{reason}]" if reason else "")

    if as_json:
        # stdout carries the document and nothing else; the failures go to stderr.
        emit_json(data=doc)
        if strict:
            for s in failing:
                print(describe(s), file=sys.stderr)
    else:
        for s in doc["stages"]:
            style = _CLOSURE_STYLE.get(s["closure"], "white")
            console.print(f"[{style}]{escape(describe(s))}[/{style}]", highlight=False,
                          soft_wrap=True)
    if strict and failing:
        names = ", ".join(f"Stage {s['id']} ({s['closure']})" for s in failing)
        print(f"strict: {len(failing)} stage(s) not verified — {names}", file=sys.stderr)
        raise typer.Exit(1)


@feature_app.command("evidence")
def evidence(feature: str = typer.Argument(None, help="Feature slug; defaults to the one the branch names."),
             stage: int = typer.Option(..., "--stage", help="The stage the evidence closes."),
             pr: int = typer.Option(None, "--pr", help="A merged PR; its merge commit and CI via gh."),
             sha: str = typer.Option(None, "--sha", help="A commit (HEAD, short SHA or full)."),
             ci_url: str = typer.Option(None, "--ci-url", help="With --sha: the CI run, recorded as manual."),
             ci_conclusion: str = typer.Option(None, "--ci-conclusion",
                                               help="With --sha: the CI run's GitHub conclusion."),
             workflow: str = typer.Option(None, "--workflow",
                                          help="Take this workflow's run when several ran.")) -> None:
    """Record one `**Closed by**:` line under a stage of stage-status.md (FR-021)."""
    from dkify.pipeline.stage import STAGE_STATUS, read_stage_status, write_evidence
    from dkify.stage_evidence import EvidenceUnavailable, collect

    root = Path.cwd()
    _, feature_dir = _resolve_feature(root, feature, "evidence")
    path = feature_dir / STAGE_STATUS
    # The stage is checked before any source is asked: exit 1 must not cost a gh round-trip.
    if read_stage_status(feature_dir).stage(stage) is None:
        output.error(f"Stage {stage} is not in {path}"
                     + ("" if path.exists() else " (the file does not exist — run `/dk-stage`)"),
                     console=console, soft_wrap=True)
        raise typer.Exit(1)
    try:
        ev = collect(root, pr=pr, sha=sha, ci_url=ci_url, ci_conclusion=ci_conclusion,
                     workflow=workflow)
        result, replaced = write_evidence(feature_dir, stage, ev)
    except EvidenceUnavailable as exc:
        output.error(exc, console=console, soft_wrap=True)
        raise typer.Exit(exc.exit_code)
    except LookupError as exc:  # the stage went away between the check and the write
        output.error(exc, console=console, soft_wrap=True)
        raise typer.Exit(1)
    except ValueError as exc:
        output.error(exc, console=console, soft_wrap=True)
        raise typer.Exit(2)
    for old in replaced:
        print(f"replaced: {old}", file=sys.stderr)
    if result == "unchanged":
        console.print("unchanged", highlight=False)
    else:
        console.print(f"{result}: Stage {stage} — {escape(ev.line())}", highlight=False,
                      soft_wrap=True)
