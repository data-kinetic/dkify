"""`dkify telemetry` — the local face of run telemetry.

`preview` is the pre-consent surface: the exact outbound payload for a run,
rendered offline from the local ledger, before anything has been enabled
(FR-008, SC-006). `enable` is the consent surface: it refuses while no org id
is set, renders the exact payload a real local run would produce, requires the
org id typed back as confirmation, and only then writes the three consent keys
into `.dk/config.yaml` (FR-011).

`flush` is the delivery half of the export path (US-6 / FR-009): the same loop
the exporter spawns detached at command end (`dkify telemetry flush --quiet`),
run by hand — every due outbox item re-validated, delivered, journaled, or
retried on the backoff, honoring the current consent gate and kill switch.
`status` is a local readout — consent keys, outbox, sent journal — that never
egresses anything. `audit` is the determinism check (US-10 / SC-011): it
re-renders the payload for a run from the ledger record and the projection
alone and compares its sha256 to what `.dk/telemetry/sent.jsonl` recorded — an
alteration of either side flips the verdict, which is exactly the point of an
append-only journal.

The inspection commands (`preview`, `status`, `audit`) read ONLY the ledger,
the outbox and the consent keys. They never consult a sink and never make a
network call — a project with telemetry untouched renders the same payload as
one fully enabled, and `DK_TELEMETRY=0` governs EGRESS, not inspection or
consent, so the switch never hides the very payload a user must see before
deciding anything (FR-008). The payload is scrubbed (`project.scrub_run`,
total whitelist) and validated (`validate.validate_payload`) before it is
shown: the thing on screen is exactly what would egress under consent, and an
invalid projection is refused rather than displayed as if it were the real
thing (`[ZVAL]`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer
from rich.console import Console

from dkify import auth
from dkify.config import update_config
from dkify.ledger import Ledger
from dkify.telemetry import consent, journal
from dkify.telemetry.flush import flush as flush_outbox
from dkify.telemetry.outbox import Outbox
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

    try:
        payload = _preview_payload(root, record)
    except ValueError as exc:
        console.print(f"[red]This run does not project to a valid outbound payload: {exc}[/red]")
        raise typer.Exit(1)

    console.print_json(data=payload)


@telemetry_app.command("enable")
def enable(
    profile: str = typer.Option("default", "--profile", help="Credential profile to bind to this destination."),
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
    credential = auth.load(profile)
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

    try:
        payload = _preview_payload(root, record, org_id=org_id, profile=profile, endpoint=credential.api_base)
    except ValueError as exc:
        console.print(f"[red]This run does not project to a valid outbound payload: {exc}[/red]")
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
    block["profile"] = profile
    block.setdefault("events", {})["enabled"] = True
    block["events"]["endpoint"] = credential.api_base.rstrip("/")
    update_config(root, telemetry=block)
    console.print(
        f"[green]Telemetry enabled[/green] for org {org_id}. "
        "The events sink is consented; telemetry.otlp.enabled stays false while "
        "dk-alchemy#1597 is open (see `dkify doctor`)."
    )


# ---------- the delivery half (US-6 / FR-009) ---------------------------------


@telemetry_app.command("flush")
def flush_cmd(
    quiet: bool = typer.Option(
        False,
        "--quiet",
        help="Suppress the summary line — the exporter spawns the flush this way.",
    ),
) -> None:
    """Deliver every due outbox item now.

    This is the loop the exporter spawns detached at command end
    (`dkify telemetry flush --quiet`), run by hand: each due item is
    re-validated (`[ZVAL]`), POSTed to its sink, journaled on success
    (`[IMMUT]`), retried on the backoff (1m → 5m → 30m → 2h → 12h), and
    dead-lettered under `.dk/telemetry/outbox/dead/` when exhausted (FR-009).
    The CURRENT consent gate and `DK_TELEMETRY=0` are honored exactly as in
    the detached run, so a manual flush never delivers what consent withdrew
    (FR-011/12). Dead-letter lines still reach stderr in quiet mode — a
    dead-letter is an event a human may need to find, not chatter.
    """
    root = Path.cwd()
    dk_dir = root / _LEDGER_REL
    if not dk_dir.is_dir():
        console.print(
            "[red]No .dk directory here[/red] — flush delivers this project's "
            "own outbox (.dk/telemetry/outbox/)."
        )
        raise typer.Exit(1)

    result = flush_outbox(root, quiet=quiet)
    if not quiet:
        console.print(
            f"telemetry: flush complete — {result.delivered} delivered, "
            f"{result.dead_lettered} dead-lettered, {result.deferred} deferred, "
            f"{result.retried} retried ({result.total} due item(s) touched)."
        )


# ---------- the local readout (US-10 / FR-014) --------------------------------


@telemetry_app.command("status")
def status() -> None:
    """Show this project's telemetry state at a glance.

    Reads only local state — the consent keys in `.dk/config.yaml`, the outbox,
    and the sent journal. Nothing egresses and nothing is spawned: status is a
    readout, not a delivery (the flush command is the delivery half). `audit`
    is the deeper check; this is the version that tells you whether to run it.
    """
    root = Path.cwd()
    dk_dir = root / _LEDGER_REL
    if not dk_dir.is_dir():
        console.print(
            "[red]No .dk directory here[/red] — status reads this project's "
            "own .dk/config.yaml, outbox and sent journal."
        )
        raise typer.Exit(1)

    block = consent.telemetry_config(root)
    kill = consent.kill_switch_on()
    effective = consent.enabled(root)
    org_id = block.get("org_id") or "(unset)"

    console.print(f"Telemetry status for {root}:\n")

    # The consent gate: what the flush will honor right now (FR-011/12).
    console.print("Consent (.dk/config.yaml):")
    state = "[red]ON (DK_TELEMETRY=0)[/red]" if kill else "off"
    console.print(f"  kill switch     {state}")
    if effective:
        eff = "[green]on[/green]"
    elif kill:
        eff = "[red]off — DK_TELEMETRY=0[/red]"
    elif not block.get("enabled"):
        eff = "[yellow]off — telemetry.enabled is false (run `dkify telemetry enable`)[/yellow]"
    elif not block.get("org_id"):
        eff = "[yellow]off — org_id unset (run `dkify auth login --org <org>`)[/yellow]"
    else:
        eff = "[yellow]off — no sink is enabled[/yellow]"
    console.print(f"  effective       {eff}")
    console.print(f"  org id          {org_id}")

    # The sinks: their own consent key, plus the readiness note a doctor should
    # stand behind (FR-013 for otlp, FR-017 for events).
    console.print("Sinks:")
    otlp = (
        "[green]on[/green]" if consent.sink_enabled(block, "otlp") else "[yellow]off[/yellow]"
    )
    events = (
        "[green]on[/green]"
        if consent.sink_enabled(block, "events")
        else "[yellow]off[/yellow]"
    )
    console.print(
        f"  otlp            {otlp} — egress stays off until dk-alchemy#1597 (FR-013)"
    )
    console.print(
        f"  events          {events} — sealed until the harness-runs probe flips (FR-017)"
    )

    # The queue and the journal — the two local artifacts under .dk/telemetry/.
    outbox = Outbox(root)
    dead = 0
    if outbox.dead_dir.exists():
        dead = len(
            [p for p in outbox.dead_dir.glob("*.json") if not p.name.endswith(".meta.json")]
        )
    console.print("Queue (.dk/telemetry/outbox/):")
    console.print(f"  pending         {len(outbox.items())}")
    console.print(f"  dead-lettered   {dead}")

    entries = journal.read(root)
    console.print("Journal (.dk/telemetry/sent.jsonl):")
    console.print(f"  entries         {len(entries)}")
    if entries:
        last: dict[str, Any] = entries[-1]
        console.print(
            f"  last delivery   {last.get('ts', '?')}  {last.get('kind', '?')}  "
            f"http {last.get('http_status', '?')}"
        )


@telemetry_app.command("audit")
def audit(
    run_id: str = typer.Argument(
        ..., help="The run id, as recorded in .dk/runs/<run_id>/run.json."
    ),
) -> None:
    """Re-render what was sent for a run and compare it to sent.jsonl (SC-011).

    The determinism check behind `[IMMUT]` (US-10 / FR-014): the payload is
    re-rendered from the ledger record and the total-whitelist projection
    alone, and its sha256 must equal every `payload_sha256` the journal
    recorded for the run. A match prints the exact payload and exits 0; no
    recorded delivery or a mismatching line exits 1 — the journal or the
    record has been altered (or nothing was ever sent). Nothing egresses:
    audit is a local verification, like every inspection command.
    """
    root = Path.cwd()
    dk_dir = root / _LEDGER_REL
    if not dk_dir.is_dir():
        console.print(
            "[red]No .dk directory here[/red] — audit re-renders what this "
            "project's own sent journal (.dk/telemetry/sent.jsonl) recorded."
        )
        raise typer.Exit(1)

    # A missing or invalid ledger record is a refusal, not a verdict: with
    # nothing to re-render, the answer is "cannot audit", never "matches".
    try:
        verdict = journal.audit(root, run_id)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    rendered = verdict.rendered_sha[:12]
    if verdict.matches:
        console.print(
            f"[green]Audit OK[/green] — run {run_id} re-renders to the payload "
            f"sent.jsonl recorded (sha {rendered}…, {len(verdict.entries)} "
            f"delivery line{'s' if len(verdict.entries) != 1 else ''})."
        )
    elif not verdict.entries:
        console.print(
            f"[red]Audit MISMATCH[/red] — run {run_id} re-renders to sha "
            f"{rendered}…, but sent.jsonl has no delivery line for it. "
            "Nothing was recorded; audit certifies deliveries, not runs."
        )
    else:
        recorded = ", ".join(
            str(entry.get("payload_sha256", "?"))[:12] for entry in verdict.entries
        )
        console.print(
            f"[red]Audit MISMATCH[/red] — run {run_id} re-renders to sha "
            f"{rendered}…, but sent.jsonl recorded {recorded}. "
            "The journal or the ledger record has been altered."
        )

    # What the journal recorded, in append order, then the re-render itself —
    # the exact payload whose sha the journal certified (SC-011).
    for entry in verdict.entries:
        console.print(
            f"  {entry.get('ts', '?')}  {entry.get('kind', '?')}  "
            f"http {entry.get('http_status', '?')}  {entry.get('bytes', '?')} B  "
            f"sha {str(entry.get('payload_sha256', ''))[:12]}…"
        )
    console.print("Re-render (exactly what was sent):")
    console.print_json(data=verdict.payload)

    if not verdict.matches:
        raise typer.Exit(1)

@telemetry_app.command("verify-live")
def verify_live_cmd() -> None:
    """Run a new local integrity check and verify its dry-run record in Carbon."""
    from dkify.telemetry.verify_live import verify_live
    result = verify_live(Path.cwd())
    console.print_json(data=result.to_dict())
    if not result.verified:
        raise typer.Exit(1)


def _preview_payload(root: Path, record: dict, *, org_id: str | None = None,
                     profile: str | None = None, endpoint: str | None = None) -> dict:
    from dkify.run_sync import project_sync_run, envelope
    from dkify.telemetry.remote import repo_remote, remote_hash
    block = consent.telemetry_config(root)
    endpoint = str(endpoint or (block.get("events") or {}).get("endpoint") or "").rstrip("/")
    binding = f"{endpoint}|{org_id or block.get('org_id') or ''}|{profile or block.get('profile') or 'default'}"
    return envelope(project_sync_run(record, remote_hash=remote_hash(repo_remote(root) or "")), binding=binding)


@telemetry_app.command("disable")
def disable(sink: str | None = typer.Option(None, "--sink", help="events or otlp; omit to disable both.")) -> None:
    """Withdraw consent immediately; retain pending data for explicit later recovery."""
    if sink is not None and sink not in consent.SINKS:
        raise typer.BadParameter("sink must be events or otlp")
    root = Path.cwd()
    block = consent.telemetry_config(root)
    for name in (sink,) if sink else consent.SINKS:
        block.setdefault(name, {})["enabled"] = False
    if sink is None:
        block["enabled"] = False
    update_config(root, telemetry=block)
    console.print(f"Telemetry disabled for {sink or 'all sinks'}; pending deliveries retained.")
