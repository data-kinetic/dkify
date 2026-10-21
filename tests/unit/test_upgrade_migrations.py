"""Real owned-output migration, interrupted resume and preservation controls."""
import json
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import paths, scaffold, upgrade as u
from dkify import upgrade_bootstrap as b

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def repo(project):
    git(project, 'add', '.')
    git(project, 'commit', '-m', 'fixture')
    return project


def preview(root, proven=None):
    return u.preview_v1({'root': str(root), 'proven': proven or {}})


def ownership(root):
    return json.loads((root / scaffold.SYNC_RECORD).read_text())


def record(root, value):
    (root / scaffold.SYNC_RECORD).write_text(json.dumps(value))


def change(root, *, nested=False):
    """Declare prior owned bytes and target override, without running an impure sync."""
    name = '.agents/skills/dk-plan/SKILL.md'
    owned = ownership(root)
    path = root / name
    assert name in owned['files']
    owned['extension'] = {'keep': ['top']}
    owned['files'][name]['extension'] = {'keep': 'entry'}
    owned['blocks']['OTHER.md'] = 'a' * 64
    stale = '.agents/skills/obsolete/SKILL.md'
    (root / stale).parent.mkdir(parents=True)
    (root / stale).write_bytes(b'stale owned')
    owned['files'][stale] = {'sha256': scaffold.sha256(b'stale owned'), 'extension': 9}
    record(root, owned)
    override = root / '.dk/overrides/commands/dk-plan.md'
    override.parent.mkdir(parents=True, exist_ok=True)
    override.write_text('---\ndescription: Changed plan\n---\n\nNew target body.\n')
    if nested:
        path.unlink()
        path.parent.rmdir()
    return name, stale


def plan_for(root, proven=None):
    result = preview(root, proven)
    plan = json.loads((REPO / 'tests/fixtures/upgrade/plan.v1.json').read_text())['valid'][0]['document']
    row = plan['projects'][0]
    row.update(root=str(root), registered=True, findings=result['findings'])
    for key in ('settings', 'ownership_valid', 'configured_agents', 'available_agents', 'format', 'dirty_paths'):
        row[key] = result[key]
    plan.update(projects=[row], selected_roots=[str(root)], excluded_roots=[], findings=result['findings'],
                input_fingerprints=result['input_fingerprints'])
    plan['shared_impact']['affected_roots'] = [str(root)]
    plan['actions'] = result['actions']
    # The controller separately proves these fixed dependencies. Keep them explicit in this fixture.
    for name in ('shared-runtime', 'machine-share', 'machine-shim'):
        runtime = name == 'shared-runtime'
        image = {'identity': name, 'state': 'runtime', 'mode': None, 'digest': None}
        plan['actions'].append({'id': name, 'scope': 'runtime' if runtime else 'machine', 'root': None,
            'surface': 'tool-install' if runtime else 'machine-share' if name.endswith('share') else 'hook-shim',
            'path': None, 'destination': None, 'kind': 'install' if runtime else 'manual',
            'ownership': 'installed-receipt', 'before': image, 'after': image,
            'migration_id': 'runtime.review.v1' if runtime else 'share.publish.v1' if name.endswith('share') else 'shim.publish.v1',
            'reason': 'Fixture shared dependency', 'backup_required': False, 'validation_ids': ['doctor'], 'depends_on': []})
    plan['action_digest'] = u.action_digest(plan)
    return plan


def journal_for(root, monkeypatch):
    plan = plan_for(root)
    journal = u.Journal.create(paths.dk_home(), 'migration', plan)
    journal.proven_dependencies = {'shared-runtime', 'machine-share', 'machine-shim'}
    monkeypatch.setattr(u, 'target_preview', lambda target, root, previous=None, proven=None: preview(root, proven))
    return journal


def action_value(root, action):
    value = preview(root)['images'][action['path']]
    return (bytes.fromhex(value[0]), value[1]) if value is not None else None


def assert_reconciled(journal, root):
    fresh = plan_for(root, journal.proven_images().get(str(root), {}))
    journal.reconcile(fresh)
    assert u.canonical_payload(fresh) == u.canonical_payload(journal.plan)


def test_owned_update_delete_metadata_and_repeat_are_reversible(repo, monkeypatch):
    name, stale = change(repo)
    before = {p: (repo / p).read_bytes() for p in (name, stale, 'AGENTS.md', scaffold.SYNC_RECORD)}
    journal = journal_for(repo, monkeypatch)
    assert journal.ordered[-1]['path'] == scaffold.SYNC_RECORD
    review = u.operation_review(journal.plan, 'apply')
    assert next(a for a in review['actions'] if a['path'] == name)['outcome'] == 'remaining'
    assert u.migrate_projects(journal)
    assert b'New target body' in (repo / name).read_bytes()
    assert not (repo / stale).exists()
    updated = ownership(repo)
    assert updated['extension'] == {'keep': ['top']}
    assert updated['files'][name]['extension'] == {'keep': 'entry'}
    assert updated['blocks']['OTHER.md'] == 'a' * 64
    assert_reconciled(journal, repo)
    assert not u.migrate_projects(journal)
    for action in reversed(journal.ordered):
        if journal._record(action):
            assert journal.restore_file(action) == 'restored'
    journal.parents(cleanup=True)
    assert {p: (repo / p).read_bytes() for p in before} == before


@pytest.mark.parametrize('boundary', ['intent', 'postimage', 'applied', 'record'])
def test_partial_resume_matches_reviewed_plan(repo, monkeypatch, boundary):
    change(repo, nested=True)
    journal = journal_for(repo, monkeypatch)
    action = next(a for a in journal.ordered if a['scope'] == 'project' and a['kind'] != 'manual')
    real = journal._replace
    if boundary in ('intent', 'postimage'):
        def interrupted(*args):
            if boundary == 'postimage':
                real(*args)
            raise OSError('interrupted')
        monkeypatch.setattr(journal, '_replace', interrupted)
        with pytest.raises(OSError, match='interrupted'):
            journal.apply_file(action, action_value(repo, action))
        monkeypatch.setattr(journal, '_replace', real)
    elif boundary == 'record':
        u.migrate_projects(journal)
    else:
        journal.apply_file(action, action_value(repo, action))
    resumed = u.Journal(journal.directory)
    resumed.proven_dependencies = journal.proven_dependencies
    assert_reconciled(resumed, repo)
    u.migrate_projects(resumed)
    assert_reconciled(resumed, repo)


@pytest.mark.parametrize('foreign', ['sibling', 'pending', 'index', 'mode', 'link', 'record'])
def test_resume_preserves_unrelated_changes(repo, monkeypatch, foreign):
    name, stale = change(repo)
    journal = journal_for(repo, monkeypatch)
    action = next(a for a in journal.ordered if a['path'] == name)
    journal.apply_file(action, action_value(repo, action))
    if foreign == 'sibling':
        (repo / '.agents/user-notes').write_bytes(b'user work')
    elif foreign == 'pending':
        (repo / stale).write_bytes(b'user edit')
    elif foreign == 'index':
        (repo / 'tracked').write_bytes(b'index edit')
        git(repo, 'add', 'tracked')
    elif foreign == 'mode':
        (repo / '.agents').chmod(0o700)
    elif foreign == 'link':
        (repo / '.agents/link').symlink_to(repo / 'AGENTS.md')
    else:
        doc = ownership(repo)
        doc['user'] = 'new metadata'
        record(repo, doc)
    fresh = plan_for(repo)
    try:
        journal.reconcile(fresh)
    except (ValueError, OSError):
        return
    assert u.action_digest(fresh) != journal.plan['action_digest']


def test_created_parents_removed_only_if_still_owned_and_empty(repo, monkeypatch):
    name, _ = change(repo, nested=True)
    journal = journal_for(repo, monkeypatch)
    action = next(a for a in journal.ordered if a['path'] == name)
    journal.apply_file(action, action_value(repo, action))
    parent = (repo / name).parent
    assert parent.is_dir()
    journal.restore_file(action)
    (parent / 'user').write_text('keep')
    with pytest.raises(OSError):
        journal.parents(cleanup=True)
    assert (parent / 'user').read_text() == 'keep'
    (parent / 'user').unlink()
    journal.parents(cleanup=True)
    assert not parent.exists()


def test_manual_surfaces_stale_edits_and_identical_foreign_outputs_stay_unowned(repo, monkeypatch):
    name, stale = change(repo)
    (repo / stale).write_text('user stale edit')
    hooks = repo / '.codex/hooks.json'
    hooks.parent.mkdir(exist_ok=True)
    hooks.write_text('{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo private"}]}]}}')
    owned = ownership(repo)
    other = next(p for p in owned['files'] if p != name)
    del owned['files'][other]
    record(repo, owned)
    before = hooks.read_bytes()
    journal = journal_for(repo, monkeypatch)
    u.migrate_projects(journal)
    assert hooks.read_bytes() == before
    assert (repo / stale).read_text() == 'user stale edit'
    updated = ownership(repo)
    assert updated['files'][stale] == owned['files'][stale]
    assert other not in updated['files']
    assert any(f['path'] == stale for f in journal.plan['findings'])


@pytest.mark.parametrize('kind', ['unproven', 'edited', 'legacy-block', 'malformed'])
def test_agents_unproven_or_edited_blocks_preserved(repo, monkeypatch, kind):
    owned = ownership(repo)
    path = repo / 'AGENTS.md'
    if kind == 'unproven':
        owned['blocks'].pop('AGENTS.md')
        record(repo, owned)
    elif kind == 'legacy-block':
        path.write_text('user prose\n<!-- dk:generated:begin v3 -->\nlegacy user policy\n<!-- dk:generated:end -->\n')
    elif kind == 'malformed':
        path.write_text('user\n<!-- dk:generated:start -->\nunfinished')
    else:
        path.write_text(path.read_text().replace('<!-- dk:generated:start -->', '<!-- dk:generated:start -->\nuser policy'))
    git(repo, 'add', 'AGENTS.md')
    git(repo, 'commit', '--allow-empty', '-m', 'user policy')
    before = path.read_bytes()
    journal = journal_for(repo, monkeypatch)
    u.migrate_projects(journal)
    assert path.read_bytes() == before


def test_true_legacy_refused_generic_app_manifest_allowed(repo):
    from dkify import paths
    manifest = repo / '.dk/manifest.json'
    manifest.write_text('{"application":"unrelated"}')
    assert preview(repo)['format'] == 'modern-toml'
    manifest.write_text('{"dkify_version":"3.0.0","entries":{}}')
    assert paths.live_3x(repo)
    result = preview(repo)
    assert not result['actions']
    assert any('UPGRADING.md' in f['what'] for f in result['findings'])


def test_dependencies_require_controller_proof(repo, monkeypatch):
    name, _ = change(repo)
    journal = journal_for(repo, monkeypatch)
    action = next(a for a in journal.ordered if a['path'] == name)
    journal.proven_dependencies.clear()
    with pytest.raises(u.DiscoveryError, match='dependencies'):
        journal.apply_file(action, action_value(repo, action))


def test_candidate_process_supplies_exact_applied_bytes(repo, env):
    import shutil
    candidate = env / 'candidate'
    shutil.copytree(Path(u.__file__).parent, candidate / 'src/dkify', ignore=shutil.ignore_patterns('__pycache__'))
    template = candidate / 'src/dkify/share/templates/agents-block.md'
    template.write_text(template.read_text() + '\nCANDIDATE MIGRATION\n')
    target = u.receipt('checkout')
    target['source'].update(repository=u.UPSTREAM, commit='a' * 40)
    target.update(environment=str(candidate), artifact_digest=u._content_digest(candidate))
    result = u.target_preview(target, repo)
    plan = plan_for(repo)
    plan['target'] = target
    plan['actions'] = [a for a in plan['actions'] if a['scope'] != 'project'] + result['actions']
    plan['action_digest'] = u.action_digest(plan)
    journal = u.Journal.create(paths.dk_home(), 'candidate', plan)
    journal.proven_dependencies = {'shared-runtime', 'machine-share', 'machine-shim'}
    assert u.migrate_projects(journal)
    assert b'CANDIDATE MIGRATION' in (repo / 'AGENTS.md').read_bytes()
    assert not u.migrate_projects(journal)
    assert not list(candidate.rglob('*.pyc'))


@pytest.mark.parametrize('surface', ['directory', 'record'])
def test_resume_new_input_membership(repo, monkeypatch, surface):
    import shutil
    change(repo)
    if surface == 'directory':
        shutil.rmtree(repo / '.agents')
    else:
        (repo / scaffold.SYNC_RECORD).unlink()
        (repo / 'AGENTS.md').unlink()
        git(repo, 'add', 'AGENTS.md')
        git(repo, 'commit', '-m', 'absent context')
    journal = journal_for(repo, monkeypatch)
    u.migrate_projects(journal)
    assert_reconciled(journal, repo)


def test_parent_creation_failure_counts_as_changed(repo, monkeypatch):
    name, _ = change(repo, nested=True)
    journal = journal_for(repo, monkeypatch)
    action = next(a for a in journal.ordered if a['path'] == name)
    before = u.mutation_images(journal)
    monkeypatch.setattr(journal, '_replace', lambda *args: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError):
        journal.apply_file(action, action_value(repo, action))
    assert u.mutation_images(journal) != before
    parent = (repo / name).parent
    (parent / 'user').write_text('preserve')
    review = u.operation_review(journal.plan, 'rollback', journal)
    assert next(row for row in review['directories'] if row['path'] == str(parent))['outcome'] == 'conflict'


@pytest.mark.parametrize('surface', ['generated', 'block'])
def test_edited_bytes_equal_target_do_not_establish_ownership(repo, monkeypatch, surface):
    name, _ = change(repo)
    if surface == 'block':
        name = 'AGENTS.md'
        override = repo / '.dk/overrides/templates/agents-block.md'
        override.parent.mkdir(parents=True)
        override.write_text('Target block already copied by user\n')
    original_record = ownership(repo)
    value = preview(repo)['images'][name]
    (repo / name).write_bytes(bytes.fromhex(value[0]))
    if surface == 'block':
        git(repo, 'add', name)
        git(repo, 'commit', '-m', 'user copied target')
    copied = (repo / name).read_bytes()
    result = preview(repo)
    assert any(f['path'] == name and f['code'] == 'upgrade.ownership-conflict' for f in result['findings'])
    journal = journal_for(repo, monkeypatch)
    u.migrate_projects(journal)
    assert (repo / name).read_bytes() == copied
    if surface == 'block':
        assert ownership(repo)['blocks'][name] == original_record['blocks'][name]
    else:
        assert ownership(repo)['files'][name] == original_record['files'][name]


def test_crlf_user_prose_preserved_even_when_managed_block_changes(repo, monkeypatch):
    path = repo / 'AGENTS.md'
    path.write_bytes(b'USER PROSE\r\n' + path.read_bytes().replace(b'\n', b'\r\n') + b'TAIL\r\n')
    git(repo, 'add', 'AGENTS.md')
    git(repo, 'commit', '-m', 'user CRLF prose')
    override = repo / '.dk/overrides/templates/agents-block.md'
    override.parent.mkdir(parents=True)
    override.write_text('New owned block\n')
    before = path.read_bytes()
    journal = journal_for(repo, monkeypatch)
    u.migrate_projects(journal)
    assert path.read_bytes() == before
    assert any(f['path'] == 'AGENTS.md' for f in journal.plan['findings'])


def test_same_owner_extension_metadata_preserved(repo, monkeypatch):
    from dkify import render
    original = render.render_all
    def rendered(*args, owners, **kwargs):
        result = original(*args, owners=owners, **kwargs)
        owners['harness:fixture'] = {'version': 'new', 'commands': {}}
        return result
    monkeypatch.setattr(render, 'render_all', rendered)
    doc = ownership(repo)
    doc['owners'] = {'harness:fixture': {'version': 'old', 'commands': {}, 'rules': 'obsolete/RULES.md', 'extension': {'keep': True}}}
    record(repo, doc)
    journal = journal_for(repo, monkeypatch)
    u.migrate_projects(journal)
    assert ownership(repo)['owners']['harness:fixture'] == {'version': 'new', 'commands': {}, 'extension': {'keep': True}}
    assert_reconciled(journal, repo)


@pytest.mark.parametrize('owners', [None, [], {'harness:fixture': None}, {'harness:fixture': []}])
def test_malformed_owner_metadata_is_preserved_and_reported(repo, owners):
    doc = ownership(repo)
    doc['owners'] = owners
    record(repo, doc)
    before = (repo / scaffold.SYNC_RECORD).read_bytes()
    result = preview(repo)
    assert not result['actions']
    assert any(f['code'] == 'upgrade.ownership-conflict' for f in result['findings'])
    assert (repo / scaffold.SYNC_RECORD).read_bytes() == before


@pytest.mark.parametrize('capability', ['missing', 'mismatch'])
def test_selected_plan_requires_target_images_before_activation(repo, monkeypatch, capability):
    change(repo)
    row = plan_for(repo)['projects'][0]
    monkeypatch.setattr(u, 'inventory', lambda: [row])
    def target_preview(target, root, previous=None, proven=None):
        result = u.preview_v1({'root': str(root) if root else None})
        if capability == 'missing':
            result.pop('images')
        elif root:
            action = next(a for a in result['actions'] if a['kind'] == 'write')
            result['images'][action['path']] = ['00', 0o644]
        return result
    monkeypatch.setattr(u, 'target_preview', target_preview)
    with pytest.raises(u.DiscoveryError, match='migration image') as error:
        u.build_plan(u.receipt(), u.receipt(), [str(repo)])
    assert error.value.code == 'upgrade.unsupported-format'
