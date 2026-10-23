"""The reduced model fixture (`tests/fixtures/model-example/`) keeps the shape and the counts of a real scheduler config
and its hand-kept inventory, and nothing else of the repository it came from (742-product-model, #711)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "model-example"
NEUTRAL = re.compile(r"(job|channel|removed)-[a-z]")
FEATURE = re.compile(r"\d{3}-[a-z]+(-[a-z]+)*")
SRC_FILE = re.compile(r"job_[a-z]\.py")
# where each fixture path goes in a project (the README's layout table)
TARGETS = {"config": "config", "scripts": "scripts", "src": "src", "tests": "tests", "model": ".dk/model", "ground": ".dk/ground",
           "specs": ".dk/specs"}


def _layout(root: Path) -> set[str]:
    """The fixture paths the README's layout table lists, without the README itself."""
    table = (root / "README.md").read_text().split("## Layout", 1)[1].split("## How a test uses it", 1)[0]
    found = set()
    for row in re.findall(r"^\| (`[^|]+`) \|", table, flags=re.M):
        found |= set(re.findall(r"`([^`]+)`", row))
    return found


def _not_neutral(root: Path) -> list[str]:
    """Everything in the fixture that is not a neutral name, and every file outside the README's layout table."""
    out = []
    listed = _layout(root)
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        covered = rel in listed or any(rel.startswith(entry) for entry in listed if entry.endswith("/"))
        covered = covered or rel == "README.md" or any(rel.startswith(f"{entry}/") for entry in listed)
        if not covered:
            out.append(f"file outside the layout table: {rel}")
        if rel.startswith("src/") and not SRC_FILE.fullmatch(path.name):
            out.append(f"source file name: {rel}")
        if rel.startswith("specs/") and not FEATURE.fullmatch(rel.split("/")[1]):
            out.append(f"feature folder: {rel.split('/')[1]}")
        text = path.read_text()
        out += [f"commit id in {rel}: {sha}" for sha in re.findall(r"@ ([0-9a-f]{4,40})\b", text) if sha != "0000000"]
    jobs = json.loads((root / "config/jobs.json").read_text())
    names = [j["name"] for j in jobs["jobs"]] + jobs["removed"]
    channels = json.loads((root / "config/channels.json").read_text())["channels"]
    names += list(channels) + [c["name"].lstrip("#") for c in channels.values()]
    out += [f"name: {name}" for name in names if not NEUTRAL.fullmatch(name)]
    return out


def _lay_out(root: Path, dest: Path) -> Path:
    """The fixture copied into a project as the README's table says."""
    for top, target in TARGETS.items():
        shutil.copytree(root / top, dest / target, dirs_exist_ok=True)
    (dest / ".dk").mkdir(exist_ok=True)
    shutil.copy(root / "dk-config.toml", dest / ".dk" / "config.toml")
    return dest


def _run(cwd: Path, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True)


def test_the_fixture_names_are_neutral() -> None:
    """SC-005: no name of the repository behind the example is in the fixture."""
    assert _not_neutral(FIXTURE) == []


def test_the_fixture_names_check_catches_a_real_looking_name(tmp_path: Path) -> None:
    """SC-005, the planted violation: one job renamed to an ordinary word is named, so the check is not vacuous."""
    root = shutil.copytree(FIXTURE, tmp_path / "copy")
    config = root / "config/jobs.json"
    config.write_text(config.read_text().replace('"job-a"', '"reconcile"', 1))
    (root / "src/job_a.py").rename(root / "src/reconcile.py")
    found = _not_neutral(root)
    assert "name: reconcile" in found and "source file name: src/reconcile.py" in found
    assert any(line.startswith("file outside the layout table: src/reconcile.py") for line in found)


def test_the_fixture_keeps_the_example_counts() -> None:
    """SC-005: 22 jobs, 19 enabled, 6 removed; 20 cron and 2 interval (one jittered); 15 commands and 7 agent turns; reports 5
    post, 5 off, 12 off with a default target; 2 channels, every posting job on the same one; no person field."""
    config = json.loads((FIXTURE / "config/jobs.json").read_text())
    jobs = config["jobs"]
    assert len(jobs) == 22 and sum(j["enabled"] for j in jobs) == 19 and len(config["removed"]) == 6
    kinds = [j["schedule"]["kind"] for j in jobs]
    assert kinds.count("cron") == 20 and kinds.count("interval") == 2
    assert sum("jitter_s" in j["schedule"] for j in jobs) == 1
    runs = [j["run"]["kind"] for j in jobs]
    assert runs.count("command") == 15 and runs.count("agent") == 7
    reports = [j["report"] for j in jobs]
    assert sum(r["mode"] == "post" for r in reports) == 5
    assert sum(r["mode"] == "off" and "default" not in r for r in reports) == 5
    assert sum(r["mode"] == "off" and "default" in r for r in reports) == 12
    assert len(json.loads((FIXTURE / "config/channels.json").read_text())["channels"]) == 2
    assert {r["channel"] for r in reports if r["mode"] == "post"} == {"channel-a"}
    assert not any(key in j for j in jobs for key in ("owner", "person", "author", "user"))


def test_the_fixture_renders_its_own_inventory(tmp_path: Path) -> None:
    """SC-005: laid out as the README says, the renderer's check passes, fails after a hand edit and passes again once rendered."""
    project = _lay_out(FIXTURE, tmp_path / "project")
    check = (sys.executable, "scripts/model/jobs.py", "--check")
    assert _run(project, *check).returncode == 0
    assert _run(project, "sh", "tests/jobs.sh").returncode == 0
    node = project / ".dk/model/jobs/inventory.md"
    node.write_text(node.read_text().replace("| job-a | yes |", "| job-a | no |", 1))
    failed = _run(project, *check)
    assert failed.returncode == 1 and "differs from config/jobs.json" in failed.stderr
    assert _run(project, sys.executable, "scripts/model/jobs.py").returncode == 0
    assert _run(project, *check).returncode == 0
