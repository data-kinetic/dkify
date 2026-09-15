"""`dkify connect` — signed out to a working MCP client, in one command.

The three steps were each possible and none of them was discoverable: sign in, find out
whether the server will actually talk to you, then get the right config shape into the
right file for whichever harness you use. People were doing the middle step by curl and the
last one by copying JSON out of a document, which is where the silent-failure mistakes come
from.

WHAT THIS REPORTS IS THE POINT, not what it configures. A client can connect perfectly and
still refuse every write, because Gladys's write posture is a deployment fact that has
nothing to do with your credential. "Connected" and "can do the thing you are about to try"
are different answers, and a command that gave the first while implying the second would be
worse than no command.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import typer
from rich.console import Console

from dkify import auth, harnesses

connect_app = typer.Typer(help="Connect this machine to a Data Kinetic service.", no_args_is_help=True)
console = Console()

GLADYS_BASE = "https://gladys.datakinetic.com"
TIMEOUT_S = 20


def _get_json(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:
            return json.loads(response.read().decode())
    except Exception:
        return None


def _initialize(base: str, token: str) -> tuple[int, str]:
    """One MCP `initialize`, which is the cheapest proof the whole chain works."""
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "dkify-connect", "version": "1"},
            },
        }
    ).encode()
    request = urllib.request.Request(
        f"{base}/mcp",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            return response.status, response.read(2000).decode(errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(500).decode(errors="replace")
    except Exception as exc:  # pragma: no cover - network shape varies
        return 0, f"{type(exc).__name__}: {exc}"


@connect_app.command("gladys", hidden=True)
@connect_app.command("mcp")
def cmd_gladys(
    harness: str = typer.Option(
        None, "--harness", help="Which client to configure. Detected if omitted."
    ),
    base: str = typer.Option(GLADYS_BASE, "--base"),
    profile: str = typer.Option("default", "--profile"),
    name: str = typer.Option("dkify", "--name"),
    write: bool = typer.Option(False, "--write", help="Write the config file for me."),
    show_token: bool = typer.Option(
        False, "--show-token",
        help="Print a config block containing the literal token. Off by default.",
    ),
) -> None:
    """Check Data Kinetic MCP access, then configure a client. Requires browser login."""
    console.print()

    # ── 1. a credential ──────────────────────────────────────────────────────
    credential = auth.active_credential(profile)
    if credential is None or not credential.token:
        console.print("  no credential — run [cyan]dkify auth login[/cyan] first\n")
        raise typer.Exit(1)
    # [NOLOG] Reject known-incompatible credentials before any network request.
    from urllib.parse import urlsplit
    if urlsplit(base).hostname == urlsplit(GLADYS_BASE).hostname and credential.token.startswith("ak_"):
        console.print("  [red]ORG API KEY[/red] — this MCP host requires browser OAuth introspection.")
        console.print(f"  Use a separate MCP profile: dkify auth login --profile mcp\n"
                      "  Then: dkify connect mcp --profile mcp\n"
                      "  Keep the Carbon API-key profile for mesh and CI.")
        raise typer.Exit(1)
    who = credential.label or credential.subject or "unknown"
    console.print(f"  [green]ok[/green]    signed in as {who}")

    # ── 2. the server, before spending a request on the token ────────────────
    ready = _get_json(f"{base}/readyz")
    if ready is None:
        console.print(f"  [red]FAIL[/red]  {base} is not answering")
        console.print("        Nothing below can work. Check the network.\n")
        raise typer.Exit(1)

    rule_data = ready.get("rule_data") or {}
    if ready.get("ready"):
        console.print(
            f"  [green]ok[/green]    Data Kinetic MCP ready  "
            f"[dim]rules={rule_data.get('rules_loaded')} "
            f"roster={rule_data.get('roster_loaded')}[/dim]"
        )
    else:
        console.print(f"  [red]FAIL[/red]  not ready: {ready.get('not_ready_because')}")

    # ── 3. the round trip ────────────────────────────────────────────────────
    status, body = _initialize(base, credential.token)
    if status == 200:
        console.print("  [green]ok[/green]    Data Kinetic MCP accepted this credential")
    elif status == 401:
        console.print("  [red]FAIL[/red]  401 — Data Kinetic MCP refused this credential")
        if credential.token.startswith("ak_"):
            # The trap worth naming: carbon accepts org API keys, gladys verifies by
            # OAuth introspection and an ak_ key introspects as active:false. So
            # `dkify auth status` says ok and this says no, and both are right.
            console.print(
                "        That is an ORG API KEY. Data Kinetic MCP verifies by OAuth introspection,\n"
                "        where an ak_ key reads as inactive. Run "
                "[cyan]dkify auth login[/cyan]\n        and complete the browser sign-in.\n"
            )
        else:
            console.print("        Run [cyan]dkify auth login[/cyan] to replace it.\n")
        raise typer.Exit(1)
    else:
        console.print(f"  [red]FAIL[/red]  unexpected {status}: {body[:160]}\n")
        raise typer.Exit(1)

    # ── 4. what you will and will not be able to do ──────────────────────────
    posture = ready.get("write_posture") or {}
    if posture.get("effective"):
        console.print("  [green]ok[/green]    writes are open")
    else:
        console.print(
            f"  [yellow]note[/yellow]  writes are OFF  "
            f"[dim]withheld_by={posture.get('withheld_by')}[/dim]"
        )
        console.print(
            "        Reads and dry_run=true work. A write returns a verdict naming\n"
            "        the posture — that is the design, not a fault."
        )

    # ── 5. the client ────────────────────────────────────────────────────────
    target = harnesses.resolve(harness) if harness else None
    if harness and target is None:
        console.print(f"\n  [red]unknown harness[/red] {harness}")
        console.print(f"  known: {', '.join(sorted(harnesses.HARNESSES))}\n")
        raise typer.Exit(1)

    if target is None:
        found = harnesses.detect()
        if len(found) == 1:
            target = found[0]
            console.print(f"  [green]ok[/green]    detected {target.label}")
        elif found:
            # Naming them beats picking one. Configuring the wrong client silently is
            # exactly the confusion this command exists to remove.
            console.print(
                f"\n  found several clients: "
                f"{', '.join(h.label for h in found)}"
            )
            console.print(
                f"  choose one:  [cyan]dkify connect mcp --harness "
                f"{found[0].key}[/cyan]\n"
            )
            return
        else:
            console.print("\n  no client detected.")
            console.print(
                f"  pick one:  [cyan]dkify auth mcp <harness>[/cyan]  "
                f"[dim]({', '.join(sorted(harnesses.HARNESSES))})[/dim]\n"
            )
            return

    block = harnesses.render_config(target, name, f"{base}/mcp", credential.token, profile=profile)
    console.print()

    # [NOLOG] applied where it actually bites. This command's output is what someone
    # pastes into a chat when it did not work, so a block carrying a live bearer token is
    # a credential one screenshot from being public. Two renderers avoid the problem
    # outright — a command line that calls `dkify auth token`, and VS Code's prompt — and
    # for the rest the token goes into a 0600 file rather than onto a terminal.
    if not (write or target.secretless or show_token):
        if target.path is not None:
            console.print(
                f"  [bold]{target.label}[/bold]  [dim]{target.path()}[/dim]\n"
                f"  This client needs the token IN its config file, so the block is not\n"
                f"  printed — terminal output gets pasted into chats.\n\n"
                f"    [cyan]dkify connect mcp --harness {target.key} --write[/cyan]"
                f"   write it (0600)\n"
                f"    [cyan]dkify connect mcp --harness {target.key} --show-token[/cyan]"
                f"   print it anyway\n"
            )
        else:
            console.print(
                f"  [bold]{target.label}[/bold] has no config file this tool can write.\n"
                f"    [cyan]dkify connect mcp --harness {target.key} --show-token[/cyan]"
                f"   print the block\n"
            )
        if target.note:
            console.print(f"  [yellow]note[/yellow] {target.note}\n")
        return

    if write and target.path is not None:
        path = target.path()
        if path.exists():
            console.print(
                f"  [yellow]{path} exists[/yellow] — not overwriting; it may hold other "
                "servers.\n  Merge a reviewed config block manually.\n"
            )
            if target.secretless or show_token:
                print(block)
            else:
                console.print("  Token-bearing block withheld; use --show-token only in a private terminal.")
            raise typer.Exit(1)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            auth._write_secure(path, block if block.endswith("\n") else block + "\n")
            console.print(f"  [green]wrote[/green] {path}  [dim](mode 0600)[/dim]")
    else:
        console.print(f"  [bold]{target.label}[/bold]", highlight=False)
        if target.path is not None:
            console.print(f"  [dim]{target.path()}[/dim]")
        console.print()
        print(block)

    if target.note:
        console.print(f"\n  [yellow]note[/yellow] {target.note}")
    console.print(
        f'\n  Then ask it: [italic]"use {name} to show the rules for DKOSPLAT"[/italic]\n'
    )
