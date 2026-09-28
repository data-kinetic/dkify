"""Command source contracts. [NOLOG]"""
import hashlib
from pathlib import Path
import pytest
from dkify import command_bodies as resolve
from dkify.scaffold import manifest as mf
from dkify.scaffold.init import _find_templates_dir


def test_wheel_default(tmp_path):
    r = resolve.body(tmp_path, 'dk.plan')
    assert r.source == 'wheel'
    assert r.text == (_find_templates_dir() / 'commands/dk-plan.md').read_text()


def test_legacy_and_completion(tmp_path):
    p = tmp_path / '.dk/commands/dk.plan.md'
    p.parent.mkdir(parents=True)
    p.write_text('legacy')
    assert resolve.body(tmp_path, 'dk-plan').source == 'legacy'
    m = mf.Manifest(migrations=[resolve.MIGRATION])
    mf.save(tmp_path, m)
    assert resolve.body(tmp_path, 'dk-plan').source == 'wheel'
    ov = tmp_path / '.dk/overrides/commands/dk-plan.md'
    ov.parent.mkdir(parents=True)
    ov.write_text('# mine\n')
    r = resolve.body(tmp_path, 'dk-plan')
    assert (r.source, r.text, r.path) == ('override', '# mine\n', ov)


@pytest.mark.parametrize('name', ['../dk-plan', '/dk-plan', 'dk-no-such', 'dk-plan/../../x', 'dk-plan\\x'])
def test_reject_names(tmp_path, name):
    with pytest.raises(ValueError):
        resolve.body(tmp_path, name)


def test_digest_direct_bodies_only(tmp_path):
    d = tmp_path / 'commands'
    d.mkdir()
    p = d / 'dk-x.md'
    p.write_bytes(b'a\r\n')
    before = resolve.digest(tmp_path)
    (d / 'reference').mkdir()
    (d / 'reference/x.md').write_text('reference')
    assert resolve.digest(tmp_path) == before
    p.write_bytes(b'a\n')
    assert resolve.digest(tmp_path) != before


def test_fresh_init_and_goose(scaffold_factory):
    root = scaffold_factory(agents=('claude', 'codex', 'goose'))
    assert not list((root / '.dk/commands').glob('*.md'))
    assert resolve.MIGRATION in mf.load(root).migrations
    assert (root / '.dk/commands/reference').is_dir()
    (root / '.goose/recipes/dk-plan.yaml').write_text('STALE-INSTRUCTION')
    ov = root / '.dk/overrides/commands/dk-plan.md'
    ov.parent.mkdir(parents=True)
    ov.write_text('SELECTED-INSTRUCTION')
    from dkify.runtime.invoke import build
    spec, argv, _ = build('goose', 'dk-plan', project_root=root)
    assert spec.body == 'SELECTED-INSTRUCTION'
    assert argv.prewrite
    recipe, text = next(iter(argv.prewrite.items()))
    assert recipe in argv.argv
    assert 'SELECTED-INSTRUCTION' in text and 'STALE-INSTRUCTION' not in text
    assert not Path(recipe).exists()


def test_override_render_and_raw_cli(scaffold_factory, monkeypatch):
    from typer.testing import CliRunner
    from dkify.cli import app
    root = scaffold_factory(agents=('claude',))
    monkeypatch.chdir(root)
    ov = root / '.dk/overrides/commands/dk-plan.md'
    ov.parent.mkdir(parents=True)
    ov.write_text('# mine [[literal]]\n')
    runner = CliRunner()
    out = runner.invoke(app, ['commands', 'show', 'dk-plan', '--source'])
    assert out.exit_code == 0
    assert out.stdout == '# mine [[literal]]\n'
    assert str(ov) in out.stderr
    out = runner.invoke(app, ['upgrade'])
    assert out.exit_code == 0, out.output
    assert '# mine [[literal]]' in (root / '.claude/skills/dk-plan/SKILL.md').read_text()


def test_upgrade_migrates_pristine_existing_bodies(scaffold_factory, monkeypatch):
    from typer.testing import CliRunner
    from dkify.cli import app
    root = scaffold_factory(agents=('claude',))
    monkeypatch.chdir(root)
    m = mf.load(root)
    m.migrations = []
    p = root / '.dk/commands/dk-plan.md'
    p.write_text('legacy project instructions')
    m.entries[str(p.relative_to(root))] = mf.Entry(sha256=mf.sha256_file(p), cls='generated', source='templates/commands/dk-plan.md')
    mf.save(root, m)
    out = CliRunner().invoke(app, ['upgrade'])
    assert out.exit_code == 0, out.output
    assert not p.exists()
    assert resolve.MIGRATION in mf.load(root).migrations
    assert 'legacy project instructions' not in (root / '.claude/skills/dk-plan/SKILL.md').read_text()


def test_body_does_not_expand_profile(scaffold_factory):
    from dkify.runtime.invoke import build
    from dkify.agents.runtime import UnsupportedInvocation
    root = scaffold_factory(profile='minimal')
    assert resolve.body(root, 'dk-debug').source == 'wheel'
    with pytest.raises(UnsupportedInvocation, match='profile'):
        build('claude', 'dk-debug', project_root=root)


def test_clarification_uses_override(tmp_path):
    from dkify.pipeline.clarification import human_body, autonomous_body
    p = tmp_path / '.dk/overrides/commands/dk-clarify.md'
    p.parent.mkdir(parents=True)
    p.write_text('selected clarification')
    assert human_body(tmp_path, None, '').startswith('selected clarification')
    assert autonomous_body(tmp_path, None, '').startswith('selected clarification')


@pytest.mark.parametrize('command,verb', [('dk-auto', 'auto run'), ('dk-implement', 'implement run'), ('dk-swarm', 'swarm run')])
@pytest.mark.parametrize('source', ['wheel', 'override'])
def test_goose_managed_recipe_keeps_launch_agent(scaffold_factory, command, verb, source):
    import yaml
    from dkify.runtime.invoke import build
    root = scaffold_factory(agents=('goose',))
    (root / f'.goose/recipes/{command}.yaml').write_text('STALE-INSTRUCTION')
    if source == 'override':
        path = root / f'.dk/overrides/commands/{command}.md'
        path.parent.mkdir(parents=True)
        path.write_text(f'dkify {verb} $ARGUMENTS\n')
    spec, argv, _ = build('goose', command, project_root=root, arguments='test-feature')
    recipe, text = next(iter(argv.prewrite.items()))
    assert recipe in argv.argv
    instructions = yaml.safe_load(text)['instructions']
    assert f'dkify {verb} --agent goose ' in instructions
    assert 'STALE-INSTRUCTION' not in instructions
    assert '--agent goose --agent goose' not in instructions
    assert str(spec.result_path) in instructions


def test_goose_literal_internal_body_keeps_exact_launch_text(scaffold_factory):
    import yaml
    from dkify.runtime.invoke import build
    root = scaffold_factory(agents=('goose',))
    literal = 'dkify auto run --agent claude fixture\n'
    _, argv, _ = build('goose', 'dk-auto', project_root=root, body=literal)
    instructions = yaml.safe_load(next(iter(argv.prewrite.values())))['instructions']
    assert literal in instructions
    assert '--agent goose' not in instructions


def test_managed_launch_transformation_does_not_duplicate_agent():
    from dkify.agents.goose import GooseIntegration
    agent = GooseIntegration()
    for name, text in [('dk-auto', 'dkify auto run --agent goose x'),
                       ('dk-implement', 'dkify implement next x --agent goose'),
                       ('dk-swarm', 'dkify swarm run --agent codex x')]:
        assert agent.launch_agent_body(name, text) == text


# ---------- spec 015: the app source (FR-009, FR-012) ----------


def _app(tmp_path):
    from dkify.app_harness import validate_harness
    from dkify.app_harness.validate import core_verbs
    from dkify.command_registry import Owner, Registry
    from tests.app_harness_fixtures import make_harness

    hdir = make_harness(tmp_path, 'dataset', skills={
        'onboard': {'body': 'Onboard {{ it }} with $ARGUMENTS.\n', 'frontmatter': {'model': 'x'}}})
    harness, errors = validate_harness(hdir, core_verbs=core_verbs())
    assert errors == []
    registry = Registry.core_and_packs(tmp_path)
    registry.register(Owner('app', 'dataset'), {s.command_id for s in harness.skills})
    return harness.skills[0], registry


def test_app_body_is_the_skill_md_bytes_with_app_provenance(tmp_path):
    skill, _ = _app(tmp_path)
    r = resolve.app_body(tmp_path, skill)
    path = tmp_path / 'harness/dataset/skills/onboard/SKILL.md'
    assert (r.source, r.path) == ('app', path)
    assert r.text == path.read_text()
    assert r.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_an_app_override_file_is_not_a_candidate(tmp_path):
    skill, _ = _app(tmp_path)
    ov = tmp_path / '.dk/overrides/commands/dataset-onboard.md'
    ov.parent.mkdir(parents=True)
    ov.write_text('OVERRIDE')
    assert resolve.app_body(tmp_path, skill).source == 'app'
    assert 'OVERRIDE' not in resolve.app_body(tmp_path, skill).text


def test_core_ids_resolve_exactly_as_before_with_a_registry(tmp_path):
    _, registry = _app(tmp_path)
    for name in ('dk-plan', 'dk.plan', 'plan'):
        assert resolve.body(tmp_path, name, registry=registry) == resolve.body(tmp_path, name)
    with pytest.raises(ValueError, match='Unknown core command'):
        resolve.body(tmp_path, 'dk-no-such', registry=registry)


def test_select_and_body_refuse_an_app_id_before_normalize_command(tmp_path, monkeypatch):
    _, registry = _app(tmp_path)
    seen = []

    def spy(value):
        seen.append(value)
        raise AssertionError(f'normalize_command saw {value!r}')

    monkeypatch.setattr('dkify.command_bodies.canonical_name', spy)
    monkeypatch.setattr('dkify.command_registry.normalize_command', spy)
    for call in (resolve.select, resolve.body):
        with pytest.raises(ValueError, match='app command: resolve with app_body'):
            call(tmp_path, 'dataset-onboard', registry=registry)
    assert seen == []
