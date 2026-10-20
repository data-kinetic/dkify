"""Black-box: the product model on the reduced example (`tests/fixtures/model-example/`) through the `dkify` binary, in a
throwaway git repository. Four of #711's Done-when bullets: cited code changed without its node fails `dkify check`;
two open branches citing one node are named; `model show` prints the spec that last changed each node; a generated
section edited by hand is reported."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import REPO, git

FIXTURE = REPO / "tests" / "fixtures" / "model-example"
TARGETS = {"config": "config", "scripts": "scripts", "src": "src", "tests": "tests", "ground": ".dk/ground"}
FEATURES = (("001-job-inventory", ("inventory", "job-a")), ("002-job-b-quiet-days", ("job-b",)))


def project(dk, make_repo) -> Path:
    """The fixture laid out as its README says, each finished feature committed on its own, the index rendered."""
    repo = make_repo("empty", "model")
    dk.init(repo, "claude")
    for top, target in TARGETS.items():
        shutil.copytree(FIXTURE / top, repo / target, dirs_exist_ok=True)
    shutil.copy(FIXTURE / "dk-config.toml", repo / ".dk" / "config.toml")
    dk.ok("sync", cwd=repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    sha = git(repo, "rev-parse", "--short", "HEAD").strip()
    for note in (repo / ".dk" / "ground").glob("*.md"):
        note.write_text(note.read_text().replace("@ 0000000", f"@ {sha}"))
    for spec, nodes in FEATURES:
        shutil.copytree(FIXTURE / "specs" / spec, repo / ".dk" / "specs" / spec)
        (repo / ".dk" / "model" / "jobs").mkdir(parents=True, exist_ok=True)
        for node in nodes:
            shutil.copy(FIXTURE / "model" / "jobs" / f"{node}.md", repo / ".dk" / "model" / "jobs" / f"{node}.md")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", spec)
    dk.ok("model", "render", cwd=repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "render the index")
    return repo


def leg(dk, repo: Path, name: str) -> dict:
    out = dk("--json", "check", cwd=repo).stdout
    legs = json.loads([line for line in out.splitlines() if line.startswith("{")][-1])["legs"]
    return next(entry for entry in legs if entry["leg"] == name)


def commit_on(repo: Path, branch: str, rel: str, text: str) -> None:
    git(repo, "switch", "-q", "main")
    git(repo, "switch", "-qc", branch)
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", f"change {rel}")


def test_a_clean_copy_passes_the_model_and_tags_legs(dk, make_repo) -> None:
    """SC-001, the control: the fixture as laid out passes both legs."""
    repo = project(dk, make_repo)
    assert leg(dk, repo, "model")["status"] == "PASS" and leg(dk, repo, "tags")["status"] == "PASS"


def test_code_changed_without_its_node_fails_the_check(dk, make_repo) -> None:
    """SC-001, Done-when 1: a commit to a cited file fails the model leg naming node and file; an uncited file passes."""
    repo = project(dk, make_repo)
    commit_on(repo, "003-uncited", "docs/notes.txt", "a note\n")
    assert leg(dk, repo, "model")["status"] == "PASS"
    commit_on(repo, "004-cited", "src/job_a.py", (repo / "src" / "job_a.py").read_text() + "# changed\n")
    failed = leg(dk, repo, "model")
    assert failed["status"] == "FAIL"
    assert any("jobs/job-a" in f and "src/job_a.py" in f for f in failed["failures"]), failed["failures"]


def test_a_hand_edited_inventory_fails_and_the_renderer_restores_it(dk, make_repo) -> None:
    """SC-004, Done-when 4: one changed cell fails the tags leg naming MODELGEN; the renderer and a commit pass it again."""
    repo = project(dk, make_repo)
    node = repo / ".dk" / "model" / "jobs" / "inventory.md"
    node.write_text(node.read_text().replace("| job-a | yes |", "| job-a | no |", 1))
    failed = leg(dk, repo, "tags")
    assert failed["status"] == "FAIL" and "MODELGEN" in json.dumps(failed)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "edit the inventory by hand")
    assert leg(dk, repo, "tags")["status"] == "FAIL"
    subprocess.run([sys.executable, "scripts/model/jobs.py"], cwd=repo, check=True)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "render the inventory")
    assert leg(dk, repo, "tags")["status"] == "PASS"


def test_a_config_change_never_rendered_fails(dk, make_repo) -> None:
    """SC-004: a committed change to config/jobs.json fails the model leg naming jobs/inventory, and the tags leg; rendering
    and committing pass both."""
    repo = project(dk, make_repo)
    config = (repo / "config" / "jobs.json").read_text()
    commit_on(repo, "003-config", "config/jobs.json", config.replace('"enabled": true', '"enabled": false', 1))
    model, tags = leg(dk, repo, "model"), leg(dk, repo, "tags")
    assert model["status"] == "FAIL" and any("jobs/inventory" in f and "config/jobs.json" in f for f in model["failures"])
    assert tags["status"] == "FAIL" and "MODELGEN" in json.dumps(tags)
    subprocess.run([sys.executable, "scripts/model/jobs.py"], cwd=repo, check=True)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "render the inventory")
    assert leg(dk, repo, "model")["status"] == "PASS" and leg(dk, repo, "tags")["status"] == "PASS"


def test_two_branches_citing_one_node_warn(dk, make_repo) -> None:
    """SC-002, Done-when 2: two feature branches whose specs cite jobs/job-b give one warning naming both; the leg passes."""
    repo = project(dk, make_repo)
    for feature in ("003-first", "004-second"):
        commit_on(repo, feature, f".dk/specs/{feature}/spec.md", f"# {feature}\n\nChanges [model: jobs/job-b].\n")
    git(repo, "switch", "-q", "003-first")
    found = leg(dk, repo, "model")
    assert found["status"] == "PASS" and len(found["warnings"]) == 1
    assert "jobs/job-b" in found["warnings"][0] and "003-first" in found["warnings"][0] and "004-second" in found["warnings"][0]


@pytest.mark.xfail(strict=True, raises=KeyError, reason="red until T020: v3.9's model show has no spec key")
def test_model_show_names_each_nodes_spec(dk, make_repo) -> None:
    """SC-003, Done-when 3: `model show jobs` names the feature folder that last changed each node."""
    repo = project(dk, make_repo)
    out = dk("--json", "model", "show", "jobs", cwd=repo).stdout
    nodes = json.loads([line for line in out.splitlines() if line.startswith("{")][-1])["nodes"]
    specs = {node["id"]: node["spec"] for node in nodes}
    assert specs["jobs/job-a"] == "001-job-inventory" and specs["jobs/job-b"] == "002-job-b-quiet-days"
