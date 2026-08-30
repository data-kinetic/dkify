"""Markdown report writing for the gtm runtime.

Small domain-specific formatting helpers (`money`, `pct`, `table`) plus a `write`
that lands a report in the pack's configured outputs dir. Path resolution comes
from the shared `dk_runtime` context (via `._ctx`), not a local config module.
"""
from __future__ import annotations

from pathlib import Path

from ._ctx import outputs_dir, repo_root


def money(x) -> str:
    if x is None or x == "":
        return "—"
    if not isinstance(x, (int, float)):
        return str(x)
    return f"${x:,.0f}"


def pct(x) -> str:
    return "—" if x is None else f"{x*100:.1f}%"


def write(practice: str, filename: str, content: str, latest: bool = True,
          latest_name: str = "latest.md") -> Path:
    """Write a dated report and (optionally) refresh a `latest` pointer. `latest_name` lets two
    report families share one practice dir without clobbering each other's latest (e.g. valuation
    vs round-options both under outputs/gtm/valuation/)."""
    d = outputs_dir(practice)
    path = d / filename
    path.write_text(content)
    if latest:
        (d / latest_name).write_text(content)
    return path


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(repo_root()))
    except ValueError:
        return str(path)


def table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)
