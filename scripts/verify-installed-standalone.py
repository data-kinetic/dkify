"""Verify the installed wheel scaffolds and executes without Carbon or network. [NOLOG]"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import sysconfig
import tempfile


def verify_wheel_commands(root, patch, fixture, execute):
    """Exercise all wheel trust outcomes with the controlled local child. [NOLOG]"""
    # Independent of the legacy compatibility case retained in main().
    from dkify.command_bodies import body, digest
    from dkify.scaffold.init import _find_templates_dir
    from dkify.runtime.invoke import integration_for
    from dkify.commands import strip_frontmatter
    import yaml
    wheel_evidence = {}
    for trust in ('missing', 'mismatch', 'matching'):
        case = root / ('wheel-' + trust)
        case.mkdir()
        project, request = fixture.execution_project.__wrapped__(case, patch)
        fixture.wheel_execution_project(project, request)
        patch.delenv('DK_TRUSTED_COMMANDS_DIGEST', raising=False)
        if trust != 'missing':
            patch.setenv('DK_TRUSTED_COMMANDS_DIGEST',
                         digest(_find_templates_dir()) if trust == 'matching' else '0' * 64)
        capture = case / 'launched-recipe.yaml'
        agent = case / 'bin/goose'
        agent.write_text(agent.read_text().replace(
            "Path('greeting.txt').write_text('hello')",
            f"Path({str(capture)!r}).write_text(Path(sys.argv[sys.argv.index('--recipe') + 1]).read_text())\n"
            "Path('greeting.txt').write_text('hello')"))
        selected = body(project, request['command'])
        assert selected.source == 'wheel'
        result = execute(request, project)
        if trust == 'matching':
            assert result['outcome'] == 'done', result
            assert result['gates'] == [{'name': 'greeting', 'exitCode': 0}], result
            instructions = yaml.safe_load(capture.read_text())['instructions']
            expected = integration_for('goose').launch_agent_body('dk-implement', strip_frontmatter(selected.text)[1])
            expected = expected.replace('$ARGUMENTS', request['feature'] + ' ' + request['taskId'])
            assert expected in instructions
            wheel_evidence[trust] = 'executed installed body through controlled Goose recipe'
        else:
            assert result['outcome'] == 'failed', result
            error = 'DK_TRUSTED_COMMANDS_DIGEST' if trust == 'missing' else 'commands digest mismatch'
            assert error in result['errorMessage'], result
            assert not capture.exists(), 'Refused trust launched the agent'
            wheel_evidence[trust] = 'refused before child launch'
    return wheel_evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo-root', type=Path, default=Path(__file__).resolve().parents[1],
                        help='Checkout containing the controlled execution fixture; never added to Python imports.')
    parser.add_argument('--expected-sha', required=True, help='Exact source SHA embedded in the tested wheel.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error('Evidence output must not already exist')

    import dkify
    from dkify.release_baseline import installed_identity
    installed_roots = {Path(sysconfig.get_path(key)).resolve() for key in ('purelib', 'platlib')}
    package_path = Path(dkify.__file__).resolve()
    assert any(package_path.is_relative_to(root) for root in installed_roots), 'dkify must be imported from the installed wheel'
    identity = installed_identity()
    assert identity.get('provenance') == 'packaged-build' and identity.get('dirty') is False, 'Clean packaged provenance is required'
    assert identity.get('sha') == args.expected_sha, 'Installed wheel source SHA differs from expected candidate'

    import pytest
    from typer.testing import CliRunner
    from dkify.cli import app
    from dkify.execution.worker import execute

    # Load only the test fixture by absolute file; do not add the source checkout
    # (or its src directory) to sys.path/PYTHONPATH.
    fixture_path = args.repo_root.resolve() / 'tests/test_execution_worker.py'
    # The fixture imports `tests.conftest`. Register `tests` as a package rooted at the
    # checkout's tests/ directory rather than putting the checkout on sys.path: that would
    # also be the one way an uninstalled `src/` could shadow the wheel under test.
    import types
    tests_pkg = types.ModuleType('tests')
    tests_pkg.__path__ = [str(args.repo_root.resolve() / 'tests')]
    sys.modules.setdefault('tests', tests_pkg)
    spec = importlib.util.spec_from_file_location('standalone_acceptance_fixture', fixture_path)
    assert spec and spec.loader, 'Controlled execution fixture is unavailable'
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)

    with tempfile.TemporaryDirectory(prefix='dkify-wheel-standalone-') as temporary, pytest.MonkeyPatch.context() as patch:
        root = Path(temporary)
        home = root / 'home'
        home.mkdir()
        patch.setenv('HOME', str(home))
        patch.setenv('XDG_CONFIG_HOME', str(home / '.config'))
        patch.setenv('XDG_DATA_HOME', str(home / '.local/share'))
        patch.setenv('DK_CREDENTIALS', str(root / 'absent-credentials.json'))
        patch.setenv('DK_CREDENTIAL_STORE', 'file')
        patch.setenv('DK_TELEMETRY', '0')
        patch.setenv('DKIFY_UPDATE_HOME', str(root / 'update-state'))
        patch.setenv('GIT_ALLOW_PROTOCOL', 'file')
        for key in tuple(os.environ):
            if key.startswith(('DK_API_', 'DK_ORG_', 'DK_EXECUTION_', 'GOOSE_', 'ANTHROPIC_', 'OPENAI_', 'OPENROUTER_', 'NVIDIA_')) or key in ('DK_RELEASE_BASELINE', 'DK_AUTH_PROFILE', 'DK_PROFILE', 'DK_SUBJECT', 'PYTHONHOME', 'DK_FLEET_EXECUTION_CONTEXT'):
                patch.delenv(key, raising=False)

        attempts = root / 'network-attempts.log'
        guard = root / 'python-network-guard'
        guard.mkdir()
        # The guard also applies to the real Python child used by the fake agent.
        # Its only import path is this guard and the installed site-packages.
        (guard / 'sitecustomize.py').write_text(
            'import socket\nfrom pathlib import Path\n'
            'def deny(*args, **kwargs):\n'
            f'    with Path({str(attempts)!r}).open("a") as handle: handle.write("attempt\\n")\n'
            '    raise RuntimeError("Network forbidden by standalone acceptance")\n'
            'socket.socket.connect = deny\nsocket.socket.connect_ex = deny\nsocket.create_connection = deny\n'
        )
        patch.setenv('PYTHONPATH', os.pathsep.join([str(guard), *sorted(map(str, installed_roots))]))
        patch.setenv('PYTHONSAFEPATH', '1')

        def deny(*_args, **_kwargs):
            with attempts.open('a') as handle:
                handle.write('attempt\n')
            raise RuntimeError('Network forbidden by standalone acceptance')

        # Install the ban before scaffolding, not merely before execution.
        patch.setattr(socket.socket, 'connect', deny)
        patch.setattr(socket.socket, 'connect_ex', deny)
        patch.setattr(socket, 'create_connection', deny)
        scaffold = root / 'scaffold'
        scaffold.mkdir()
        patch.chdir(scaffold)
        result = CliRunner().invoke(app, ['init', 'standalone', '--ai', 'goose', '--no-git',
                                        '--no-interactive', '--distributor', 'off'])
        assert result.exit_code == 0, result.output
        assert (scaffold / '.goose/recipes/dk-specify.yaml').is_file()
        enabled = root / 'distributor-scaffold'
        enabled.mkdir()
        patch.chdir(enabled)
        result = CliRunner().invoke(app, ['init', 'offline-distributor', '--ai', 'codex',
                                        '--no-git', '--no-interactive', '--distributor', 'on'])
        assert result.exit_code == 0, result.output
        assert not (enabled / '.dk/distributor').exists()
        tasks = enabled / '.dk/specs/001-offline/tasks.md'
        tasks.parent.mkdir(parents=True)
        tasks.write_text('# Tasks\n\n## Phase 1\n- [ ] T001 Implement offline acceptance\n')
        result = CliRunner().invoke(app, ['distributor', 'run', '--estimate', '--tasks', str(tasks)])
        assert result.exit_code == 0, result.output
        result = CliRunner().invoke(app, ['distributor', 'run', '--task', 'T001', '--feature',
                                        '001-offline', '--dry-run', '--allow-dirty'])
        assert result.exit_code == 0, result.output
        assert not (home / '.dk/runtimes').exists(), 'Preview provisioned a runtime'
        assert not (home / '.dk/cache/openrouter').exists(), 'Offline command created catalogue cache'
        from dkify.distributor import dkd_config_modules
        modules = dkd_config_modules(enabled)
        assert Path(modules.config.__file__).is_relative_to(package_path.parent)
        project, request = fixture.execution_project.__wrapped__(root, patch)
        result = execute(request, project)
        assert result['outcome'] == 'done', result
        assert result['gates'] == [{'name': 'greeting', 'exitCode': 0}], result
        assert (project / 'greeting.txt').read_text() == 'hello'
        wheel_evidence = verify_wheel_commands(root, patch, fixture, execute)
        assert not attempts.exists(), 'Standalone attempted a network connection'
        assert not (home / '.dk/cache/openrouter').exists(), 'Standalone created catalogue cache'

        for name, module in tuple(sys.modules.items()):
            if name == 'dkify' or name.startswith('dkify.'):
                location = getattr(module, '__file__', None)
                assert not location or any(Path(location).resolve().is_relative_to(path) for path in installed_roots), name
        report = {'schema': 'dk.standalone-acceptance.v1', 'installation': identity,
                  'standalone': 'passed', 'scaffold': 'passed', 'gate': 'passed',
                  'wheel_command_trust': wheel_evidence,
                  'distributor': 'passed-from-wheel', 'distributor_preview_runtime': 'absent',
                  'network_attempts': 0, 'network_denied_before_scaffold': True,
                  'carbon_credentials': 'absent', 'package_import': 'installed-wheel',
                  'execution': 'controlled local child process; no provider calls'}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as handle:
        handle.write(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
