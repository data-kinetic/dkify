"""Release bootstrap refuses mutable/uncertified inputs before installation. [NOLOG]"""
from pathlib import Path
import importlib.util
import json
import os
import subprocess

import pytest

SCRIPT=Path(__file__).resolve().parents[1]/'install.sh'
BUILD_SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/build-release.py'
SPEC = importlib.util.spec_from_file_location('build_release', BUILD_SCRIPT)
build_release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_release)


def release_view(*, prerelease=True, name='dkify 2.3.0 candidate', assets=None):
    return {
        'tagName': build_release.V230_TAG,
        'name': name,
        'isDraft': False,
        'isPrerelease': prerelease,
        'targetCommitish': 'main',
        'url': 'https://github.com/data-kinetic/dkify/releases/tag/v2.3.0',
        'assets': assets if assets is not None else [
            {'name': asset_name, 'digest': digest}
            for asset_name, digest in build_release.V230_ASSETS.items()
        ],
    }


def promotion_runner(responses, commands):
    def run(argv, **kwargs):
        commands.append(argv)
        if argv[1:3] == ['release', 'view']:
            return subprocess.CompletedProcess(argv, 0, json.dumps(responses.pop(0)), '')
        assert argv[1:3] == ['release', 'edit']
        return subprocess.CompletedProcess(argv, 0, '', '')
    return run


# ---------- dev channel: the default while releases are not being cut ----------

GIT_ENV = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't',
           'GIT_COMMITTER_EMAIL': 't@t'}


def _source_repo(tmp_path):
    """A checkout with one commit on `main`, standing in for data-kinetic/dkify."""
    repo = tmp_path / 'source'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q', '-b', 'main', str(repo)], check=True)
    (repo / 'README.md').write_text('fixture\n')
    subprocess.run(['git', '-C', str(repo), 'add', '.'], check=True)
    subprocess.run(['git', '-C', str(repo), 'commit', '-q', '-m', 'fixture'],
                   check=True, env={**os.environ, **GIT_ENV})
    return repo


def _stub_uv(tmp_path):
    """A `uv` that records its argv instead of building anything."""
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    log = tmp_path / 'uv.log'
    uv = bin_dir / 'uv'
    uv.write_text(f"""#!/usr/bin/env bash
echo "$*" >> '{log}'
if [ "$1 $2" = "tool dir" ]; then echo '{bin_dir}'; fi
""")
    uv.chmod(0o755)
    return bin_dir, log


def _dev_env(tmp_path, bin_dir, **extra):
    env = {**os.environ, 'PATH': f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
           'TMPDIR': str(tmp_path), **extra}
    env.pop('DKIFY_MANIFEST', None)
    return env


def test_dev_channel_stamps_the_clone_before_installing_it(tmp_path):
    """No manifest means the dev channel, and an unstamped install is the thing it prevents."""
    repo = _source_repo(tmp_path)
    bin_dir, log = _stub_uv(tmp_path)
    sha = subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'],
                         capture_output=True, text=True, check=True).stdout.strip()

    result = subprocess.run(['bash', str(SCRIPT)], cwd=tmp_path, text=True, capture_output=True,
                            env=_dev_env(tmp_path, bin_dir, DKIFY_SOURCE=str(repo)))

    assert result.returncode == 0, result.stderr
    calls = log.read_text().splitlines()
    stamp = next(i for i, c in enumerate(calls) if 'scripts/stamp-build.py' in c)
    install = next(i for i, c in enumerate(calls) if c.startswith('tool install --force'))
    assert stamp < install, 'the stamp must exist before the wheel is built'
    assert f'--sha {sha}' in calls[stamp]
    assert sha in result.stdout
    assert not [p for p in tmp_path.iterdir() if p.name.startswith('dkify-install-')], \
        'the temporary clone is removed'


def test_dev_channel_installs_nothing_when_the_ref_does_not_exist(tmp_path):
    repo = _source_repo(tmp_path)
    bin_dir, log = _stub_uv(tmp_path)

    result = subprocess.run(['bash', str(SCRIPT)], cwd=tmp_path, text=True, capture_output=True,
                            env=_dev_env(tmp_path, bin_dir, DKIFY_SOURCE=str(repo),
                                         DKIFY_REF='no-such-branch'))

    assert result.returncode == 1
    assert 'no-such-branch' in result.stderr
    assert not log.exists() or 'tool install' not in log.read_text()


def test_dev_channel_without_uv_says_how_to_get_it(tmp_path):
    if any((Path(d) / 'uv').exists() for d in ('/usr/bin', '/bin')):
        pytest.skip('uv is installed system-wide on this host')
    env = {**os.environ, 'PATH': '/usr/bin:/bin'}
    env.pop('DKIFY_MANIFEST', None)
    result = subprocess.run(['bash', str(SCRIPT)], cwd=tmp_path, env=env, text=True,
                            capture_output=True)
    assert result.returncode == 1
    assert 'requires uv' in result.stderr
    assert not list(tmp_path.iterdir())


def test_candidate_refused_before_wheel_or_installer(tmp_path):
    manifest=tmp_path/'candidate.json'
    manifest.write_text(json.dumps({'schema':'dk.release-baseline.v1','status':'candidate'}))
    result=subprocess.run(['bash',str(SCRIPT)],cwd=tmp_path,
            env={**os.environ,'DKIFY_MANIFEST':str(manifest),'TMPDIR':str(tmp_path)},text=True,capture_output=True)
    assert result.returncode==1
    assert 'Existing installation retained' in result.stderr
    assert list(tmp_path.iterdir())==[manifest]


def test_installer_refuses_wrong_wheel_digest_before_execution(tmp_path):
    wheel=tmp_path/'dkify-2.2.0-py3-none-any.whl'
    wheel.write_bytes(b'not executable')
    manifest=tmp_path/'accepted.json'
    manifest.write_text(json.dumps({'schema':'dk.release-baseline.v1','status':'certified',
        'artifacts':{'dkify_wheel':{'url':str(wheel),'sha256':'sha256:'+'0'*64}}}))
    result=subprocess.run(['bash',str(SCRIPT)],cwd=tmp_path,
        env={**os.environ,'DKIFY_MANIFEST':str(manifest),'TMPDIR':str(tmp_path)},text=True,capture_output=True)
    assert result.returncode==1
    assert 'Existing installation retained' in result.stderr
    assert len(list(tmp_path.iterdir()))==2


def test_stable_promotion_changes_metadata_only_and_reads_assets_back(tmp_path):
    commands = []
    runner = promotion_runner(
        [release_view(), release_view(prerelease=False, name='dkify 2.3.0')],
        commands,
    )
    receipt = tmp_path / 'promotion.json'
    evidence = build_release.promote_v230(receipt, runner=runner)
    assert evidence['status'] == 'passed'
    assert json.loads(receipt.read_text()) == evidence
    assert len(commands) == 3
    assert commands[1][1:3] == ['release', 'edit']
    assert '--prerelease=false' in commands[1]
    assert not any(word in {'create', 'upload'} for command in commands for word in command)


def test_stable_promotion_refuses_replaced_asset_before_edit(tmp_path):
    commands = []
    changed = release_view()
    changed['assets'][0] = {**changed['assets'][0], 'digest': 'sha256:' + '0' * 64}
    runner = promotion_runner([changed], commands)
    with pytest.raises(ValueError, match='assets differ'):
        build_release.promote_v230(tmp_path / 'promotion.json', runner=runner)
    assert len(commands) == 1
    assert not (tmp_path / 'promotion.json').exists()


def test_stable_promotion_refuses_changed_asset_after_edit(tmp_path):
    commands = []
    changed = release_view(prerelease=False, name='dkify 2.3.0')
    changed['assets'] = changed['assets'][:-1]
    runner = promotion_runner([release_view(), changed], commands)
    with pytest.raises(ValueError, match='assets differ'):
        build_release.promote_v230(tmp_path / 'promotion.json', runner=runner)
    assert len(commands) == 3
    assert not (tmp_path / 'promotion.json').exists()


def test_stable_promotion_refuses_duplicate_asset_name_before_edit(tmp_path):
    commands = []
    duplicate = release_view()
    duplicate['assets'].append(dict(duplicate['assets'][0]))
    runner = promotion_runner([duplicate], commands)
    with pytest.raises(ValueError, match='assets differ'):
        build_release.promote_v230(tmp_path / 'promotion.json', runner=runner)
    assert len(commands) == 1


def test_stable_promotion_refuses_wrong_candidate_title_before_edit(tmp_path):
    commands = []
    runner = promotion_runner([release_view(name='dkify 2.3.0')], commands)
    with pytest.raises(ValueError, match='expected candidate'):
        build_release.promote_v230(tmp_path / 'promotion.json', runner=runner)
    assert len(commands) == 1
