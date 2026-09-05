"""`dkify telemetry` — the local face of run telemetry.

`preview` is the pre-consent surface: the exact outbound payload for a run,
rendered offline from the local ledger, before anything has been enabled
(FR-008, SC-006). `enable`/`flush`/`status`/`audit` land with later tasks in
the same app — the registration pattern in `src/dkify/cli.py` is one line.

Preview reads ONLY the ledger. It does not consult `config.yaml`, consent keys,
or any sink — a project with telemetry untouched renders the same payload as
one fully enabled, and no network call is ever made on this path. The payload
is scrubbed (`project.scrub_run`, total whitelist) and validated
(`validate.validate_payload`) before it is shown: the thing on screen is
exactly what would egress under consent, and an invalid projection is refused
rather than displayed as if it were the real thing (`[ZVAL]`).
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from dkify.ledger import Ledger
from dkify.telemetry.project import scrub_run
from dkify.telemetry.validate import validate_payload

telemetry_app = typer.Typer(
    name="telemetry",
    help="Inspect and manage run telemetry.",
    no_args_is_help=True,
)
console = Console()

#: Where the command looks, relative to the working directory. The ledger is the
#: project's own record of what ran here — the one thing a run leaves behind.
_LEDGER_REL = ".dk"


@telemetry_app.command("preview")
def preview(
    run_id: str = typer.Argument(..., help="The run id, as recorded in .dk/runs/<run_id>/run.json."),
) -> None:
    """Render the exact outbound telemetry payload for a run, offline.

    Works before telemetry is enabled: scrubs the local run record and validates
    the result against the same contract the exporter enforces. Nothing egresses.
    """
    root = Path.cwd()
    dk_dir = root / _LEDGER_REL
    if not dk_dir.is_dir():
        console.print(
            "[red]No .dk directory here[/red] — preview renders a run from this "
            "project's own ledger (.dk/runs/<run_id>/run.json)."
        )
        raise typer.Exit(1)

    ledger = Ledger(root)
    if not ledger.run_path(run_id).exists():
        console.print(
            f"[red]No run '{run_id}' in the ledger[/red] — expected "
            f"{ledger.run_path(run_id).relative_to(root)}."
        )
        raise typer.Exit(1)

    record = ledger.load(run_id)
    if record is None:
        console.print(
            f"[red]Run '{run_id}' could not be read[/red] — "
            f"{ledger.run_path(run_id).relative_to(root)} is not valid JSON."
        )
        raise typer.Exit(1)

    payload = scrub_run(record)
    violations = validate_payload(payload)
    if violations:
        console.print("[red]This run does not project to a valid outbound payload:[/red]")
        for violation in violations:
            console.print(f"  [red]- {violation}[/red]")
        raise typer.Exit(1)

    console.print_json(data=payload)