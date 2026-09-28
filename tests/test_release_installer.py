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


def _commit(repo, message):
    subprocess.run(['git', '-C', str(repo), 'commit', '-q', '--allow-empty', '-m', message],
                   check=True, env={**os.environ, **GIT_ENV})
    return subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'],
                          capture_output=True, text=True, check=True).stdout.strip()


def test_dev_channel_installs_a_commit_named_by_its_full_sha(tmp_path):
    """`git clone --branch` takes only names; a pinned commit must still install, and not the tip."""
    repo = _source_repo(tmp_path)
    pinned = _commit(repo, 'pinned')
    _commit(repo, 'tip')
    bin_dir, log = _stub_uv(tmp_path)

    result = subprocess.run(['bash', str(SCRIPT)], cwd=tmp_path, text=True, capture_output=True,
                            env=_dev_env(tmp_path, bin_dir, DKIFY_SOURCE=str(repo),
                                         DKIFY_REF=pinned))

    assert result.returncode == 0, result.stderr
    stamp = next(c for c in log.read_text().splitlines() if 'scripts/stamp-build.py' in c)
    assert f'--sha {pinned}' in stamp
    assert f'at {pinned}' in result.stdout


def test_dev_channel_explains_an_abbreviated_sha(tmp_path):
    repo = _source_repo(tmp_path)
    short = _commit(repo, 'pinned')[:12]
    bin_dir, log = _stub_uv(tmp_path)

    result = subprocess.run(['bash', str(SCRIPT)], cwd=tmp_path, text=True, capture_output=True,
                            env=_dev_env(tmp_path, bin_dir, DKIFY_SOURCE=str(repo),
                                         DKIFY_REF=short))

    assert result.returncode == 1
    assert 'full 40-character sha' in result.stderr
    assert not log.exists() or 'tool install' not in log.read_text()


def _path_without_dkify():
    """The host PATH minus any directory holding a real `dkify`, so these tests do not
    depend on whether the machine running them has dkify installed."""
    return [d for d in os.environ['PATH'].split(os.pathsep)
            if d and not os.access(Path(d) / 'dkify', os.X_OK)]


def _fake_dkify(directory):
    directory.mkdir(exist_ok=True)
    dkify = directory / 'dkify'
    dkify.write_text('#!/usr/bin/env bash\n')
    dkify.chmod(0o755)
    return dkify


def _install_with_path(tmp_path, bin_dir, *front):
    repo = _source_repo(tmp_path)
    path = os.pathsep.join([*map(str, front), str(bin_dir), *_path_without_dkify()])
    env = {**_dev_env(tmp_path, bin_dir, DKIFY_SOURCE=str(repo)), 'PATH': path}
    return subprocess.run(['bash', str(SCRIPT)], cwd=tmp_path, text=True, capture_output=True,
                          env=env)


def test_dev_channel_says_when_the_tool_bin_is_not_on_path(tmp_path):
    bin_dir, _ = _stub_uv(tmp_path)  # the stub reports bin_dir as uv's tool bin, holding no dkify

    result = _install_with_path(tmp_path, bin_dir)

    assert result.returncode == 0, result.stderr
    assert 'is not on PATH' in result.stderr
    assert 'uv tool update-shell' in result.stderr
    assert 'Run: dkify --version' not in result.stdout


def test_dev_channel_names_a_dkify_that_shadows_the_new_install(tmp_path):
    """One binary per machine: an older dkify ahead on PATH means nothing changed for any session."""
    bin_dir, _ = _stub_uv(tmp_path)
    _fake_dkify(bin_dir)
    stale = _fake_dkify(tmp_path / 'stale')

    result = _install_with_path(tmp_path, bin_dir, stale.parent)

    assert result.returncode == 0, result.stderr
    assert f"'dkify' on PATH is {stale}" in result.stderr
    assert 'Run: dkify --version' not in result.stdout


def test_dev_channel_is_quiet_when_path_resolves_to_the_new_install(tmp_path):
    """Issue #410: identical path strings must never reach the resolved-path fallback
    at all — this is the exact false warning DK-OS-v3 reported."""
    bin_dir, _ = _stub_uv(tmp_path)
    _fake_dkify(bin_dir)

    result = _install_with_path(tmp_path, bin_dir)

    assert result.returncode == 0, result.stderr
    assert 'Run: dkify --version' in result.stdout
    assert 'PATH' not in result.stderr


def test_dev_channel_is_quiet_when_path_is_a_symlink_to_the_new_install(tmp_path):
    """Issue #410: a symlink ahead of `bin` on PATH that resolves to the same binary is
    not a shadowing install either, once the strings differ but the target does not."""
    bin_dir, _ = _stub_uv(tmp_path)
    real = _fake_dkify(bin_dir)
    link_dir = tmp_path / 'linked'
    link_dir.mkdir()
    (link_dir / 'dkify').symlink_to(real)

    result = _install_with_path(tmp_path, bin_dir, link_dir)

    assert result.returncode == 0, result.stderr
    assert 'Run: dkify --version' in result.stdout
    assert 'PATH' not in result.stderr


def test_dev_channel_still_warns_when_a_different_binary_shadows_it_by_symlink(tmp_path):
    """A symlink does not launder a genuinely different, earlier binary into a match."""
    bin_dir, _ = _stub_uv(tmp_path)
    _fake_dkify(bin_dir)
    stale = _fake_dkify(tmp_path / 'stale')
    link_dir = tmp_path / 'linked'
    link_dir.mkdir()
    (link_dir / 'dkify').symlink_to(stale)

    result = _install_with_path(tmp_path, bin_dir, link_dir)

    assert result.returncode == 0, result.stderr
    assert f"'dkify' on PATH is {link_dir / 'dkify'}" in result.stderr
    assert 'Run: dkify --version' not in result.stdout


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
    assert 'candidates are not stable updates' in result.stderr, 'the refusal names its reason'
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
    assert 'Wheel checksum mismatch' in result.stderr, 'the refusal names its reason'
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


def test_release_build_emits_commands_digest(tmp_path, monkeypatch):
    """Artifact inventory hashes the built wheel, independent of live templates. [NOLOG]"""
    import hashlib
    import zipfile
    from dkify.command_bodies import digest
    from dkify.scaffold.init import _find_templates_dir
    source = tmp_path / 'source'
    (source / 'src/dkify').mkdir(parents=True)
    marker = {'version': 'test', 'sha': 'a' * 40}
    (source / 'src/dkify/_build.json').write_text(json.dumps(marker))
    output = tmp_path / 'dist'
    packaged = tmp_path / 'packaged'
    (packaged / 'commands').mkdir(parents=True)
    (packaged / 'commands/dk-specify.md').write_text('built bytes differ from live source')
    (packaged / 'commands/dk-plan.md').write_text('another command')

    def build(args, **kwargs):
        if '-m' not in args:
            return
        with zipfile.ZipFile(output / 'test.whl', 'w') as wheel:
            wheel.writestr('dkify/_build.json', json.dumps(marker))
            for path in (packaged / 'commands').glob('*.md'):
                wheel.writestr('dkify/templates/commands/' + path.name, path.read_bytes())
            for name in ['dkify/store/schema.sql', 'dkify/schemas/exported/dk.execution.v1.json', 'dkify/local_worker.py']:
                wheel.writestr(name, '')
    monkeypatch.setattr(build_release, 'ROOT', source)
    monkeypatch.setattr(build_release.subprocess, 'run', build)
    monkeypatch.setattr('sys.argv', ['build-release.py', '--output', str(output)])
    build_release.main()
    artifact = output / 'commands-digest.txt'
    assert artifact.read_text().strip() == digest(packaged)
    assert artifact.read_text().strip() != digest(_find_templates_dir())
    checksum = hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert checksum + '  commands-digest.txt' in (output / 'SHA256SUMS').read_text()
    assert {'name': 'commands-digest.txt', 'sha256': 'sha256:' + checksum} in json.loads((output / 'release.json').read_text())['artifacts']
