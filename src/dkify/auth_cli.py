"""`dkify auth` — log in to the hosted mesh and telemetry."""

from __future__ import annotations

from pathlib import Path

import os
from collections.abc import Mapping
from typing import Any

import typer
from rich.console import Console

from dkify import auth
from dkify.output import emit_json

auth_app = typer.Typer(help="Credentials for Carbon mesh/CI and Data Kinetic MCP. Local execution needs no login.", no_args_is_help=True)
console = Console()

ORG_ENV = "DK_ORG_ID"


def _resolve_org(
    explicit: str | None, profile: str, *, claims: Mapping[str, Any] | None = None
) -> str:
    """The organization id — without making someone type one the machine already knows.

    This used to be an unconditional `typer.prompt`, which made `dkify auth login` an
    interactive command that could not complete unattended, and left the browser flow
    blocking on a question AFTER the token exchange had already succeeded. Nothing was ever
    attempted before asking; the four rungs below are all new.

    In order, and the order is the argument:

      1. `--org`, because an explicit instruction outranks anything inferred.
      2. `DK_ORG_ID`, which `auth.load()` already honours for the env credential channel
         (`auth.py`) but which login never consulted — so CI could supply a token and not
         the org it belonged to.
      3. **What the last login settled on.** This is the rung that matters for a returning
         human: they answered this question once, and being asked again is the bug.
      4. An `org_id` claim from `/oauth/userinfo`. `user:org:read` has been in
         `DEFAULT_SCOPES` since the browser flow shipped and was never read; Clerk lists
         `org_id` in `claims_supported`, so ask for the grant AND use it.

    Only a genuinely new machine with no flag, no env and no claim reaches the prompt, and
    there it is a real question rather than a ritual.

    **Announced, not silent.** A value that arrives from rung 2, 3 or 4 is printed with the
    rung it came from. An org id silently inherited from a stale profile is exactly the kind
    of correct-looking wrong answer that sends someone reading their mesh config; naming the
    source costs one line and answers "why that one?" before it is asked.
    """
    for raw, where in (
        (explicit, "--org"),
        (os.environ.get(ORG_ENV), ORG_ENV),
        (auth.stored_org(profile), "a previous login"),
        ((claims or {}).get("org_id"), "your Clerk profile"),
    ):
        value = str(raw or "").strip()
        if not value:
            continue
        if where != "--org":
            console.print(f"  organization [cyan]{value}[/cyan] — from {where}")
        return value
    return str(typer.prompt("Organization id (org_...)")).strip()


@auth_app.command("login")
def cmd_login(
    org: str = typer.Option(
        None, "--org",
        help="Clerk organization id (org_...). Optional — resolved from DK_ORG_ID, your "
             "last login, or Clerk. Pass it to override.",
    ),
    api_base: str = typer.Option(auth.DEFAULT_API_BASE, "--api-base"),
    token: str = typer.Option(
        None, "--token",
        help="A Clerk API key. Implies --api-key. Omit to sign in through the browser.",
    ),
    api_key: bool = typer.Option(False, "--api-key", help="Paste an API key instead of signing in."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Print the URL; do not open it."),
    client_id: str = typer.Option(None, "--client-id", help="OAuth client id (or DKIFY_OAUTH_CLIENT_ID)."),
    issuer: str = typer.Option(None, "--issuer", help="OAuth issuer base URL."),
    port: int = typer.Option(None, "--port", help="Loopback port for the callback."),
    timeout: int = typer.Option(None, "--timeout", help="Seconds to wait for the callback."),
    profile: str = typer.Option("default", "--profile"),
) -> None:
    """Sign in for hosted services; local authoring and execution need no login.

    Browser OAuth (default) is required for Data Kinetic MCP. Use --api-key for
    Carbon mesh, Fleet and CI. Carbon org API keys do not work with the default
    MCP host's OAuth introspection. Use separate --profile values for these
    credentials so one login does not replace the other.
    """
    from dkify.credential_store import CredentialStoreError
    try:
        api_base = auth.normalize_api_base(api_base)
    except CredentialStoreError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    if token or api_key:
        _login_api_key(token, org, api_base, profile)
        return
    _login_browser(org, api_base, profile, client_id, issuer, port, timeout, no_browser)


def _login_api_key(token: str, org: str, api_base: str, profile: str) -> None:
    """The original flow, unchanged but for recording `source`.

    The token is prompted for rather than passed as an argument by default: an argument
    lands in shell history and in the process list, where anyone on the box can read it.
    """
    if not token:
        token = typer.prompt("API token", hide_input=True).strip()
    if not token:
        console.print("[red]No token given.[/red]")
        raise typer.Exit(1)
    org = _resolve_org(org, profile)

    credential = auth.Credential(org_id=org, token=token, api_base=api_base, source="api-key")

    # Verify before storing. A credential that is saved and then turns out not to work
    # sends the user looking at their mesh config instead of at their token.
    from dkify.mesh.backends.http import HttpBackend

    health = HttpBackend(api_base=api_base, org_id=org, token=token).health()
    if health != "ok":
        console.print(f"[red]That credential did not work:[/red] {health}")
        console.print("  Nothing was saved.")
        raise typer.Exit(1)

    path = auth.save(credential, profile)
    _saved(path, org, api_base)
    console.print("  Carbon API key saved. MCP requires browser login in a separate profile.\n")


def _login_browser(
    org: str, api_base: str, profile: str, client_id: str | None,
    issuer: str | None, port: int | None, timeout: int | None, no_browser: bool,
) -> None:
    import os
    import queue

    from dkify import oauth, oauth_listener

    resolved_client = client_id or os.environ.get("DKIFY_OAUTH_CLIENT_ID") or oauth.DEFAULT_CLIENT_ID
    resolved_issuer = issuer or os.environ.get("DKIFY_OAUTH_ISSUER") or oauth.DEFAULT_ISSUER
    resolved_port = port or oauth.DEFAULT_REDIRECT_PORT
    resolved_timeout = timeout or oauth_listener.DEFAULT_TIMEOUT_S

    if os.environ.get("DK_API_TOKEN"):
        # This footgun exists today and is silent: `load()` prefers the environment, so a
        # credential saved here would be masked the moment the command returns.
        console.print(
            "[yellow]DK_API_TOKEN is set — it beats the stored profile, so what you sign "
            "in as here will be ignored until you unset it.[/yellow]\n"
        )

    slot: queue.Queue = queue.Queue(maxsize=1)
    # Bind BEFORE opening a browser. A tab that opens and then fails against a dead port
    # is a far worse diagnostic than a refusal on the terminal.
    try:
        servers, bound = oauth_listener.bind_loopback(resolved_port, slot)
    except oauth_listener.ListenerError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    try:
        request = oauth.begin(resolved_client, bound, issuer=resolved_issuer)
        oauth_listener.serve(servers)
        console.print(f"  Sign in at:\n  [cyan]{request.authorize_url}[/cyan]\n")
        if not no_browser and not oauth_listener.open_browser(request.authorize_url):
            console.print("  [dim](could not open a browser — use the URL above)[/dim]\n")
        console.print(f"  [dim]waiting for the callback on localhost:{bound}…[/dim]")

        code = oauth_listener.wait_for_callback(slot, request.state, resolved_timeout)
        tokens = oauth.exchange_code(request, code)
    except (oauth.OAuthError, oauth_listener.ListenerError) as exc:
        console.print(f"\n[red]{exc}[/red]")
        console.print("  Nothing was saved.")
        raise typer.Exit(1)
    finally:
        oauth_listener.shutdown(servers)

    profile_info = oauth.fetch_userinfo(tokens.access_token, issuer=resolved_issuer)
    subject = str(profile_info.get("sub") or "")
    email = str(profile_info.get("email") or "")

    org = _resolve_org(org, profile, claims=profile_info)

    credential = auth.Credential(
        org_id=org, token=tokens.access_token, api_base=api_base,
        subject=subject, label=email, expires_at=tokens.expires_at, source="oauth",
    )
    path = auth.save_oauth(
        credential,
        auth.OAuthState(
            refresh_token=tokens.refresh_token, client_id=resolved_client,
            issuer=resolved_issuer, scopes=tokens.scopes,
        ),
        profile,
    )
    _saved(path, org, api_base, who=email or subject)

    # Saved BEFORE the health check, unlike the api-key path. Clerk just issued this
    # token, so it is provably valid; a non-ok health here is almost always an
    # org-scoping question, and throwing away a fresh token would force a second trip
    # through the browser to recover from something `auth status` could have explained.
    from dkify.mesh.backends.http import HttpBackend

    health = HttpBackend(api_base=api_base, org_id=org, token=tokens.access_token).health()
    if health != "ok":
        console.print(f"  [yellow]saved, but the hosted mesh said:[/yellow] {health}")
        console.print("  [dim]the credential is good; check the org id. dkify auth status[/dim]\n")


def _saved(path, org: str, api_base: str, who: str = "") -> None:
    storage = auth.storage_provenance()
    console.print(f"  [green]saved[/green] {storage['kind']}  [dim]{storage['reason']}[/dim]")
    if who:
        console.print(f"  signed in as {who}")
    console.print(f"  org: {org}   api: {api_base}\n")
    console.print("  Check access: dkify auth status --check (with the same --profile).")
    console.print("  MCP: dkify connect mcp --harness <client> --profile <profile>")
    console.print("  Carbon checkout: dkify mesh init --mode on-http, then dkify mesh enroll.")
    console.print("  Login does not enroll this checkout or upgrade its scaffold. See docs/user-guide/auth.md.\n")


@auth_app.command("status")
def cmd_status(profile: str = typer.Option("default", "--profile"),
               check: bool = typer.Option(False, "--check", help="Check authenticated API connectivity.")) -> None:
    """Who this machine is, and whether the credential still works. Never prints the token."""
    credential = auth.load(profile)
    if credential is None:
        console.print("[dim]Not logged in.[/dim]  dkify auth login")
        raise typer.Exit(1)

    for key, value in credential.redacted().items():
        console.print(f"  {key:12} {value}")
    if credential.expired:
        console.print("\n[yellow]This credential has expired.[/yellow]  dkify auth login")
        raise typer.Exit(1)
    if credential.expires_at is None:
        # Say so rather than letting a silent `expires_at: null` read as "not expired".
        # A browser sign-in now records a real expiry, so this line no longer applies to
        # every credential — only to an API key, for which RQ-1 (does Clerk issue org
        # keys with an expiry at all?) is still open. "No expiry recorded" is not the
        # same claim as "does not expire", and the difference is the whole of FR-003.
        console.print(
            "\n  [dim]no expiry recorded — this cannot tell you whether the token has "
            "lapsed; only the live check below can.[/dim]"
        )

    state = auth.oauth_state(profile)
    if state is not None:
        for key, value in state.redacted().items():
            console.print(f"  {key:12} {value}")

    if not check:
        return

    from dkify.mesh.backends.http import HttpBackend

    health = HttpBackend(
        api_base=credential.api_base, org_id=credential.org_id, token=credential.token
    ).health()
    colour = "green" if health == "ok" else "yellow"
    console.print(f"\n  [{colour}]{health}[/{colour}]\n")
    if health != "ok":
        raise typer.Exit(1)


@auth_app.command("logout")
def cmd_logout(
    profile: str = typer.Option("default", "--profile"),
    no_revoke: bool = typer.Option(False, "--no-revoke", help="Delete locally; tell nobody."),
) -> None:
    """Revoke at the issuer, then forget locally — and forget locally either way.

    THE REFRESH TOKEN IS REVOKED FIRST. It outlives the access token, so if only one call
    gets through it must be that one. platform-api's R-04a was exactly this bug in
    reverse: it deleted the access key and left the refresh key live for up to 24 hours.

    The local file is deleted whether or not the revoke succeeded. A logout that aborts
    because the network is down would mean an offline user cannot log out at all and
    keeps the token on disk — strictly worse than a server-side token they believe is
    gone, and they are told which happened.
    """
    from dkify import oauth

    # Read before deleting: you cannot revoke what you have already erased.
    credential = auth.load(profile)
    state = auth.oauth_state(profile)

    # Revoke grants while the Carbon bearer still works, before OAuth revocation.
    # Forget always purges remaining local tokens even when the broker is offline.
    from dkify.credential_broker import revoke_profile
    broker_report = revoke_profile(profile) if not no_revoke else {"revoked": 0, "unconfirmed": 0}
    revoked = None
    if state is not None and not no_revoke:
        client = state.client_id or oauth.DEFAULT_CLIENT_ID
        issuer = state.issuer or oauth.DEFAULT_ISSUER
        try:
            revoked = oauth.revoke(state.refresh_token, client, issuer=issuer)
            if credential is not None and credential.token:
                oauth.revoke(credential.token, client, issuer=issuer)
        except oauth.OAuthError:
            revoked = False

    removed = auth.forget(profile)
    if removed:
        console.print(f"  [green]removed[/green] profile {profile}")
    else:
        console.print(f"  [dim]no profile {profile} to remove[/dim]")

    if broker_report["revoked"]:
        console.print(f"  revoked {broker_report['revoked']} GitHub grant(s)")
    if broker_report["unconfirmed"]:
        console.print(f"  {broker_report['unconfirmed']} GitHub grant revocation(s) unconfirmed; local tokens removed, expiry evidence retained")
    if revoked is True:
        console.print("  [green]revoked[/green] at the issuer")
    elif revoked is False:
        console.print(
            "  [yellow]could not reach the issuer[/yellow] — the local credential is "
            "gone, but the token may stay live until it expires."
        )
        console.print("  [dim]Revoke it in the Clerk dashboard if that matters.[/dim]")
    elif state is not None and no_revoke:
        console.print("  [dim]--no-revoke: the issuer was not told[/dim]")


# ──────────────────────────────────────────────────────────────── emitting a token

GLADYS_URL = "https://gladys.datakinetic.com/mcp"


@auth_app.command("token")
def cmd_token(
    profile: str = typer.Option("default", "--profile"),
    quiet: bool = typer.Option(
        False, "--quiet", "-q", help="Print nothing but the token, even on failure."
    ),
) -> None:
    """Print the bearer token, and nothing else, so it can be piped.

    THE ONE COMMAND HERE THAT DELIBERATELY EMITS A SECRET. Everything else in this module
    is built not to: `status` shows four characters, `_saved` shows a path. That is the
    right default, and it left people running
    `jq -r '.profiles.default.token' ~/.dk/credentials.json` — reaching past the tool into
    its storage, which is both undocumented and exactly the shape that breaks silently when
    the file format changes.

    So: one command, named for what it does, that writes the value to stdout and every
    other word to stderr. `$(dkify auth token)` therefore captures the token alone, and the
    value never lands in a terminal buffer or a shell history the way `echo $TOKEN` does.
    """
    credential = auth.active_credential(profile)
    if credential is None or not credential.token:
        if not quiet:
            console.print(
                "[red]No credential.[/red] Run [cyan]dkify auth login[/cyan].", style=None
            )
        raise typer.Exit(1)
    # stdout gets the token; typer's console writes elsewhere. Redirection is the contract.
    print(credential.token)  # dk:allow NOLOG stdout is the output; redirection is the contract


# ───────────────────────────────────────────────────────────── configuring a client


@auth_app.command("mcp")
def cmd_mcp(
    harness: str = typer.Argument(
        ..., help="claude-code, cursor, vscode, goose, windsurf, zed, cline, continue, "
                  "codex, claude-desktop, jetbrains"
    ),
    name: str = typer.Option("dkify", "--name", help="Server name in the client."),
    url: str = typer.Option(GLADYS_URL, "--url"),
    profile: str = typer.Option("default", "--profile"),
    write: bool = typer.Option(
        False, "--write", help="Write into the harness's config file instead of printing."
    ),
) -> None:
    """Emit the MCP config block for a named harness.

    The shapes differ in ways that fail SILENTLY: Windsurf wants `serverUrl` where the
    others want `url`, Codex wants `mcp_servers` in TOML, Zed calls them `context_servers`
    and launches a command. Every one of those mistakes makes the harness ignore the entry
    and show no error — the server is simply absent and nothing says why.

    Printing is the default. Writing edits a file this tool does not own, and a person who
    has not seen the block yet cannot check it.
    """
    from dkify import harnesses

    target = harnesses.resolve(harness)
    if target is None:
        console.print(f"[red]Unknown harness:[/red] {harness}")
        console.print(f"  known: {', '.join(sorted(harnesses.HARNESSES))}")
        raise typer.Exit(1)

    credential = auth.active_credential(profile)
    if credential is None or not credential.token:
        console.print("[red]No credential.[/red] Run [cyan]dkify auth login[/cyan] first.")
        raise typer.Exit(1)

    from urllib.parse import urlsplit
    if urlsplit(url).hostname == urlsplit(GLADYS_URL).hostname and credential.token.startswith("ak_"):
        console.print("[red]ORG API KEY[/red] — the default MCP host requires browser OAuth introspection.")
        console.print("Use dkify auth login --profile mcp, then repeat with --profile mcp.")
        raise typer.Exit(1)

    block = harnesses.render_config(target, name, url, credential.token, profile=profile)

    if not write:
        console.print(f"\n[bold]{target.label}[/bold]", highlight=False)
        if target.path is not None:
            console.print(f"  [dim]{target.path()}[/dim]")
        console.print()
        print(block)
        if target.note:
            console.print(f"\n  [yellow]note[/yellow] {target.note}\n")
        return

    if target.path is None:
        console.print(
            f"[yellow]{target.label} has no config file to write[/yellow] — it is "
            "configured by command. Run the block above."
        )
        raise typer.Exit(1)

    path = target.path()
    if path.exists():
        # Refusing is the whole point: these files hold OTHER servers, and a naive
        # overwrite would delete them. Merging JSON blind is worse — it silently
        # reformats a file someone hand-maintains.
        console.print(
            f"[yellow]{path} already exists.[/yellow] Not overwriting it.\n"
            "  Paste the block from `dkify auth mcp "
            f"{target.key}` into it yourself — it may hold other servers."
        )
        raise typer.Exit(1)
    path.parent.mkdir(parents=True, exist_ok=True)
    auth._write_secure(path, block if block.endswith("\n") else block + "\n")
    console.print(f"  [green]wrote[/green] {path}  [dim](mode 0600)[/dim]")
    if target.note:
        console.print(f"  [yellow]note[/yellow] {target.note}")


@auth_app.command("migrate")
def cmd_migrate(
    source: str = typer.Option("typescript-dk-cli", "--from"),
    source_file: Path = typer.Option(Path.home() / ".dk/config.yaml", "--source-file"),
    org: str = typer.Option(..., "--org", help="Verified Carbon organization ID; github_org is not a tenant ID."),
    profile: str = typer.Option("legacy-dk-cli", "--profile"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Preserve retired TypeScript dk-cli credentials and Doppler material in the common store."""
    from dkify.auth_migration import migrate_typescript
    from dkify.credential_store import CredentialStoreError
    if source != "typescript-dk-cli":
        raise typer.BadParameter("Use typescript-dk-cli here; Python projects use dkify migrate --from tumeke-tools")
    try:
        report = migrate_typescript(source_file, org_id=org, profile=profile, dry_run=dry_run)
    except CredentialStoreError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    emit_json(data=report)
    console.print("Legacy platform tokens remain bound to their original API. Use dkify auth login for a Carbon profile.")


from dkify.credential_broker_cli import github_app  # noqa: E402

auth_app.add_typer(github_app, name="github")
