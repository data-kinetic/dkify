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
IMAGE_WORKFLOWS = ["image.yml", "release-image.yml"]  # tag-version.yml has its own rules below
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


def common_problems(text: str, *, keeps_credentials: bool = False, hosted: bool = True) -> list[str]:
    """Invariants for every image workflow. `keeps_credentials`: tag-version's push needs the checkout's token."""
    problems = pin_problems(text)
    data = load(text)
    for name, job in data["jobs"].items():
        if hosted and job.get("runs-on") != "ubuntu-latest":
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


# ----------------------------------------------------------------------------------------- release-image

RELEASE_GRANTS = {"contents": "write", "packages": "write", "id-token": "write", "attestations": "write",
                  "artifact-metadata": "write"}


def step_text(step: dict) -> str:
    return str(step.get("run", "")) + " " + str(step.get("uses", ""))


def first(steps: list[dict], needle: str, start: int = 0) -> int:
    for i in range(start, len(steps)):
        if needle in step_text(steps[i]):
            return i
    return -1


def release_problems(text: str) -> list[str]:
    problems = common_problems(text)
    data = load(text)
    triggers = data["on"]
    if set(triggers) != {"push", "workflow_dispatch"} or triggers["push"] != {"tags": ["v*"]}:
        problems.append("triggers must be a v* tag push and workflow_dispatch only")
    if triggers.get("workflow_dispatch"):
        problems.append("workflow_dispatch takes no inputs: the ref is the tag")
    if data.get("permissions") != {"contents": "read"}:
        problems.append("workflow permissions must be exactly contents: read")
    conc = data.get("concurrency", {})
    if conc.get("group") != "release-image-${{ github.ref }}" or conc.get("cancel-in-progress") is not False:
        problems.append("concurrency must be one group per ref and never cancel a release")
    (job,) = data["jobs"].values()
    if job.get("permissions") != RELEASE_GRANTS:
        problems.append(f"job permissions must be exactly {sorted(RELEASE_GRANTS)}")
    steps = job["steps"]
    ctx = first(steps, "context --release")
    repro = first(steps, "verify-reproducible")
    smoke = first(steps, "release_image.py smoke")
    login = first(steps, "docker login")
    publish = first(steps, "release_image.py publish")
    pushed_smoke = first(steps, 'smoke --image "ghcr.io/data-kinetic/dkify@')
    release = first(steps, "github-release")
    if min(ctx, repro, smoke, login, publish, pushed_smoke, release) < 0:
        problems.append("a required step is missing")
    elif not ctx < repro < smoke < login < publish < pushed_smoke < release:
        problems.append("step order must be: context, reproduce, smoke, login, publish, smoke the pushed image, release")
    if steps[-1].get("if") != "always()" or "cleanup" not in step_text(steps[-1]):
        problems.append("the last step must be an always() cleanup")
    if publish >= 0:
        cmd = steps[publish]["run"]
        tags = re.findall(r"--tag\s+(\S+)", cmd)
        if tags != ['"$TAG"', '"$COMMIT"']:
            problems.append(f"publish may add only the tag and the commit, not {tags}")
        if "latest" in cmd:
            problems.append("publish must not mention latest")
    if login >= 0 and ("--password-stdin" not in steps[login]["run"] or "secrets.GITHUB_TOKEN" in steps[login]["run"]):
        problems.append("the registry token goes through env and --password-stdin")
    return problems


@pytest.fixture(scope="module")
def release_text() -> str:
    return (WORKFLOWS / "release-image.yml").read_text()


def test_the_release_workflow_has_no_problems(release_text: str) -> None:
    assert release_problems(release_text) == []
    data = load(release_text)
    assert data["name"] == "release-image" and list(data["jobs"]) == ["release"]


RELEASE_PLANTS = {
    "branch trigger": (lambda t: swap(t, '    tags: ["v*"]', '    tags: ["v*"]\n    branches: [main]'), "triggers must be"),
    "pull request trigger": (lambda t: swap(t, "  workflow_dispatch:\n", "  workflow_dispatch:\n  pull_request:\n"), "triggers must be"),
    "any tag": (lambda t: swap(t, '["v*"]', '["*"]'), "triggers must be"),
    "dispatch input": (lambda t: swap(t, "  workflow_dispatch:\n", "  workflow_dispatch:\n    inputs:\n      tag:\n        type: string\n"), "takes no inputs"),
    "cancel in progress": (lambda t: swap(t, "cancel-in-progress: false", "cancel-in-progress: true"), "concurrency"),
    "shared concurrency group": (lambda t: swap(t, "group: release-image-${{ github.ref }}", "group: release-image"), "concurrency"),
    "extra grant": (lambda t: swap(t, "      artifact-metadata: write", "      artifact-metadata: write\n      pull-requests: write"), "job permissions"),
    "missing grant": (lambda t: swap(t, "      attestations: write\n", ""), "job permissions"),
    "workflow write": (lambda t: swap(t, "permissions:\n  contents: read\n\nconcurrency", "permissions:\n  contents: write\n\nconcurrency"), "exactly contents: read"),
    "no release check": (lambda t: swap(t, "run: python3 scripts/release_image.py context --release", "run: python3 scripts/release_image.py context"), "required step"),
    "latest tag": (lambda t: swap(t, '--tag "$COMMIT" --builder', '--tag "$COMMIT" --tag latest --builder'), "only the tag and the commit"),
    "short tag": (lambda t: swap(t, '--tag "$COMMIT" --builder', '--tag "$COMMIT" --tag 3.9 --builder'), "only the tag and the commit"),
    "token on the command line": (lambda t: swap(t, "--password-stdin", "-p $TOKEN"), "password-stdin"),
    "no cleanup guard": (lambda t: swap(t, "        if: always()\n", ""), "cleanup"),
    "a secret": (lambda t: swap(t, "      - name: Remove the builder", "      - env:\n          T: ${{ secrets.NPM_TOKEN }}\n        run: true\n      - name: Remove the builder"), "secrets.NPM_TOKEN"),
}


@pytest.mark.parametrize("name", sorted(RELEASE_PLANTS))
def test_each_release_rule_fails_on_a_plant(name: str, release_text: str) -> None:
    mutate, expect = RELEASE_PLANTS[name]
    problems = release_problems(mutate(release_text))
    assert any(expect in p for p in problems), problems


def test_publishing_before_the_smoke_or_the_reproducibility_check_fails(release_text: str) -> None:
    data = load(release_text)
    steps = data["jobs"]["release"]["steps"]
    publish = next(i for i, st in enumerate(steps) if "release_image.py publish" in step_text(st))
    smoke = next(i for i, st in enumerate(steps) if "release_image.py smoke" in step_text(st))
    repro = next(i for i, st in enumerate(steps) if "verify-reproducible" in step_text(st))
    for a, b in ((publish, smoke), (publish, repro)):
        swapped = list(steps)
        swapped[a], swapped[b] = swapped[b], swapped[a]
        data["jobs"]["release"]["steps"] = swapped
        mutated = yaml.safe_dump(data, sort_keys=False)
        assert any("step order" in p for p in release_problems(mutated))


# ------------------------------------------------------------------------------------------- tag-version

def tag_version_problems(text: str) -> list[str]:
    problems = pin_problems(text)
    data = load(text)
    if data.get("permissions") != {"contents": "write", "actions": "write"}:
        problems.append("tag-version permissions must be exactly contents: write and actions: write")
    steps = data["jobs"]["tag"]["steps"]
    checkout = steps[0]
    if str(checkout.get("uses", "")).split("@")[0] != "actions/checkout" or checkout.get("with", {}).get("persist-credentials") is False:
        problems.append("the tag push needs the checkout's credentials")
    tag = next((st for st in steps if st.get("id") == "tag"), None)
    if tag is None:
        return problems + ["the tag step needs id: tag"]
    run = tag["run"]
    if "created=false" not in run or run.index("created=false") > run.index("exit 0"):
        problems.append("the already-tagged path must write created=false")
    if "created=true" not in run or run.rindex("created=true") < run.index("git push"):
        problems.append("created=true is written only after the tag was pushed")
    last = steps[-1]
    if last.get("if") != "steps.tag.outputs.created == 'true'":
        problems.append("the dispatch runs only when this run created the tag")
    if "release-image.yml/dispatches" not in last.get("run", "") or "refs/tags/v$VERSION" not in last.get("run", ""):
        problems.append("the dispatch must target release-image.yml on the new tag")
    if "${{" in last.get("run", ""):
        problems.append("the dispatch script takes its values from env")
    return problems


@pytest.fixture(scope="module")
def tag_text() -> str:
    return (WORKFLOWS / "tag-version.yml").read_text()


def test_tag_version_starts_the_release_and_keeps_its_credentials(tag_text: str) -> None:
    assert tag_version_problems(tag_text) == []
    assert common_problems(tag_text, keeps_credentials=True, hosted=False) == []


TAG_PLANTS = {
    "unconditional dispatch": (lambda t: swap(t, "        if: steps.tag.outputs.created == 'true'\n", ""), "only when this run created"),
    "wrong guard": (lambda t: swap(t, "created == 'true'", "created != 'false'"), "only when this run created"),
    "no actions grant": (lambda t: swap(t, "  actions: write", "  checks: write"), "permissions must be exactly"),
    "floating checkout": (lambda t: swap(t, "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1", "actions/checkout@v4"), "not pinned"),
    "no credentials": (lambda t: swap(t, "          fetch-depth: 0\n", "          fetch-depth: 0\n          persist-credentials: false\n"), "credentials"),
    "wrong workflow": (lambda t: swap(t, "release-image.yml/dispatches", "ci.yml/dispatches"), "release-image.yml on the new tag"),
    "branch ref": (lambda t: swap(t, "refs/tags/v$VERSION", "refs/heads/main"), "release-image.yml on the new tag"),
    "created before the push": (lambda t: swap(t, '          echo "created=true" >> "$GITHUB_OUTPUT"\n', "").replace("git push origin", 'echo "created=true" >> "$GITHUB_OUTPUT"; git push origin', 1), "only after"),
    "no created=false": (lambda t: swap(t, '            echo "created=false" >> "$GITHUB_OUTPUT"\n', ""), "created=false"),
}


@pytest.mark.parametrize("name", sorted(TAG_PLANTS))
def test_each_tag_version_rule_fails_on_a_plant(name: str, tag_text: str) -> None:
    mutate, expect = TAG_PLANTS[name]
    problems = tag_version_problems(mutate(tag_text))
    assert any(expect in p for p in problems), problems
