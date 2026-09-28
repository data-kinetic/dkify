"""Build provenance survives archives/worktrees without trusting changed bytes. [NOLOG]"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tarfile
import pathlib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def stamp(root: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(root / "scripts/stamp-build.py"), *args],
        capture_output=True, text=True, env=env,
    )


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    for name in (".dockerignore", "LICENSE", "README.md", "deploy/dkify/Dockerfile"):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture\n")
    (root / "pyproject.toml").write_text('[project]\nversion = "2.1.0"\n')
    (root / "scripts").mkdir()
    for name in ("stamp-build.py", "build-release.py"):
        shutil.copy2(ROOT / "scripts" / name, root / "scripts" / name)
    for name in ("src/dkify/__init__.py", "templates/command.md", "schemas/test.json"):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture\n")
    (root / ".gitignore").write_text("src/dkify/_build.json\n**/__pycache__/\n*.pyc\n")
    git(root, "init", "--quiet")
    git(root, "add", ".")
    git(root, "-c", "user.name=Dkify by Data Kinetic", "-c", "user.email=dkify@datakinetic.com",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Provenance test fixture")
    return root


def archive(root: Path, target: Path) -> Path:
    target.mkdir()
    tar = target.parent / "source.tar"
    subprocess.run(["git", "-C", str(root), "archive", "--format=tar", "HEAD", "-o", str(tar)], check=True)
    with tarfile.open(tar) as source:
        source.extractall(target, filter="data")
    shutil.copy2(root / "src/dkify/_build.json", target / "src/dkify/_build.json")
    return target


def test_clean_checkout_stamps_and_exact_archive_verifies_without_git(checkout, tmp_path):
    sha = git(checkout, "rev-parse", "HEAD")
    assert stamp(checkout, "--sha", sha).returncode == 0
    context = archive(checkout, tmp_path / "archive")
    result = stamp(context, "--verify", "--sha", sha, env={**os.environ, "PATH": ""})
    assert result.returncode == 0, result.stderr
    marker = json.loads((context / "src/dkify/_build.json").read_text())
    assert marker["sha"] == sha and marker["source_digest"].startswith("sha256:")


def test_host_stamp_resolves_a_worktree_git_pointer(checkout, tmp_path):
    worktree = tmp_path / "worktree"
    git(checkout, "worktree", "add", "--detach", str(worktree), "HEAD")
    assert (worktree / ".git").is_file()
    sha = git(worktree, "rev-parse", "HEAD")
    assert stamp(worktree, "--sha", sha).returncode == 0
    context = archive(worktree, tmp_path / "archive")
    assert stamp(context, "--verify", "--sha", sha).returncode == 0


def test_explicit_sha_cannot_stamp_a_different_or_dirty_checkout(checkout):
    sha = git(checkout, "rev-parse", "HEAD")
    assert "does not match" in stamp(checkout, "--sha", "f" * 40).stderr
    (checkout / "src/dkify/__init__.py").write_text("unreviewed\n")
    assert "dirty source" in stamp(checkout, "--sha", sha).stderr


def test_untracked_packaged_inputs_cannot_claim_the_commit(checkout):
    (checkout / "src/dkify/untracked.py").write_text("unreviewed\n")
    result = stamp(checkout)
    assert result.returncode != 0 and "untracked" in result.stderr


@pytest.mark.parametrize("change", ["source", "build-helper", "version", "sha", "executable", "missing"])
def test_container_verification_rejects_changed_inputs_or_metadata(checkout, tmp_path, change):
    sha = git(checkout, "rev-parse", "HEAD")
    assert stamp(checkout).returncode == 0
    context = archive(checkout, tmp_path / "archive")
    if change == "source":
        (context / "src/dkify/__init__.py").write_text("changed after verification\n")
    elif change == "build-helper":
        (context / "scripts/build-release.py").write_text("changed after verification\n")
    elif change == "version":
        (context / "pyproject.toml").write_text('[project]\nversion = "0.0.0"\n')
    elif change == "executable":
        (context / "src/dkify/__init__.py").chmod(0o755)
    elif change == "missing":
        (context / "src/dkify/_build.json").unlink()
    else:
        sha = "f" * 40
    result = stamp(context, "--verify", "--sha", sha)
    assert result.returncode != 0 and "provenance" in result.stderr


def test_arbitrary_archive_cannot_mint_its_own_stamp(checkout, tmp_path):
    assert stamp(checkout).returncode == 0
    context = archive(checkout, tmp_path / "archive")
    result = stamp(context, "--sha", git(checkout, "rev-parse", "HEAD"))
    assert result.returncode != 0 and "Git checkout" in result.stderr


def test_pr_image_gate_cannot_publish_and_main_publishes_only_the_scanned_image():
    # BaseLoader preserves the YAML key "on" and expression strings.
    workflow = yaml.load((ROOT / ".github/workflows/build-runner.yaml").read_text(), Loader=yaml.BaseLoader)
    assert "pull_request" in workflow["on"]
    assert workflow["permissions"] == {"contents": "read"}
    build = workflow["jobs"]["build"]
    assert "permissions" not in build
    docker = next(step for step in build["steps"] if step.get("uses", "").startswith("docker/build-push-action@"))
    assert docker["with"]["push"] == "false" and docker["with"]["load"] == "true"
    checkout_step = build["steps"][0]
    assert checkout_step["with"] == {"ref": "${{ github.sha }}", "persist-credentials": "false"}
    scan = next(step for step in build["steps"] if step.get("uses", "").startswith("aquasecurity/trivy-action@"))
    assert scan["with"]["severity"] == "CRITICAL" and scan["with"]["exit-code"] == "1"
    assert not any("docker/login-action" in step.get("uses", "") for step in build["steps"])
    publish = workflow["jobs"]["publish"]
    main_only = "github.event_name != 'pull_request' && (github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/v'))"
    # A published image must also pass the full suite against the installed wheel (the
    # install.sh path); that job runs on main and release tags only, never on a PR.
    assert publish["needs"] == ["build", "wheel"]
    assert publish["if"] == main_only
    wheel = workflow["jobs"]["wheel"]
    assert wheel["if"] == main_only
    assert wheel["steps"][-1]["run"].strip() == (
        "env -u PYTHONPATH pytest tests/ -q -n auto --dist worksteal -p no:cacheprovider"
    )
    assert workflow["on"]["push"]["tags"] == ["v*"]
    assert not any("build-push-action" in step.get("uses", "") for step in publish["steps"])
    assert 'docker push "$IMAGE:$SOURCE_SHA"' in publish["steps"][-1]["run"]


def test_tool_caches_do_not_block_a_stamp(checkout):
    """#169. ruff/pytest/mypy caches are regenerated, never build inputs.

    Each writes a `.gitignore` containing `*` inside its own cache directory, so
    `git status` reports a clean tree while the build walk sees untracked files. That
    combination made the refusal undiagnosable from git, and it blocked real release
    stamps twice — once for two weeks unnoticed.
    """
    for cache in (".ruff_cache", ".mypy_cache", ".pytest_cache", "__pycache__"):
        directory = checkout / "templates" / cache
        directory.mkdir(parents=True)
        (directory / ".gitignore").write_text("*\n")
        (directory / "CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55\n")
    result = stamp(checkout)
    assert result.returncode == 0, result.stderr


def test_an_untracked_input_refusal_names_the_offending_paths(checkout):
    """#169. "Contains untracked files" over 886 inputs, naming none, is why the
    blocked stamp went undiagnosed. The refusal must say which."""
    (checkout / "src/dkify/untracked.py").write_text("unreviewed\n")
    result = stamp(checkout)
    assert result.returncode != 0
    assert "src/dkify/untracked.py" in result.stderr


def test_cache_directories_match_the_dockerignore_excludes():
    """#169/#170. `build_inputs` exists to reproduce what .dockerignore admits. A name
    present in one and absent from the other is exactly the drift that caused this."""
    import re

    source = (ROOT / "scripts/stamp-build.py").read_text()
    declared = re.search(r"CACHE_DIRECTORIES = \((.*?)\)", source, re.S).group(1)
    declared = {name.strip().strip('"') for name in declared.split(",") if name.strip()}
    ignored = {
        line.strip().removeprefix("**/")
        for line in (ROOT / ".dockerignore").read_text().splitlines()
        if line.strip().startswith("**/") and not line.strip().endswith(".pyc")
    }
    assert declared == ignored, (
        f"stamp-build.py and .dockerignore disagree: "
        f"only in stamp-build {declared - ignored}, only in .dockerignore {ignored - declared}"
    )


def test_packaged_templates_cannot_ship_a_tool_cache():
    """#170. `templates/` is packaged into the wheel, so a cache left there could ship
    into every scaffolded project.

    Presence on disk is not the risk — `__pycache__` appears the moment anyone runs the
    scaffold suite, and the wheel excludes it. The risk is a cache path that git does
    not ignore, because then it can be committed and packaged. Assert the ignore rules
    cover every cache name under the packaged tree.
    """
    import re

    source = (ROOT / "scripts/stamp-build.py").read_text()
    declared = re.search(r"CACHE_DIRECTORIES = \((.*?)\)", source, re.S).group(1)
    caches = sorted(name.strip().strip('"') for name in declared.split(",") if name.strip())

    unignored = []
    for cache in caches:
        probe = f"templates/scaffold-distributor/{cache}/probe"
        result = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", probe])
        if result.returncode != 0:
            unignored.append(probe)
    assert not unignored, f"packaged paths git would let you commit: {unignored}"

    tracked = subprocess.check_output(
        ["git", "-C", str(ROOT), "ls-files", "templates/"], text=True
    ).splitlines()
    shipped = [path for path in tracked if set(pathlib.PurePosixPath(path).parts) & set(caches)]
    assert not shipped, f"tool cache files tracked under templates/: {shipped}"


def test_runner_digest_command_survives_filtered_build_context(tmp_path):
    """Run Docker's digest command with only its admitted scripts. [NOLOG]"""
    import re
    import runpy
    import zipfile
    from dkify.command_bodies import digest

    context = tmp_path / 'context'
    context.mkdir()
    # The actual context uses COPY ., and scripts have explicit file exceptions.
    rules = (ROOT / '.dockerignore').read_text().splitlines()
    admitted = {line[1:] for line in rules
                if line.startswith('!scripts/') and not line.endswith('/')}
    assert all('*' not in name for name in admitted), 'Update projection for script globs'
    for name in admitted:
        destination = context / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, destination)
    dockerfile = (ROOT / 'deploy/dkify/Dockerfile').read_text()
    assert 'COPY . /build/dkify' in dockerfile
    script = re.search(r'python (scripts/[^ ]+) --commands-digest-wheel', dockerfile).group(1)
    templates = tmp_path / 'packaged-templates'
    (templates / 'commands').mkdir(parents=True)
    (templates / 'commands/dk-specify.md').write_text('built wheel instructions')
    wheel = context / 'fixture.whl'
    with zipfile.ZipFile(wheel, 'w') as archive:
        archive.writestr('dkify/templates/commands/dk-specify.md',
                         (templates / 'commands/dk-specify.md').read_bytes())
    result = subprocess.run([sys.executable, script, '--commands-digest-wheel', str(wheel)],
                            cwd=context, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == digest(templates)
    # Every admitted executable build script must also be sealed by provenance.
    stamp_module = runpy.run_path(str(ROOT / 'scripts/stamp-build.py'))
    assert admitted <= set(stamp_module['BUILD_FILES'])
