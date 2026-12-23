"""Read GitHub checks for declared tenants. This observation never authorizes a release."""

from __future__ import annotations

import argparse
import json
import re
from itertools import batched
from urllib.parse import quote

from dkify import config, emit, paths, proc, tenants


def read(endpoint: str) -> dict:
    code, stdout, _, timed_out = proc.run(
        ["gh", "api", "--hostname", "github.com", endpoint], cwd=None, timeout=120
    )
    if code or timed_out:
        raise OSError
    value = json.loads(stdout)
    if not isinstance(value, dict):
        raise TypeError
    return value


def complete(page: dict, field: str) -> list:
    items = page[field]
    if (
        not isinstance(items, list)
        or type(page["total_count"]) is not int
        or len(items) != page["total_count"]
    ):
        raise ValueError
    return items


def same_url(actual: object, expected: str) -> bool:
    # GitHub returns the canonical casing even for a lowercase repository input.
    return (
        isinstance(actual, str)
        and actual.isascii()
        and actual.lower() == expected.lower()
    )


def observe(row: tenants.Row) -> dict:
    """Resolve the ref once. Drop server data and CLI errors except validated identifiers."""
    result = {
        "tenant": row.id,
        "repo": row.repo,
        "sha": None,
        "passed": 0,
        "pending": 0,
        "attention": [],
        "problems": [],
    }
    declaration = row.declaration or {}
    ref = declaration.get("ref", "")
    if (
        declaration.get("repo") != row.repo
        or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", row.repo)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", ref)
        or any(part in {"", ".", ".."} for part in (row.repo + "/" + ref).split("/"))
    ):
        return {**result, "problems": ["invalid_binding"]}
    root = f"repos/{row.repo}"
    base = f"https://api.github.com/{root}"
    try:
        commit = read(f"{root}/commits/{quote(ref, safe='')}")
        sha = commit["sha"]
        if (
            not re.fullmatch("[0-9a-f]{40}", sha)
            or not same_url(commit["url"], f"{base}/commits/{sha}")
            or (re.fullmatch("[0-9a-fA-F]{40}", ref) and sha != ref.lower())
        ):
            raise ValueError
        result["sha"] = sha
        runs = complete(
            read(f"{root}/commits/{sha}/check-runs?per_page=100"), "check_runs"
        )
        status = read(f"{root}/commits/{sha}/status?per_page=100")
        if status["sha"] != sha or not same_url(status["commit_url"], commit["url"]):
            raise ValueError
        contexts = complete(status, "statuses")
        attention = []
        pending = 0
        seen = set()
        for job in runs:
            key = job["id"]
            if (
                type(key) is not int
                or key <= 0
                or key in seen
                or job["head_sha"] != sha
                or not same_url(job["url"], f"{base}/check-runs/{key}")
            ):
                raise ValueError
            seen.add(key)
            if job["status"] != "completed" or job["conclusion"] != "success":
                attention.append(key)
                pending += int(job["status"] != "completed")
        problems = []
        if not runs:
            problems.append("no_checks")
        if pending:
            problems.append("checks_pending")
        if len(attention) > pending:
            problems.append("checks_not_passing")
        if contexts and (
            status["state"] != "success"
            or any(item["state"] != "success" for item in contexts)
        ):
            problems.append("status_not_passing")
        if not contexts and status["state"] != "pending":
            raise ValueError
        return {
            **result,
            "passed": len(runs) - len(attention),
            "pending": pending,
            "attention": sorted(attention),
            "problems": problems,
        }
    except OSError:
        return {**result, "problems": ["unavailable"]}
    except (KeyError, TypeError, ValueError, RecursionError):
        return {**result, "problems": ["incomplete_or_mismatched"]}


def report(rows: list[tenants.Row]) -> dict:
    items = []
    for batch in batched(rows, 3):
        items.extend(proc.fan_out(observe, list(batch)))
    return {
        "schema": "dk.registry-checks.v1",
        "tenants": items,
        "ok": bool(items) and not any(item["problems"] for item in items),
    }


def run(args: argparse.Namespace) -> int:
    import yaml

    project = paths.find_project()
    try:
        if project is None:
            raise ValueError
        cfg, _ = config.load(project)
        rows, findings = tenants.rows(project, cfg)
        selected = [row for row in rows if args.only is None or args.only == row.id]
        if findings or not selected:
            raise ValueError
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        yaml.YAMLError,
        RecursionError,
    ):
        emit.event(
            "error",
            "Provide a valid registry and matching tenant for registry checks",
            log=False,
        )
        return 2
    data = report(selected)
    lines = [
        f"{item['repo']}  {item['sha'] or 'unknown'}  {item['passed']} passed  "
        f"{', '.join(item['problems']) or 'ok'}"
        + (
            "  check IDs " + ", ".join(map(str, item["attention"]))
            if item["attention"]
            else ""
        )
        for item in data["tenants"]
    ]
    emit.result(data, "\n".join(lines))
    return 0 if data["ok"] else 1
