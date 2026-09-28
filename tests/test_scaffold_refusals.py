"""Required shared output must not silently fail setup. [NOLOG]"""
from copy import deepcopy

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf
from dkify.scaffold.artifacts import _claude_artifacts
from dkify.scaffold.refresh import Mode, Status, apply

runner = CliRunner()
SETTINGS = '.claude/settings.json'


@pytest.mark.parametrize('content', [b'[[invalid', b'[]', b'\xff'])
@pytest.mark.parametrize('history', ['contribution', 'missing', 'legacy'])
def test_invalid_settings_block_upgrade_without_verified_provenance(scaffold_factory, content, history):
    root = scaffold_factory(extra=('--no-runtime',))
    path = root / SETTINGS
    path.write_bytes(content)
    m = mf.load(root)
    if history == 'missing':
        m.entries.pop(SETTINGS)
    elif history == 'legacy':
        m.entries[SETTINGS].sha256 = mf.sha256_bytes(content)
    mf.save(root, m)
    before = deepcopy(m)
    art = next(a for a in _claude_artifacts(root) if a.rel == SETTINGS)
    assert apply([art], m, root, mode=Mode.CHECK).of(Status.BLOCKED)
    assert m == before
    tree = mf.tree_hash(root)
    checked = runner.invoke(app, ['upgrade', '--check'])
    assert checked.exit_code == 1, checked.output
    assert SETTINGS in checked.output and 'blocked' in checked.output.lower()
    assert mf.tree_hash(root) == tree
    applied = runner.invoke(app, ['upgrade'])
    assert SETTINGS in applied.output and 'blocked' in applied.output.lower()
    assert path.read_bytes() == content
    assert mf.load(root).entries[SETTINGS].sha256 is None


@pytest.mark.parametrize('content', [b'[[invalid', b'[]', b'\xff'])
def test_init_reports_invalid_settings_and_records_successful_writes(tmp_path, monkeypatch, content):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / SETTINGS
    path.parent.mkdir()
    path.write_bytes(content)
    result = runner.invoke(app, ['init', 'demo', '--ai', 'claude', '--no-git', '--no-runtime', '--no-interactive'])
    assert result.exit_code == 1, result.output
    assert SETTINGS in result.output and 'incomplete' in result.output.lower()
    assert 'rerun' in result.output.lower()
    assert path.read_bytes() == content
    m = mf.load(tmp_path)
    assert m.entries[SETTINGS].sha256 is None
    assert m.entries['.claude/skills/dk-plan/SKILL.md'].sha256
    path.unlink()
    retry = runner.invoke(app, ['init', 'demo', '--ai', 'claude', '--force', '--no-git', '--no-runtime', '--no-interactive'])
    assert retry.exit_code == 0, retry.output


@pytest.mark.parametrize('agent,rel,content', [
    ('claude', '.mcp.json', b'{"mcpServers":{"dkify":{"command":"custom"}}}\n'),
    ('codex', '.codex/config.toml', b'mcp_servers = { mine = { command = "mine" } }\n'),
    ('goose', '.goose/extensions.yaml', b'[[invalid'),
])
def test_init_reports_refused_mcp(tmp_path, monkeypatch, agent, rel, content):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    result = runner.invoke(app, ['init', 'demo', '--ai', agent, '--no-git', '--no-runtime', '--no-interactive'])
    assert result.exit_code == 1, result.output
    assert rel in result.output and 'incomplete' in result.output.lower()
    assert path.read_bytes() == content
    surface = {'claude': '.claude/skills/dk-plan/SKILL.md',
               'codex': '.codex/skills/dk-plan/SKILL.md',
               'goose': '.goose/recipes/dk-plan.yaml'}[agent]
    assert mf.load(tmp_path).entries[surface].sha256
    if agent == 'goose':
        assert '.goose/recipes/dk-status.yaml' in mf.load(tmp_path).entries


@pytest.mark.parametrize('target', ['mcp', 'env'])
@pytest.mark.parametrize('history', ['contribution', 'missing', 'legacy'])
def test_pack_add_reports_refusal_and_records_partial_install(scaffold_factory, tmp_path, monkeypatch, target, history):
    from tests.test_packs import _make_templates_with_pack, _use_templates
    root = scaffold_factory(extra=('--no-runtime',))
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    rel = '.mcp.json' if target == 'mcp' else '.env.example'
    path = root / rel
    content = b'[[invalid' if target == 'mcp' else b'# user env\nKEEP=mine\n'
    if target == 'env':
        outside = tmp_path / 'outside-env'
        outside.write_bytes(content)
        path.unlink()
        path.symlink_to(outside)
    else:
        path.write_bytes(content)
    m = mf.load(root)
    if history == 'missing':
        m.entries.pop(rel)
    elif history == 'legacy':
        m.entries[rel].sha256 = mf.sha256_bytes(content)
    mf.save(root, m)
    result = runner.invoke(app, ['pack', 'add', 'demo', '--yes'])
    assert result.exit_code == 1, result.output
    assert rel in result.output and 'incomplete' in result.output.lower()
    assert 'rerun' in result.output.lower()
    assert path.read_bytes() == content
    m = mf.load(root)
    assert m.entries[rel].sha256 is None
    assert m.entries['.dk/packs/demo/pack.yaml'].sha256
    assert m.entries['.claude/skills/demo-setup/SKILL.md'].sha256
    path.unlink()
    retry = runner.invoke(app, ['pack', 'add', 'demo', '--yes'])
    assert retry.exit_code == 0, retry.output


def test_init_with_pack_reports_required_server_refusal(tmp_path, monkeypatch):
    from tests.test_packs import _make_templates_with_pack, _use_templates
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    root = tmp_path / 'project'
    root.mkdir()
    monkeypatch.chdir(root)
    path = root / '.mcp.json'
    path.write_text('{"mcpServers":{"hubspot":{"command":"custom"}}}\n')
    result = runner.invoke(app, ['init', 'demo', '--ai', 'claude', '--packs', 'demo',
                                 '--no-git', '--no-runtime', '--no-interactive'])
    assert result.exit_code == 1, result.output
    assert '.mcp.json' in result.output and 'incomplete' in result.output.lower()
    assert 'custom' in path.read_text()
    m = mf.load(root)
    assert m.entries['.mcp.json'].sha256 is None
    assert m.entries['.dk/packs/demo/pack.yaml'].sha256
    assert m.entries['.claude/skills/dk-plan/SKILL.md'].sha256


def test_init_reports_blocked_opt_in_ci(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    root.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    (root / '.github').symlink_to(outside, target_is_directory=True)
    monkeypatch.chdir(root)
    result = runner.invoke(app, ['init', 'demo', '--ai', 'claude', '--github-ci',
                                 '--no-git', '--no-runtime', '--no-interactive'])
    assert result.exit_code == 1, result.output
    assert '.github/workflows/ci.yml' in result.output
    assert 'incomplete' in result.output.lower()
    assert not list(outside.iterdir())
    assert mf.load(root).entries['.claude/skills/dk-plan/SKILL.md'].sha256


def test_pack_reports_blocked_build_registration(scaffold_factory, tmp_path, monkeypatch):
    from tests.test_packs import _make_templates_with_pack, _use_templates
    root = scaffold_factory(extra=('--no-runtime',))
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    outside = tmp_path / 'missing-user-makefile'
    (root / '.dk/make/demo.mk').symlink_to(outside)
    result = runner.invoke(app, ['pack', 'add', 'demo', '--yes'])
    assert result.exit_code == 1, result.output
    assert '.dk/make/demo.mk' in result.output and 'incomplete' in result.output.lower()
    assert not outside.exists()
    assert mf.load(root).entries['.dk/packs/demo/pack.yaml'].sha256
