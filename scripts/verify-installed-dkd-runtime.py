"""Verify an installed wheel's central dkd and direct engine offline. [NOLOG]

Supply a local wheelhouse containing dkd's declared dependencies and hatchling's
build dependencies. The runtime installs the packaged source non-editably under
PIP_NO_INDEX; the subsequent previews and real direct child run under a socket ban.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import sys
import sysconfig
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-sha', required=True)
    parser.add_argument('--wheelhouse', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    wheelhouse = args.wheelhouse.resolve(strict=True)
    output = args.output.resolve()
    if output.exists():
        parser.error('Evidence output already exists')

    import dkify
    from dkify.release_baseline import installed_identity
    installed = Path(sysconfig.get_path('purelib')).resolve()
    assert Path(dkify.__file__).resolve().is_relative_to(installed)
    identity = installed_identity()
    assert identity['sha'] == args.expected_sha and identity['dirty'] is False
    assert identity['provenance'] == 'packaged-build'

    from dkify import dkd_runtime
    from dkify.cli import app
    from dkify.runtime.invoke import run_headless
    from typer.testing import CliRunner

    with tempfile.TemporaryDirectory(prefix='dkify-central-wheel-') as temporary:
        root = Path(temporary)
        os.environ.update(HOME=str(root / 'home'), DKIFY_UPDATE_HOME=str(root / 'update'),
                          PIP_NO_INDEX='1', PIP_FIND_LINKS=str(wheelhouse),
                          PIP_DISABLE_PIP_VERSION_CHECK='1', DK_TELEMETRY='0',
                          DKIFY_SKIP_RUNTIME_SETUP='1', DK_CREDENTIAL_STORE='file',
                          DK_CREDENTIALS=str(root / 'absent-credentials.json'))
        for key in ('DKIFY_PYTHON', 'DK_TEMPLATES_DIR', 'PYTHONHOME', 'DK_RELEASE_BASELINE'):
            os.environ.pop(key, None)
        assert dkd_runtime.source_dir().resolve().is_relative_to(installed)
        for key in tuple(os.environ):
            if key.startswith(('DK_API_', 'DK_ORG_', 'DK_EXECUTION_', 'ANTHROPIC_',
                               'OPENAI_', 'OPENROUTER_', 'NVIDIA_')):
                del os.environ[key]
        # Installation itself uses only the wheelhouse. No provider requests occur.
        generation = dkd_runtime.ensure(bootstrap=True)
        assert generation != dkd_runtime.runtime_dir()
        assert dkd_runtime.ensure(bootstrap=False) == generation
        assert not list(generation.rglob('dkify-engine.pth'))

        attempts = root / 'network-attempts'
        guard = root / 'guard'
        guard.mkdir()
        guard_code = (
            'import socket\nfrom pathlib import Path\n'
            'def deny(*args, **kwargs):\n'
            f'    with Path({str(attempts)!r}).open("a") as f: f.write("attempt\\n")\n'
            '    raise RuntimeError("Network forbidden by central runtime acceptance")\n'
            'socket.socket.connect = deny\nsocket.socket.connect_ex = deny\nsocket.create_connection = deny\n'
        )
        (guard / 'sitecustomize.py').write_text(guard_code)
        exec(compile(guard_code, '<network guard>', 'exec'), {})
        sys.path.insert(0, str(guard))
        project = root / 'project'
        project.mkdir()
        os.chdir(project)
        result = CliRunner().invoke(app, ['init', 'central', '--ai', 'codex', '--no-git',
                                         '--no-interactive', '--distributor', 'on'])
        assert result.exit_code == 0, result.output
        assert not (project / '.dk/distributor').exists()
        tasks = project / '.dk/specs/001-offline/tasks.md'
        tasks.parent.mkdir(parents=True)
        tasks.write_text('# Tasks\n\n## Phase 1\n- [ ] T001 Implement offline acceptance\n')
        for argv in (['distributor', 'run', '--estimate', '--tasks', str(tasks)],
                     ['distributor', 'run', '--task', 'T001', '--feature', '001-offline',
                      '--dry-run', '--allow-dirty'], ['distributor', 'report', '--no-bootstrap']):
            result = CliRunner().invoke(app, argv)
            assert result.exit_code == 0, result.output
        # A real provider child refuses an unpriced capped call before any API request.
        (project / '.dk/prices.yaml').unlink()
        os.environ.update(OPENROUTER_API_KEY='offline-test-value',
                          NVIDIA_API_KEY='offline-test-value', OPENAI_API_KEY='offline-test-value')
        result = run_headless('dkd', 'dk-plan', project_root=project, body='Prepare a plan',
                              model='fast', budget_usd=1, timeout_s=20, finalize_export=False)
        assert result.run.outcome == 'budget_halt', result.stderr
        assert result.result.outcome == 'budget_halt'
        assert not attempts.exists()
        assert dkd_runtime.ready() == generation
        report = {'schema': 'dk.central-runtime-acceptance.v1', 'installation': identity,
                  'runtime': 'installed-from-packaged-source', 'installation_network': 'disabled-by-pip-no-index',
                  'distributor': 'passed-from-wheel', 'direct': 'real-child-budget-halt',
                  'legacy_tree': 'absent', 'network_attempts': 0}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as handle:
        handle.write(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
