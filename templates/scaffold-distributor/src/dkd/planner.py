"""LLM planner that assigns [model:alias] then workers execute.

Falls back to the heuristic allocator when OPENROUTER_API_KEY is missing.
Writes a dispatch_plan row into `.dk/dkify.sqlite` when that DB exists.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from dkd.allocator import Classification, allocate_feature, write_markers
from dkd.config import DistributorConfig
from dkd.tasks import parse_tasks_md


def plan_first(
    tasks_path: Path,
    config: DistributorConfig,
    *,
    feature: str,
    repo_root: Path,
    force: bool = False,
) -> tuple[list[Classification], str]:
    """Assign aliases. Returns (classifications, source) where source is planner|allocate."""
    planner = config.routes.planner
    key = os.environ.get("OPENROUTER_API_KEY")
    source = "allocate"
    if planner and key:
        try:
            classifications = _llm_assign(tasks_path, config, feature=feature, alias=planner)
            source = "planner"
        except Exception:  # noqa: BLE001 — planner must not block dispatch
            classifications, _ = allocate_feature(
                tasks_path, config, feature=feature, force=force, dry_run=True
            )
            source = "allocate"
    else:
        classifications, _ = allocate_feature(
            tasks_path, config, feature=feature, force=force, dry_run=True
        )
    write_markers(tasks_path, classifications, force=force)
    _record_plan(repo_root, feature=feature, planner_alias=planner, source=source,
                 classifications=classifications)
    return classifications, source


def _llm_assign(
    tasks_path: Path,
    config: DistributorConfig,
    *,
    feature: str,
    alias: str,
) -> list[Classification]:
    from dkd.providers import openrouter as openrouter_provider

    text = tasks_path.read_bytes().decode("utf-8")
    tasks = parse_tasks_md(text, feature=feature)
    aliases = list(config.registry.aliases())
    model = config.registry.get(alias)
    provider = config.registry.providers[model.provider]
    client = openrouter_provider.make_client(provider)
    payload = {
        "tasks": [
            {"task_id": t.task_id, "kind": t.kind, "description": t.description[:400]}
            for t in tasks
            if not t.done
        ],
        "aliases": aliases,
    }
    prompt = (
        "Assign each task to exactly one alias from the list. "
        "Return JSON {\"assignments\": [{\"task_id\": \"T001\", \"alias\": \"...\"}]}.\n"
        + json.dumps(payload)
    )
    resp = client.chat.completions.create(
        model=model.id,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    content = (resp.choices[0].message.content or "").strip()
    parsed = json.loads(_extract_json(content))
    by_id = {a["task_id"]: a["alias"] for a in parsed.get("assignments") or []
             if a.get("alias") in config.registry.aliases()}
    out: list[Classification] = []
    for t in tasks:
        proposed = by_id.get(t.task_id)
        if proposed is None:
            continue
        out.append(Classification(
            task_id=t.task_id,
            kind=t.kind,
            complexity="medium",
            risk="low",
            proposed_alias=proposed,
            reason=f"planner {alias}",
            would_modify=t.model_marker != proposed,
            existing_marker=t.model_marker,
        ))
    return out


def _extract_json(text: str) -> str:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("planner did not return JSON")
    return text[start : end + 1]


def _record_plan(
    repo_root: Path,
    *,
    feature: str,
    planner_alias: str | None,
    source: str,
    classifications: list[Classification],
) -> None:
    payload = {
        "feature": feature,
        "created_at": datetime.now(tz=UTC).isoformat(),
        "planner_alias": planner_alias,
        "source": source,
        "assignments": [
            {"task_id": c.task_id, "alias": c.proposed_alias, "reason": c.reason}
            for c in classifications
        ],
    }
    dest = repo_root / ".dk" / "telemetry" / "dispatch_plans"
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    (dest / f"{stamp}-{feature}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    db = repo_root / ".dk" / "dkify.sqlite"
    if not db.is_file():
        return
    con = sqlite3.connect(str(db))
    try:
        con.execute(
            """
            INSERT INTO dispatch_plans (feature, created_at, planner_alias, source, payload)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                feature,
                payload["created_at"],
                planner_alias,
                source,
                json.dumps(payload),
            ),
        )
        con.commit()
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()
