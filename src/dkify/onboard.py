"""`dkify onboard`: register this repository with the DK API and print the delivery profile it declared.

The declaration is the repository's own `.dk/app.toml`, held to `dkav3.app.v1` by the same rules `dkify app check`
applies, in this process and offline: a repository whose declaration does not pass is refused here and nothing is sent.
Only a declaration that passes leaves the checkout, as the registration body `{fullName, installationId}` with an
`Idempotency-Key` of sha256(repository name + the file's bytes), so a re-run after a network failure replays the same
registration instead of creating a second one.

The profile itself is read by the server from the repository's default branch through its GitHub App; this command never
describes the repository. `POST /v1/repositories/:id/profile` re-reads the declaration after `.dk/app.toml` changes, and
the command prints it with the key referenced through `$DK_API_KEY`, never its value.

Tags: [IDMPT] [NOLOG] [TYPED]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from dkify import api, app, emit, paths

APP_TOML = ".dk/app.toml"
#: `owner/name`, as `dk.api.repository-create.v1` states it
FULL_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
#: a git remote reduced to what the API names: `git@github.com:owner/name.git`, `https://github.com/owner/name`
REMOTE = re.compile(
    r"^(?:[A-Za-z0-9_.-]+@[^:/]+:|(?:https?|ssh|git)://(?:[^@/]+@)?[^/]+/)"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<name>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
FINDINGS = ("rule", "pointer", "message")


class OnboardError(Exception):
    """Nothing was sent: no declaration, an unreadable schema, or nothing to name the repository with."""


def full_name(url: str) -> str | None:
    """`owner/name` from a git remote URL, or None when the URL names no repository this API accepts."""
    match = REMOTE.match(url.strip())
    return f"{match['owner']}/{match['name']}" if match else None


def repository(project: Path) -> str | None:
    """This checkout's `owner/name`, from `git remote get-url origin`."""
    url = (paths.git(project, "remote", "get-url", "origin") or "").strip()
    return full_name(url) if url else None


def declaration(project: Path) -> tuple[Path, bytes]:
    """The app declaration and its exact bytes: the bytes are what the idempotency key and the server see."""
    target = project / APP_TOML
    if not target.is_file():
        raise OnboardError(f"no {APP_TOML}: a repository declares how it is delivered there (dkav3.app.v1)")
    try:
        return target, target.read_bytes()
    except OSError as exc:
        raise OnboardError(f"cannot read {APP_TOML}: {exc.strerror or exc}") from None


def findings(project: Path, data: bytes) -> list[dict]:
    """What `dkify app check` reports for this checkout's declaration (`data`, so it is read once), structured: the same
    schema source and the same `app.check` (`app.cmd_check` is the command form of these lines), so the CLI and the
    server cannot disagree about validity."""
    committed = project / ".dk" / "platform" / app.SCHEMA_FILE
    source = committed if committed.is_file() else paths.PACKAGE_SHARE / "contracts" / app.SCHEMA_FILE
    try:
        raw = source.read_bytes()
        releases = app.release_index(project, None)
    except OSError as exc:
        raise OnboardError(f"cannot read the schema or the pin: {exc.strerror or exc}") from None
    if source != committed and hashlib.sha256(raw).hexdigest() != app.SCHEMA_SHA256:
        raise OnboardError(f"vendored {app.SCHEMA_FILE} is not sha256 {app.SCHEMA_SHA256[:12]}: reinstall dkify")
    return [dict(zip(FINDINGS, found)) for found in app.check(data, json.loads(raw), releases)]


def re_read(repository_id: str) -> str:
    """The command that re-reads the declaration. The key is a reference to the environment, never a value."""
    return (f'curl -fsS -X POST "$DK_API_URL/v1/repositories/{repository_id or ":id"}/profile" '
            '-H "Authorization: Bearer $DK_API_KEY" -H "X-DK-Org: $DK_ORG_ID" '
            '-H "Idempotency-Key: $(git rev-parse HEAD)"')


def register(client: api.ApiClient, repository_name: str, installation_id: int, data: bytes) -> dict:
    """POST the registration with the one idempotency key the repository and its declaration define."""
    key = hashlib.sha256(repository_name.encode("utf-8") + data).hexdigest()
    answer = client.post("/v1/repositories",
                         {"fullName": repository_name, "installationId": installation_id},
                         idempotency_key=key)
    return answer if isinstance(answer, dict) else {}


def profile_of(answer: dict) -> tuple[dict, dict]:
    """(repository row, profile) from the registration's answer; either may be empty."""
    row = answer.get("repository") if isinstance(answer.get("repository"), dict) else answer
    profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
    return row, profile


def report(repository_name: str, answer: dict) -> int:
    """Print what the API answered: the profile's environments and images, and the command that re-reads it."""
    row, profile = profile_of(answer)
    identifier = str(row.get("id") or "")
    environments = [str(name) for name in profile.get("environments") or []]
    images = profile.get("images") if isinstance(profile.get("images"), dict) else {}
    created = bool(answer.get("created", True))
    payload = {"repository": repository_name, "id": identifier, "created": created,
               "profile": profile or None, "re_read": re_read(identifier)}
    lines = [f"{repository_name} onboarded as {identifier or '(no id in the answer)'}"
             + ("" if created else " (it was already registered)")]
    if profile:
        lines.append(f"  environments: {', '.join(environments) or '(none)'}")
        lines.append(f"  images:       {', '.join(f'{name}={image}' for name, image in images.items()) or '(none)'}")
        lines.append(f"  declaration:  commit {str(profile.get('commitSha') or '?')[:12]}, "
                     f"sha256 {str(profile.get('sha256') or '?')[:12]}")
    else:
        lines.append("  no profile in this answer (the repository was already registered): read the stored one back "
                     "below")
    lines.append("re-read after .dk/app.toml changes:")
    lines.append(f"  {re_read(identifier)}")
    emit.result(payload, "\n".join(lines))
    return 0


def run(args: argparse.Namespace) -> int:
    """`dkify onboard [--repo owner/name] [--installation-id N] [--url URL]`: local check first, never after."""
    project = paths.find_project()
    if project is None:
        emit.event("error", "not a dkify project: run `dkify init` here first", log=False)
        return 2
    try:
        target, data = declaration(project)
        found = findings(project, data)
    except OnboardError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    if found:
        for item in found:
            emit.event("app.finding", f"{item['rule']:<24} {item['pointer'] or '(document)'}: {item['message']}",
                       rule=item["rule"], pointer=item["pointer"], message=item["message"], log=False)
        emit.event("error", f"{target.name}: {len(found)} finding(s); nothing was sent "
                            "(`dkify app check` shows the same ones)", log=False)
        return 1
    repository_name = args.repo or repository(project)
    if not repository_name or not FULL_NAME.fullmatch(repository_name):
        emit.event("error", "no repository to onboard: pass `--repo owner/name` "
                            f"(this checkout's origin names {repository_name or 'nothing'})", log=False)
        return 2
    if args.installation_id is None:
        emit.event("error", "no GitHub App installation id: pass `--installation-id N` "
                            "(the App's installation settings list it)", log=False)
        return 2
    try:
        answer = register(api.client(args.url), repository_name, args.installation_id, data)
    except api.ApiConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiUnreachable as exc:
        emit.event("error", str(exc), log=False)
        return 2
    except api.ApiError as exc:
        message = api.is_not_deployed(exc, "the repository onboarding routes") or exc.describe()
        emit.event("error", message, log=False)
        return 1
    return report(repository_name, answer)


def register_command(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser("onboard", help="register this repository with the DK API and print the delivery profile "
                                            "it declares (dkify app check runs first, offline)")
    parser.add_argument("--repo", metavar="OWNER/NAME", help="the repository (default: this checkout's `origin`)")
    parser.add_argument("--installation-id", type=int, metavar="N",
                        help="the GitHub App installation id for that repository")
    parser.add_argument("--url", metavar="URL",
                        help="the API base URL for this run (default: DK_API_URL, else the stored credential)")
    parser.set_defaults(fn=run)
