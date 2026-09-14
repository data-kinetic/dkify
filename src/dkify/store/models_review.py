"""Catalog discovery, explicitly separate from measured benchmarks. [NOLOG]"""

from __future__ import annotations

import json
import os
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path

from dkify.store.db import db_path, dumps, open_store, utc_now_iso


OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"


def fetch_openrouter_ids(api_key: str | None) -> list[str]:
    if not api_key:
        return []
    req = urllib.request.Request(
        OPENROUTER_MODELS,
        headers={
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://datakinetic.com",
            "X-Title": "dkify",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return []
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, list):
        return []
    return sorted({str(m.get("id")) for m in data if isinstance(m, dict) and m.get("id")})


def review_models(
    project_root: Path,
    *,
    dry_run: bool = True,
    budget_usd: float = 2.0,
    max_new_models: int = 3,
) -> dict:
    """Diff the catalog; --live persists discovery, never fabricated quality scores."""
    if max_new_models < 0 or budget_usd < 0:
        raise ValueError("model count and budget must be nonnegative")
    api_key = os.environ.get("OPENROUTER_API_KEY")
    ids = fetch_openrouter_ids(api_key)
    now = utc_now_iso()
    if dry_run:
        known = set()
        path = db_path(project_root)
        if path.exists():
            with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as con:
                known = {r[0] for r in con.execute("SELECT model_id FROM model_catalog WHERE provider='openrouter'")}
        new = [i for i in ids if i not in known]
        return {"new_ids": new[:max_new_models], "skipped": new[max_new_models:],
                "catalog_size": len(ids), "dry_run": True, "review_id": None,
                "budget_usd": budget_usd, "benchmark_status": "not_run"}
    with open_store(project_root) as con:
        known = {
            r["model_id"]
            for r in con.execute(
                "SELECT model_id FROM model_catalog WHERE provider = 'openrouter'"
            ).fetchall()
        }
        new_ids = [i for i in ids if i not in known]
        skipped = new_ids[max_new_models:]
        candidates = new_ids[:max_new_models]
        con.execute(
            """
            INSERT INTO model_reviews (started_at, ended_at, new_ids, skipped, budget_usd, dry_run)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                now,
                now,
                dumps(candidates),
                dumps(skipped),
                budget_usd,
                1 if dry_run else 0,
            ),
        )
        review_id = con.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        for model_id in ids:
            con.execute(
                """
                INSERT INTO model_catalog (provider, model_id, first_seen_at, last_seen_at)
                VALUES ('openrouter', ?, ?, ?)
                ON CONFLICT(provider, model_id) DO UPDATE SET last_seen_at = excluded.last_seen_at
                """,
                (model_id, now, now),
            )
    return {
        "new_ids": candidates,
        "skipped": skipped,
        "catalog_size": len(ids),
        "dry_run": dry_run,
        "review_id": review_id,
        "budget_usd": budget_usd,
        "benchmark_status": "not_run",
    }


def install_launchd(project_root: Path) -> Path:
    """Install a weekly launchd plist for `dkify models review` on this repo."""
    import shutil
    import sys

    home = Path.home()
    dest = home / "Library" / "LaunchAgents" / "com.datakinetic.dkify.models-review.plist"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dkify_bin = shutil.which("dkify") or sys.executable
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        "<dict>\n"
        "  <key>Label</key><string>com.datakinetic.dkify.models-review</string>\n"
        f"  <key>WorkingDirectory</key><string>{project_root}</string>\n"
        "  <key>ProgramArguments</key>\n"
        "  <array>\n"
        f"    <string>{dkify_bin}</string>\n"
        "    <string>models</string>\n"
        "    <string>review</string>\n"
        "    <string>--dry-run</string>\n"
        "  </array>\n"
        "  <key>StartCalendarInterval</key>\n"
        "  <dict>\n"
        "    <key>Weekday</key><integer>1</integer>\n"
        "    <key>Hour</key><integer>9</integer>\n"
        "    <key>Minute</key><integer>0</integer>\n"
        "  </dict>\n"
        "</dict>\n"
        "</plist>\n"
    )
    dest.write_text(body, encoding="utf-8")
    return dest
