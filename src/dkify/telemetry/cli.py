"""`dkify telemetry` — the local face of run telemetry.

`preview` is the pre-consent surface: the exact outbound payload for a run,
rendered offline from the local ledger, before anything has been enabled
(FR-008, SC-006). `enable` is the consent surface: it refuses while no org id
is set, renders the exact payload a real local run would produce, requires the
org id typed back as confirmation, and only then writes the three consent keys
into `.dk/config.yaml` (FR-011).

Both commands read ONLY the ledger and the consent keys. They never consult a
sink and never make a network call — a project with telemetry untouched
renders the same payload as one fully enabled, and `DK_TELEMETRY=0` governs
EGRESS, not inspection or consent, so the switch never hides the very payload a
user must see before deciding anything (FR-008). The payload is scrubbed
(`project.scrub_run`, total whitelist) and validated
(`validate.validate_payload`) before it is shown: the thing on screen is
exactly what would egress under consent, and an invalid projection is refused
rather than displayed as if it were the real thing (`[ZVAL]`).
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from dkify import auth
from dkify.config import update_config
from dkify.ledger import Ledger
from dkify.telemetry import consent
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


@telemetry_app.command("enable")
def enable(
    run_id: str | None = typer.Argument(
        None,
        help="The run to render (default: the most recent run in .dk/runs/).",
    ),
) -> None:
    """Turn telemetry on — consent is explicit and typed (US-7 / FR-011).

    Refuses while no org id is set: resolving the tenant is the whole point of
    consent, so nothing is ever attributed to the wrong project by accident.
    Set it with `dkify auth login --org <org>` (or `DK_ORG_ID`).

    Renders the exact outbound payload for a REAL local run from .dk/runs/ —
    the latest by default — requires the org id typed back as confirmation, and
    only then writes the three consent keys (`telemetry.enabled`,
    `telemetry.org_id`, and the per-sink `enabled` for the events sink) into
    .dk/config.yaml. `telemetry.otlp.enabled` stays `false`: the OTLP tenancy
    partition (dk-alchemy#1597) is still open, so doctor keeps explaining it
    rather than this command silently flipping a sink that cannot ship (FR-013).

    This is consent, not egress: `DK_TELEMETRY=0` governs what is SENT, and does
    not hide the payload or the enable flow — the switch stops delivery, and the
    three-key gate reads `enabled: false` until the user consents here.
    """
    root = Path.cwd()
    dk_dir = root / _LEDGER_REL
    if not dk_dir.is_dir():
        console.print(
            "[red]No .dk directory here[/red] — enable writes this project's own "
            "consent into .dk/config.yaml."
        )
        raise typer.Exit(1)

    # 1. The tenant. Refuse while unset (FR-011) — nothing is ever attributed to
    #    the wrong org by accident. The org comes from the same store exporter
    #    egress will use (`~/.dk/credentials.json` / `DK_ORG_ID`), so consent
    #    and delivery can never name different tenants.
    credential = auth.load()
    org_id = (credential.org_id if credential else "").strip()
    if not org_id:
        console.print(
            "[red]No org id set.[/red] telemetry cannot be enabled until the "
            "tenant is known — run [cyan]dkify auth login --org <org>[/cyan] "
            "(or set DK_ORG_ID) and retry."
        )
        raise typer.Exit(1)

    # 2. A real local run to render (`.dk/runs/`). Explicit id wins; otherwise
    #    the most recent run is the honest demonstration of what would egress.
    ledger = Ledger(root)
    selected = run_id
    if selected is None:
        latest = ledger.latest()
        if latest is None:
            console.print(
                "[red]No run in the ledger to render.[/red] Run any dkify "
                "command first — enable demonstrates the exact payload a real "
                "local run would produce."
            )
            raise typer.Exit(1)
        selected = str(latest["run_id"])
    if not ledger.run_path(selected).exists():
        console.print(
            f"[red]No run '{selected}' in the ledger[/red] — expected "
            f"{ledger.run_path(selected).relative_to(root)}."
        )
        raise typer.Exit(1)

    record = ledger.load(selected)
    if record is None:
        console.print(
            f"[red]Run '{selected}' could not be read[/red] — "
            f"{ledger.run_path(selected).relative_to(root)} is not valid JSON."
        )
        raise typer.Exit(1)

    payload = scrub_run(record)
    violations = validate_payload(payload)
    if violations:
        console.print("[red]This run does not project to a valid outbound payload:[/red]")
        for violation in violations:
            console.print(f"  [red]- {violation}[/red]")
        raise typer.Exit(1)

    # 3. Show exactly what would egress if the user consents.
    console.print(
        f"Telemetry payload for run [cyan]{selected}[/cyan] "
        f"(would attribute to org [cyan]{org_id}[/cyan]):"
    )
    console.print_json(data=payload)

    # 4. Typed confirmation: the org id must be typed back exactly (FR-011).
    typed = typer.prompt(
        f"Type '{org_id}' to enable telemetry for this org ('no' to cancel)",
        default="",
        show_default=False,
    ).strip()
    if typed != org_id:
        console.print(
            "[yellow]Confirmation did not match — nothing was written.[/yellow]"
        )
        raise typer.Exit(1)

    # 5. Write the three consent keys, merge-not-clobber (the same rule as the
    #    `_ensure_telemetry_block` backfill). `enabled` + `org_id` + the events
    #    sink's `enabled`; OTLP is left off until dk-alchemy#1597 lands, so the
    #    consent gate still requires the sink a doctor can stand behind.
    block = consent.telemetry_config(root)
    block["enabled"] = True
    block["org_id"] = org_id
    block.setdefault("events", {})["enabled"] = True
    update_config(root, telemetry=block)
    console.print(
        f"[green]Telemetry enabled[/green] for org {org_id}. "
        "The events sink is consented; telemetry.otlp.enabled stays false while "
        "dk-alchemy#1597 is open (see `dkify doctor`)."
    )