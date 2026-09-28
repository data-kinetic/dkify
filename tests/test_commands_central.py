"""Command migration preserves exact user bytes. [NOLOG]"""
from pathlib import Path
import pytest
from typer.testing import CliRunner
from dkify.cli import app
from dkify.command_bodies import MIGRATION
from dkify.scaffold import manifest as mf


def test_upgrade_preserves_unrecorded_body(scaffold_factory, monkeypatch):
    root = scaffold_factory(agents=('claude', 'goose'))
    monkeypatch.chdir(root)
    m = mf.load(root)
    m.migrations = []
    mf.save(root, m)
    p = root / '.dk/commands/dk-plan.md'
    p.write_bytes(b'# MY LOCAL RULE\r\n')
    before = mf.tree_hash(root)
    check = CliRunner().invoke(app, ['upgrade', '--check'])
    assert check.exit_code == 1, check.output
    assert mf.tree_hash(root) == before
    assert 'dk-plan.md' in check.output
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 0, result.output
    assert not p.exists()
    assert (root / '.dk/overrides/commands/dk-plan.md').read_bytes() == b'# MY LOCAL RULE\r\n'
    assert 'MY LOCAL RULE' in (root / '.goose/recipes/dk-plan.yaml').read_text()
    assert MIGRATION in mf.load(root).migrations
    assert CliRunner().invoke(app, ['upgrade', '--check']).exit_code == 0


def test_collision_retains_both(scaffold_factory, monkeypatch):
    root = scaffold_factory()
    monkeypatch.chdir(root)
    m = mf.load(root); m.migrations = []; mf.save(root, m)
    p = root / '.dk/commands/dk-plan.md'; p.write_text('legacy')
    ov = root / '.dk/overrides/commands/dk-plan.md'
    ov.parent.mkdir(parents=True); ov.write_text('explicit')
    for flags in (['--check'], [], ['--force']):
        result = CliRunner().invoke(app, ['upgrade', *flags])
        assert result.exit_code == 1, result.output
        assert p.read_text() == 'legacy' and ov.read_text() == 'explicit'
        assert MIGRATION not in mf.load(root).migrations


@pytest.mark.parametrize('fixture', ['rc1_project', 'scaffold_251', 'scaffold_260'])
def test_historical_upgrade(request, fixture):
    root = request.getfixturevalue(fixture)
    p = root / '.dk/commands/dk-tasks.md'
    if not p.exists():
        p = root / '.dk/commands/dk.tasks.md'
    edited = p.read_bytes() + b'\nLOCAL HISTORICAL RULE\n'
    p.write_bytes(edited)
    config = root / '.dk/config.yaml'
    config.write_text(config.read_text() + '\n# retained local comment\n')
    before = mf.tree_hash(root)
    index = (root / '.git/index').read_bytes()
    check = CliRunner().invoke(app, ['upgrade', '--check'])
    assert check.exit_code == 1, check.output
    assert p.name in check.output
    assert mf.tree_hash(root) == before
    assert (root / '.git/index').read_bytes() == index
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 0, result.output
    assert not list((root / '.dk/commands').glob('*.md'))
    assert (root / '.dk/commands/reference').is_dir()
    assert (root / '.dk/overrides/commands/dk-tasks.md').read_bytes() == edited
    assert '# retained local comment' in config.read_text()
    assert MIGRATION in mf.load(root).migrations
    check = CliRunner().invoke(app, ['upgrade', '--check'])
    assert check.exit_code == 0, check.output


@pytest.mark.parametrize('kind', ['identical', 'dotted', 'missing', 'link', 'parent_link', 'unknown', 'double'])
def test_migration_inventory(tmp_path, kind):
    from dkify.scaffold.command_migration import plan_migration, apply_migration
    from dkify.scaffold.init import _find_templates_dir
    root = tmp_path
    folder = root / '.dk/commands'; folder.mkdir(parents=True)
    p = folder / ('dk.plan.md' if kind == 'dotted' else 'dk-plan.md')
    p.write_bytes(b'edited\r\n')
    m = mf.Manifest()
    if kind == 'missing':
        p.unlink(); m.entries['.dk/commands/dk-plan.md'] = mf.Entry('old', 'generated', 'old')
    if kind == 'identical':
        ov = root / '.dk/overrides/commands/dk-plan.md'; ov.parent.mkdir(parents=True); ov.write_bytes(p.read_bytes())
    if kind == 'link':
        p.unlink(); p.symlink_to(root / 'absent')
    if kind == 'parent_link':
        folder.rename(root / 'saved'); folder.symlink_to(root / 'saved', target_is_directory=True)
    if kind == 'unknown':
        p.rename(folder / 'unrecognized.md')
    if kind == 'double':
        (folder / 'dk.plan.md').write_text('different')
    plan = plan_migration(root, m, _find_templates_dir())
    if kind in ('link', 'parent_link', 'unknown', 'double'):
        assert plan.blocked
        return
    assert not plan.blocked
    apply_migration(root, plan, m)
    assert not p.exists()
    if kind != 'missing':
        assert (root / '.dk/overrides/commands/dk-plan.md').read_bytes() == b'edited\r\n'


def test_adopt_does_not_bless_legacy(scaffold_factory, monkeypatch):
    root = scaffold_factory(); monkeypatch.chdir(root)
    m = mf.load(root); m.migrations = []; mf.save(root, m)
    p = root / '.dk/commands/dk-plan.md'; p.write_text('edited')
    result = CliRunner().invoke(app, ['upgrade', '--adopt'])
    assert result.exit_code == 0, result.output
    assert p.read_text() == 'edited'
    assert not (root / '.dk/overrides').exists()
    assert MIGRATION not in mf.load(root).migrations
    assert '.dk/commands/dk-plan.md' not in mf.load(root).entries


@pytest.mark.parametrize('fixture', ['rc1_project', 'scaffold_251', 'scaffold_260'])
def test_release_hash_fallback_without_manifest(request, fixture):
    from dkify.scaffold.command_migration import plan_migration
    from dkify.scaffold.init import _find_templates_dir
    root = request.getfixturevalue(fixture)
    plan = plan_migration(root, mf.Manifest(state='corrupt'), _find_templates_dir())
    assert not plan.blocked
    assert plan.actions and all(a.destination is None for a in plan.actions)


def test_failed_copy_leaves_original_and_can_retry(tmp_path, monkeypatch):
    from dkify.scaffold import command_migration as migration
    from dkify.scaffold.init import _find_templates_dir
    root = tmp_path
    p = root / '.dk/commands/dk-plan.md'; p.parent.mkdir(parents=True); p.write_text('user work')
    m = mf.Manifest()
    plan = migration.plan_migration(root, m, _find_templates_dir())
    original = migration.safe._copy
    def fail(*args):
        raise OSError('copy failed')
    monkeypatch.setattr(migration.safe, '_copy', fail)
    with pytest.raises(OSError, match='copy failed'):
        migration.apply_migration(root, plan, m)
    assert p.read_text() == 'user work'
    monkeypatch.setattr(migration.safe, '_copy', original)
    migration.apply_migration(root, plan, m)
    assert not p.exists()
    assert (root / '.dk/overrides/commands/dk-plan.md').read_text() == 'user work'


def test_parent_swap_refuses_unbacked_deletion(tmp_path, monkeypatch):
    from dkify.scaffold import command_migration as migration
    from dkify.scaffold.init import _find_templates_dir
    import os
    root = tmp_path
    p = root / '.dk/commands/dk-plan.md'; p.parent.mkdir(parents=True); p.write_text('user work')
    replacement = root / '.dk/replacement'
    replacement.mkdir()
    os.link(p, replacement / p.name)
    m = mf.Manifest()
    plan = migration.plan_migration(root, m, _find_templates_dir())
    original = migration.safe._unlink
    def swapped(root, rel, expected):
        parent = p.parent
        parent.rename(root / '.dk/old-commands')
        replacement.rename(parent)
        original(root, rel, expected)
    monkeypatch.setattr(migration.safe, '_unlink', swapped)
    with pytest.raises(OSError, match='changed'):
        migration.apply_migration(root, plan, m)
    assert p.read_text() == 'user work'
    assert (root / '.dk/old-commands/dk-plan.md').read_text() == 'user work'


def test_preview_uses_post_migration_wheel_and_override(scaffold_factory):
    from dkify.scaffold.command_migration import plan_migration
    from dkify.scaffold.artifacts import build_core_plan
    from dkify.scaffold.init import _find_templates_dir
    from dkify.config import read_config
    root = scaffold_factory(agents=('claude', 'codex', 'goose'))
    templates = _find_templates_dir()
    m = mf.load(root); m.migrations = []
    for name, data in [('dk-plan', 'STALE PRISTINE'), ('dk-tasks', 'LOCAL EDIT')]:
        p = root / f'.dk/commands/{name}.md'; p.write_text(data)
    m.entries['.dk/commands/dk-plan.md'] = mf.Entry(mf.sha256_bytes(b'STALE PRISTINE'), 'generated', 'templates/commands/dk-plan.md')
    mf.save(root, m)
    plan = plan_migration(root, m, templates)
    artifacts = build_core_plan(root, read_config(root), templates, agents=('claude', 'codex', 'goose'), projected_bodies=plan.projected)
    renders = {a.rel: a.render() for a in artifacts if a.agent and any(part in ('dk-plan', 'dk-tasks', 'dk-plan.yaml', 'dk-tasks.yaml') for part in Path(a.rel).parts)}
    assert len(renders) == 6
    for rel, text in renders.items():
        assert b'STALE PRISTINE' not in text
        if 'dk-tasks' in rel:
            assert b'LOCAL EDIT' in text


def test_renderer_conflict_retains_incomplete_marker(scaffold_factory, monkeypatch):
    root = scaffold_factory(agents=('claude',)); monkeypatch.chdir(root)
    m = mf.load(root); m.migrations = []; mf.save(root, m)
    p = root / '.dk/commands/dk-plan.md'; p.write_text('local body')
    rendered = root / '.claude/skills/dk-plan/SKILL.md'
    rendered.write_text('local rendered surface')
    result = CliRunner().invoke(app, ['upgrade'])
    assert result.exit_code == 1, result.output
    assert MIGRATION not in mf.load(root).migrations
    assert rendered.read_text() == 'local rendered surface'
    assert (root / '.dk/overrides/commands/dk-plan.md').read_text() == 'local body'
    result = CliRunner().invoke(app, ['upgrade', '--force'])
    assert result.exit_code == 0, result.output
    assert MIGRATION in mf.load(root).migrations
