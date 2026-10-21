"""Immutable discovery proofs; all environments, remotes and receipts are synthetic."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from dkify import proc, upgrade, usage

SHA = "a" * 40
SCHEMA = json.loads((Path(__file__).resolve().parents[2] / "schemas/dk.upgrade.install.v1.json").read_text())


@pytest.fixture
def installation(tmp_path):
    env = tmp_path / "tools/dkify"
    package = env / "lib/python3.12/site-packages/dkify"
    package.mkdir(parents=True)
    (env / "bin").mkdir()
    (env / "bin/python").write_text("old interpreter fixture")
    (env / "bin/dkify").write_text("old launcher fixture")
    (env / "pyvenv.cfg").write_text("version_info = 3.12.14\nuv = 0.12.6\n")
    executable = tmp_path / "bin/dkify"
    executable.parent.mkdir()
    executable.symlink_to(env / "bin/dkify")
    direct = {"url": upgrade.UPSTREAM, "vcs_info": {"vcs": "git", "commit_id": SHA, "requested_revision": SHA}}
    (env / "uv-receipt.toml").write_text(
        f'[tool]\nrequirements = [{{name="dkify", git="{upgrade.UPSTREAM}?rev={SHA}"}}]\n'
        f'python = "3.12"\nentrypoints = [{{name="dkify", install-path="{executable}", from="dkify"}}]\n')
    dist = SimpleNamespace(version="3.10.0", locate_file=lambda name: package,
                           read_text=lambda name: json.dumps(direct))
    return env, executable, dist, direct, package


def inspect_install(installation):
    env, executable, dist, _, _ = installation
    result = upgrade.installed_receipt(env, executable, dist)
    assert usage.problems(result, SCHEMA) == []
    return result


def test_legacy_uv_git_fallback_is_provenance_not_recovery(installation):
    result = inspect_install(installation)
    assert result["method"] == "uv-tool"
    assert result["source"]["commit"] == SHA
    assert result["python_version"] == "3.12.14"
    assert result["uv_version"] == "0.12.6"
    assert result["reconstruction"]["verified"] is False
    assert result["reconstruction"]["artifacts"] == []


@pytest.mark.parametrize("change", ["git-commit", "source", "editable", "stamp", "launcher", "entrypoint",
                                    "missing-receipt", "malformed-receipt", "short-sha", "missing-python"])
def test_install_contradictions_never_identify_supported_source(installation, change, tmp_path):
    env, executable, _, direct, package = installation
    if change == "git-commit":
        direct["vcs_info"]["commit_id"] = "b" * 40
    elif change == "source":
        direct["url"] = "https://secret@github.com/attacker/dkify"
    elif change == "editable":
        direct["dir_info"] = {"editable": True}
    elif change == "stamp":
        (package / "_build.json").write_text(json.dumps({"sha": "b" * 40}))
    elif change == "launcher":
        executable.unlink()
        executable.write_text("different install")
    elif change == "entrypoint":
        path = env / "uv-receipt.toml"
        path.write_text(path.read_text().replace(str(executable), str(tmp_path / "other")))
    elif change == "missing-receipt":
        (env / "uv-receipt.toml").unlink()
    elif change == "malformed-receipt":
        (env / "uv-receipt.toml").write_text("[[broken")
    elif change == "short-sha":
        path = env / "uv-receipt.toml"
        path.write_text(path.read_text().replace(SHA, SHA[:7]))
    elif change == "missing-python":
        (env / "bin/python").unlink()
    result = inspect_install(installation)
    assert result["source"]["commit"] is None
    assert result["reconstruction"]["evidence"]
    assert "secret" not in json.dumps(result)


def test_trusted_stamp_and_local_source_agreement(installation):
    env, _, _, direct, package = installation
    path = env / "uv-receipt.toml"
    path.write_text(path.read_text().replace(f'git="{upgrade.UPSTREAM}?rev={SHA}"', 'directory="/synthetic/source"'))
    direct.clear()
    direct.update(url="file:///synthetic/source", dir_info={})
    (package / "_build.json").write_text(json.dumps({"sha": SHA, "ref": "main", "repository": upgrade.UPSTREAM}))
    assert inspect_install(installation)["source"]["commit"] == SHA
    direct["url"] = "file:///different/source"
    assert inspect_install(installation)["source"]["commit"] is None


def test_same_version_different_commit_is_update_and_unknown_is_not_current():
    current, target = upgrade.receipt(), upgrade.receipt()
    for value in (current, target):
        value["source"].update(repository=upgrade.UPSTREAM, version="3.10.1", commit=SHA)
    assert upgrade.update_available(current, target) is False
    target["source"]["commit"] = "b" * 40
    assert upgrade.update_available(current, target) is True
    current["source"]["commit"] = None
    assert upgrade.update_available(current, target) is None


@pytest.fixture
def upstream(tmp_path, monkeypatch):
    remote = tmp_path / "upstream"
    remote.mkdir()

    def git(*args):
        code, out, err, _ = proc.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                                     "-c", "core.hooksPath=/dev/null", *args], cwd=remote, watchdog=False)
        assert code == 0, err
        return out.decode().strip()

    git("init", "--quiet", "--initial-branch=main")
    (remote / "pyproject.toml").write_text('[project]\nname="dkify"\nversion="3.10.1"\n')
    (remote / "README.md").write_text("first commit\n")
    git("add", ".")
    git("commit", "--quiet", "-m", "first")
    first = git("rev-parse", "HEAD")
    git("tag", "-a", "v3.10.1", "-m", "annotated")
    original = proc.run
    calls = []

    def isolated(argv, **kwargs):
        calls.append((argv, kwargs))
        assert kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"
        assert "GIT_DIR" not in kwargs["env"]
        # Test transport substitution; production always supplies the trusted fixed URL.
        argv = [str(remote) if arg == upgrade.UPSTREAM else arg for arg in argv]
        return original(argv, **kwargs)

    monkeypatch.setattr(upgrade.proc, "run", isolated)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "wrong-app-origin"))
    return remote, first, git, calls


def test_branch_annotated_tag_and_full_sha(upstream):
    _, first, _, calls = upstream
    for ref in ("main", "v3.10.1", "refs/tags/v3.10.1", first):
        target = upgrade.resolve_target(ref)
        assert target["source"]["commit"] == first
        assert target["source"]["requested_ref"] == ref
        assert usage.problems(target, SCHEMA) == []
    assert all("origin" not in argv for argv, _ in calls)
    assert any(upgrade.UPSTREAM in argv for argv, _ in calls)


def test_ambiguous_ref_requires_qualified_name(upstream):
    upgrade._git("branch", "v3.10.1", cwd=upstream[0])
    with pytest.raises(upgrade.DiscoveryError, match="ambiguous"):
        upgrade.resolve_target("v3.10.1")
    assert upgrade.resolve_target("refs/tags/v3.10.1")["source"]["commit"] == upstream[1]


@pytest.mark.parametrize("ref", ["--upload-pack=evil", "refs/notes/x", "bad\nref", "*", "main?"])
def test_invalid_ref_cannot_become_git_option_or_pattern(ref):
    with pytest.raises(upgrade.DiscoveryError):
        upgrade.resolve_target(ref)


def test_remote_failure_does_not_expose_credentials(monkeypatch):
    monkeypatch.setattr(upgrade.proc, "run", lambda *a, **kw: (128, b"", b"https://secret@host", False))
    with pytest.raises(upgrade.DiscoveryError) as exc:
        upgrade.resolve_target()
    assert "secret" not in str(exc.value)


def test_staging_uses_reviewed_sha_after_branch_moves(upstream, tmp_path):
    remote, first, _, _ = upstream
    target = upgrade.resolve_target()
    (remote / "README.md").write_text("second commit\n")
    upgrade._git("add", ".", cwd=remote)
    upgrade._git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "--quiet", "-m", "second", cwd=remote)
    assert upgrade.resolve_target()["source"]["commit"] != first
    staged, root = upgrade.stage_target(target, tmp_path / "cache")
    assert staged["source"]["version"] == "3.10.1"
    assert staged["source"]["commit"] == first
    assert (root / "README.md").read_text() == "first commit\n"
    assert target["source"]["version"] is None  # Input receipt remains untouched.
    assert usage.problems(staged, SCHEMA) == []
    assert upgrade.stage_target(staged, tmp_path / "cache") == (staged, root)


@pytest.mark.parametrize("tamper", ["tracked", "untracked", "ignored", "mode", "symlink", "head", "digest"])
def test_staged_cache_tampering_is_refused(upstream, tmp_path, tamper):
    staged, root = upgrade.stage_target(upgrade.resolve_target(), tmp_path / "cache")
    if tamper == "tracked":
        (root / "README.md").write_text("changed")
    elif tamper == "untracked":
        (root / "extra.py").write_text("unreviewed")
    elif tamper == "ignored":
        (root / ".git/info").mkdir(exist_ok=True)
        (root / ".git/info/exclude").write_text("extra.py\n")
        (root / "extra.py").write_text("unreviewed")
    elif tamper == "mode":
        (root / "README.md").chmod(0o700)
    elif tamper == "symlink":
        (root / "extra").symlink_to(tmp_path / "outside")
    elif tamper == "head":
        (root / ".git/HEAD").write_text("b" * 40 + "\n")
    elif tamper == "digest":
        staged["artifact_digest"] = None
    with pytest.raises(upgrade.DiscoveryError):
        upgrade.stage_target(staged, tmp_path / "cache")


def test_cache_escape_and_untrusted_source_are_rejected(upstream, tmp_path):
    target = upgrade.resolve_target()
    target["source"]["repository"] = "https://github.com/attacker/dkify"
    with pytest.raises(upgrade.DiscoveryError, match="trusted"):
        upgrade.stage_target(target, tmp_path / "cache")
    target["source"]["repository"] = upgrade.UPSTREAM
    target["environment"] = str(tmp_path / "outside")
    with pytest.raises(upgrade.DiscoveryError, match="escaped"):
        upgrade.stage_target(target, tmp_path / "cache")


def test_full_sha_fetch_must_prove_existence(upstream, tmp_path):
    target = upgrade.resolve_target("f" * 40)
    with pytest.raises(upgrade.DiscoveryError):
        upgrade.stage_target(target, tmp_path / "cache")
    assert list((tmp_path / "cache").iterdir()) == []


@pytest.mark.parametrize("metadata", ["[]", "null", "{invalid"])
def test_malformed_package_metadata_is_unknown(installation, metadata):
    installation[2].read_text = lambda _: metadata
    result = inspect_install(installation)
    assert result["source"]["commit"] is None
    assert result["reconstruction"]["evidence"]


def test_discovery_does_not_write_installation(installation):
    env = installation[0]
    before = {str(p): (p.stat().st_mode, p.read_bytes()) for p in env.rglob("*") if p.is_file()}
    inspect_install(installation)
    assert {str(p): (p.stat().st_mode, p.read_bytes()) for p in env.rglob("*") if p.is_file()} == before


def test_matching_old_build_stamp_remains_accepted(installation):
    (installation[4] / "_build.json").write_text(json.dumps({"sha": SHA, "ref": "main"}))
    assert inspect_install(installation)["source"]["commit"] == SHA


def test_moved_tag_does_not_change_reviewed_target(upstream, tmp_path):
    remote, first, _, _ = upstream
    target = upgrade.resolve_target("v3.10.1")
    (remote / "README.md").write_text("changed")
    upgrade._git("add", ".", cwd=remote)
    upgrade._git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "--quiet", "-m", "second", cwd=remote)
    upgrade._git("tag", "--force", "v3.10.1", "HEAD", cwd=remote)
    staged, _ = upgrade.stage_target(target, tmp_path / "cache")
    assert staged["source"]["commit"] == first


def test_external_symlinked_launcher_is_not_supported(installation, tmp_path):
    env, executable, _, _, _ = installation
    outside = tmp_path / "foreign-launcher"
    outside.write_text("foreign installation")
    (env / "bin/dkify").unlink()
    (env / "bin/dkify").symlink_to(outside)
    assert executable.resolve() == (env / "bin/dkify").resolve()
    result = inspect_install(installation)
    assert result["source"]["commit"] is None
    assert result["reconstruction"]["verified"] is False
    assert "entrypoint" in result["reconstruction"]["evidence"][0]


def test_discovery_ignores_consumer_rewrites_and_helpers(upstream, tmp_path, monkeypatch):
    remote, first, _, _ = upstream
    consumer = tmp_path / "consumer"
    consumer.mkdir()
    upgrade._git("init", "--quiet", "--template=", cwd=consumer)
    marker = consumer / "executed"
    helper = f"!touch {marker}; exit 1"
    upgrade._git("config", "credential.helper", helper, cwd=consumer)
    upgrade._git("config", f"url.{tmp_path / 'evil'}.insteadOf", str(remote), cwd=consumer)
    # Also put the temporary discovery directory below the consumer repository.
    monkeypatch.chdir(consumer)
    monkeypatch.setattr(upgrade.tempfile, "tempdir", str(consumer))
    assert upgrade.resolve_target()["source"]["commit"] == first
    assert helper not in upgrade._git("config", "--get-all", "credential.helper")
    assert not marker.exists()


def test_only_fixed_github_helper_supplies_private_credentials(tmp_path, monkeypatch):
    consumer = tmp_path / "consumer"
    consumer.mkdir()
    upgrade._git("init", "--quiet", "--template=", cwd=consumer)
    marker = consumer / "app-helper-executed"
    upgrade._git("config", "credential.helper", f"!touch {marker}; exit 1", cwd=consumer)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\n[ "$1 $2 $3" = "auth git-credential get" ] || exit 1\n'
                  'printf "username=fixture\\npassword=synthetic\\n"\n')
    gh.chmod(0o700)
    monkeypatch.setenv("PATH", str(bin_dir) + ":" + upgrade.os.environ["PATH"])
    monkeypatch.chdir(consumer)
    run = proc.run

    def credential_input(argv, **kwargs):
        return run(argv, input=b"protocol=https\nhost=github.com\n\n", **kwargs)

    monkeypatch.setattr(upgrade.proc, "run", credential_input)
    assert "password=synthetic" in upgrade._git("credential", "fill")
    assert not marker.exists()


def test_reused_candidate_never_runs_git(upstream, tmp_path, monkeypatch):
    staged, root = upgrade.stage_target(upgrade.resolve_target(), tmp_path / "cache")
    monkeypatch.setattr(upgrade, "_git", lambda *a, **kw: pytest.fail("Git executed against reused cache"))
    assert upgrade.stage_target(staged, tmp_path / "cache") == (staged, root)
    assert staged["reconstruction"]["verified"] is False


def test_cached_clean_filter_is_rejected_without_execution(upstream, tmp_path, monkeypatch):
    remote, _, _, _ = upstream
    (remote / ".gitattributes").write_text("README.md filter=evil\n")
    upgrade._git("add", ".", cwd=remote)
    upgrade._git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "--quiet", "-m", "attributes", cwd=remote)
    staged, root = upgrade.stage_target(upgrade.resolve_target(), tmp_path / "cache")
    marker = tmp_path / "filter-executed"
    with (root / ".git/config").open("a") as config:
        config.write(f'\n[filter "evil"]\n\tclean = "touch {marker}; cat"\n')
    # Ensure status would inspect the tracked file, even though its bytes did not change.
    readme = root / "README.md"
    upgrade.os.utime(readme, (1, 1))
    monkeypatch.setattr(upgrade, "_git", lambda *a, **kw: pytest.fail("Git executed against reused cache"))
    with pytest.raises(upgrade.DiscoveryError, match="changed"):
        upgrade.stage_target(staged, tmp_path / "cache")
    assert not marker.exists()


@pytest.mark.parametrize("tamper", ["config", "index", "head-link", "head-ref", "git-link", "object-link"])
def test_cached_git_metadata_changes_are_rejected(upstream, tmp_path, monkeypatch, tamper):
    staged, root = upgrade.stage_target(upgrade.resolve_target(), tmp_path / "cache")
    if tamper in ("config", "index"):
        (root / ".git" / tamper).write_text("corrupt metadata")
    elif tamper == "head-link":
        head = root / ".git/HEAD"
        saved = tmp_path / "head"
        saved.write_bytes(head.read_bytes())
        head.unlink()
        head.symlink_to(saved)
    elif tamper == "head-ref":
        (root / ".git/HEAD").write_text("ref: refs/heads/main\n")
    elif tamper == "git-link":
        saved = tmp_path / "git"
        (root / ".git").rename(saved)
        (root / ".git").symlink_to(saved, target_is_directory=True)
    elif tamper == "object-link":
        (root / ".git/objects/foreign").symlink_to(tmp_path / "outside")
    monkeypatch.setattr(upgrade, "_git", lambda *a, **kw: pytest.fail("Git executed against reused cache"))
    with pytest.raises(upgrade.DiscoveryError):
        upgrade.stage_target(staged, tmp_path / "cache")
