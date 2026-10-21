"""Real temporary file/lock boundaries; never the machine installation."""
import copy
import json
import os
from pathlib import Path
import stat

import pytest

from dkify import upgrade as u, upgrade_bootstrap as b

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    home = tmp_path / 'home'
    monkeypatch.setenv('DKIFY_HOME', str(home))
    root = tmp_path / 'project'
    root.mkdir()
    target = root / 'owned.txt'
    target.write_bytes(b'old\x00bytes')
    target.chmod(0o751)
    plan = json.loads((REPO / 'tests/fixtures/upgrade/plan.v1.json').read_text())['valid'][0]['document']
    row = plan['projects'][0]
    row['root'] = str(root)
    row['registered'] = True
    plan['projects'] = [row]
    plan['selected_roots'] = [str(root)]
    plan['excluded_roots'] = []
    plan['shared_impact']['affected_roots'] = [str(root)]
    action = {'id': 'owned', 'scope': 'project', 'root': str(root), 'surface': 'project-file',
              'path': 'owned.txt', 'destination': None, 'kind': 'write', 'ownership': 'generated-hash',
              'before': u.fingerprint(target), 'after': u.fingerprint(target, (b'new', 0o640), proposed=True),
              'migration_id': 'sync.preview.v1', 'reason': 'fixture', 'backup_required': True,
              'validation_ids': ['sync'], 'depends_on': []}
    plan['actions'] = [action]
    plan['action_digest'] = u.action_digest(plan)
    return home, target, plan, action


def create(fixture):
    home, target, plan, action = fixture
    return u.Journal.create(home, 'run-1', plan), target, action


@pytest.mark.parametrize('kind', ['plan', 'run', 'install'])
def test_packaged_contracts_match_source(kind):
    relative = f'dk.upgrade.{kind}.v1.json'
    assert (REPO / 'schemas' / relative).read_bytes() == (REPO / 'src/dkify/share/data' / relative).read_bytes()


def test_private_exact_plan_and_truthful_initial_state(fixture):
    journal, _, _ = create(fixture)
    assert journal.plan == fixture[2]
    u.validate_document(journal.run, 'run')
    assert journal.run['consent'] is None
    assert journal.run['runtime_status'] == 'unchanged'
    assert not journal.run['recovery']['verified']
    assert journal.run['projects'][0]['status'] == 'deferred'
    for path in [journal.directory.parent, journal.directory]:
        assert stat.S_IMODE(path.stat().st_mode) == 0o700
    for name in ['plan.json', 'run.json']:
        assert stat.S_IMODE((journal.directory / name).stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        u.Journal.create(fixture[0], 'run-1', fixture[2])


def test_durable_writer_order_and_partial_failure(tmp_path, monkeypatch):
    target = tmp_path.resolve() / 'record'
    target.write_bytes(b'old')
    events = []
    real_sync, real_replace = os.fsync, os.replace
    def sync(fd):
        events.append('directory' if stat.S_ISDIR(os.fstat(fd).st_mode) else 'file')
        real_sync(fd)
    def replace(source, destination):
        assert Path(source).read_bytes() == b'new'
        assert stat.S_IMODE(Path(source).stat().st_mode) == 0o600
        events.append('replace')
        real_replace(source, destination)
    monkeypatch.setattr(os, 'fsync', sync)
    monkeypatch.setattr(os, 'replace', replace)
    b.durable_write(target, b'new')
    assert events == ['file', 'replace', 'directory']
    monkeypatch.setattr(os, 'fsync', lambda fd: (_ for _ in ()).throw(OSError('disk failure')))
    with pytest.raises(OSError):
        b.durable_write(target, b'incomplete')
    assert target.read_bytes() == b'new'
    assert list(tmp_path.iterdir()) == [target]


def test_apply_replay_restore_preserves_bytes_modes(fixture):
    journal, target, action = create(fixture)
    assert journal.apply_file(action, (b'new', 0o640)) == 'applied'
    backup = journal.directory / journal.run['actions'][0]['backup_path']
    assert backup.read_bytes() == b'old\x00bytes'
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert journal.apply_file(action, (b'new', 0o640)) == 'applied'
    assert journal.restore_file(action) == 'restored'
    assert journal.restore_file(action) == 'restored'
    assert target.read_bytes() == b'old\x00bytes'
    assert stat.S_IMODE(target.stat().st_mode) == 0o751


@pytest.mark.parametrize('boundary', ['intent', 'published', 'restored'])
def test_interruption_reconciles_actual_images(fixture, monkeypatch, boundary):
    journal, target, action = create(fixture)
    real = journal._replace
    def interrupted(*args):
        if boundary != 'intent':
            real(*args)
        raise OSError('power interruption')
    if boundary == 'restored':
        journal.apply_file(action, (b'new', 0o640))
    monkeypatch.setattr(journal, '_replace', interrupted)
    with pytest.raises(OSError):
        if boundary == 'restored':
            journal.restore_file(action)
        else:
            journal.apply_file(action, (b'new', 0o640))
    resumed = u.Journal(journal.directory)
    if boundary == 'restored':
        assert resumed.restore_file(action) == 'restored'
    else:
        assert resumed.run['actions'][0]['state'] == 'intent'
        assert resumed.apply_file(action, (b'new', 0o640)) == 'applied'
        assert target.read_bytes() == b'new'


def test_later_edit_preserved_and_backup_errors_distinct(fixture):
    journal, target, action = create(fixture)
    journal.apply_file(action, (b'new', 0o640))
    target.write_bytes(b'user edit')
    assert journal.restore_file(action) == 'conflict'
    assert target.read_bytes() == b'user edit'
    backup = journal.directory / journal.run['actions'][0]['backup_path']
    backup.write_bytes(b'bad backup')
    with pytest.raises(u.DiscoveryError, match='Corrupt'):
        journal.restore_file(action)
    backup.unlink()
    with pytest.raises(u.DiscoveryError, match='Missing'):
        journal.restore_file(action)
    assert target.read_bytes() == b'user edit'


@pytest.mark.parametrize('mutation', ['migration', 'scope', 'identity', 'path', 'duplicate', 'cycle', 'command', 'root'])
def test_recomputed_digest_does_not_authorize_bad_plan(fixture, mutation):
    _, _, plan, action = fixture
    if mutation == 'migration':
        action['migration_id'] = 'evil.execute.v1'
    elif mutation == 'scope':
        action['surface'] = 'tool-install'
    elif mutation == 'identity':
        action['after']['identity'] = '/etc/passwd'
    elif mutation == 'path':
        action['path'] = '../escape'
    elif mutation == 'duplicate':
        duplicate = copy.deepcopy(action)
        duplicate['reason'] = 'distinct entry same ID'
        plan['actions'].append(duplicate)
    elif mutation == 'cycle':
        action['depends_on'] = [action['id']]
    elif mutation == 'command':
        action['validation_ids'] = ['sh -c evil']
    else:
        plan['projects'][0]['registered'] = False
    plan['action_digest'] = u.action_digest(plan)
    with pytest.raises(u.DiscoveryError):
        u.validate_plan(plan)


@pytest.mark.parametrize('link', ['symlink', 'hardlink'])
def test_linked_file_rejected_before_backup(fixture, link):
    journal, target, action = create(fixture)
    other = target.with_name('other')
    target.rename(other)
    if link == 'symlink':
        target.symlink_to(other)
    else:
        os.link(other, target)
    with pytest.raises(ValueError):
        journal.apply_file(action, (b'new', 0o640))
    assert not journal.run['actions']
    assert other.read_bytes() == b'old\x00bytes'


def test_locks_contend_and_stale_pid_is_not_authority(fixture):
    home = fixture[0]
    with b.upgrade_locks(home, [fixture[1].parent]) as descriptor:
        inode = os.fstat(descriptor).st_ino
        with pytest.raises(BlockingIOError):
            with b.upgrade_locks(home):
                pytest.fail('second acquisition succeeded')
    lock = home / 'upgrades/machine.lock'
    lock.write_text('99999999 stale pid')
    with b.upgrade_locks(home) as descriptor:
        assert os.fstat(descriptor).st_ino == inode
    assert lock.exists()


def test_disk_shortage_and_insecure_directory_refused(fixture, monkeypatch):
    monkeypatch.setattr(b.shutil, 'disk_usage', lambda path: type('Space', (), {'free': 0})())
    with pytest.raises(OSError, match='space'):
        create(fixture)
    assert not (fixture[0] / 'upgrades/run-1').exists()
    (fixture[0] / 'upgrades').chmod(0o755)
    with pytest.raises(ValueError, match='0700'):
        create(fixture)


def test_manual_action_or_changed_candidate_not_executable(fixture):
    journal, target, action = create(fixture)
    with pytest.raises(u.DiscoveryError, match='postimage'):
        journal.apply_file(action, (b'evil', 0o640))
    altered = copy.deepcopy(action)
    altered['kind'] = 'manual'
    with pytest.raises(u.DiscoveryError, match='approved'):
        journal.apply_file(altered, (b'new', 0o640))
    assert target.read_bytes() == b'old\x00bytes'


def test_inherited_lock_description_remains_locked_on_parent_close(fixture):
    with b.upgrade_locks(fixture[0]) as descriptor:
        inherited = os.dup(descriptor)
    try:
        with pytest.raises(BlockingIOError):
            with b.upgrade_locks(fixture[0]):
                pytest.fail('close released the inherited lock')
    finally:
        os.close(inherited)
    with b.upgrade_locks(fixture[0]):
        pass


def test_failed_intent_write_cannot_be_skipped_on_same_object_retry(fixture, monkeypatch):
    journal, target, action = create(fixture)
    original = journal.save
    def fail():
        raise OSError('journal full')
    monkeypatch.setattr(journal, 'save', fail)
    with pytest.raises(OSError):
        journal.apply_file(action, (b'new', 0o640))
    assert target.read_bytes() == b'old\x00bytes'
    with pytest.raises(OSError):
        journal.apply_file(action, (b'new', 0o640))
    assert target.read_bytes() == b'old\x00bytes'
    monkeypatch.setattr(journal, 'save', original)
    assert journal.apply_file(action, (b'new', 0o640)) == 'applied'


def test_quarantine_and_absent_file_restore(fixture):
    home, target, plan, action = fixture
    action['kind'] = 'quarantine'
    action['after'] = u.fingerprint(target, None, proposed=True)
    plan['action_digest'] = u.action_digest(plan)
    journal = u.Journal.create(home, 'delete', plan)
    assert journal.apply_file(action, None) == 'applied'
    assert not target.exists()
    assert journal.restore_file(action) == 'restored'
    target.unlink()
    action['kind'] = 'write'
    action['before'] = u.fingerprint(target)
    action['after'] = u.fingerprint(target, (b'created', 0o644), proposed=True)
    action['backup_required'] = False
    plan['action_digest'] = u.action_digest(plan)
    journal = u.Journal.create(home, 'create', plan)
    assert journal.apply_file(action, (b'created', 0o644)) == 'applied'
    assert journal.restore_file(action) == 'restored'
    assert not target.exists()


def test_reverse_dependency_order(fixture):
    home, target, plan, action = fixture
    second = copy.deepcopy(action)
    second['id'] = 'dependent'
    second['path'] = 'second'
    second['depends_on'] = ['owned']
    other = target.with_name('second')
    second['before'] = u.fingerprint(other)
    second['after'] = u.fingerprint(other, (b'two', 0o600), proposed=True)
    plan['actions'].append(second)
    plan['action_digest'] = u.action_digest(plan)
    journal = u.Journal.create(home, 'deps', plan)
    with pytest.raises(u.DiscoveryError, match='dependencies'):
        journal.apply_file(second, (b'two', 0o600))
    journal.apply_file(action, (b'new', 0o640))
    journal.apply_file(second, (b'two', 0o600))
    with pytest.raises(u.DiscoveryError, match='dependent'):
        journal.restore_file(action)
    journal.restore_file(second)
    journal.restore_file(action)
    assert target.read_bytes() == b'old\x00bytes'
    assert not other.exists()


@pytest.mark.parametrize('field', ['excluded_roots', 'input_fingerprints'])
def test_conflicting_duplicate_identities_rejected(fixture, field):
    plan = fixture[2]
    if field == 'excluded_roots':
        root = copy.deepcopy(plan['projects'][0])
        root['root'] += '-excluded'
        plan['projects'].append(root)
        plan[field] = [{'root': root['root'], 'reason': 'one'}, {'root': root['root'], 'reason': 'two'}]
    else:
        duplicate = copy.deepcopy(plan[field][0])
        duplicate['digest'] = 'sha256:' + 'f' * 64
        plan[field].append(duplicate)
    plan['action_digest'] = u.action_digest(plan)
    with pytest.raises(u.DiscoveryError, match='selection'):
        u.validate_plan(plan)


def test_journal_outcomes_must_cover_selected_roots_once(fixture):
    journal, _, _ = create(fixture)
    duplicate = copy.deepcopy(journal.run['projects'][0])
    duplicate['status'] = 'blocked'
    journal.run['projects'].append(duplicate)
    journal.save()
    with pytest.raises(u.DiscoveryError, match='outcomes'):
        u.Journal(journal.directory)
    journal.run['projects'] = []
    journal.save()
    with pytest.raises(u.DiscoveryError, match='outcomes'):
        u.Journal(journal.directory)
