"""`dkify harness verify [NAME] [--json]` (spec 015 US-3, FR-023-FR-026). [NOHRN] [NOLOG]

Exit codes: 0 when every check passes or is n/a, 1 when any check fails, 2 when verify
cannot run (no `.dk/`, an unknown name, a corrupt or future manifest). It writes nothing.
"""
from __future__ import annotations

from pathlib import Path

import typer

from dkify.output import emit_json

harness_app = typer.Typer(help="Verify app harnesses (harness/<name>/harness.yaml).",
                          no_args_is_help=True)

_MARK = {"pass": "✓", "fail": "✗", "n/a": "-"}


def _print(report) -> None:
    title = f"{report.harness} (removed: harness.yaml is gone)" if report.vanished else report.harness
    typer.echo(title)
    for check in report.checks:
        head = f"  {_MARK[check.status]} {check.id} {check.label}"
        if check.status == "n/a":
            typer.echo(f"{head}: n/a ({check.note})")
        elif len(check.failures) == 1:
            typer.echo(f"{head}: {check.failures[0]}")
        elif check.failures:
            typer.echo(f"{head}: {len(check.failures)} failures")
            for failure in check.failures:
                typer.echo(f"      {failure}")
        else:
            typer.echo(head)
    typer.echo(f"{report.harness}: {len(report.failed)} of {len(report.checks)} checks failed")


@harness_app.command("verify")
def verify_command(
    name: str = typer.Argument(None, help="One harness (or removed app: owner); default all."),
    as_json: bool = typer.Option(False, "--json", help="Print one dk.harness-verify.v1 document."),
) -> None:
    """Prove a harness and its renders are coherent: schema, requires, renders, CLI, CI-skip."""
    from dkify.app_harness.verify import REPORT_SCHEMA, VerifyUsageError, verify

    try:
        reports = verify(Path.cwd(), name)
    except VerifyUsageError as exc:
        typer.echo(f"harness verify: {exc}", err=True)
        raise typer.Exit(2) from None
    if as_json:
        emit_json(data={"schema": REPORT_SCHEMA, "harnesses": [r.to_dict() for r in reports]})
    elif not reports:
        typer.echo("No harness under harness/ and no app: owner in the manifest.")
    else:
        for report in reports:
            _print(report)
    raise typer.Exit(1 if any(r.failed for r in reports) else 0)
