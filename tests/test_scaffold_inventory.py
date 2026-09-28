"""Ownership is inventory, not permission to erase user data. [NOLOG]"""
from copy import deepcopy

from dkify.scaffold import manifest as mf
from dkify.scaffold.refresh import Artifact, Mode, apply, reconcile_dropped


def test_unknown_seed_backfill_never_authorizes_retirement(tmp_path):
    path = tmp_path / 'seed.txt'
    path.write_bytes(b'user edits\n')
    art = Artifact('seed.txt', 'seeded', lambda: b'original\n', 'test')
    m = mf.Manifest()
    apply([art], m, tmp_path)
    assert m.entries[art.rel].sha256 is None
    mf.save(tmp_path, m)
    m = mf.load(tmp_path)
    reconcile_dropped([Artifact('other', 'generated', lambda: b'', 'test')], m,
                      tmp_path, prefixes=(), retired=('seed.txt',))
    assert path.read_bytes() == b'user edits\n'


def test_merge_digest_describes_contribution_not_user_bytes(tmp_path):
    path = tmp_path / 'mixed'
    path.write_bytes(b'user\n')
    art = Artifact('mixed', 'merge', lambda: b'owned\n', 'test',
                   merge=lambda current: current if b'owned\n' in (current or b'') else (current or b'') + b'owned\n')
    m = mf.Manifest()
    apply([art], m, tmp_path)
    first = m.entries['mixed'].sha256
    assert first.startswith('contrib:')
    path.write_bytes(b'changed user\nowned\n')
    apply([art], m, tmp_path)
    assert m.entries['mixed'].sha256 == first
    reconcile_dropped([Artifact('other', 'generated', lambda: b'', 'test')], m,
                      tmp_path, prefixes=(), retired=('mixed',))
    assert path.exists()


def test_check_preserves_manifest_and_init_honors_seed_tombstones(tmp_path):
    art = Artifact('seed', 'seeded', lambda: b'seed', 'test')
    m = mf.Manifest(tombstones=['seed'])
    apply([art], m, tmp_path, mode=Mode.INIT)
    assert not (tmp_path / 'seed').exists()
    (tmp_path / 'seed').write_bytes(b'restored')
    before = deepcopy(m)
    apply([art], m, tmp_path, mode=Mode.CHECK)
    assert m == before


def test_fresh_three_agent_inventory(scaffold_factory):
    from dkify.scaffold.artifacts import PROJECT_OWNED_UNMANIFESTED
    root = scaffold_factory(agents=('claude', 'codex', 'goose'), extra=('--no-runtime',))
    manifest = mf.load(root)
    files = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and '.git' not in p.relative_to(root).parts}
    runtime = {'.dk/dkify.sqlite'}
    assert files - set(manifest.entries) - PROJECT_OWNED_UNMANIFESTED - runtime == set()


def test_pending_rules_and_aliases_are_readonly_and_settle(scaffold_factory):
    from typer.testing import CliRunner

    from dkify.cli import app
    root = scaffold_factory(extra=('--no-runtime',))
    (root / '.gitignore').write_text('# user rule\nprivate/\n')
    (root / '.dk/models.yaml').write_text('# user comment\nmodels:\n  quick:\n    claude: custom\n')
    runner = CliRunner()
    before = mf.tree_hash(root)
    result = runner.invoke(app, ['upgrade', '--check'])
    assert result.exit_code == 1, result.output
    assert '.gitignore' in result.output and '.dk/models.yaml' in result.output
    assert mf.tree_hash(root) == before
    result = runner.invoke(app, ['upgrade'])
    assert result.exit_code == 0, result.output
    assert '# user comment' in (root / '.dk/models.yaml').read_text()
    result = runner.invoke(app, ['upgrade', '--check'])
    assert result.exit_code == 0, result.output


import pytest


@pytest.mark.parametrize('agent,rel,content', [
    ('claude', '.mcp.json', '{"mcpServers":{"mine":{"command":"custom"}},"note":"keep"}\n'),
    ('codex', '.codex/config.toml', '# keep this comment\n[mcp_servers.mine]\ncommand = "custom"\n'),
    ('goose', '.goose/extensions.yaml', '# keep this comment\nextensions:\n  mine:\n    cmd: custom\n'),
])
def test_mcp_preserves_user_data_and_contribution_hash(tmp_path, agent, rel, content):
    from dkify.scaffold.owned import mcp_artifact
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    art = mcp_artifact(tmp_path, agent)
    m = mf.Manifest()
    apply([art], m, tmp_path)
    assert 'custom' in path.read_text()
    if '# keep' in content:
        assert '# keep this comment' in path.read_text()
    assert not apply([art], m, tmp_path, mode=Mode.CHECK).has_drift
    path.write_text('[[invalid')
    assert apply([art], m, tmp_path, mode=Mode.CHECK).has_drift
    apply([art], m, tmp_path, force=True)
    assert path.read_text() == '[[invalid'


def test_feature_enabled_inventory(scaffold_factory):
    from dkify.scaffold.artifacts import PROJECT_OWNED_UNMANIFESTED
    root = scaffold_factory(agents=('claude', 'codex', 'goose'), distributor='on',
                            extra=('--no-runtime', '--plane', '--plane-agent', 'claude', '--mesh-mode', 'on-local'))
    m = mf.load(root)
    files = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and '.git' not in p.relative_to(root).parts}
    files = {rel for rel in files if not rel.startswith(('.dk/distributor/', '.dk/plane/', '.dk/runtime-base/'))}
    assert files - set(m.entries) - PROJECT_OWNED_UNMANIFESTED - {'.dk/dkify.sqlite'} == set()
    assert '.dk/store/schema.sql' in m.entries
    assert '.dk/make/distributor.mk' not in m.entries
    assert '.dk/templates/plane-lifecycle-template.yaml' in m.entries


def test_initial_snapshot_preserves_unknown_seed_origin(tmp_path):
    from dkify.scaffold.init import _find_templates_dir, _record_initial_manifest
    path = tmp_path / '.dk/models.yaml'
    path.parent.mkdir()
    path.write_text('models: {custom: {claude: mine}}\n')
    _record_initial_manifest(tmp_path, {'ai':['claude']}, _find_templates_dir(), ['claude'], False)
    assert mf.load(tmp_path).entries['.dk/models.yaml'].sha256 is None


def test_pristine_seed_and_later_user_edit_have_distinct_retirement(tmp_path):
    art = Artifact('seed', 'seeded', lambda: b'original', 'test')
    survivor = Artifact('other', 'generated', lambda: b'', 'test')
    m = mf.Manifest()
    (tmp_path / 'seed').write_bytes(b'original')
    apply([art], m, tmp_path)
    assert m.entries['seed'].sha256 == mf.sha256_bytes(b'original')
    (tmp_path / 'seed').write_bytes(b'edited after backfill')
    mf.save(tmp_path, m)
    reconcile_dropped([survivor], mf.load(tmp_path), tmp_path, prefixes=(), retired=('seed',))
    assert (tmp_path / 'seed').read_bytes() == b'edited after backfill'
    (tmp_path / 'seed').write_bytes(b'original')
    reconcile_dropped([survivor], m, tmp_path, prefixes=(), retired=('seed',))
    assert not (tmp_path / 'seed').exists()


def test_env_aggregation_preserves_two_packs_and_comments(tmp_path):
    from dkify.scaffold.owned import env_artifact
    packs = [{'slug':'one','requires':{'env':['ONE_KEY']}}, {'slug':'two','requires':{'env':['TWO_KEY']}}]
    path = tmp_path / '.env.example'
    path.write_text('# user comment\nMY_KEY=example\n')
    art = env_artifact(tmp_path, {'jev':{'mode':'off'}}, packs)
    m = mf.Manifest()
    apply([art], m, tmp_path)
    assert path.read_text().count('ONE_KEY=') == 1
    assert path.read_text().count('TWO_KEY=') == 1
    assert '# user comment\nMY_KEY=example' in path.read_text()
    apply([env_artifact(tmp_path, {'jev':{'mode':'off'}}, packs[:1])], m, tmp_path)
    assert 'TWO_KEY=' in path.read_text()


@pytest.mark.parametrize('mode', [Mode.INIT, Mode.UPGRADE, Mode.CHECK])
def test_shared_plan_never_writes_through_parent_link(tmp_path, mode):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'config').write_bytes(b'user')
    (tmp_path / 'linked').symlink_to(outside, target_is_directory=True)
    art = Artifact('linked/config', 'generated', lambda: b'new', 'test')
    m = mf.Manifest()
    assert apply([art], m, tmp_path, mode=mode, force=True).has_drift
    assert (outside / 'config').read_bytes() == b'user'
    assert not m.entries


def test_ci_opt_out_and_user_workflow_remain_owned_by_project(scaffold_factory):
    root = scaffold_factory(extra=('--no-runtime', '--no-github-ci'),
                            pre_init={'.github/workflows/ci.yml':'# user workflow\nname: Mine\n'})
    path = root / '.github/workflows/ci.yml'
    assert path.read_text() == '# user workflow\nname: Mine\n'
    assert mf.load(root).entries['.github/workflows/ci.yml'].sha256 is None


def test_inline_toml_mcp_is_preserved_and_reported(tmp_path):
    from dkify.scaffold.owned import mcp_artifact
    path = tmp_path / '.codex/config.toml'
    path.parent.mkdir()
    content = b'# valid inline user config\nmcp_servers = { mine = { command = "mine" } }\n'
    path.write_bytes(content)
    m = mf.Manifest()
    report = apply([mcp_artifact(tmp_path, 'codex')], m, tmp_path, force=True)
    assert report.has_drift
    assert path.read_bytes() == content
    assert m.entries[".codex/config.toml"].sha256 is None
