"""The constitution: principles C-01..C-10, each bound to a dictionary tag or a named gate (FR-023, FR-024).

Tiers, first found wins: repo .dk/memory/constitution.md, machine ~/.dk/constitution.md (`dkify setup` installs it when
missing and never overwrites it), packaged share/templates/constitution.md.

Impact Score 0-100: dimensions weighted prevention 40, detection 25, reliability 20, verification 15, renormalised over
those with local data; a dimension without data is null, never 0. Prevention is null today (a hook tag-gate block is
not recorded); detection is 100 when the principle's tag is active, else 0 (null for a gate); reliability is the
first-pass rate and verification the Jev agreement, both from `report review`. The DK-OS connection's
constitution.json ({principles: [{id, score}]}), when present, adds the fleet score. No network.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from dkify import emit, paths

SCHEMA = "dk.constitution.v1"
WEIGHTS = {"prevention": 40, "detection": 25, "reliability": 20, "verification": 15}
HEAD = re.compile(r"^### (C-\d\d)\s+[—-]+\s+(.+?)\s*$", re.M)
FIELD = re.compile(r"^\*\*(Tag|Gate|Scope)\*\*:\s*(.+?)\s*$", re.M)


def locate(project: Path | None) -> tuple[str, Path] | None:
    """(tier, file) of the constitution this project reads."""
    if project and (repo := project / ".dk" / "memory" / "constitution.md").is_file():
        return "repo", repo
    if (machine := paths.dk_home() / "constitution.md").is_file():
        return "machine", machine
    found = paths.resolve("templates/constitution.md", project)
    return ("packaged", found[1]) if found else None


def parse(text: str) -> tuple[str | None, list[dict]]:
    """(version, [{id, title, binding, kind, tags, gate, scope}]) from a constitution file. A principle may bind
    several tags (`**Tag**: NOLOG, SECRT`) and name the gate beside them; with no tag it is a gate's."""
    version = re.search(r"^version:\s*(\S+)", text, re.M)
    parts, rows = HEAD.split(text), []
    for i in range(1, len(parts), 3):
        f = {k.lower(): v for k, v in FIELD.findall(parts[i + 2])}
        tags = [t.strip() for t in f.get("tag", "").split(",") if t.strip()]
        rows.append({"id": parts[i], "title": parts[i + 1], "binding": ", ".join(tags) or f.get("gate"),
                     "kind": "tag" if tags else "gate", "tags": tags, "gate": f.get("gate"), "scope": f.get("scope", "")})
    return (version.group(1) if version else None), rows


def _fleet(project: Path | None) -> dict[str, float]:
    from dkify import config

    try:
        doc = json.loads((config.ops_dir(project) / "constitution.json").read_text()) if project else {}
        return {p["id"]: p["score"] for p in doc.get("principles", []) if isinstance(p.get("score"), (int, float))}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {}


def score(dims: dict[str, float | None]) -> float | None:
    have = {k: v for k, v in dims.items() if v is not None}
    return round(sum(WEIGHTS[k] * v for k, v in have.items()) / sum(WEIGHTS[k] for k in have), 1) if have else None


def build(project: Path | None, scores: bool) -> dict | None:
    from dkify import config, report, tags

    where = locate(project)
    if where is None:
        return None
    version, rows = parse(where[1].read_text())
    active = set()
    if project:
        active = {t["id"] for t in tags.load(config.load(project)[0], strict=False)[0] if t["active"]}
    review = report.review(project) if scores and project else {}
    fleet = _fleet(project) if scores else {}
    for row in rows:
        row["active"] = all(t in active for t in row["tags"]) if row["tags"] else None
        if scores:
            first, agree = review.get("first_pass_rate"), (review.get("jev") or {}).get("agreement")
            row["dimensions"] = {"prevention": None, "detection": (100.0 if row["active"] else 0.0) if row["kind"] == "tag" else None,
                                 "reliability": first and round(first * 100, 1), "verification": agree and round(agree * 100, 1)}
            row["score"], row["fleet_score"] = score(row["dimensions"]), fleet.get(row["id"])
    return {"schema": SCHEMA, "version": version, "source": where[0], "path": str(where[1]), "principles": rows}


def _built(scores: bool) -> dict | None:
    data = build(paths.find_project(), scores)
    if data is None:
        emit.event("error", "no constitution found: run `dkify setup`", log=False)
    return data


def _num(v: object) -> str:
    return "no data" if v is None else f"{v:g}"


def cmd_show(args: argparse.Namespace) -> int:
    data = _built(args.scores)
    if data is None:
        return 2
    for p in data["principles"]:
        extra = f"  score {_num(p['score'])}  fleet {_num(p['fleet_score'])}" if args.scores else ""
        emit.say(f"{p['id']}  {p['kind']} {p['binding']:<10} {'active' if p['active'] else '-':<6} {p['title']}{extra}")
    emit.result(data, f"constitution v{data['version']} ({data['source']}): {len(data['principles'])} principles")
    return 0


def cmd_recommend(args: argparse.Namespace) -> int:
    data = _built(True)
    if data is None:
        return 2
    todo = sorted((p for p in data["principles"] if p["kind"] == "tag" and not p["active"]),
                  key=lambda p: (p["score"] is None, -(p["score"] or 0), p["id"]))
    for p in todo:
        emit.say(f"{p['id']}  score {_num(p['score'])}  {p['title']}  -> dkify constitution apply {p['id']}")
    emit.result({**data, "recommended": [dict(p, command=f"dkify constitution apply {p['id']}") for p in todo]},
                f"{len(todo)} principle(s) not yet enforced")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    from dkify import tags

    project, data = paths.find_project(), _built(False)
    if project is None or data is None:
        return 2 if data is None else (emit.event("error", paths.no_project(), log=False) or 2)
    row = next((p for p in data["principles"] if p["id"] == args.id.upper()), None)
    catalog = tags.catalog()
    if row is None or not row["tags"] or any(t not in catalog for t in row["tags"]):
        why = "no such principle" if row is None else (f"{row['id']} is bound to {row['binding']}: nothing to apply"
              if not row["tags"] else f"{row['id']} names a tag this dkify does not ship: {row['binding']}")
        emit.event("error", why, log=False)
        return 2
    for tag in row["tags"]:
        if code := tags.write_tag(project, tag, dict(catalog[tag]), catalog[tag]["enforce"]):
            return code
    rows = tags.self_test(row["tags"])
    ok = bool(rows) and all(r["control_ok"] and r["violation_ok"] for r in rows)
    emit.result({"id": row["id"], "tags": row["tags"], "tag": row["tags"][0], "added": True, "self_test_ok": ok},
                f"{row['id']}: [{', '.join(row['tags'])}] added; self-test {'pass' if ok else 'FAIL'}")
    return 0 if ok else 1


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("constitution", help="the principles C-01..C-10, their Impact Scores, and the tags that enforce them")
    csub = p.add_subparsers(dest="constitution_action", metavar="<action>", required=True)
    s = csub.add_parser("show", help="print the principles from the repo, machine or packaged constitution")
    s.add_argument("--scores", action="store_true", help="compute each principle's 0-100 Impact Score from .dk/runs/ "
                   "(and the fleet score from the DK-OS connection's constitution.json when present)")
    s.set_defaults(fn=cmd_show)
    csub.add_parser("recommend", help="rank the principles whose tag is not active here, best score first"
                    ).set_defaults(fn=cmd_recommend)
    a = csub.add_parser("apply", help="add a principle's tag to .dk/config.toml and run that tag's self-test")
    a.add_argument("id", help="principle id, e.g. C-01")
    a.set_defaults(fn=cmd_apply)
