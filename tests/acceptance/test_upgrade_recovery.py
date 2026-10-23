"""Actual dkify/PyYAML reconstruction; every installer root is private and offline."""
import base64
import csv
from contextlib import suppress
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import threading
import time

import pytest

from dkify import proc, upgrade as u, upgrade_bootstrap as b

REPO = Path(__file__).resolve().parents[2]


def actual_distributions(root, package=None):
    """Assemble the actual checkout package and installed native dependency, no fake CLI."""
    import yaml

    if not yaml.__with_libyaml__:
        pytest.skip('Actual native recovery requires LibYAML; this interpreter has pure Python PyYAML only')
    site = root / 'lib' / f'python{sys.version_info.major}.{sys.version_info.minor}' / 'site-packages'
    site.mkdir(parents=True)
    shutil.copytree(package or REPO / 'src/dkify', site / 'dkify', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    dkify = importlib.metadata.distribution('dkify')
    metadata = site / f'dkify-{dkify.version}.dist-info'
    metadata.mkdir()
    for name in ('METADATA', 'entry_points.txt'):
        (metadata / name).write_text(dkify.read_text(name))
    (metadata / 'WHEEL').write_text('Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
    record = io.StringIO()
    writer = csv.writer(record)
    for path in sorted(site.rglob('*')):
        if path.is_file():
            data = path.read_bytes()
            writer.writerow([str(path.relative_to(site)), 'sha256=' + base64.urlsafe_b64encode(
                hashlib.sha256(data).digest()).rstrip(b'=').decode(), len(data)])
    writer.writerow([metadata.name + '/RECORD', '', ''])
    (metadata / 'RECORD').write_text(record.getvalue())
    yaml = importlib.metadata.distribution('PyYAML')
    for name in {Path(str(path)).parts[0] for path in yaml.files if '..' not in Path(str(path)).parts}:
        source = Path(yaml.locate_file(name))
        if source.is_dir():
            shutil.copytree(source, site / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    return site


def prepare(root, site=None, python=None, receipt=None):
    root = root.resolve()
    site = site or actual_distributions(root / 'source')
    python = python or Path(sys._base_executable).resolve()
    receipt = json.loads(json.dumps(receipt or u.receipt('uv-tool')))
    receipt.update(environment=str(root / 'tools/dkify'), executable=str(root / 'bin/dkify'),
                   artifact_digest=u._content_digest(site / 'dkify', bytecode=True, allow_hardlinks=True))
    # Isolated test receipt; source discovery is covered separately, never touches a real install.
    receipt['source'].update(repository=u.UPSTREAM, commit=receipt['source']['commit'] or 'a' * 40)
    evidence_path = b.prepare_recovery(root / 'recovery', receipt, site, python, Path(shutil.which('uv')))
    request, command = b.recovery_request(evidence_path, root / 'home')
    return evidence_path, request, command


def run_helper(command, request):
    env = json.loads(b.read_private(request))['environment']
    return proc.run(command, cwd=request.parent, env=env, timeout=60, reap=0)


def test_actual_distribution_missing_environment_recovers_offline(tmp_path):
    (tmp_path / 'tools').mkdir(mode=0o755)
    (tmp_path / 'bin').mkdir(mode=0o755)
    evidence, request, command = prepare(tmp_path)
    assert not (tmp_path / 'tools/dkify').exists()
    result = run_helper(command, request)
    assert result[0] == 0, result
    assert (tmp_path / 'tools').stat().st_mode & 0o777 == 0o755
    assert (tmp_path / 'bin').stat().st_mode & 0o777 == 0o755
    document = b.load_evidence(evidence)
    restored = tmp_path / 'tools/dkify' / document['site_relative']
    assert u._content_digest(restored / 'dkify', bytecode=True, allow_hardlinks=True) == document['installed']['artifact_digest']
    direct = json.loads(next(restored.glob('dkify-*.dist-info/direct_url.json')).read_text())
    wheel = next(a['path'] for a in document['artifacts'] if Path(a['path']).name.startswith('dkify-'))
    assert b.retained_source(evidence, restored, {'name': 'dkify', 'path': wheel}, direct) == document['installed']
    assert run_helper(command, request)[0] == 0
    assert json.loads(b.read_private(request.parent / 'runtime-state.json'))['status'] == 'verified'
    shutil.rmtree(tmp_path / 'tools/dkify')
    assert run_helper(command, request)[0] == 0


def test_real_legacy_snapshot_offline_recovery(tmp_path):
    fixture = REPO / '.dk/runs/actual-legacy-install'
    if not fixture.exists():
        pytest.skip('Optional captured legacy installation; portable actual-package proof runs above')
    config = json.loads((fixture / 'fixture.json').read_text())
    receipt = json.loads((fixture / 'original-receipt.json').read_text())
    evidence, request, command = prepare(tmp_path, fixture / 'lib/python3.12/site-packages',
                                         Path(config['base_python']), receipt)
    result = run_helper(command, request)
    assert result[0] == 0, result
    doc = b.load_evidence(evidence)
    assert doc['runtime_versions'] == ['3.12.14', '6.0.3']
    assert doc['installed']['artifact_digest'] == receipt['artifact_digest']
    assert not (tmp_path / 'tools/dkify/lib/python3.12/site-packages/dkify/_build.json').exists()


def test_corrupt_retained_wheel_does_not_start_installer(tmp_path):
    evidence, request, command = prepare(tmp_path)
    artifact = Path(b.load_evidence(evidence)['artifacts'][0]['path'])
    b.durable_write(artifact, b'corrupt')
    result = run_helper(command, request)
    assert result[0] != 0
    assert not (tmp_path / 'tools/dkify').exists()
    assert not (request.parent / 'runtime-state.json').exists()


def observe_runtime_state(path):
    """Discard only a replaced snapshot; the watcher's original deadline bounds retries."""
    try:
        data = b.read_private(path)
    except ValueError as exc:
        if str(exc) != 'Replaced upgrade artifact during read':
            raise
        return {}
    return json.loads(data)


def test_observe_runtime_state_retries_replaced_snapshot(tmp_path, monkeypatch):
    path = tmp_path / 'runtime-state.json'
    state = {'status': 'running', 'pgid': 123}
    calls = []

    def read_private(requested):
        assert requested == path
        calls.append(requested)
        if len(calls) == 1:
            raise ValueError('Replaced upgrade artifact during read')
        return json.dumps(state).encode()

    monkeypatch.setattr(b, 'read_private', read_private)
    assert observe_runtime_state(path) == {}
    assert observe_runtime_state(path) == state
    assert len(calls) == 2


@pytest.mark.parametrize('error', [
    ValueError('Upgrade file must be owned and private (0600)'),
    ValueError('Replaced upgrade artifact during read: unexpected detail'),
    FileNotFoundError('Journal disappeared'),
])
def test_observe_runtime_state_propagates_other_read_errors(tmp_path, monkeypatch, error):
    def read_private(path):
        raise error

    monkeypatch.setattr(b, 'read_private', read_private)
    with pytest.raises(type(error)) as caught:
        observe_runtime_state(tmp_path / 'runtime-state.json')
    assert caught.value is error


def test_observe_runtime_state_rejects_malformed_json(tmp_path, monkeypatch):
    monkeypatch.setattr(b, 'read_private', lambda path: b'{"status":')
    with pytest.raises(json.JSONDecodeError):
        observe_runtime_state(tmp_path / 'runtime-state.json')


@pytest.mark.parametrize('legacy', [False, True])
def test_kill_helper_during_live_uv_install_then_reconstruct(tmp_path, legacy):
    if legacy:
        fixture = REPO / '.dk/runs/actual-legacy-install'
        if not fixture.exists():
            pytest.skip('Additional legacy proof requires captured installation')
        config = json.loads((fixture / 'fixture.json').read_text())
        receipt = json.loads((fixture / 'original-receipt.json').read_text())
        evidence, request, command = prepare(tmp_path, fixture / 'lib/python3.12/site-packages',
                                             Path(config['base_python']), receipt)
    else:
        evidence, request, command = prepare(tmp_path)
    state_path = request.parent / 'runtime-state.json'
    import platform

    retained = b.load_evidence(evidence)
    observations = {'platform': platform.platform(), 'uv': retained['uv_version'],
                    'runtime_versions': retained['runtime_versions'],
                    'package_digest': retained['installed']['artifact_digest']}
    environment = tmp_path.resolve() / 'tools/dkify'
    bin_dir = tmp_path.resolve() / 'bin'
    required = {'@launcher', 'uv-receipt.toml', retained['site_relative'] + '/dkify/__init__.py'}
    expected = retained['environment_images'][0]
    assert required <= expected.keys()
    retained_bytes = {path: path.read_bytes() for path in (evidence, request)}
    observations['snapshots'] = []
    failures = []

    def interrupt():
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if state_path.exists():
                    state = observe_runtime_state(state_path)
                    if state.get('pgid') and environment.exists():
                        pgid = state['pgid']
                        observations['pgid'] = pgid
                        os.killpg(pgid, signal.SIGSTOP)
                        status = proc.run(['/bin/ps', '-p', str(pgid), '-o', 'ppid=,stat=,comm='],
                                          cwd=tmp_path, timeout=5)[1].decode().strip().split(maxsplit=2)
                        assert len(status) == 3 and Path(status[2]).name == 'uv', status
                        assert 'T' in status[1], ('Installer was not stopped', status)
                        # A marker alone can coexist with another half-written file. Accept only
                        # a measured, image-compatible *incomplete* tree while actual uv is stopped.
                        # Rejected observations are retained; no file or recovery image is rewritten.
                        try:
                            current = b.environment_image(environment, bin_dir)
                        except ValueError as exc:
                            observations['snapshots'].append({'unreadable_image': str(exc)})
                            os.killpg(pgid, signal.SIGCONT)
                            assert len(observations['snapshots']) < 100, observations
                            continue
                        missing = sorted(required - current.keys())
                        conflicts = {rel: row for rel, row in current.items()
                                     if not any(image.get(rel) == row for image in retained['environment_images'])}
                        observations['snapshots'].append({'files': len(current), 'missing': missing,
                                                          'conflicts': conflicts})
                        assert current and missing, ('Missed incomplete installer boundary', observations)
                        if conflicts:
                            os.killpg(pgid, signal.SIGCONT)
                            assert len(observations['snapshots']) < 100, observations
                            continue
                        b.check_environment(retained)
                        observations.update(uv_running=True, stopped_image=current,
                                            installed_files=len(current), missing_required=missing)
                        # Direct evidence of uv and every currently existing descendant's session.
                        table = proc.run(['/bin/ps', '-axo', 'pid=,ppid=,pgid=,comm='],
                                         cwd=tmp_path, timeout=5)[1].decode().splitlines()
                        rows = [line.split(maxsplit=3) for line in table if len(line.split(maxsplit=3)) == 4]
                        descendants = {pgid}
                        for _ in rows:
                            descendants.update(int(r[0]) for r in rows if int(r[1]) in descendants)
                        assert all(int(r[2]) == pgid for r in rows if int(r[0]) in descendants)
                        observations['descendants'] = sorted(descendants)
                        if sys.platform == 'darwin':
                            fds = proc.run(['/usr/sbin/lsof', '-a', '-p', str(pgid), '-d', '0', '-Fn'],
                                           cwd=tmp_path, timeout=5)[1].decode()
                            observations['uv_lock_fd0'] = str(tmp_path.resolve() / 'home/upgrades/machine.lock') in fds
                            assert observations['uv_lock_fd0'], fds
                        with pytest.raises(BlockingIOError):
                            with b.upgrade_locks(tmp_path.resolve() / 'home'):
                                pytest.fail('Live installer lost the machine lock')
                        observations['live_lock_excludes_recovery'] = True
                        os.kill(int(status[0]), signal.SIGKILL)
                        return
                time.sleep(0.001)
            raise AssertionError('Did not observe live uv installation mutation')
        except BaseException as exc:
            failures.append(exc)
            if observations.get('pgid'):
                with suppress(ProcessLookupError):
                    os.killpg(observations['pgid'], signal.SIGKILL)

    watcher = threading.Thread(target=interrupt)
    watcher.start()
    interrupted = run_helper(command, request)
    watcher.join(25)
    assert not watcher.is_alive()
    assert not failures, failures
    assert interrupted[0] != 0, interrupted
    assert observations['uv_running']
    assert json.loads(b.read_private(state_path))['status'] == 'running'
    # A cooperating recovery must not race the stopped installer, even after its parent died.
    if proc.alive(observations['pgid']):
        assert run_helper(command, request)[0] != 0
    deadline = time.monotonic() + 10
    while proc.alive(observations['pgid']) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not proc.alive(observations['pgid']), 'Watchdog left the actual uv group alive'
    observations['group_dead_after_parent_loss'] = True
    assert b.environment_image(environment, bin_dir) == observations['stopped_image']
    assert all(path.read_bytes() == data for path, data in retained_bytes.items())
    recovered = run_helper(command, request)
    assert recovered[0] == 0, recovered
    assert json.loads(b.read_private(state_path))['status'] == 'verified'
    assert u._content_digest(environment / retained['site_relative'] / 'dkify',
                             bytecode=True, allow_hardlinks=True) == retained['installed']['artifact_digest']
    assert all(path.read_bytes() == data for path, data in retained_bytes.items())
    observations['offline_reconstructed'] = True
    b.durable_json(tmp_path.resolve() / 'proof.json', observations)


@pytest.mark.parametrize('contents', [b'', b'unrecognized partial write'])
def test_unrecognized_partial_file_refuses_recovery_and_preserves_artifacts(tmp_path, contents):
    from conftest import snapshot

    evidence, request, command = prepare(tmp_path)
    retained = b.load_evidence(evidence)
    environment = tmp_path / 'tools/dkify'
    changed = environment / retained['site_relative'] / '_virtualenv.pth'
    rel = str(changed.relative_to(environment))
    assert retained['environment_images'][0][rel]['digest'] != b.digest(contents)
    # Reproduce create-before-write deterministically, without rewriting a retained image.
    changed.parent.mkdir(parents=True)
    changed.write_bytes(contents)
    changed.chmod(0o644)
    partial_image = b.environment_image(environment, tmp_path / 'bin')
    assert partial_image[rel] == {'mode': 0o644, 'digest': b.digest(contents)}
    assert {name for name, row in partial_image.items()
            if not any(image.get(name) == row for image in retained['environment_images'])} == {rel}
    before = snapshot(request.parent, skip=())
    result = run_helper(command, request)
    assert result[0] != 0, result
    diagnostic = 'Runtime recovery conflict; preserve subsequent edit: ' + rel
    assert diagnostic.encode() in result[2], result
    assert b'Installing verified runtime offline' not in result[1]
    assert not (request.parent / 'runtime-state.json').exists()
    assert changed.read_bytes() == contents
    assert b.environment_image(environment, tmp_path / 'bin') == partial_image
    assert snapshot(request.parent, skip=()) == before
    assert b.load_evidence(evidence) == retained


def test_candidate_private_copy_activation_and_old_recovery(tmp_path, monkeypatch):
    evidence, request, recover = prepare(tmp_path)
    assert run_helper(recover, request)[0] == 0
    original = b.load_evidence(evidence)
    source = tmp_path.resolve() / 'reviewed'
    shutil.copytree(REPO / 'src/dkify', source / 'src/dkify', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (source / '.git').mkdir()
    (source / '.git/HEAD').write_text('b' * 40 + '\n')
    target = u.receipt('checkout')
    target.update(environment=str(source), artifact_digest=u._content_digest(source))
    target['source'].update(repository=u.UPSTREAM, requested_ref='main', commit='b' * 40)
    original_checked = b.checked

    def offline_builder(argv, **kwargs):
        if 'build' in argv and '--wheel' in argv:
            work = Path(argv[-1])
            assert not (source / 'src/dkify/_build.json').exists()
            site = actual_distributions(tmp_path / 'test-builder', work / 'src/dkify')
            artifacts = b.retain_distributions(site, tmp_path.resolve() / 'test-builder-wheels')
            wheel = next(a['path'] for a in artifacts if Path(a['path']).name.startswith('dkify-'))
            shutil.copyfile(wheel, Path(argv[argv.index('--out-dir') + 1]) / Path(wheel).name)
            return b''
        return original_checked(argv, **kwargs)

    monkeypatch.setattr(b, 'checked', offline_builder)
    b.prepare_candidate(evidence, target)
    assert u._content_digest(source) == target['artifact_digest']
    activate_request, activate = b.recovery_request(evidence, tmp_path.resolve() / 'home', activate=True)
    activated = run_helper(activate, activate_request)
    if not b.activation_support(original)['supported']:
        assert activated[0] != 0
        return
    assert activated[0] == 0, activated
    installed = tmp_path / 'tools/dkify' / original['site_relative'] / 'dkify'
    assert json.loads((installed / '_build.json').read_text())['sha'] == 'b' * 40
    assert run_helper(recover, request)[0] == 0
    assert u._content_digest(installed, bytecode=True, allow_hardlinks=True) == original['installed']['artifact_digest']


def test_parent_lock_is_forwarded_without_reacquisition(tmp_path):
    evidence, request, command = prepare(tmp_path)
    env = json.loads(b.read_private(request))['environment']
    with b.upgrade_locks(tmp_path.resolve() / 'home') as descriptor:
        result = proc.run(command, cwd=request.parent, env=env, stdin=descriptor, input=None, timeout=60)
        assert result[0] == 0, result
        with pytest.raises(BlockingIOError):
            with b.upgrade_locks(tmp_path.resolve() / 'home'):
                pytest.fail('Inherited helper release unlocked the parent')


def test_ambiguous_launch_requires_manual_recovery(tmp_path):
    _, request, command = prepare(tmp_path)
    b.durable_json(request.parent / 'runtime-state.json',
                   {'request': b.digest(b.read_private(request)), 'request_path': str(request), 'status': 'starting'})
    result = run_helper(command, request)
    assert result[0] != 0
    assert b'Ambiguous interrupted launch' in result[2]
    assert not (tmp_path / 'tools/dkify').exists()


@pytest.mark.parametrize('edit', ['package', 'extra-env', 'extra-metadata', 'metadata', 'mode', 'launcher', 'record'])
def test_direct_recovery_preserves_subsequent_runtime_edits(tmp_path, edit):
    evidence, request, command = prepare(tmp_path)
    assert run_helper(command, request)[0] == 0
    retained = b.load_evidence(evidence)
    environment = tmp_path / 'tools/dkify'
    site = environment / retained['site_relative']
    metadata = next(site.glob('dkify-*.dist-info'))
    if edit == 'package':
        changed = site / 'dkify/__init__.py'
        changed.write_bytes(changed.read_bytes() + b'\n# user edit\n')
    elif edit == 'extra-env':
        changed = environment / 'my-important-notes.txt'
        changed.write_text('user notes')
    elif edit == 'extra-metadata':
        changed = metadata / 'notes.txt'
        changed.write_text('user notes')
    elif edit == 'metadata':
        changed = metadata / 'METADATA'
        changed.write_bytes(changed.read_bytes() + b'\nCustom: user edit\n')
    elif edit == 'mode':
        changed = site / 'dkify'
        changed.chmod(0o700)
    elif edit == 'launcher':
        changed = tmp_path / 'bin/dkify'
        changed.unlink()
        changed.symlink_to('/usr/bin/true')
    else:
        changed = metadata / 'RECORD'
        changed.write_text(changed.read_text().replace('../../../bin/dkify,sha256=', '../../../bin/dkify,sha1='))
    before = (changed.lstat().st_mode, os.readlink(changed) if changed.is_symlink() else
              changed.read_bytes() if changed.is_file() else None)
    result = run_helper(command, request)
    assert result[0] != 0
    assert (changed.lstat().st_mode, os.readlink(changed) if changed.is_symlink() else
            changed.read_bytes() if changed.is_file() else None) == before


def test_complete_real_legacy_environment_is_known_owned_state(tmp_path):
    fixture = REPO / '.dk/runs/actual-complete-legacy'
    if not fixture.exists():
        pytest.skip('Additional full legacy environment proof requires captured installation')
    config = json.loads((fixture / 'fixture.json').read_text())
    partial = REPO / '.dk/runs/actual-legacy-install'
    original = json.loads((partial / 'original-receipt.json').read_text())
    base = json.loads((partial / 'fixture.json').read_text())
    root = tmp_path.resolve()
    environment = root / 'tools/dkify'
    shutil.copytree(fixture / 'environment', environment, symlinks=True,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    bin_dir = root / 'bin'
    bin_dir.mkdir(mode=0o755)
    (bin_dir / 'dkify').symlink_to(environment / 'bin/dkify')
    old_environment = Path(original['environment'])
    old_bin = Path(original['executable']).parent
    for path in [environment / 'pyvenv.cfg', environment / 'uv-receipt.toml', *(environment / 'bin').iterdir()]:
        if path.is_file() and not path.is_symlink():
            path.write_bytes(path.read_bytes().replace(str(old_environment).encode(), str(environment).encode())
                             .replace(str(old_bin).encode(), str(bin_dir).encode()))
    site = environment / 'lib/python3.12/site-packages'
    record = site / 'dkify-3.10.0.dist-info/RECORD'
    rows = list(csv.reader(record.read_text().splitlines()))
    launcher = (environment / 'bin/dkify').read_bytes()
    for row in rows:
        if row[0] == '../../../bin/dkify':
            row[1:] = ['sha256=' + base64.urlsafe_b64encode(hashlib.sha256(launcher).digest()).rstrip(b'=').decode(), str(len(launcher))]
    stream = io.StringIO()
    csv.writer(stream).writerows(rows)
    record.write_text(stream.getvalue())
    evidence, request, command = prepare(root, site, Path(base['base_python']), original)
    result = run_helper(command, request)
    assert result[0] == 0, result
    assert b.load_evidence(evidence)['installed']['artifact_digest'] == original['artifact_digest']


def test_direct_recovery_refuses_dangling_environment_link(tmp_path):
    _, request, command = prepare(tmp_path)
    environment = tmp_path / 'tools/dkify'
    missing = tmp_path / 'foreign-missing'
    environment.symlink_to(missing, target_is_directory=True)
    result = run_helper(command, request)
    assert result[0] != 0
    assert environment.is_symlink() and environment.readlink() == missing
    assert not missing.exists()
    assert not (request.parent / 'runtime-state.json').exists()


@pytest.fixture
def publication(tmp_path, monkeypatch):
    from types import SimpleNamespace
    home = tmp_path / 'machine'
    monkeypatch.setenv('DKIFY_HOME', str(home))
    share = home / 'share'
    share.mkdir(parents=True)
    (share / 'owned').write_text('old')
    (share / 'entries').mkdir()
    (share / 'entries/cache').write_text('preserved cache')
    source = tmp_path / 'candidate'
    (source / 'src/dkify/share').mkdir(parents=True)
    (source / 'src/dkify/share/owned').write_text('candidate')
    current = u.receipt('uv-tool')
    current.update(environment=str(tmp_path / 'old-tool'), artifact_digest='sha256:' + 'a' * 64)
    current['share']['content_digest'] = u.share_digest(share)
    target = u.receipt('staged-source')
    target['environment'] = str(source)
    target['source'].update(commit='b' * 40, repository=u.UPSTREAM, version='3.10.1')
    actions = u.machine_actions(current, target)
    directory = home / 'upgrades/publication'
    b.private_directory(directory)
    journal = SimpleNamespace(directory=directory, plan={'current': current, 'target': target},
                              ordered=[a for a in actions if a['id'] == 'machine-share'])
    return journal, share


def test_shared_publication_rechecks_after_staging_and_keeps_editor_bytes(publication, monkeypatch):
    journal, share = publication
    prepare = u.staged_share
    def edit_after_staging(*args):
        prepare(*args)
        (share / 'owned').write_text('edited during preparation')
    monkeypatch.setattr(u, 'staged_share', edit_after_staging)
    with pytest.raises(u.DiscoveryError, match='changed before publication'):
        u.publish_machine(journal)
    assert (share / 'owned').read_text() == 'edited during preparation'
    assert not (journal.directory / 'machine-share-old').exists()


def test_shared_publication_resumes_between_renames_and_preserves_cache(publication, monkeypatch):
    journal, share = publication
    replace = os.replace
    def interrupt(source, destination):
        replace(source, destination)
        if source == share:
            raise OSError('interrupted after retaining beforeimage')
    with monkeypatch.context() as context:
        context.setattr(os, 'replace', interrupt)
        with pytest.raises(OSError, match='interrupted'):
            u.publish_machine(journal)
    assert not share.exists()
    assert u.publish_machine(journal)
    assert (share / 'owned').read_text() == 'candidate'
    assert (share / 'entries/cache').read_text() == 'preserved cache'
    assert u.publish_machine(journal) is False
    assert u.publish_machine(journal, rollback=True)
    assert (share / 'owned').read_text() == 'old'
    assert (share / 'entries/cache').read_text() == 'preserved cache'
    assert u.publish_machine(journal, rollback=True) is False


def test_shared_recovery_preserves_subsequent_edits(publication):
    journal, share = publication
    u.publish_machine(journal)
    (share / 'owned').write_text('user edit after publication')
    with pytest.raises(u.DiscoveryError, match='conflict'):
        u.publish_machine(journal, rollback=True)
    assert (share / 'owned').read_text() == 'user edit after publication'
    assert (journal.directory / 'machine-share-old/owned').read_text() == 'old'


def test_hook_shim_quotes_installation_paths_without_shell_expansion(tmp_path):
    environment = tmp_path / 'tool $(touch injected) `touch also-injected` "quoted"'
    (environment / 'bin').mkdir(parents=True)
    python = environment / 'bin/python'
    python.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    python.chmod(0o755)
    data, mode = u.shim_value({'environment': str(environment)})
    shim = tmp_path / 'shim'
    shim.write_bytes(data)
    shim.chmod(mode)
    result = proc.run([str(shim), 'literal argument'], cwd=tmp_path, timeout=5)
    assert result[:2] == (0, b'-m\ndkify\nliteral argument\n')
    assert not (tmp_path / 'injected').exists() and not (tmp_path / 'also-injected').exists()


def reviewable_publication(journal):
    journal.plan.update(action_digest='sha256:' + 'a' * 64, selected_roots=[], excluded_roots=[],
                        required_consents=[], shared_impact={}, actions=journal.ordered)
    journal.plan['current']['executable'] = str(journal.directory / 'bin/dkify')
    journal.run = {'runtime_status': 'verified', 'state': 'partial', 'recovery': {'available': True},
                   'findings': [], 'consent': {'action_digest': journal.plan['action_digest'], 'granted': []}}
    journal._record = lambda action: None
    journal.save = lambda: None
    return journal


def test_rollback_review_checks_backups_and_current_conflicts_read_only(publication):
    from conftest import snapshot
    journal, share = publication
    reviewable_publication(journal)
    u.publish_machine(journal)
    before = snapshot(share.parent)
    row = u.operation_review(journal.plan, 'rollback', journal)['actions'][0]
    assert row['outcome'] == 'remaining' and row['backup']['valid'] is True
    assert row['after'] == journal.ordered[0]['before']
    assert snapshot(share.parent) == before
    (journal.directory / 'machine-share-old/owned').write_text('damaged backup')
    before = snapshot(share.parent)
    row = u.operation_review(journal.plan, 'rollback', journal)['actions'][0]
    assert row['outcome'] == 'conflict' and row['backup']['valid'] is False
    assert 'backup' in row['conflict']
    assert snapshot(share.parent) == before


def test_controller_counts_failed_publication_after_first_rename(publication, monkeypatch, capsys):
    from contextlib import nullcontext
    journal, share = publication
    reviewable_publication(journal)
    u.publish_machine(journal)
    monkeypatch.setenv('DKIFY_UPGRADE_JSON', '1')
    monkeypatch.setattr(u, 'Journal', lambda directory: journal)
    monkeypatch.setattr(u, 'inventory', lambda: [])
    monkeypatch.setattr(u, 'action_digest', lambda plan: journal.plan['action_digest'])
    monkeypatch.setattr(b, 'upgrade_locks', lambda *args: nullcontext(0))
    monkeypatch.setattr(b, 'load_evidence', lambda path: {'installed': journal.plan['current'],
                                                       'candidate': {'target': journal.plan['target']}})
    replace = os.replace
    def fail_after_move(source, destination):
        replace(source, destination)
        if source == share:
            raise OSError('injected failure after moving the published share')
    monkeypatch.setattr(os, 'replace', fail_after_move)
    assert u.controller_main(str(journal.directory), 'rollback') == 1
    result = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert result['changed'] is True and result['state'] == 'recovery-required'
    assert not share.exists()
    assert (journal.directory / 'machine-share-old/owned').read_text() == 'old'


@pytest.mark.parametrize('operation', ['apply', 'resume'])
def test_controller_stale_preflight_preserves_concurrent_editor_bytes(publication, monkeypatch, capsys, operation):
    from contextlib import nullcontext
    journal, share = publication
    reviewable_publication(journal)
    u.publish_machine(journal)
    monkeypatch.setenv('DKIFY_UPGRADE_JSON', '1')
    monkeypatch.setattr(u, 'Journal', lambda directory: journal)
    monkeypatch.setattr(u, 'inventory', lambda: [])
    monkeypatch.setattr(u, 'action_digest', lambda plan: journal.plan['action_digest'])
    monkeypatch.setattr(b, 'upgrade_locks', lambda *args: nullcontext(0))
    monkeypatch.setattr(b, 'load_evidence', lambda path: {'installed': journal.plan['current'],
                                                       'candidate': {'target': journal.plan['target']}})
    def edit_during_preflight(*args):
        (share / 'owned').write_text('concurrent editor bytes')
        raise u.DiscoveryError('Inputs changed during reassessment', 'upgrade.stale-plan')
    monkeypatch.setattr(u, 'fresh_plan', edit_during_preflight)
    assert u.controller_main(str(journal.directory), operation) == 2
    result = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert result['code'] == 'upgrade.stale-plan' and result['changed'] is False
    assert result['state'] == 'partial' and result['runtime_status'] == 'verified'
    assert journal.run['state'] == 'partial' and journal.run['findings'] == []
    assert (share / 'owned').read_text() == 'concurrent editor bytes'


def test_recovery_clears_an_environment_uv_never_finished(tmp_path, monkeypatch):
    """uv killed before it wrote pyvenv.cfg leaves bin/python and no venv marker; reinstalling over that makes uv
    take the leftover for a system interpreter and write into the base Python (found 23 Oct, intermittent tests).
    Deterministic and contained: the installer and probe are stubbed, only the tree at launch time is observed."""
    evidence, request, command = prepare(tmp_path)
    assert run_helper(command, request)[0] == 0
    environment = tmp_path / 'tools/dkify'
    for leftover in ('pyvenv.cfg', 'lib', 'bin/dkify'):
        target = environment / leftover
        shutil.rmtree(target) if target.is_dir() else target.unlink()
    (tmp_path / 'bin/dkify').unlink()
    assert (environment / 'bin/python').is_symlink() and not (environment / 'pyvenv.cfg').exists()
    launched = []
    monkeypatch.setattr(b, 'checked', lambda *a, **k: launched.append((environment / 'pyvenv.cfg').exists() or not environment.exists()) or b'')
    monkeypatch.setattr(b, 'probe_runtime', lambda *a: None)
    monkeypatch.setattr(sys, 'argv', ['helper', 'recover', str(request)])
    assert b.helper_main() == 0
    assert launched == [True], 'the installer was launched over an environment without pyvenv.cfg'
