"""Readiness inventory controls use only synthetic repositories and private scratch."""
from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path

import pytest

from dkify import proc

SPEC = importlib.util.spec_from_file_location("public_readiness", Path(__file__).resolve().parents[2] / "scripts/public_readiness.py")
pr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pr)


def git(root, *args):
    code, out, err, _ = proc.run(["git", *args], cwd=root, timeout=20, watchdog=False)
    assert code == 0, err
    return out.decode().strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "fixture@example.invalid")
    (root / "tracked").write_text("original")
    (root / ".gitignore").write_text("ignored/\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "fixture")
    return root


def manifest(repo):
    return pr.make_inventory(pr.local_inventory(repo), None)


def test_inventory_all_states_and_private_projection(repo, tmp_path):
    (repo / "tracked").write_text("staged")
    git(repo, "add", "tracked")
    (repo / "tracked").write_text("unstaged")
    (repo / "untracked-secret-name").write_text("private seeded credential")
    (repo / "ignored").mkdir()
    (repo / "ignored" / "secret").write_text("never walk this")
    os.symlink(tmp_path / "outside", repo / "external-link")
    git(repo, "tag", "v0-fixture")
    snapshot = manifest(repo)
    entries = {row["path"]: row for row in snapshot["scope"]["local"]["worktrees"][0]["entries"]}
    assert entries["tracked"]["sha256"] == pr.hashlib.sha256(b"unstaged").hexdigest()
    assert entries["ignored"]["boundary"]
    assert "ignored/secret" not in entries
    assert entries["external-link"]["kind"] == "symlink"
    assert "v0-fixture" in str(snapshot["scope"]["local"]["refs"])
    tree = snapshot["scope"]["local"]["worktrees"][0]
    assert tree["index_sha256"] and tree["reflog_objects"] and tree["status"]
    safe = json.dumps(pr.projection(snapshot))
    assert "secret" not in safe and str(repo) not in safe and "fixture" not in safe
    assert snapshot["restrictions"] == ["structural-only", "no-authority", "no-content-clearance"]


def test_modes_index_refs_and_detached_worktree_bind_identity(repo, tmp_path):
    first = manifest(repo)
    (repo / "tracked").chmod(0o755)
    assert "source_drift" in pr.verify(first, manifest(repo))
    (repo / "tracked").chmod(0o644)
    (repo / "tracked").write_text("stage")
    git(repo, "add", "tracked")
    (repo / "tracked").write_text("original")
    assert "source_drift" in pr.verify(first, manifest(repo))
    git(repo, "reset", "--hard", "HEAD")
    other = tmp_path / "other"
    git(repo, "worktree", "add", "--detach", str(other), "HEAD")
    current = manifest(repo)
    assert len(current["scope"]["local"]["worktrees"]) == 2
    assert "source_drift" in pr.verify(first, current)
    git(other, "update-ref", "refs/worktree/private", "HEAD")
    assert "source_drift" in pr.verify(current, manifest(repo))


def test_disposition_omission_duplicate_extra_and_tampering(repo):
    first = manifest(repo)
    second = manifest(repo)
    rows = [{"item_id": e["id"], "action": "retain"} for e in first["scope"]["local"]["worktrees"][0]["entries"]]
    assert pr.verify(first, second, rows) == []
    assert "disposition_coverage" in pr.verify(first, second, rows[:-1])
    assert "duplicate_disposition" in pr.verify(first, second, rows + rows[:1])
    assert "disposition_coverage" in pr.verify(first, second, rows + [{"item_id": "foreign", "action": "retain"}])
    tampered = copy.deepcopy(first)
    tampered["scope"]["local"]["refs"] = []
    assert "invalid_scope_digest" in pr.verify(tampered, second)
    assert "missing_or_stale_authority" in pr.verify(first, second, approval={"approved": True}, purpose="cleanup")
    forged = {"purpose": "cleanup", "scope_digest": first["scope_digest"], "approved": True}
    assert pr.verify(first, second, approval=forged, purpose="cleanup") == ["manual_authority_required"]


def test_private_destination_and_atomic_no_overwrite(repo, tmp_path):
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    assert pr.private_directory(private, repo) == private
    output = pr.write_private(private, "evidence.json", {"private": True})
    assert output.stat().st_mode & 0o777 == 0o600
    with pytest.raises(pr.Refusal, match="evidence_exists"):
        pr.write_private(private, "evidence.json", {})
    assert json.loads(output.read_text()) == {"private": True}
    with pytest.raises(pr.Refusal, match="unsafe_destination"):
        pr.write_private(private, "../escape", {})
    inside = repo / "audit"
    inside.mkdir(mode=0o700)
    with pytest.raises(pr.Refusal, match="unsafe_destination"):
        pr.private_directory(inside, repo)
    private.chmod(0o755)
    with pytest.raises(pr.Refusal, match="unsafe_destination"):
        pr.private_directory(private, repo)
    private.chmod(0o700)
    link = tmp_path / "link"
    link.symlink_to(private, target_is_directory=True)
    with pytest.raises(pr.Refusal, match="unsafe_destination"):
        pr.private_directory(link, repo)


def test_hosted_pagination_unavailability_and_safe_errors(repo, monkeypatch, capsys):
    calls = []
    def run(argv, **kwargs):
        calls.append(argv)
        if "repos/owner/project/actions/artifacts" in argv:
            return 1, b"raw credential", b"private host details", False
        return 0, b'[[{"id":1}],[{"id":2}]]', b"", False
    monkeypatch.setattr(pr.proc, "run", run)
    hosted = pr.hosted_inventory(repo, "owner/project", ("pulls", "artifacts"))
    assert hosted["records"]["pulls"] == [[{"id": 1}], [{"id": 2}]]
    assert all("--paginate" in call and "--slurp" in call for call in calls)
    assert hosted["unavailable"] == ["artifacts"] and not hosted["content_reviewed"]
    local = {"baseline": "a" * 40, "worktrees": [], "refs": []}
    record = pr.make_inventory(local, hosted)
    assert "incomplete_coverage" in pr.verify(record, record)
    assert capsys.readouterr() == ("", "")


def test_cli_safe_output_and_missing_evidence(repo, tmp_path, capsys):
    private = tmp_path / "audit"
    private.mkdir(mode=0o700)
    assert pr.main(["--json", "inventory", "--project", str(repo), "--private-dir", str(private)]) == 0
    output = capsys.readouterr().out
    assert str(repo) not in output and str(private) not in output and "tracked" not in output.replace('"tracked": 2', '')
    evidence = next(private.glob("inventory-*.json"))
    assert pr.main(["--json", "verify", "--manifest", str(evidence), "--current", str(evidence)]) == 0
    capsys.readouterr()
    assert pr.main(["--json", "verify", "--manifest", str(private / "secret-missing"), "--current", str(evidence)]) == 2
    assert "secret-missing" not in capsys.readouterr().out


def test_observations_never_execute_repository_filters_or_fsmonitor(repo, tmp_path):
    marker = tmp_path / "executed"
    git(repo, "config", "filter.trap.clean", f"touch {marker}; cat")
    git(repo, "config", "core.fsmonitor", f"touch {marker}")
    (repo / ".gitattributes").write_text("tracked filter=trap\n")
    (repo / "tracked").write_text("changed")
    snapshot = manifest(repo)
    assert snapshot["complete"] and not marker.exists()


def test_hosted_id_only_change_is_drift(repo):
    local = pr.local_inventory(repo)
    hosted = {"records": {"pulls": [[{"id": 1, "path": "x", "category": "tracked"}]]}, "unavailable": []}
    first = pr.make_inventory(local, hosted)
    changed = copy.deepcopy(hosted)
    changed["records"]["pulls"][0][0]["id"] = 2
    assert "source_drift" in pr.verify(first, pr.make_inventory(local, changed))


def test_evidence_input_links_permissions_and_configured_ops_boundary(repo, tmp_path, monkeypatch):
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    path = pr.write_private(private, "evidence.json", {"synthetic": True})
    assert pr.read_private(path) == {"synthetic": True}
    path.chmod(0o644)
    with pytest.raises(pr.Refusal, match="unsafe_evidence"):
        pr.read_private(path)
    path.chmod(0o600)
    link = private / "link"
    link.symlink_to(path)
    with pytest.raises(pr.Refusal, match="unsafe_evidence"):
        pr.read_private(link)
    connection = repo / "custom-connection"
    connection.mkdir()
    (connection / "restricted").write_text("must not hash")
    monkeypatch.setattr(pr.config, "ops_dir", lambda root: connection)
    entries = pr.local_inventory(repo)["worktrees"][0]["entries"]
    row = next(e for e in entries if e["path"] == "custom-connection/restricted")
    assert row["kind"] == "boundary" and "sha256" not in row


def backup_fixture(repo, tmp_path):
    private = tmp_path / 'backup'
    private.mkdir(mode=0o700)
    frozen = manifest(repo)
    return frozen, private, pr.backup(repo, frozen, private)


def test_backup_restore_all_objects_indexes_modes_and_links(repo, tmp_path):
    (repo / 'tracked').write_text('staged version')
    git(repo, 'add', 'tracked')
    (repo / 'tracked').write_text('unstaged version')
    (repo / 'tracked').chmod(0o755)
    (repo / 'untracked').write_bytes(b'private\x00bytes')
    (repo / 'link').symlink_to('untracked')
    # Unreferenced objects are not retained by a normal bundle.
    orphan = git(repo, 'hash-object', '-w', '--stdin')
    other = tmp_path / 'detached'
    git(repo, 'worktree', 'add', '--detach', str(other), 'HEAD')
    (other / 'detached-only').write_text('unique detached work')
    git(other, 'add', 'detached-only')
    git(other, 'commit', '-qm', 'detached fixture')
    detached_oid = git(other, 'rev-parse', 'HEAD')
    (other / 'tracked').unlink()
    git(repo, 'update-ref', 'refs/tags/kept', 'HEAD')
    frozen, private, saved = backup_fixture(repo, tmp_path)
    assert orphan in saved['objects']
    scratch = tmp_path / 'restore'
    scratch.mkdir(mode=0o700)
    proof = pr.restore_proof(repo, frozen, private, scratch)
    assert proof['complete'] and proof['worktrees'] == 2
    restored = scratch / 'tree-0000'
    assert (restored / 'tracked').read_text() == 'unstaged version'
    assert (restored / 'tracked').stat().st_mode & 0o777 == 0o755
    assert (restored / 'link').readlink() == Path('untracked')
    assert git(restored, 'show', ':tracked') == 'staged version'
    assert not (scratch / 'tree-0001' / 'tracked').exists()
    assert git(scratch / 'tree-0001', 'rev-parse', 'HEAD') == detached_oid
    assert git(restored, 'cat-file', '-t', orphan) == 'blob'
    safe = json.dumps(pr.backup_projection(saved)) + json.dumps(proof)
    assert str(repo) not in safe and 'untracked' not in safe and 'private' not in safe
    assert (private / 'backup.json').stat().st_mode & 0o777 == 0o600


def test_backup_drift_and_destination_controls(repo, tmp_path):
    private = tmp_path / 'backup'
    private.mkdir(mode=0o700)
    frozen = manifest(repo)
    (repo / 'tracked').write_text('changed')
    with pytest.raises(pr.Refusal, match='source_drift'):
        pr.backup(repo, frozen, private)
    assert not (private / 'backup.json').exists()
    inside = repo / 'private'
    inside.mkdir(mode=0o700)
    with pytest.raises(pr.Refusal, match='unsafe_destination'):
        pr.backup(repo, manifest(repo), inside)


@pytest.mark.parametrize('artifact', ['objects.pack', 'index-0000', 'content'])
def test_restore_rejects_corrupt_artifacts(repo, tmp_path, artifact):
    frozen, private, saved = backup_fixture(repo, tmp_path)
    name = artifact if artifact != 'content' else saved['trees'][0]['files'][0]['artifact']
    (private / name).write_bytes(b'corrupt private diagnostic')
    scratch = tmp_path / 'restore'
    scratch.mkdir(mode=0o700)
    with pytest.raises(pr.Refusal, match='invalid_backup'):
        pr.restore_proof(repo, frozen, private, scratch)


def test_backup_mid_capture_drift_missing_objects_and_escaping_links(repo, tmp_path, monkeypatch):
    private = tmp_path / 'backup'
    private.mkdir(mode=0o700)
    original = pr.write_blob
    def mutate(directory, name, data):
        result = original(directory, name, data)
        if name == 'objects.pack':
            (repo / 'tracked').write_text('raced')
        return result
    monkeypatch.setattr(pr, 'write_blob', mutate)
    with pytest.raises(pr.Refusal, match='source_drift'):
        pr.backup(repo, manifest(repo), private)
    assert not (private / 'backup.json').exists()
    monkeypatch.setattr(pr, 'write_blob', original)
    second = tmp_path / 'second'
    second.mkdir(mode=0o700)
    (repo / 'escape').symlink_to('../outside')
    with pytest.raises(pr.Refusal, match='unsafe_source_link'):
        pr.backup(repo, manifest(repo), second)


def test_restore_refuses_missing_pack_nonempty_scratch_and_scope_drift(repo, tmp_path):
    frozen, private, saved = backup_fixture(repo, tmp_path)
    scratch = tmp_path / 'restore'
    scratch.mkdir(mode=0o700)
    (scratch / 'existing').write_text('preserve')
    with pytest.raises(pr.Refusal, match='nonempty_destination'):
        pr.restore_proof(repo, frozen, private, scratch)
    assert (scratch / 'existing').read_text() == 'preserve'
    (scratch / 'existing').unlink()
    (repo / 'tracked').write_text('drift')
    with pytest.raises(pr.Refusal, match='source_drift'):
        pr.restore_proof(repo, frozen, private, scratch)
    (repo / 'tracked').write_text('original')
    (private / 'objects.pack').unlink()
    with pytest.raises(pr.Refusal, match='invalid_backup'):
        pr.restore_proof(repo, frozen, private, scratch)


def test_backup_split_index_and_ignored_boundaries(repo, tmp_path):
    git(repo, 'update-index', '--split-index')
    (repo / 'ignored').mkdir()
    (repo / 'ignored' / 'secret').write_text('do not traverse')
    frozen, private, saved = backup_fixture(repo, tmp_path)
    assert saved['trees'][0]['shared_indexes']
    assert saved['boundaries'] == 1
    scratch = tmp_path / 'restore'
    scratch.mkdir(mode=0o700)
    assert pr.restore_proof(repo, frozen, private, scratch)['complete']
    assert not (scratch / 'tree-0000' / 'ignored').exists()


def test_backup_rejects_unsupported_object_sources_and_missing_objects(repo, tmp_path):
    private = tmp_path / 'backup'
    private.mkdir(mode=0o700)
    (repo / '.git' / 'objects' / 'info' / 'alternates').write_text('/private/elsewhere\n')
    with pytest.raises(pr.Refusal, match='unsupported_object_source'):
        pr.backup(repo, manifest(repo), private)


def test_backup_detects_missing_staged_only_blob(repo, tmp_path):
    (repo / 'tracked').write_text('unique staged only blob')
    git(repo, 'add', 'tracked')
    oid = git(repo, 'rev-parse', ':tracked')
    snapshot = manifest(repo)
    (repo / '.git/objects' / oid[:2] / oid[2:]).unlink()
    private = tmp_path / 'backup'
    private.mkdir(mode=0o700)
    with pytest.raises(pr.Refusal, match='missing_objects'):
        pr.backup(repo, snapshot, private)


def test_explicit_selection_is_exact_and_requires_tracked_files(repo, tmp_path):
    (repo / 'optional').write_text('preserve only if selected')
    snapshot = manifest(repo)
    entries = snapshot['scope']['local']['worktrees'][0]['entries']
    private = tmp_path / 'backup'
    private.mkdir(mode=0o700)
    with pytest.raises(pr.Refusal, match='invalid_selection'):
        pr.backup(repo, snapshot, private, [])
    selected = [e['id'] for e in entries if e['category'] == 'tracked']
    saved = pr.backup(repo, snapshot, private, selected)
    assert saved['excluded_files'] == 1
    scratch = tmp_path / 'restore'
    scratch.mkdir(mode=0o700)
    assert pr.restore_proof(repo, snapshot, private, scratch)['complete']
    assert not (scratch / 'tree-0000/optional').exists()


def test_backup_cli_keeps_paths_and_diagnostics_private(repo, tmp_path, capsys):
    evidence = tmp_path / 'evidence'
    evidence.mkdir(mode=0o700)
    inventory = pr.write_private(evidence, 'inventory.json', manifest(repo))
    private = tmp_path / 'backup'
    private.mkdir(mode=0o700)
    args = ['--json', 'backup', '--project', str(repo), '--manifest', str(inventory), '--private-dir', str(private)]
    assert pr.main(args) == 0
    output = capsys.readouterr().out
    assert str(repo) not in output and str(private) not in output and 'tracked' not in output
    scratch = tmp_path / 'restore'
    scratch.mkdir(mode=0o700)
    args[1] = 'restore-proof'
    args.extend(['--scratch-dir', str(scratch)])
    assert pr.main(args) == 0
    assert str(repo) not in capsys.readouterr().out
    (private / 'objects.pack').write_bytes(b'private host and seeded credential')
    other = tmp_path / 'other-scratch'
    other.mkdir(mode=0o700)
    args[-1] = str(other)
    assert pr.main(args) == 2
    output = capsys.readouterr().out
    assert 'invalid_backup' in output and 'seeded credential' not in output and str(other) not in output


def test_restore_does_not_execute_source_filters_or_global_git_environment(repo, tmp_path, monkeypatch):
    marker = tmp_path / 'executed'
    git(repo, 'config', 'filter.trap.smudge', f'touch {marker}; cat')
    git(repo, 'config', 'core.fsmonitor', f'touch {marker}')
    (repo / '.gitattributes').write_text('tracked filter=trap\n')
    monkeypatch.setenv('GIT_CONFIG_COUNT', '1')
    monkeypatch.setenv('GIT_CONFIG_KEY_0', 'core.fsmonitor')
    monkeypatch.setenv('GIT_CONFIG_VALUE_0', f'touch {marker}')
    frozen, private, saved = backup_fixture(repo, tmp_path)
    scratch = tmp_path / 'restore'
    scratch.mkdir(mode=0o700)
    assert pr.restore_proof(repo, frozen, private, scratch)['complete']
    assert not marker.exists()


def test_backup_rejects_empty_forged_snapshot_and_metadata_paths(repo, tmp_path):
    private = tmp_path / 'backup'
    private.mkdir(mode=0o700)
    scope = {'local': {'worktrees': []}}
    forged = {'format': pr.FORMAT, 'scope': scope, 'scope_digest': pr.digest(scope), 'complete': True}
    with pytest.raises(pr.Refusal, match='invalid_snapshot'):
        pr.backup(repo, forged, private)
    for value in ('.git/config', 'nested/../.git/HEAD', '../escape', '/absolute'):
        with pytest.raises(pr.Refusal, match='unsafe_source_path'):
            pr.safe_relative(value)


def test_backup_keeps_reflog_only_commit_and_source_refs_unchanged(repo, tmp_path):
    start = git(repo, 'rev-parse', 'HEAD')
    (repo / 'reflog-only').write_text('retained before reset')
    git(repo, 'add', 'reflog-only')
    git(repo, 'commit', '-qm', 'reflog-only fixture')
    abandoned = git(repo, 'rev-parse', 'HEAD')
    git(repo, 'reset', '--hard', start)
    before = git(repo, 'for-each-ref', '--format=%(refname) %(objectname)')
    frozen, private, saved = backup_fixture(repo, tmp_path)
    assert abandoned in saved['objects']
    scratch = tmp_path / 'restore'
    scratch.mkdir(mode=0o700)
    assert pr.restore_proof(repo, frozen, private, scratch)['complete']
    assert git(scratch / 'tree-0000', 'show', abandoned + ':reflog-only') == 'retained before reset'
    assert git(repo, 'for-each-ref', '--format=%(refname) %(objectname)') == before
