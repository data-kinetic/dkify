"""Central runtime and package provenance contracts. [NOLOG]"""
import sys
from pathlib import Path

from dkify import dkd_runtime


def test_runtime_dir_is_per_version(monkeypatch, tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path))
    assert dkd_runtime.runtime_dir('3.0.1') == tmp_path / '.dk/runtimes/dkd-3.0.1'


def test_package_loader_never_captures_project_path(tmp_path):
    from dkify.distributor import dkd_config_modules
    legacy = tmp_path / '.dk/distributor/src/dkd'
    legacy.mkdir(parents=True)
    (legacy / '__init__.py').write_text('')
    (legacy / 'config.py').write_text("raise AssertionError('legacy loaded')")
    before = list(sys.path)
    modules = dkd_config_modules(tmp_path)
    assert modules.config.__file__ != str(legacy / 'config.py')
    assert sys.path == before


def test_init_vendors_nothing(scaffold_factory):
    root = scaffold_factory(distributor='on')
    assert not (root / '.dk/distributor').exists()
    assert (root / '.dk/distributor.yaml').is_file()

import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture
def runtime_factory(monkeypatch, tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    calls = []
    def build(path, expected):
        calls.append(path)
        time.sleep(.02)
        (path / 'bin').mkdir()
        (path / 'bin/python').symlink_to(sys.executable)
        binary = path / 'bin/dkd'
        binary.write_text(f'#!{path}/bin/python\nprint("runtime launched")\n')
        binary.chmod(0o755)
        (path / 'dkd').mkdir()
        (path / 'dkd/__init__.py').write_text('')
        return {'dkd': '0.1.0'}
    monkeypatch.setattr(dkd_runtime, '_build', build)
    monkeypatch.setattr(dkd_runtime, '_probe', lambda path: {
        'python': dkd_runtime.python_abi(), 'dkd': str(path / 'dkd/__init__.py'),
        'dependencies': {'dkd': '0.1.0'}, 'interpreter': str(Path(sys._base_executable).resolve())})
    return calls


def test_atomic_publication_retains_runnable_generations(runtime_factory):
    first = dkd_runtime.ensure(bootstrap=True)
    assert first == dkd_runtime.ready()
    assert dkd_runtime.ensure(bootstrap=False) == first
    second = dkd_runtime.ensure(bootstrap=True, force=True)
    assert second != first
    assert first.exists()
    assert dkd_runtime.runtime_dir().is_symlink()
    assert subprocess.check_output([str(first / 'bin/dkd')], text=True).strip() == 'runtime launched'
    assert len(runtime_factory) == 2


def test_concurrent_installers_publish_once(runtime_factory):
    with ThreadPoolExecutor(max_workers=4) as pool:
        paths = list(pool.map(lambda _: dkd_runtime.ensure(bootstrap=True), range(4)))
    assert len(set(paths)) == 1
    assert len(runtime_factory) == 1


def test_failed_install_preserves_previous_generation(runtime_factory, monkeypatch):
    first = dkd_runtime.ensure(bootstrap=True)
    def fail(*args):
        raise KeyboardInterrupt()
    monkeypatch.setattr(dkd_runtime, '_build', fail)
    with pytest.raises(KeyboardInterrupt):
        dkd_runtime.ensure(bootstrap=True, force=True)
    assert dkd_runtime.ready() == first


@pytest.mark.parametrize('key', ['source_digest', 'package_digest', 'python', 'interpreter', 'base_interpreter', 'recipe'])
def test_runtime_rebuilt_on_identity_mismatch(runtime_factory, key):
    first = dkd_runtime.ensure(bootstrap=True)
    marker = first / dkd_runtime.MARKER
    data = json.loads(marker.read_text())
    data[key] = 'obsolete'
    marker.write_text(json.dumps(data))
    assert dkd_runtime.ready() is None
    assert dkd_runtime.ensure(bootstrap=True) != first


@pytest.mark.parametrize('damage', ['missing', 'shebang', 'marker'])
def test_incomplete_generation_is_never_ready(runtime_factory, damage):
    first = dkd_runtime.ensure(bootstrap=True)
    if damage == 'missing':
        (first / 'bin/dkd').unlink()
    elif damage == 'shebang':
        (first / 'bin/dkd').write_text('#!/wrong/python\n')
    else:
        (first / dkd_runtime.MARKER).write_text('{')
    assert dkd_runtime.ready() is None


def test_no_consent_never_creates_runtime(monkeypatch, tmp_path):
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setattr('dkify.distributor._is_interactive', lambda: False)
    for value in (False, None):
        with pytest.raises(dkd_runtime.RuntimeUnavailable, match='--bootstrap'):
            dkd_runtime.ensure(bootstrap=value)
    assert not (tmp_path / '.dk').exists()


def test_tty_consent(runtime_factory, monkeypatch):
    monkeypatch.setattr('dkify.distributor._is_interactive', lambda: True)
    monkeypatch.setattr('typer.confirm', lambda *a, **kw: True)
    assert dkd_runtime.ensure(bootstrap=None)


def _host_site_packages() -> str:
    """The `.pth` body that lends a fixture runtime this interpreter's dependencies.

    Every site-packages directory on `sys.path`, not just `purelib`: under
    `uv run --with-editable` (this repo's own gate) `purelib` names uv's throwaway overlay
    env and the project's dependencies (typer, …) sit in `.venv`, so a purelib-only link
    failed four tests locally while CI, which installs one env, was green."""
    return "".join(p + "\n" for p in sys.path if p.endswith("site-packages"))


def test_probe_checks_actual_child_package_without_host_paths(tmp_path, monkeypatch):
    import shutil
    import venv
    generation = tmp_path / 'runtime'
    venv.EnvBuilder(with_pip=False, symlinks=True, system_site_packages=True).create(generation)
    site = next((generation / 'lib').glob('python*/site-packages'))
    shutil.copytree(dkd_runtime.source_dir() / 'src/dkd', site / 'dkd')
    (site / 'test-dependencies.pth').write_text(_host_site_packages())
    monkeypatch.setenv('PYTHONPATH', '/does/not/exist')
    result = dkd_runtime._probe(generation)
    assert result['python'] == dkd_runtime.python_abi()
    assert Path(result['dkd']).is_relative_to(generation)


def test_bootstrap_script_delegates_to_cli():
    from dkify.scaffold.init import _find_templates_dir
    text = (_find_templates_dir() / 'scripts/distributor-bootstrap.sh').read_text()
    assert 'exec dkify distributor bootstrap "$@"' in text
    assert 'pip install' not in text


def test_engine_environment_drops_legacy_dkd_roots(monkeypatch, tmp_path):
    from dkify.distributor import _engine_env
    legacy = tmp_path / 'old/src'
    (legacy / 'dkd').mkdir(parents=True)
    monkeypatch.syspath_prepend(str(legacy))
    assert str(legacy) not in _engine_env()['PYTHONPATH'].split(os.pathsep)


def test_estimate_and_dry_run_need_no_runtime(scaffold_factory, monkeypatch, tmp_path):
    from typer.testing import CliRunner
    from dkify.cli import app
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    root = scaffold_factory(distributor='on')
    monkeypatch.chdir(root)
    tasks = root / '.dk/specs/001-offline/tasks.md'
    tasks.parent.mkdir(parents=True)
    tasks.write_text('# Tasks\n\n## Phase 1\n- [ ] T001 Implement the offline check\n')
    monkeypatch.setattr(dkd_runtime, 'ensure', lambda **kw: pytest.fail('provision attempted'))
    estimate = CliRunner().invoke(app, ['distributor', 'run', '--estimate', '--tasks', str(tasks)])
    assert estimate.exit_code == 0, estimate.output
    dry = CliRunner().invoke(app, ['distributor', 'run', '--task', 'T001', '--feature',
                                  '001-offline', '--dry-run', '--allow-dirty'])
    assert dry.exit_code == 0, dry.output
    assert not (root / '.dk/distributor').exists()
    assert not dkd_runtime.runtime_dir().parent.exists()


def test_force_init_preserves_legacy_edited_tree(scaffold_factory, monkeypatch):
    from typer.testing import CliRunner
    from dkify.cli import app
    root = scaffold_factory(distributor='on')
    legacy = root / '.dk/distributor/src/dkd/private.py'
    legacy.parent.mkdir(parents=True)
    legacy.write_text('# user work\n')
    monkeypatch.chdir(root)
    result = CliRunner().invoke(app, ['init', 'x', '--ai', 'claude', '--no-interactive',
                                     '--no-git', '--distributor', 'on', '--force'])
    assert result.exit_code == 0, result.output
    assert legacy.read_text() == '# user work\n'
    assert not (root / '.dk/distributor/pyproject.toml').exists()


def test_packaging_metadata_changes_identity(monkeypatch, tmp_path):
    source = tmp_path / 'package'
    (source / 'src/dkd').mkdir(parents=True)
    (source / 'src/dkd/__init__.py').write_text('')
    metadata = source / 'pyproject.toml'
    metadata.write_text('[project]\ndependencies = []\n')
    monkeypatch.setattr(dkd_runtime, 'source_dir', lambda: source)
    first = dkd_runtime.identity()
    metadata.write_text('[project]\ndependencies = ["openai>=2"]\n')
    second = dkd_runtime.identity()
    assert first['source_digest'] == second['source_digest']
    assert first['package_digest'] != second['package_digest']


def test_invocation_prioritizes_immutable_runtime_over_host_dkd(tmp_path, monkeypatch):
    from dkify.distributor import _engine_env
    runtime = tmp_path / 'generation'
    site = runtime / f'lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages'
    (site / 'dkd').mkdir(parents=True)
    (site / 'dkd/__init__.py').write_text('ORIGIN="runtime"\n')
    env = _engine_env(runtime)
    assert env['PYTHONPATH'].split(os.pathsep)[0] == str(site)
    child = subprocess.run([sys.executable, '-P', '-c', 'import dkd; print(dkd.ORIGIN)'],
                           env=env, capture_output=True, text=True, check=True)
    assert child.stdout.strip() == 'runtime'


def test_process_installers_share_one_publication(tmp_path):
    home = tmp_path / 'home'
    log = tmp_path / 'installs'
    code = '''
import json, os, sys, time
from pathlib import Path
from dkify import dkd_runtime as r
os.environ['HOME'] = sys.argv[1]
def build(path, expected):
    with Path(sys.argv[2]).open('a') as f: f.write('install\\n')
    time.sleep(.1)
    (path / 'bin').mkdir()
    (path / 'bin/python').symlink_to(sys.executable)
    binary = path / 'bin/dkd'
    binary.write_text(f'#!{path}/bin/python\\n')
    binary.chmod(0o755)
    return {}
r._build = build
r._probe = lambda p: {'python':r.python_abi(), 'interpreter':str(Path(sys._base_executable).resolve()), 'dkd':str(p / 'dkd/__init__.py')}
print(r.ensure(bootstrap=True))
'''
    processes = [subprocess.Popen([sys.executable, '-c', code, str(home), str(log)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for _ in range(3)]
    outputs = [p.communicate(timeout=30) for p in processes]
    assert all(p.returncode == 0 for p in processes), outputs
    assert len({out for out, err in outputs}) == 1
    assert log.read_text().splitlines() == ['install']


def test_same_generation_uses_each_invoking_engine(tmp_path, monkeypatch):
    import dkify
    from dkify.distributor import _engine_env
    runtime = tmp_path / 'generation'
    site = runtime / f'lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages'
    (site / 'dkd').mkdir(parents=True)
    (site / 'dkd/__init__.py').write_text('ORIGIN="shared runtime"\n')
    for label in ('engine-one', 'engine-two'):
        engine = tmp_path / label / 'dkify/__init__.py'
        engine.parent.mkdir(parents=True)
        engine.write_text(f'ORIGIN={label!r}\n')
        monkeypatch.setattr(dkify, '__file__', str(engine))
        child = subprocess.run([sys.executable, '-P', '-c',
                                'import dkify,dkd; print(dkify.ORIGIN,dkd.ORIGIN)'],
                               env=_engine_env(runtime), capture_output=True, text=True, check=True)
        assert child.stdout.strip() == f'{label} shared runtime'
    assert not list(runtime.rglob('*.pth'))


def test_physical_runtime_directory_is_preserved(runtime_factory):
    first = dkd_runtime.ensure(bootstrap=True)
    public = dkd_runtime.runtime_dir()
    public.unlink()
    public.mkdir()
    (public / 'user-file').write_text('preserve me\n')
    with pytest.raises(dkd_runtime.RuntimeUnavailable, match='legacy physical'):
        dkd_runtime.ensure(bootstrap=True, force=True)
    assert first.exists()
    assert (public / 'user-file').read_text() == 'preserve me\n'


def test_wrong_interpreter_is_not_ready(runtime_factory, monkeypatch):
    path = dkd_runtime.ensure(bootstrap=True)
    monkeypatch.setattr(dkd_runtime, '_probe', lambda p: {
        'python': dkd_runtime.python_abi(), 'interpreter': '/wrong/python',
        'dkd': str(path / 'dkd/__init__.py')})
    assert dkd_runtime.ready() is None


@pytest.mark.parametrize('selection', ['environment', 'invoking-engine'])
def test_copied_venv_interpreter_builds_and_reuses_runtime(tmp_path, monkeypatch, selection):
    """Exercise real copied/base interpreters; replace only pip's offline installation."""
    import shutil
    import sysconfig
    import venv

    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    selected = tmp_path / 'selected'
    venv.EnvBuilder(with_pip=False, symlinks=False).create(selected)
    # uv's macOS executable resolves libpython relative to itself even when copied.
    library = Path(sys.base_prefix) / 'lib' / (sysconfig.get_config_var('LDLIBRARY') or '')
    if sys.platform == 'darwin' and library.is_file():
        (selected / 'lib' / library.name).symlink_to(library)
    executable = selected / 'bin/python'
    dependencies = _host_site_packages()
    if selection == 'environment':
        monkeypatch.setenv('DKIFY_PYTHON', str(executable))
    else:
        monkeypatch.delenv('DKIFY_PYTHON', raising=False)
        monkeypatch.setattr(sys, 'executable', str(executable))
    real_run = subprocess.run
    installs = []

    def offline_install(argv, **kwargs):
        if argv[1:4] != ['-m', 'pip', 'install']:
            return real_run(argv, **kwargs)
        generation = Path(argv[0]).parent.parent
        installs.append(generation)
        site = next((generation / 'lib').glob('python*/site-packages'))
        shutil.copytree(dkd_runtime.source_dir() / 'src/dkd', site / 'dkd')
        (site / 'test-dependencies.pth').write_text(dependencies)
        entry = generation / 'bin/dkd'
        entry.write_text(f'#!{generation}/bin/python\nimport dkd\n')
        entry.chmod(0o755)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(subprocess, 'run', offline_install)
    generation = dkd_runtime.ensure(bootstrap=True)
    probe = dkd_runtime._probe(generation)
    marker = json.loads((generation / dkd_runtime.MARKER).read_text())
    assert marker['interpreter'] == str(executable.resolve())
    assert marker['interpreter'] != probe['interpreter']
    assert marker['base_interpreter'] == probe['interpreter']
    assert dkd_runtime.ensure(bootstrap=False) == generation
    assert dkd_runtime.ready() == generation
    assert installs == [generation]
    # Same underlying base is not permission to reuse a different selected launcher.
    monkeypatch.setenv('DKIFY_PYTHON', probe['interpreter'])
    changed = dkd_runtime.identity()
    assert changed['interpreter'] != marker['interpreter']
    assert changed['base_interpreter'] == marker['base_interpreter']
    assert dkd_runtime.ready() is None


def test_symlinked_home_builds_canonical_generation_and_reuses_it(tmp_path, monkeypatch):
    """Real venv/import/launcher paths agree even when HOME names a symlink."""
    import shutil
    import sysconfig

    physical = tmp_path / 'physical-home'
    physical.mkdir()
    home = tmp_path / 'home-alias'
    home.symlink_to(physical, target_is_directory=True)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.delenv('DKIFY_PYTHON', raising=False)
    dependencies = _host_site_packages()
    real_run = subprocess.run
    installs = []

    def offline_install(argv, **kwargs):
        if argv[1:4] != ['-m', 'pip', 'install']:
            return real_run(argv, **kwargs)
        generation = Path(argv[0]).parent.parent
        installs.append(generation)
        site = next((generation / 'lib').glob('python*/site-packages'))
        shutil.copytree(dkd_runtime.source_dir() / 'src/dkd', site / 'dkd')
        (site / 'test-dependencies.pth').write_text(dependencies)
        entry = generation / 'bin/dkd'
        entry.write_text(f'#!{generation}/bin/python\nimport dkd\nprint(dkd.__file__)\n')
        entry.chmod(0o755)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(subprocess, 'run', offline_install)
    generation = dkd_runtime.ensure(bootstrap=True)
    assert generation == generation.resolve()
    assert generation.is_relative_to(physical.resolve())
    assert dkd_runtime.runtime_dir().is_symlink()
    assert dkd_runtime.runtime_dir().resolve() == generation
    assert dkd_runtime.ready() == generation
    assert dkd_runtime.ensure(bootstrap=False) == generation
    assert installs == [generation]
    child = real_run([str(generation / 'bin/dkd')], capture_output=True, text=True, check=True)
    assert Path(child.stdout.strip()).resolve().is_relative_to(generation)


def test_ready_answers_none_when_the_interpreter_probe_fails(monkeypatch, tmp_path):
    """ready() is an inspect. A base-interpreter probe that fails means 'not ready', and
    must not raise into doctor, routing or distributor status."""
    monkeypatch.setenv("HOME", str(tmp_path))

    def broken(_selected):
        raise dkd_runtime.RuntimeUnavailable("Selected Python failed its base interpreter check")

    monkeypatch.setattr(dkd_runtime, "_base_interpreter", broken)
    assert dkd_runtime.ready() is None
