"""Bounded upgrade reporting regressions. [NOLOG]"""
import re

import pytest
import typer

from dkify.config.lane_migrate import LaneMigration
from dkify.scaffold.refresh import Report
from dkify.scaffold.upgrade_steps import UpgradeCtx, sparse_config, summary


@pytest.mark.parametrize('dry', [True, False])
def test_replacement_migration_is_an_update_not_an_addition(tmp_path, monkeypatch, capsys, dry):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    path = tmp_path / '.dk/prices.yaml'
    path.parent.mkdir()
    original = '# local choice\ncustom: {prompt_per_mtok: 9, completion_per_mtok: 12}\n'
    path.write_text(original)
    ctx = UpgradeCtx.from_flags(tmp_path, check_only=dry)
    ctx.lanes_done = LaneMigration()
    ctx.sparse_sources = {'prices': (path, original, False)}
    ctx.report = Report()
    sparse_config(ctx)
    if dry:
        with pytest.raises(typer.Exit) as exc:
            summary(ctx)
        assert exc.value.exit_code == 1
        assert path.read_text() == original
    else:
        summary(ctx)
        assert '# local choice' in path.read_text()
        assert 'inherit: none' in path.read_text()
    output = capsys.readouterr().out
    assert ('would migrate' if dry else 'migrated') + ' .dk/prices.yaml to explicit replacement' in output
    assert re.search(r'added:\s+0\b', output)
    assert re.search(r'updated:\s+1\b', output)
    assert 'Already up to date' not in output


@pytest.mark.parametrize('dry', [True, False])
def test_edited_retired_vendor_backup_tense(tmp_path, monkeypatch, capsys, dry):
    from dkify import packs
    templates = tmp_path / 'templates'
    source = templates / 'fixture'
    source.mkdir(parents=True)
    (source / 'current.txt').write_text('current')
    dest = tmp_path / '.dk/fixture'
    dest.mkdir(parents=True)
    (dest / 'retired.txt').write_text('local edit')
    monkeypatch.setitem(packs.VENDORED_TREES, 'fixture', ('fixture', '.dk/fixture'))
    monkeypatch.setitem(packs.RETIRED_VENDORED_FILES, 'fixture', {'retired.txt': {'not-the-local-hash'}})
    ctx = UpgradeCtx.from_flags(tmp_path, check_only=dry)
    ctx.templates_dir = templates
    ctx.vendor_guarded('fixture')
    output = capsys.readouterr().out
    assert '.dk/fixture/retired.txt' in output
    assert ('would back up before refresh' if dry else 'backed up before refresh') in output
    if dry:
        assert 'backed up' not in output
        assert 'backed up' not in ' '.join(ctx.added)
        assert (dest / 'retired.txt').read_text() == 'local edit'
        assert not (tmp_path / '.dk/.upgrade-backup').exists()
    else:
        assert not (dest / 'retired.txt').exists()
        backups = list((tmp_path / '.dk/.upgrade-backup').rglob('retired.txt'))
        assert len(backups) == 1 and backups[0].read_text() == 'local edit'
