"""Shared report rendering + writing.

Every cf.* report is template-driven: load a `.dk-cf/templates/*.md` file, fill its {{TOKEN}}
placeholders, and write the result under `outputs/<practice>/` (plus a refreshed `latest.md`).
Keeps the reconcile / validate / close / spend / runway outputs consistent over time.

Generic path/config plumbing comes from `_ctx` (over the shared `dk_runtime` base); only the
report-shape helpers below live here.
"""
from __future__ import annotations

from pathlib import Path

from ._ctx import cf_root, config, practice_dir, repo_root


def money(x: float | None) -> str:
    if x is None:
        return "—"
    return f"${x:,.2f}"


def _company() -> str:
    """A display name for report headers, from config (first legal name, else pack name)."""
    cfg = config()
    names = (cfg.get("company", {}) or {}).get("legal_names") or []
    if names:
        return str(names[0])
    return str(cfg.get("name", "Company"))


def render(template_name: str, mapping: dict[str, str]) -> str:
    """Load templates/<template_name> and replace each {{KEY}} with mapping[KEY].

    A `COMPANY` token is auto-injected from config so report headers are genericized;
    an explicit `COMPANY` in `mapping` still wins.
    """
    text = (cf_root() / "templates" / template_name).read_text()
    merged = {"COMPANY": _company(), **mapping}
    for key, val in merged.items():
        text = text.replace("{{" + key + "}}", str(val))
    return text


def write(practice: str, filename: str, content: str, latest: bool = True) -> Path:
    """Write outputs/<practice>/<filename> (idempotent) and refresh latest.md."""
    out_dir = practice_dir(practice)
    path = out_dir / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    if latest:
        (out_dir / "latest.md").write_text(content)
    return path


def write_period(practice: str, period: str, filename: str, content: str) -> Path:
    """Write outputs/<practice>/<period>/<filename> (for month-end / spend)."""
    out_dir = practice_dir(practice) / period
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / filename
    path.write_text(content)
    return path


def rel(path: Path) -> str:
    """Repo-root-relative path string for printing."""
    try:
        return str(path.relative_to(repo_root()))
    except ValueError:
        return str(path)
