"""Pure preview and registry inventory controls: real local Git, isolated machine state."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import config, emit, gitsrc, lock, paths, scaffold, upgrade


@pytest.fixture
def repo(project):
    (project / 'tracked.txt').write_text('original\n')
    git(project, 'add', 'tracked.txt')
    git(project, 'commit', '-m', 'fixture')
    return project


def snapshot(root):
    return {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mode)
            for p in root.rglob('*') if p.is_file() and not p.is_symlink()}


def preview(root):
    return upgrade.preview_v1({'root': str(root)})


def test_preview_zero_writes_no_execution_and_final_actions(repo, env, monkeypatch, capsys):
    (repo / 'AGENTS.md').unlink()
    (repo / scaffold.SYNC_RECORD).unlink()
    before = snapshot(env)
    emit.configure(json_mode=True, project=repo)
    monkeypatch.delenv('DKIFY_NO_EVENTS')
    monkeypatch.setattr(gitsrc, 'hydrate', lambda *a: pytest.fail('cache hydration'))
    from dkify import doctor, gates
    monkeypatch.setattr(doctor, 'collect', lambda *a, **kw: pytest.fail('impure collector'))
    monkeypatch.setattr(gates, 'run_all', lambda *a, **kw: pytest.fail('project gate'))
    capsys.readouterr()
    result = preview(repo)
    assert result['supported'] and result['ownership_valid'], result
    assert result['actions']
    assert scaffold.SYNC_RECORD in {a['path'] for a in result['actions']}
    assert result['choices']['agents'] == list(config.CHOICES['agents'])
    omitted = next(f for f in result['findings'] if f['code'] == 'upgrade.validation-failed')
    assert omitted['severity'] == 'info' and omitted['validation_required'] == ['doctor']
    assert snapshot(env) == before
    assert capsys.readouterr().out == '' and emit._project == repo
    assert result == preview(repo)


def test_capture_reports_final_bytes_modes_and_collapses_intermediate_actions(repo):
    path = repo / 'tracked.txt'
    path.chmod(0o755)
    tx = upgrade._Capture(repo)
    tx.delete('tracked.txt')
    tx.write('tracked.txt', 'original\n')
    tx.write('temporary', 'new')
    tx.delete('temporary')
    assert tx.actions() == []
    tx.write('tracked.txt', 'changed')
    assert tx.actions()[0]['after']['mode'] == '0755'
    assert path.read_text() == 'original\n'


@pytest.mark.parametrize('bad', ['{', 'null', '{"files": []}', '{"files":{"../escape":{"sha256":"a"}}}',
                                '{"files":{"/escape":{"sha256":"a"}}}', '{"files":{"safe":{"sha256":null}}}'])
def test_corrupt_record_never_adopts_or_reads_escaped_content(repo, bad):
    (repo / scaffold.SYNC_RECORD).write_text(bad)
    before = snapshot(repo)
    result = preview(repo)
    assert not result['ownership_valid'] and not result['actions']
    assert 'upgrade.ownership-conflict' in {f['code'] for f in result['findings']}
    assert snapshot(repo) == before


@pytest.mark.parametrize('kind', ['ancestor', 'file', 'hardlink', 'override', 'config', 'broken'])
def test_links_are_refused_before_open(repo, env, kind):
    outside = env / 'secret'
    outside.write_text('never read')
    if kind == 'ancestor':
        shutil.rmtree(repo / '.agents')
        (repo / '.agents').symlink_to(env, target_is_directory=True)
    elif kind == 'override':
        (repo / '.dk/overrides').symlink_to(env, target_is_directory=True)
    elif kind == 'config':
        (repo / '.dk/config.toml').unlink()
        (repo / '.dk/config.toml').symlink_to(outside)
    elif kind == 'hardlink':
        (repo / 'AGENTS.md').unlink()
        os.link(outside, repo / 'AGENTS.md')
    else:
        (repo / 'AGENTS.md').unlink()
        (repo / 'AGENTS.md').symlink_to(outside if kind == 'file' else env / 'absent')
    before = outside.read_bytes()
    result = preview(repo)
    assert not result['actions'] and not result['ownership_valid']
    assert outside.read_bytes() == before


def test_registry_alias_offline_and_unregistered_active_worktree_are_retained(repo, env, monkeypatch):
    alias = env / 'alias'
    alias.symlink_to(repo, target_is_directory=True)
    wt = env / 'linked'
    git(repo, 'worktree', 'add', '-b', 'linked', str(wt))
    (wt / '.dk/runs/current').mkdir(parents=True)
    (wt / '.dk/runs/current/T012.json').write_text('{broken')
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    registry = f'{repo}\n{alias}\n{env / "offline"}\n'
    (home / 'projects.txt').write_text(registry)
    monkeypatch.setenv('DKIFY_REGISTER_TEMP', '1')
    rows = {row['root']: row for row in upgrade.inventory()}
    assert len(rows) == 3
    assert rows[str(repo)]['registry_spellings'] == sorted([str(repo), str(alias)])
    assert rows[str(wt)]['active_work'] and not rows[str(wt)]['registered']
    assert rows[str(wt)]['worktree'] == 'linked'
    assert rows[str(wt)]['common_dir'] == rows[str(repo)]['common_dir']
    assert not rows[str(env / 'offline')]['reachable']
    assert not rows[str(env / 'offline')]['active_work']
    assert (home / 'projects.txt').read_text() == registry


@pytest.mark.parametrize('body,active', [('{bad', True), ('{}', True),
    ('{"schema":"dk.swarm-run.v1","status":"prepared"}', True),
    ('{"schema":"dk.swarm-run.v1","status":"merged"}', False)])
def test_activity_manifest_unknown_is_blocking(repo, body, active):
    runs = repo / '.dk/runs'
    (runs / 'run').mkdir(parents=True)
    (runs / 'events.jsonl').write_text('ordinary log')
    (runs / 'run/swarm.json').write_text(body)
    assert upgrade._activity(repo) is active


def test_dirty_check_never_executes_clean_filter(repo, env):
    marker = env / 'executed'
    git(repo, 'config', 'filter.trap.clean', f'touch {marker}; cat')
    (repo / '.gitattributes').write_text('tracked.txt filter=trap\n')
    before = snapshot(repo / '.git')
    assert upgrade.dirty_paths(repo) == []
    (repo / 'tracked.txt').write_text('changed\n')
    assert upgrade.dirty_paths(repo) == ['tracked.txt']
    assert not marker.exists() and snapshot(repo / '.git') == before


def test_settings_inheritance_locks_unknown_and_secrets(repo, monkeypatch, env):
    baseline = config.review(repo)
    defaults = env / 'defaults.toml'
    defaults.write_text(config.DEFAULTS.read_text().replace('preset = "auto"', 'preset = "none"'))
    monkeypatch.setattr(config, 'DEFAULTS', defaults)
    ops = repo / '.dk/runs/ops'
    ops.mkdir(parents=True)
    (ops / 'config.toml').write_text('agents=["codex"]\n')
    (ops / 'locks.json').write_text('["agents"]')
    (repo / '.dk/config.local.toml').write_text('agents=["claude"]\ncustom_token="very-secret"\n')
    result = preview(repo)
    review = config.review(repo, baseline['values'])
    rows = {r['key']: r for r in review['settings']}
    assert rows['gates.preset']['classification'] == 'inherited-change'
    assert rows['agents']['classification'] == 'locked' and rows['agents']['layer'] == 'server'
    assert rows['custom_token']['classification'] == 'unknown-review'
    assert 'very-secret' not in json.dumps(result)
    assert 'doctor.config-locked' in {f['code'] for f in result['findings']}
    old = result['input_fingerprints']
    (repo / '.dk/config.local.toml').write_text('custom_token="another-secret"\n')
    assert preview(repo)['input_fingerprints'] != old


def test_missing_cache_is_named_and_never_hydrated(repo, monkeypatch):
    lock.write(repo, {'example': {'kind':'plugin', 'version':'1.0.0', 'ref':'example--v1.0.0',
               'sha':'a'*40, 'content_hash':'sha256:'+'b'*64, 'source':'private'}})
    monkeypatch.setattr(gitsrc, 'hydrate', lambda *a: pytest.fail('fetch'))
    from dkify import render
    with pytest.raises(render.BlockedError, match='plugin:example.*pinned cache is missing'):
        render.load_entries(repo, hydrate=False)
    result = preview(repo)
    assert not result['actions'] and not result['ownership_valid']
    assert 'doctor.sync-unchecked' in {f['code'] for f in result['findings']}


def test_refusal_preserves_stale_and_edited_generated_files(repo):
    assert scaffold.sync(repo) == 0
    record = json.loads((repo / scaffold.SYNC_RECORD).read_text())
    rel = next(iter(record['files']))
    (repo / rel).write_text('user edit')
    stale = 'stale-owned.txt'
    (repo / stale).write_text('user edit too')
    record['files'][stale] = {'sha256':'a'*64, 'source':'core'}
    (repo / scaffold.SYNC_RECORD).write_text(json.dumps(record))
    before = snapshot(repo)
    result = preview(repo)
    refused = {f['path'] for f in result['findings'] if f['code'] == 'upgrade.ownership-conflict'}
    assert {rel, stale} <= refused
    assert not result['ownership_valid']
    assert snapshot(repo) == before


def test_target_uses_own_defaults_and_templates_ignores_old_central_and_no_pyc(repo, env):
    candidate = env / 'candidate'
    shutil.copytree(Path(upgrade.__file__).parent, candidate / 'src/dkify', ignore=shutil.ignore_patterns('__pycache__'))
    template = candidate / 'src/dkify/share/templates/agents-block.md'
    template.write_text(template.read_text() + '\nCANDIDATE ONLY\n')
    defaults = candidate / 'src/dkify/share/config.defaults.toml'
    defaults.write_text(defaults.read_text().replace('preset = "auto"', 'preset = "none"'))
    central = paths.dk_home() / 'share'
    shutil.copytree(paths.PACKAGE_SHARE, central)
    from dkify import __version__
    (central / 'VERSION').write_text(__version__)
    (repo / 'AGENTS.md').unlink()
    current = preview(repo)
    receipt = upgrade.receipt('checkout')
    receipt['source'].update(repository=upgrade.UPSTREAM, commit='a'*40)
    receipt.update(environment=str(candidate), artifact_digest=upgrade._content_digest(candidate))
    before = snapshot(env)
    target = upgrade.target_preview(receipt, repo, current['values'])
    assert target['supported'] and target['ownership_valid'], target
    setting = next(row for row in target['settings'] if row['key'] == 'gates.preset')
    assert setting['classification'] == 'inherited-change'
    assert setting['new_effective_json'] == '"none"'
    old_action = next(a for a in current['actions'] if a['path'] == 'AGENTS.md')
    new_action = next(a for a in target['actions'] if a['path'] == 'AGENTS.md')
    assert old_action['after']['digest'] != new_action['after']['digest']
    assert snapshot(env) == before
    assert not list(candidate.rglob('*.pyc'))
    (candidate / 'src/dkify/upgrade.py').write_text('')
    receipt['artifact_digest'] = upgrade._content_digest(candidate)
    assert upgrade.target_preview(receipt, repo)['supported'] is False


@pytest.mark.parametrize('contents', ['unexpected', 'directory', 'file'])
def test_unknown_current_activity_state_blocks(repo, contents):
    current = repo / '.dk/runs/current'
    current.parent.mkdir(parents=True, exist_ok=True)
    if contents == 'file':
        current.write_text('corrupt pointer directory')
    else:
        current.mkdir()
        if contents == 'directory':
            (current / 'unexpected').mkdir()
        else:
            (current / 'unexpected').write_text('unknown')
    assert upgrade._activity(repo)


@pytest.mark.parametrize('key,value', [('execution.worktree_setup', ['API_TOKEN=secret command']),
                                      ('gates.extra', [{'name': 'custom', 'run': 'API_TOKEN=secret command'}])])
def test_nested_and_list_commands_are_redacted(repo, key, value):
    config.set_value(repo / '.dk/config.local.toml', key, value)
    review = config.review(repo)
    assert 'API_TOKEN=secret' not in json.dumps(review)
    assert review['values'][key]['redacted']


def test_desired_escape_refused_before_scaffold_source_read(repo, env, monkeypatch):
    from dkify import render
    outside = env / 'external'
    outside.write_text('private')
    monkeypatch.setattr(render, 'render_all', lambda *a, **kw: {'../external': ('replace', 'project:bad')})
    original = Path.read_bytes
    def guarded(path):
        if path.resolve() == outside:
            pytest.fail('read outside rendered target')
        return original(path)
    monkeypatch.setattr(Path, 'read_bytes', guarded)
    result = preview(repo)
    assert not result['actions'] and not result['ownership_valid']


def test_linked_git_metadata_and_registry_are_refused_before_reads(repo, env, monkeypatch):
    outside = env / 'outside'
    outside.write_text('secret')
    (repo / '.git/config').unlink()
    (repo / '.git/config').symlink_to(outside)
    original = Path.read_text
    def guarded(path, *args, **kwargs):
        if path.resolve() == outside:
            pytest.fail('read linked metadata')
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)
    assert not preview(repo)['ownership_valid']
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    (home / 'projects.txt').symlink_to(outside)
    with pytest.raises(upgrade.DiscoveryError):
        upgrade.inventory()


def test_invalid_enumerated_secret_and_malformed_locks_are_not_exposed(repo):
    (repo / '.dk/config.local.toml').write_text('agents=["secret-token"]\n')
    assert 'secret-token' not in json.dumps(preview(repo))
    ops = repo / '.dk/runs/ops'
    ops.mkdir(parents=True)
    (ops / 'locks.json').write_text('{bad')
    assert not preview(repo)['actions']


def test_linked_worktree_reads_main_server_lock_without_writes(repo, env):
    wt = env / 'worktree'
    git(repo, 'add', '.dk/config.toml')
    git(repo, 'commit', '-m', 'project configuration')
    git(repo, 'worktree', 'add', '-b', 'worktree', str(wt))
    ops = repo / '.dk/runs/ops'
    ops.mkdir(parents=True)
    (ops / 'config.toml').write_text('agents=["codex"]\n')
    (ops / 'locks.json').write_text('["agents"]')
    before = snapshot(env)
    result = preview(wt)
    assert result['ownership_valid'], result
    agent = next(s for s in result['settings'] if s['key'] == 'agents')
    assert agent['classification'] == 'locked' and agent['new_effective_json'] == '["codex"]'
    assert snapshot(env) == before


def test_directory_swarm_manifest_is_unknown_activity(repo):
    (repo / '.dk/runs/run/swarm.json').mkdir(parents=True)
    assert upgrade._activity(repo)


def test_capture_new_file_mode_matches_umask_and_restores_process(repo):
    old = os.umask(0o077)
    try:
        capture = upgrade._Capture(repo)
        capture.write('new-private', 'private')
        assert capture.actions()[0]['after']['mode'] == '0600'
        observed = os.umask(0o077)
        assert observed == 0o077
    finally:
        os.umask(old)


@pytest.mark.parametrize('name,body,active', [
    ('T007.reported', '{"schema":"dk.task-attempt.v1","task":"T007","feature":"one","run_id":"run","outcome":"done"}', False),
    ('T007.reported', '{bad', True), ('T007.reported', '{}', True), ('random.reported', '{}', True),
    ('T007.lock', '', True)])
def test_only_valid_terminal_reports_are_inactive(repo, name, body, active):
    current = repo / '.dk/runs/current'
    current.mkdir(parents=True)
    (current / name).write_text(body)
    assert upgrade._activity(repo) is active


def test_special_regular_file_mode_is_manual_and_preserved(repo):
    target = repo / 'AGENTS.md'
    target.chmod(0o2644)
    if not target.stat().st_mode & 0o2000:
        pytest.skip('filesystem did not retain the special permission bit')
    before = target.read_bytes(), target.stat().st_mode
    result = preview(repo)
    assert not result['ownership_valid'] and not result['actions']
    assert (target.read_bytes(), target.stat().st_mode) == before
