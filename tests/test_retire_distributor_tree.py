"""Legacy distributor retirement preserves every unproven byte and link. [NOLOG]"""
import hashlib
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner
from dkify.cli import app


def retire(root, dry=False, register=None):
    from dkify.scaffold.retirement import retire_tree
    return retire_tree(root, '.dk/distributor', register or {}, dry)


def tree(root):
    target = root / '.dk/distributor'
    target.mkdir(parents=True)
    return target


def test_unknown_and_venv_links_are_backed_up(tmp_path):
    target = tree(tmp_path)
    (target / '.venv').mkdir()
    (target / '.venv/custom').write_bytes(b'local\x00bytes')
    outside = tmp_path / 'outside'
    outside.write_text('untouched')
    (target / '.venv/python').symlink_to(outside)
    (target / 'broken').symlink_to('missing')
    result = retire(tmp_path)
    assert not result.kept
    assert not target.exists()
    assert len(result.backed_up) == 3
    saved = tmp_path / result.backed_up['.dk/distributor/.venv/custom']
    assert saved.read_bytes() == b'local\x00bytes'
    assert os.readlink(tmp_path / result.backed_up['.dk/distributor/.venv/python']) == str(outside)
    assert outside.read_text() == 'untouched'


def test_pristine_only_is_deleted_without_backup(tmp_path):
    target = tree(tmp_path)
    (target / 'known').write_bytes(b'known')
    result = retire(tmp_path, register={'known': {hashlib.sha256(b'known').hexdigest()}})
    assert result.deleted == ['.dk/distributor/known']
    assert not result.backed_up and not result.kept
    assert not (tmp_path / '.dk/.upgrade-backup').exists()


@pytest.mark.parametrize('fixture', ['rc1_project', 'scaffold_251', 'scaffold_260'])
def test_historical_upgrade_retires_whole_tree(request, fixture):
    root = request.getfixturevalue(fixture)
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 0, result.output
    assert not (root / '.dk/distributor').exists()
    assert not (root / '.dk/make/distributor.mk').exists()
    assert not list((root / '.dk/.upgrade-backup').glob('*/.dk/distributor'))
    result = CliRunner().invoke(app, ['upgrade', '--check'])
    assert result.exit_code == 0, result.output


def snapshot(root):
    result = {}
    for parent, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(parent) / name
            info = path.lstat()
            result[str(path.relative_to(root))] = (
                info.st_mode, info.st_mtime_ns,
                os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else None)
    return result


@pytest.mark.parametrize('fixture', ['rc1_project', 'scaffold_251', 'scaffold_260'])
@pytest.mark.parametrize('enabled', [True, False])
def test_check_is_pure_and_apply_converges(request, fixture, enabled):
    root = request.getfixturevalue(fixture)
    from dkify.config import read_config, write_config
    config_path = root / '.dk/config.yaml'
    config_path.write_text(config_path.read_text() + '\n# my upgrade note\n')
    cfg = read_config(root)
    cfg['distributor']['mode'] = 'on' if enabled else 'off'
    write_config(root, cfg)
    target = root / '.dk/distributor'
    (target / 'notes.md').write_text('my notes')
    (target / '.venv').mkdir(exist_ok=True)
    (target / '.venv/custom').write_text('venv edit')
    before = snapshot(root)
    result = CliRunner().invoke(app, ['upgrade', '--check'])
    assert result.exit_code == 1, result.output
    assert 'would retire .dk/distributor/' in result.output
    assert 'notes.md' in result.output and '.venv/custom' in result.output
    assert snapshot(root) == before
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 0, result.output
    assert not target.exists()
    assert '.upgrade-backup/' in result.output
    assert '# my upgrade note' in config_path.read_text()
    assert next((root / '.dk/.upgrade-backup').glob('*/.dk/distributor/notes.md')).read_text() == 'my notes'
    result = CliRunner().invoke(app, ['upgrade', '--check'])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize('ancestor', ['.dk', '.dk/.upgrade-backup'])
def test_linked_ancestry_is_refused(tmp_path, ancestor):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (tmp_path / '.dk').mkdir(exist_ok=True)
    link = tmp_path / ancestor
    if link.is_dir():
        link.rmdir()
    link.symlink_to(outside, target_is_directory=True)
    target = tmp_path / '.dk/distributor'
    target.mkdir()
    (target / 'notes').write_text('preserve')
    before = snapshot(tmp_path)
    result = retire(tmp_path)
    assert result.kept
    assert snapshot(tmp_path) == before


def test_linked_root_is_refused(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'keep').write_text('keep')
    (tmp_path / '.dk').mkdir()
    (tmp_path / '.dk/distributor').symlink_to(outside, target_is_directory=True)
    assert retire(tmp_path).kept
    assert (outside / 'keep').read_text() == 'keep'


def test_external_directory_link_is_saved_without_traversing(tmp_path):
    target = tree(tmp_path)
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'keep').write_text('keep')
    (target / 'directory').symlink_to(outside, target_is_directory=True)
    result = retire(tmp_path)
    assert not result.kept
    assert (tmp_path / result.backed_up['.dk/distributor/directory']).is_symlink()
    assert (outside / 'keep').read_text() == 'keep'


@pytest.mark.parametrize('fault', ['copy', 'verify', 'source'])
def test_backup_failure_leaves_every_original(tmp_path, monkeypatch, fault):
    from dkify.scaffold import retirement as module
    target = tree(tmp_path)
    (target / 'a').write_text('a')
    (target / 'b').write_text('b')
    original = module._copy
    def failing(root, rel, saved, expected):
        if fault == 'copy':
            raise OSError('injected copy failure')
        original(root, rel, saved, expected)
        if fault == 'verify':
            (root / saved).write_text('corrupt')
        else:
            (root / rel).write_text('concurrent edit')
    monkeypatch.setattr(module, '_copy', failing)
    result = retire(tmp_path)
    assert result.kept
    assert (target / 'a').exists() and (target / 'b').exists()
    if fault != 'source':
        assert (target / 'a').read_text() == 'a'


def test_interrupted_delete_retries_without_overwriting_backup(tmp_path, monkeypatch):
    from dkify.scaffold import retirement as module
    target = tree(tmp_path)
    (target / 'a').write_text('first')
    (target / 'b').write_text('second')
    original = module._unlink
    def interrupted(root, rel, expected):
        if rel.endswith('/b'):
            raise OSError('injected interruption')
        original(root, rel, expected)
    monkeypatch.setattr(module, '_unlink', interrupted)
    first = retire(tmp_path)
    assert first.kept
    assert not (target / 'a').exists()
    (target / 'b').write_text('new second')
    monkeypatch.setattr(module, '_unlink', original)
    second = retire(tmp_path)
    assert not second.kept and not target.exists()
    assert (tmp_path / first.backed_up['.dk/distributor/b']).read_text() == 'second'
    assert (tmp_path / second.backed_up['.dk/distributor/b']).read_text() == 'new second'


def test_changed_source_immediately_before_delete_is_preserved(tmp_path, monkeypatch):
    from dkify.scaffold import retirement as module
    target = tree(tmp_path)
    (target / 'a').write_text('before')
    original = module._unlink
    def changed(root, rel, expected):
        (root / rel).write_text('after')
        original(root, rel, expected)
    monkeypatch.setattr(module, '_unlink', changed)
    assert retire(tmp_path).kept
    assert (target / 'a').read_text() == 'after'


def test_collision_cannot_replace_previous_backup(tmp_path, monkeypatch):
    from dkify.scaffold import retirement as module
    class Clock:
        @staticmethod
        def now(_):
            class Stamp:
                def strftime(self, _): return 'fixed'
            return Stamp()
    class UUID:
        hex = 'fixed'
    monkeypatch.setattr(module, 'datetime', Clock)
    monkeypatch.setattr(module.uuid, 'uuid4', lambda: UUID())
    target = tree(tmp_path)
    (target / 'a').write_text('old')
    first = retire(tmp_path)
    target.mkdir()
    (target / 'a').write_text('new')
    second = retire(tmp_path)
    assert second.kept
    assert (target / 'a').read_text() == 'new'
    assert (tmp_path / first.backed_up['.dk/distributor/a']).read_text() == 'old'


def test_blocked_retirement_keeps_old_pin(scaffold_260, monkeypatch):
    from dkify.config import read_config
    from dkify.scaffold import retirement as module
    root = scaffold_260
    old = read_config(root)['version']
    (root / '.dk/distributor/notes').write_text('keep')
    def fail(*args): raise OSError('backup refused')
    monkeypatch.setattr(module, '_copy', fail)
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 1, result.output
    assert read_config(root)['version'] == old
    assert '.dk/distributor/.venv/' in (root / '.gitignore').read_text()
    assert 'backup refused' in result.output
    assert 'planned backups' in result.output
    assert 'planned backup (may be unpublished)' in result.output
    assert 'retained backup slot:' in result.output
    assert not list((root / '.dk/.upgrade-backup').glob('*/.dk/distributor/notes'))
    assert (root / '.dk/distributor/notes').read_text() == 'keep'


def test_exact_make_and_ignore_contributions_only(rc1_project):
    root = rc1_project
    mk = root / '.dk/make/distributor.mk'
    custom = '\n# retain dk-pack commentary\ncustom:\n\t@echo dk-pack\n'
    mk.write_text(mk.read_text() + custom)
    ignore = root / '.gitignore'
    comments = '\n# my distributor cache\n.dk/distributor/my-cache/\n'
    ignore.write_text(ignore.read_text() + comments)
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 0, result.output
    assert custom in mk.read_text()
    assert '$(call dk-pack,distributor,.dk/distributor)' not in mk.read_text()
    assert comments in ignore.read_text()
    assert '.dk/distributor/.venv/' not in ignore.read_text()
    assert '.dk/.upgrade-backup/' in ignore.read_text()
    import subprocess
    proc = subprocess.run(['make', '-n', 'test'], cwd=root, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_adopt_never_retires(rc1_project):
    before = snapshot(rc1_project / '.dk/distributor')
    result = CliRunner().invoke(app, ['upgrade', '--adopt'])
    assert result.exit_code == 0, result.output
    assert snapshot(rc1_project / '.dk/distributor') == before


def test_edited_shipped_file_is_named_and_saved(rc1_project):
    path = rc1_project / '.dk/distributor/src/dkd/cli.py'
    content = path.read_bytes() + b'\n# user extension\n'
    path.write_bytes(content)
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 0, result.output
    assert '.dk/distributor/src/dkd/cli.py' in result.output
    saved = next((rc1_project / '.dk/.upgrade-backup').glob('*/.dk/distributor/src/dkd/cli.py'))
    assert saved.read_bytes() == content


def test_real_cli_estimate_and_dry_run_before_bootstrap(rc1_project, tmp_path, monkeypatch):
    import subprocess
    import sys
    root = rc1_project
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 0, result.output
    tasks = root / '.dk/specs/001-offline/tasks.md'
    tasks.parent.mkdir(parents=True)
    tasks.write_text('# Tasks\n\n## Phase 1\n- [ ] T001 Implement offline check\n')
    guard = tmp_path / 'socket-ban'
    guard.mkdir()
    (guard / 'sitecustomize.py').write_text(
        'import socket\ndef deny(*a, **kw): raise RuntimeError("network forbidden")\n'
        'socket.socket.connect = deny\nsocket.socket.connect_ex = deny\n'
        'socket.create_connection = deny\n')
    home = tmp_path / 'isolated-home'
    home.mkdir()
    env = dict(os.environ, HOME=str(home), DKIFY_UPDATE_HOME=str(home / 'update'),
               PYTHONPATH=str(guard) + os.pathsep + os.environ.get('PYTHONPATH', ''))
    for args in (['--estimate', '--tasks', str(tasks)],
                 ['--task', 'T001', '--feature', '001-offline', '--dry-run', '--allow-dirty']):
        proc = subprocess.run([sys.executable, '-m', 'dkify', 'distributor', 'run', *args],
                              cwd=root, env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not (home / '.dk/runtimes').exists()
    assert not (root / '.dk/distributor').exists()


def test_staged_intermediate_link_is_refused(tmp_path, monkeypatch):
    from dkify.scaffold import retirement as module
    target = tree(tmp_path)
    (target / 'a').write_text('keep')
    outside = tmp_path / 'outside'
    outside.mkdir()
    original = module._copy
    def linked(root, rel, saved, expected):
        slot = root / Path(saved).parents[3]
        (slot / '.pending').symlink_to(outside, target_is_directory=True)
        original(root, rel, saved, expected)
    monkeypatch.setattr(module, '_copy', linked)
    assert retire(tmp_path).kept
    assert (target / 'a').read_text() == 'keep'
    assert list(outside.iterdir()) == []


def test_unknown_special_entry_blocks_without_deleting_any_file(tmp_path):
    target = tree(tmp_path)
    (target / 'a').write_text('keep')
    os.mkfifo(target / 'pipe')
    result = retire(tmp_path)
    assert result.kept and 'unsupported entry type' in result.kept[0]
    assert (target / 'a').read_text() == 'keep'


def test_backup_verification_of_later_file_precedes_all_deletions(tmp_path, monkeypatch):
    from dkify.scaffold import retirement as module
    target = tree(tmp_path)
    (target / 'a').write_text('a')
    (target / 'b').write_text('b')
    original = module._copy
    def corrupt_last(root, rel, saved, expected):
        original(root, rel, saved, expected)
        if rel.endswith('/b'):
            (root / saved).write_text('corrupt')
    monkeypatch.setattr(module, '_copy', corrupt_last)
    assert retire(tmp_path).kept
    assert (target / 'a').read_text() == 'a'
    assert (target / 'b').read_text() == 'b'


def test_source_directory_swap_to_link_blocks_and_preserves_external(tmp_path, monkeypatch):
    from dkify.scaffold import retirement as module
    target = tree(tmp_path)
    (target / 'nested').mkdir()
    (target / 'nested/a').write_text('original')
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'a').write_text('external')
    original = module._copy
    def swap(root, rel, saved, expected):
        original(root, rel, saved, expected)
        (target / 'nested').rename(target / 'held')
        (target / 'nested').symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(module, '_copy', swap)
    assert retire(tmp_path).kept
    assert (outside / 'a').read_text() == 'external'
    assert (target / 'held/a').read_text() == 'original'


@pytest.mark.parametrize("hardlinked", [False, True])
@pytest.mark.parametrize("operation", ["unlink", "copy"])
def test_parent_swap_cannot_validate_one_directory_and_unlink_another(tmp_path, monkeypatch, hardlinked, operation):
    """An opened replacement directory must not borrow the original path's proof."""
    from contextlib import contextmanager
    from dkify.scaffold import retirement as module

    target = tree(tmp_path)
    (target / 'a').write_bytes(b'known')
    replacement = tmp_path / 'replacement'
    replacement.mkdir()
    content = b'known' if hardlinked else b'unbacked user work'
    if hardlinked:
        os.link(target / 'a', replacement / 'a')
    else:
        (replacement / 'a').write_bytes(content)
    held = tmp_path / 'held'
    original_parent = module._parent
    original_unlink = module._unlink
    original_copy = module._copy
    swapped = False

    @contextmanager
    def swapping_parent(root, rel, **kwargs):
        nonlocal swapped
        if rel != '.dk/distributor/a' or swapped:
            with original_parent(root, rel, **kwargs) as entry:
                yield entry
            return
        swapped = True
        target.rename(held)
        replacement.rename(target)
        with original_parent(root, rel, **kwargs) as entry:
            # The held descriptor now refers to replacement, but a path reopen
            # would see the original file and incorrectly authorize deletion.
            target.rename(replacement)
            held.rename(target)
            yield entry

    def raced_unlink(root, rel, expected):
        with monkeypatch.context() as patch:
            patch.setattr(module, '_parent', swapping_parent)
            original_unlink(root, rel, expected)

    def raced_copy(root, rel, saved, expected):
        with monkeypatch.context() as patch:
            patch.setattr(module, '_parent', swapping_parent)
            original_copy(root, rel, saved, expected)

    if operation == 'unlink':
        monkeypatch.setattr(module, '_unlink', raced_unlink)
        register = {'a': {hashlib.sha256(b'known').hexdigest()}}
    else:
        monkeypatch.setattr(module, '_copy', raced_copy)
        register = {}
    result = retire(tmp_path, register=register)
    assert swapped
    assert result.kept
    assert (target / 'a').read_bytes() == b'known'
    assert (replacement / 'a').read_bytes() == content


def test_directory_removal_validates_the_held_parent(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from dkify.scaffold import retirement as module

    target = tree(tmp_path)
    (target / 'nested').mkdir()
    replacement = tmp_path / 'replacement'
    (replacement / 'nested').mkdir(parents=True)
    held = tmp_path / 'held'
    expected = module._state(tmp_path, '.dk/distributor/nested')[0][:2]
    original_parent = module._parent

    @contextmanager
    def swapping_parent(root, rel, **kwargs):
        target.rename(held)
        replacement.rename(target)
        with original_parent(root, rel, **kwargs) as entry:
            target.rename(replacement)
            held.rename(target)
            yield entry

    monkeypatch.setattr(module, '_parent', swapping_parent)
    with pytest.raises(OSError, match='directory changed before removal'):
        module._rmdir(tmp_path, '.dk/distributor/nested', expected)
    assert (target / 'nested').is_dir()
    assert (replacement / 'nested').is_dir()
