"""The leak rule: content from a private marketplace source (any scope) never goes to an
outbound destination other than that same source.

Every outbound path asks `allowed(record_source, destination)` at SEND time, with the
record's provenance taken from the current rendered-from record (`classify`). A refusal
is a withheld record with a named reason (`withheld(...)`), reported once, counted as
handled, never silently dropped and never redacted into something that looks complete.
Unknown provenance fails closed.

`NETWORK_MODULES` inventories every module under src/dkify that can reach the network.
A test fails when a module imports a network library without being listed here, so a new
outbound path cannot appear without someone deciding whether the leak rule applies to it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: module -> (direction, what it reaches, whether the leak rule applies)
NETWORK_MODULES: dict[str, tuple[str, str, str]] = {
    "auth_login": ("outbound", "the configured OIDC issuer and DK API: authorization-code + PKCE "
                                "exchange, session org admission and API-key mint", "n/a: sends OAuth/control "
                                "fields and the chosen scopes only, never project content"),
    "gitsrc": ("inbound", "git fetch/ls-remote against configured marketplace sources, and a "
                          "marketplace repo's origin", "n/a: reads only; sends no project content"),
    "nudge": ("outbound", "the configured agent CLI or OpenRouter (DK-OS's egress instead when "
                          ".dk/runs/ops/egress.json exists, #581): the state packet (stage, next action, "
                          "failure excerpts, blockers)", "project content leaves the machine only in "
                          "[nudge] mode suggest/auto; via = claude|codex uses the user's own agent"),
    "feedback": ("outbound", "gh issue search/create/comment on [feedback] repo (dkify feedback send --yes)",
                 "only dkify's own incident fields (kind, command, version, frame, summary, count): never "
                 "project names, paths or content; nothing is sent without --yes"),
    "report": ("outbound", "gh issue search with an error signature (report issue --dedupe)",
               "sends a hash, never content; issue drafts are printed, never filed"),
    "routine_file": ("outbound", "gh api against the repository a dk-routine-* runs in: its marked issues; issue "
                                 "create/comment/update/reopen (every routine files through it)",
                     "writes only redacted findings to that same repository's tracker; --dry-run writes nothing"),
    "routine_prs": ("outbound", "gh: the repository's open PRs, their checks and rules; gh pr merge --auto and "
                                "update-branch on them", "sends PR numbers and head shas to that same repository only"),
    "routine_sweep": ("outbound", "git fetch/push --delete against the checkout's origin; gh api for the open PRs' heads",
                      "deletes only branches git proves the default branch contains; sends no content"),
    "routine_ci": ("inbound", "gh api: the default branch's workflow runs and jobs, its ruleset and its head's checks",
                   "n/a: reads only; files through routine_file"),
    "routine_hygiene": ("outbound", "git fetch/push of one routine/hygiene-* branch to the checkout's origin; gh: open "
                                    "PR heads and pr create", "pushes only the intent appendix repair to that same "
                                    "repository; sends no other content"),
    "routine_evals": ("outbound", "git fetch/push of one routine/evals-* branch to the checkout's origin; gh: open PR "
                                  "heads and pr create", "pushes only experiment state and reason edits to that same "
                                  "repository; the suite runner is the project's own command"),
    "routine_experiments": ("outbound", "git fetch/push of one routine/experiments-* branch to the checkout's origin; "
                                        "gh: open PR heads and pr create", "pushes only new experiment files to that "
                                        "same repository; sends no other content"),
    "routine_triage": ("inbound", "gh api: the default branch's workflow runs", "n/a: reads only; files through routine_file"),
    "api": ("outbound", "a DK API at DK_API_URL or ~/.config/dkify/api.json: repositories, profiles, intents (dkify api, onboard, intent offload)",
            "sends the intent body and the repository name the operator names, to that origin only; the bearer key is sent as a header and never logged"),
}
#: Imports that mean "this module can talk to the network" (urllib.parse is parsing only).
NETWORK_IMPORTS = ("socket", "ssl", "http", "http.client", "http.server", "urllib", "urllib.request",
                   "urllib3", "requests", "httpx", "aiohttp", "ftplib", "smtplib", "xmlrpc", "websockets")


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""


def allowed(record_source: object, destination: str) -> Verdict:
    """May a record whose provenance is `record_source` go to `destination`?

    `record_source` is `"core"`, an owner record from `.dk/.sync.json` "owners" (with
    kind, visibility, source), or None for unknown provenance (refused)."""
    from dkify import gitsrc

    if record_source == "core":
        return Verdict(True)
    if not isinstance(record_source, dict):
        return Verdict(False, "source unknown")
    kind = record_source.get("kind")
    if kind == "app":
        return Verdict(True)  # the repo's own harness: its content already lives with the repo
    visibility = record_source.get("visibility")
    if visibility == "public":
        return Verdict(True)
    if visibility != "private":
        return Verdict(False, "source unknown")
    source = record_source.get("source")
    scope = record_source.get("scope")
    why = f"{scope} scope" if scope else "private source"
    if not isinstance(source, str) or gitsrc.location_problem(destination) or gitsrc.location_problem(source):
        return Verdict(False, why)
    same = gitsrc.identity(gitsrc.fetch_url(destination)) == gitsrc.identity(gitsrc.fetch_url(source))
    return Verdict(True) if same else Verdict(False, why)


def classify(project: Path, *, command_id: str | None = None, rel: str | None = None) -> object:
    """The provenance of a record, decided now from the rendered-from record: "core", an
    owner record, or None (unknown, fails closed)."""
    from dkify import paths, render, validate

    sync = paths.json_doc(project / ".dk" / ".sync.json") or {}
    owners = sync.get("owners", {})
    if command_id is not None:
        if command_id in validate.core_names(project):
            return "core"
        for owner, rec in owners.items():
            if command_id in rec.get("commands", {}):
                return {**rec, "owner": owner}
        return None
    if rel is not None:
        parts = rel.split("/")
        if parts[:2] == [".dk", "plugins"] and len(parts) > 2:
            rec = owners.get(f"plugin:{parts[2]}")
            return {**rec, "owner": f"plugin:{parts[2]}"} if rec else None
        row = sync.get("files", {}).get(rel)
        if row is not None:
            owner = render.owner_of(row.get("source", ""))
            return "core" if owner == "core" else ({**owners[owner], "owner": owner} if owner in owners else None)
        return "core"  # a project file no plugin owns
    return None


def withheld(record_id: str, destination: str, record_source: object, verdict: Verdict) -> str:
    """The one refusal line: names the owner and the source kind, never content."""
    owner = record_source.get("owner", record_source.get("kind", "?")) if isinstance(record_source, dict) else "unowned"
    return f"withheld {record_id} from {destination}: {owner} ({verdict.reason})"
