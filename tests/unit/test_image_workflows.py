"""The image workflows' invariants (FR-008, FR-014, SC-007; contracts/workflows.md).

Each rule is a function over workflow text: the real file must have no problems, and a copy with one planted
violation must be caught by the rule meant for it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
IMAGE_WORKFLOWS = ["image.yml"]  # release-image.yml and tag-version.yml join in the rows that write them
USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)(.*)$")


def load(text: str) -> dict:
    data = yaml.safe_load(text)
    if True in data:  # YAML 1.1 reads the key `on` as a boolean
        data["on"] = data.pop(True)
    return data


def code_lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]


def pin_problems(text: str) -> list[str]:
    """Every `uses:` is owner/repo@<40-hex commit> with a `# vX.Y.Z` comment: no tag, no branch."""
    problems = []
    for ln in code_lines(text):
        m = USES.match(ln)
        if not m:
            continue
        ref, rest = m.groups()
        if not re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref):
            problems.append(f"{ref} is not pinned to a commit")
        elif not re.match(r"\s*#\s*v\d+(\.\d+)*", rest):
            problems.append(f"{ref} has no version comment")
    return problems


def common_problems(text: str, *, keeps_credentials: bool = False) -> list[str]:
    """Invariants for every image workflow. `keeps_credentials`: tag-version's push needs the checkout's token."""
    problems = pin_problems(text)
    data = load(text)
    for name, job in data["jobs"].items():
        if job.get("runs-on") != "ubuntu-latest":
            problems.append(f"job {name}: runs-on is not literally ubuntu-latest")
        if "timeout-minutes" not in job:
            problems.append(f"job {name}: no timeout-minutes")
        for step in job.get("steps", []):
            if "${{" in str(step.get("run", "")):
                problems.append(f"job {name}: a ${{{{ }}}} expression inside a run script (use env:)")
            if str(step.get("uses", "")).startswith("actions/checkout@") \
                    and step.get("with", {}).get("persist-credentials") is not False and not keeps_credentials:
                problems.append(f"job {name}: checkout keeps credentials")
    for m in re.finditer(r"secrets\.(\w+)", "\n".join(code_lines(text))):
        if m.group(1) != "GITHUB_TOKEN":
            problems.append(f"secrets.{m.group(1)} is not allowed")
    return problems


FORBIDDEN_IN_PR_CHECK = ["docker login", "login-action", "--push", "push-by-digest", "publish", "packages: write",
                         "id-token", "attestations", "contents: write"]


def image_problems(text: str) -> list[str]:
    problems = common_problems(text)
    data = load(text)
    triggers = data["on"]
    pr = triggers.get("pull_request")
    if "pull_request" not in triggers or pr:
        problems.append("pull_request must be unfiltered (no branches, paths or types)")
    push = triggers.get("push") or {}
    if set(triggers) != {"pull_request", "push"} or push != {"branches": ["main"]}:
        problems.append("triggers must be pull_request and push to main only")
    if data.get("permissions") != {"contents": "read"}:
        problems.append("workflow permissions must be exactly contents: read")
    if any("permissions" in job for job in data["jobs"].values()):
        problems.append("no job-level permissions")
    body = "\n".join(code_lines(text))
    for word in FORBIDDEN_IN_PR_CHECK:
        if word in body:
            problems.append(f"the PR check must never contain {word!r}")
    return problems


@pytest.fixture(scope="module")
def image_text() -> str:
    return (WORKFLOWS / "image.yml").read_text()


@pytest.mark.parametrize("name", IMAGE_WORKFLOWS)
def test_every_image_workflow_pins_its_actions_and_keeps_the_common_invariants(name: str) -> None:
    assert common_problems((WORKFLOWS / name).read_text()) == []


def test_the_image_workflow_has_no_problems(image_text: str) -> None:
    assert image_problems(image_text) == []
    data = load(image_text)
    assert data["name"] == "image" and list(data["jobs"]) == ["build"]


def swap(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


PINS = {
    "tag ref": lambda t: swap(t, "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1", "actions/checkout@v4"),
    "branch ref": lambda t: swap(t, "docker/setup-qemu-action@99012661954931238ded8c8b007157a8430204e1", "docker/setup-qemu-action@main"),
    "short sha": lambda t: swap(t, "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "actions/checkout@3d3c42e"),
    "no version comment": lambda t: swap(t, " # v4.4.0", ""),
}


@pytest.mark.parametrize("name", sorted(PINS))
def test_the_pin_rule_fails_on_a_plant(name: str, image_text: str) -> None:
    assert pin_problems(PINS[name](image_text)), name


PLANTS = {
    "path filter": (lambda t: swap(t, "  pull_request:\n", "  pull_request:\n    paths: ['src/**']\n"), "unfiltered"),
    "branch filter": (lambda t: swap(t, "  pull_request:\n", "  pull_request:\n    branches: [main]\n"), "unfiltered"),
    "extra trigger": (lambda t: swap(t, "  push:\n", "  workflow_dispatch:\n  push:\n"), "triggers must be"),
    "write permission": (lambda t: swap(t, "permissions:\n  contents: read", "permissions:\n  contents: write"), "exactly contents: read"),
    "job permissions": (lambda t: swap(t, "    timeout-minutes: 30\n", "    timeout-minutes: 30\n    permissions:\n      contents: read\n"), "job-level"),
    "registry login": (lambda t: swap(t, "      - name: Remove the builder", "      - run: docker login ghcr.io\n      - name: Remove the builder"), "docker login"),
    "push flag": (lambda t: swap(t, "--load dkify:ci-amd64", "--push-by-digest"), "push-by-digest"),
    "packages write": (lambda t: swap(t, "permissions:\n  contents: read", "permissions:\n  contents: read\n  packages: write"), "packages: write"),
    "oidc": (lambda t: swap(t, "permissions:\n  contents: read", "permissions:\n  contents: read\n  id-token: write"), "id-token"),
    "self-hosted runner": (lambda t: swap(t, "runs-on: ubuntu-latest", "runs-on: ${{ vars.CI_RUNNER }}"), "ubuntu-latest"),
    "no timeout": (lambda t: swap(t, "    timeout-minutes: 30\n", ""), "timeout-minutes"),
    "expression in a script": (lambda t: swap(t, 'run: python3 scripts/release_image.py cleanup', 'run: echo ${{ github.head_ref }}; python3 scripts/release_image.py cleanup'), "expression"),
    "a secret": (lambda t: swap(t, "      - name: Remove the builder", "      - env:\n          T: ${{ secrets.NPM_TOKEN }}\n        run: true\n      - name: Remove the builder"), "secrets.NPM_TOKEN"),
    "checkout keeps credentials": (lambda t: swap(t, "          persist-credentials: false\n", ""), "keeps credentials"),
}


@pytest.mark.parametrize("name", sorted(PLANTS))
def test_each_image_workflow_rule_fails_on_a_plant(name: str, image_text: str) -> None:
    mutate, expect = PLANTS[name]
    problems = image_problems(mutate(image_text))
    assert any(expect in p for p in problems), problems


def test_a_comment_that_mentions_a_forbidden_word_is_not_a_violation(image_text: str) -> None:
    assert image_problems("# publish id-token docker login\n" + image_text) == []
