"""Read two local registry CLI results for the digest. No network or release decisions.

Use fresh CLI results from a trusted collector with the same reviewed checkout. The result
timestamp measures report age. The health observer separately checked reconciliation age
at capture. Neither observation verifies the publisher, running image, service or soak.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from dkify import registry_health, routine

MAX_AGE = 900
MAX_BYTES = 1024 * 1024
SHA = re.compile("[0-9a-f]{40}")
HEALTH = {
    "missing",
    "transition",
    "spec_drift",
    "comparison_drift",
    "not_synced",
    "revision_mismatch",
    "not_healthy",
    "conditions",
    "operation_unsettled",
    "stale_or_future",
    "unknown_age",
}
UNAVAILABLE = {"invalid_binding", "unavailable", "incomplete_or_mismatched"}


def _read(folder: Path, name: str, now: float) -> dict:
    path = folder / f"{name}.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError
    data = json.loads(raw, object_pairs_hook=registry_health._unique)
    when = datetime.fromisoformat(data["ts"])
    if (
        data["event"] != "result"
        or data["schema"] != f"dk.{name}.v1"
        or when.tzinfo is None
        or not 0 <= now - when.timestamp() <= MAX_AGE
    ):
        raise ValueError
    data["ts"] = when.astimezone(UTC).isoformat(timespec="seconds")
    return data


def _index(rows: list, key: str, expected: dict) -> dict:
    if not isinstance(rows, list) or not expected or len(rows) != len(expected):
        raise ValueError
    indexed = {row[key]: row for row in rows}
    if indexed.keys() != expected.keys():
        raise ValueError
    return indexed


def _health(data: dict, inventory: dict, head: str | None) -> dict[str, str]:
    if (
        not SHA.fullmatch(head or "")
        or data["revision"] != head
        or type(data["max_age_s"]) is not int
        or not 0 < data["max_age_s"] <= MAX_AGE
        or type(data["unexpected"]) is not int
        or data["unexpected"] < 0
    ):
        raise ValueError
    rows = _index(data["applications"], "name", inventory)
    issues = {}
    for name, (spec, repo) in sorted(inventory.items()):
        row = rows[name]
        problems = row["problems"]
        if (
            row["project"] != spec["project"]
            or row["tenant_repo"] != repo
            or not isinstance(problems, list)
            or not set(problems) <= HEALTH
        ):
            raise ValueError
        if problems:
            issues[f"app-{name}"] = (
                f"Inspect Argo CD {name} at {head[:12]} ({', '.join(sorted(set(problems)))})"
            )
    if data["unexpected"]:
        issues["extra"] = (
            f"Review {data['unexpected']} unexpected Argo CD application(s)"
        )
    return issues


def _check_detail(row: dict) -> str:
    """Only output validated IDs, SHAs and bounded reasons. Reject inconsistent green rows."""
    passed, pending, ids = row["passed"], row["pending"], row["attention"]
    sha, problems = row["sha"], row["problems"]
    if (
        type(passed) is not int
        or not 0 <= passed <= 100
        or type(pending) is not int
        or not isinstance(ids, list)
        or not 0 <= pending <= len(ids)
        or passed + len(ids) > 100
        or len(set(ids)) != len(ids)
        or any(type(key) is not int or not 0 < key < 2**64 for key in ids)
        or not isinstance(problems, list)
        or (sha is not None and not SHA.fullmatch(sha))
    ):
        raise ValueError
    if len(problems) == 1 and problems[0] in UNAVAILABLE:
        return f"Refresh checks for {row['repo']} ({problems[0]})"
    expected = set()
    if not passed and not ids:
        expected.add("no_checks")
    if pending:
        expected.add("checks_pending")
    if len(ids) > pending:
        expected.add("checks_not_passing")
    if "status_not_passing" in problems:
        expected.add("status_not_passing")
    if not sha or set(problems) != expected:
        raise ValueError
    if not problems:
        return ""
    sample = f" check IDs {', '.join(map(str, sorted(ids)[:5]))}" if ids else ""
    return (
        f"Inspect {row['repo']} at {sha[:12]} ({', '.join(sorted(expected))}){sample}"
    )


def _checks(data: dict, inventory: dict) -> dict[str, str]:
    tenants = {
        app.removeprefix("tenant-"): repo
        for app, (_, repo) in inventory.items()
        if repo
    }
    rows = _index(data["tenants"], "tenant", tenants)
    issues = {}
    for tenant, repo in sorted(tenants.items()):
        row = rows[tenant]
        if row["repo"] != repo:
            raise ValueError
        if detail := _check_detail(row):
            issues[tenant] = detail
    return issues


def observe(run: routine.Run, project: Path, folder: Path, now: float) -> str:
    """Add read-only evidence to this run. Validate each source before recording any of its findings."""
    import yaml

    invalid = (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    )
    lines = ["Delivery observations (deployment unverified)"]
    try:
        inventory = registry_health.inventory(project)
    except (*invalid, yaml.YAMLError):
        inventory = {}
    for name in ("registry-health", "registry-checks"):
        try:
            data = _read(folder, name, now)
            issues = (
                _health(data, inventory, run.head_sha)
                if name == "registry-health"
                else _checks(data, inventory)
            )
            if type(data["ok"]) is not bool or data["ok"] == bool(issues):
                raise ValueError
        except invalid:
            status, detail = "unavailable", "missing, stale or inconsistent evidence"
            issues = {"snapshot": f"Check the hub inventory and refresh {name}.json"}
        else:
            status, detail = "ok", f"{len(issues)} hold(s) at {data['ts']}"
        run.sources.append({"name": name, "status": status, "detail": detail})
        lines.append(f"- {name}  {detail}")
        for key, title in issues.items():
            routine.append_finding(
                run, routine.cause_key(f"{name}-{key}"), "unknown", title, name, title
            )
            lines.append(f"  {title}")
    return "\n".join(lines)
