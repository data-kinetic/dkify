"""`dkify health`: one report-only hygiene view for every repo.

Six sections, one JSON shape, no gate and no network: dependencies, dead code, architecture, docs,
cluster and contract. A finding never changes the exit code; promotion and the cycle read the report
and the policy decides thresholds later (intent 860).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

from dkify import emit, paths

SECTIONS = ("dependencies", "dead_code", "architecture", "docs", "cluster", "contract")
LOCKFILES = ("uv.lock", "poetry.lock", "Pipfile.lock", "pnpm-lock.yaml", "package-lock.json",
             "yarn.lock", "bun.lock", "bun.lockb", "go.sum", "Cargo.lock", "Gemfile.lock")
AUTOMATION = ("renovate.json", ".github/renovate.json", ".renovaterc", ".renovaterc.json",
              ".github/dependabot.yml", ".github/dependabot.yaml", "dependabot.yml")
DEAD_CONFIGS = (".vulture_whitelist.py", "vulture.toml", "knip.json", "knip.jsonc", ".knip.json",
                "ts-prune.json", "deadcode.toml")
ARCH_CONFIGS = (".importlinter", "importlinter.toml", "import-linter.toml",
                ".dependency-cruiser.js", ".dependency-cruiser.cjs", "archunit.properties",
                ".archunit")
APP_KEYS = ("schema", "name", "environments", "images", "kustomize", "verdict", "commands",
            "platform")
LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
STALE_DAYS = 90


def _finding(file: str, rule: str, fix: str, severity: str = "info") -> dict:
    return {"file": file, "rule": rule, "fix": fix, "severity": severity}


def _section(status: str, source: str, findings: list[dict]) -> dict:
    return {"status": status, "source": source, "findings": findings}


def _status(findings: list[dict]) -> str:
    return "findings" if findings else "pass"


def dependencies(root: Path, now: dt.date) -> dict:
    locks = [name for name in LOCKFILES if (root / name).is_file()]
    automation = [name for name in AUTOMATION if (root / name).is_file()]
    findings: list[dict] = []
    for name in locks:
        age = (now - dt.date.fromtimestamp((root / name).stat().st_mtime)).days
        if age > STALE_DAYS:
            findings.append(_finding(name, f"lockfile is {age} days old",
                                     "refresh the lockfile", "warn"))
    if not automation:
        findings.append(_finding(".", "no Renovate or Dependabot config",
                                 "add a grouped Renovate config and auto-merge on green"))
    source = ", ".join([*locks, *automation]) or "no lockfile or automation found"
    return _section("unavailable" if not locks else _status(findings), source, findings)


def dead_code(root: Path) -> dict:
    configs = [name for name in DEAD_CONFIGS if (root / name).is_file()]
    if not configs:
        finding = _finding(".", "no dead-code configuration",
                           "add vulture (Python) or knip (TypeScript), report-only at first")
        return _section("unavailable", "no tool configured", [finding])
    return _section("unavailable", ", ".join(configs),
                    [_finding(configs[0], "configured but not run by this report",
                              "run the tool in the daily lane and attach its output")])


def architecture(root: Path) -> dict:
    configs = [name for name in ARCH_CONFIGS if (root / name).is_file()]
    pyproject = root / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8", errors="ignore") if pyproject.is_file() else ""
    if "importlinter" in text:
        configs.append("pyproject.toml#tool.importlinter")
    if not configs:
        finding = _finding(".", "no architecture or import rule",
                           "add import-linter (Python) or dependency-cruiser (TypeScript)")
        return _section("unavailable", "no rule configured", [finding])
    return _section("unavailable", ", ".join(configs),
                    [_finding(configs[0], "configured but not run by this report",
                              "run the rule in the daily lane and attach its output")])


def docs(root: Path) -> dict:
    base = root / "docs"
    if not base.is_dir():
        return _section("unavailable", "no docs/ directory", [])
    findings: list[dict] = []
    checked = 0
    for page in sorted(base.rglob("*.md")):
        text = page.read_text(encoding="utf-8", errors="ignore")
        for target in LINK.findall(text):
            target = target.split("#", 1)[0].strip()
            if not target or "://" in target or target.startswith(("mailto:", "/")):
                continue
            checked += 1
            if not (page.parent / target).exists():
                rel = str(page.relative_to(root))
                findings.append(_finding(f"{rel}: {target}", "link target does not exist",
                                         "fix the path or remove the link", "warn"))
    return _section(_status(findings), f"{checked} local links checked", findings)


def _toml(path: Path) -> dict:
    try:
        import tomllib
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def cluster(root: Path) -> dict:
    app = _toml(root / ".dk" / "app.toml")
    overlays = root / "k8s" / "overlays"
    if not app and not overlays.is_dir():
        return _section("unavailable", "no app.toml or k8s overlays", [])
    findings: list[dict] = []
    envs = [env for env in app.get("environments", []) if isinstance(env, str)]
    for env in envs:
        if not (overlays / env).is_dir():
            findings.append(_finding(f"k8s/overlays/{env}", "declared environment has no overlay",
                                     "add the overlay or remove the environment", "warn"))
    return _section(_status(findings), f"{len(envs)} declared environments", findings)


def contract(root: Path) -> dict:
    path = root / ".dk" / "app.toml"
    if not path.is_file():
        return _section("unavailable", "no .dk/app.toml",
                        [_finding(".dk/app.toml", "no app contract",
                                  "run `dkify app check` after adding the file")])
    app = _toml(path)
    findings = [_finding(".dk/app.toml", f"missing key {key}",
                         "add the key the contract requires", "warn")
                for key in APP_KEYS if key not in app]
    return _section(_status(findings), ".dk/app.toml", findings)


def report(root: Path, only: list[str] | None = None, now: dt.date | None = None) -> dict:
    now = now or dt.date.today()
    selected = only or list(SECTIONS)
    built = {
        "dependencies": dependencies(root, now),
        "dead_code": dead_code(root),
        "architecture": architecture(root),
        "docs": docs(root),
        "cluster": cluster(root),
        "contract": contract(root),
    }
    return {"schema": "dk.health.v1", "repo": str(root), **{name: built[name] for name in selected}}


def scorecard(data: dict) -> str:
    lines = [f"health {data['repo']}", ""]
    for name in SECTIONS:
        section = data.get(name)
        if section is None:
            continue
        count = len(section["findings"])
        status = section["status"]
        lines.append(f"{name:14} {status:12} {count:2} finding(s)  ({section['source']})")
    return "\n".join(lines)


def cmd_health(args: argparse.Namespace) -> int:
    only = [name.strip() for name in args.only.split(",") if name.strip()] if args.only else None
    bad = [name for name in only or [] if name not in SECTIONS]
    if bad:
        print(f"health: unknown section(s): {', '.join(bad)} "
              f"(choose from {', '.join(SECTIONS)})", file=sys.stderr)
        return 2
    root = paths.find_project(Path.cwd()) or Path.cwd()
    data = report(root, only)
    human = scorecard(data) if args.scorecard else json.dumps(data, indent=1)
    emit.result(data, human)
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "health",
        help="report-only hygiene: dependencies, dead code, architecture, docs, cluster, contract",
    )
    p.add_argument("--only", help=f"comma-separated sections from {', '.join(SECTIONS)}")
    p.add_argument("--scorecard", action="store_true",
                   help="one row per section instead of the JSON body")
    p.set_defaults(fn=cmd_health)
