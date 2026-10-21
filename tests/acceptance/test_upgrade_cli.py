"""Private-source CLI controls; all Git traffic is redirected to a synthetic local mirror."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from conftest import REPO, git, snapshot


@pytest.fixture
def upstream(tmp_path, dk):
    source = tmp_path / 'upstream'
    source.mkdir()
    shutil.copytree(REPO / 'src/dkify', source / 'src/dkify', ignore=shutil.ignore_patterns('__pycache__'))
    (source / 'pyproject.toml').write_text('[project]\nname="dkify"\nversion="3.10.1"\n')
    git(source, 'init', '-q', '-b', 'main')
    git(source, 'add', '.')
    git(source, 'commit', '-qm', 'synthetic candidate')
    commit = git(source, 'rev-parse', 'HEAD').strip()
    binary = tmp_path / 'bin'
    binary.mkdir()
    real = shutil.which('git')
    shim = binary / 'git'
    shim.write_text(f'#!{sys.executable}\nimport os,sys\nargs=[{str(source)!r} if a in '
                    "('https://github.com/data-kinetic/dkify', 'https://github.com/data-kinetic/dkify.git') else a for a in sys.argv[1:]]\n"
                    f'os.execv({real!r}, [{real!r}, *args])\n')
    shim.chmod(0o755)
    dk.env['DKIFY_REGISTER_TEMP'] = '1'
    dk.env['PATH'] = str(binary) + os.pathsep + os.environ['PATH']
    return source, commit


def read(path):
    return json.loads(path.read_text())


def plan(dk, tmp_path, *args, cwd=None, name='review.json'):
    destination = tmp_path / 'private' / name
    result = dk('--json', 'upgrade', '--plan', str(destination), *args, cwd=cwd or dk.user_home)
    return result, read(destination) if destination.exists() else None


def invoke_python(dk, code, *args):
    result = subprocess.run([sys.executable, '-B', '-c', code, *args], env=dk.env,
                            cwd=dk.user_home, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def oracle_payload(document):
    def encode(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    def normalize(value):
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            return sorted((normalize(item) for item in value), key=encode)
        return value
    document = copy.deepcopy(document)
    for key in ('plan_id', 'created_at', 'planner_version', 'action_digest'):
        document.pop(key)
    for key in ('current', 'target'):
        document[key].pop('created_at')
    return encode(normalize(document))


def test_real_producer_matches_canonical_control(dk):
    fixture = REPO / 'tests/fixtures/upgrade/plan.v1.json'
    control = read(REPO / 'tests/fixtures/upgrade/canonical.v1.json')
    result = invoke_python(dk, "from dkify import upgrade; import json,sys; p=json.load(open(sys.argv[1]))['valid'][0]['document']; print(json.dumps([upgrade.canonical_payload(p),upgrade.action_digest(p)]))", str(fixture))
    assert result == [control['payload'], control['action_digest']]
    result = invoke_python(dk, """from dkify import upgrade
import json,sys
p=json.load(open(sys.argv[1]))['valid'][0]['document']
p['actions'].append(p['actions'][0])
try: upgrade.action_digest(p)
except upgrade.DiscoveryError: print('true')
else: print('false')
""", str(fixture))
    assert result


def test_real_plan_is_schema_valid_stable_private_and_nonmutating(dk, upstream, make_repo, tmp_path):
    root = make_repo('empty')
    dk.init(root, agents='codex')
    before = snapshot(root, skip=('.git/',))
    machine = snapshot(dk.home, skip=('cache/',))
    result, document = plan(dk, tmp_path, '--project', str(root), cwd=root)
    assert result.returncode == 2  # editable test environment has no immutable installed provenance
    assert document and document['selected_roots'] == [str(root)], result.stdout
    assert snapshot(root, skip=('.git/',)) == before
    assert snapshot(dk.home, skip=('cache/',)) == machine
    assert (tmp_path / 'private/review.json').stat().st_mode & 0o777 == 0o600
    assert (tmp_path / 'private').stat().st_mode & 0o777 == 0o700
    assert [event['event'] for event in result.events()] == ['upgrade.planned', 'result']
    errors = invoke_python(dk, "from dkify import usage; import json,sys; print(json.dumps(usage.problems(json.load(open(sys.argv[1])),json.load(open(sys.argv[2])))))", str(tmp_path / 'private/review.json'), str(REPO / 'schemas/dk.upgrade.plan.v1.json'))
    assert errors == []
    assert document['action_digest'] == 'sha256:' + hashlib.sha256(oracle_payload(document).encode()).hexdigest()
    _, repeat = plan(dk, tmp_path, '--project', str(root), name='repeat.json')
    assert repeat['action_digest'] == document['action_digest']
    _, empty = plan(dk, tmp_path, name='empty.json')
    assert empty['selected_roots'] == []
    assert empty['required_consents'] == ['shared-activation', 'unverified-consumers', 'validation-commands']
    assert empty['action_digest'] != document['action_digest']
    config = root / '.dk/config.toml'
    config.write_text(config.read_text() + '\n# changed private inputs\n')
    _, changed = plan(dk, tmp_path, '--project', str(root), name='changed.json')
    assert changed['action_digest'] != document['action_digest']
    config.chmod(0o600)
    _, mode = plan(dk, tmp_path, '--project', str(root), name='mode.json')
    assert mode['action_digest'] != changed['action_digest']


def test_all_retains_offline_and_activity_with_secrets_redacted(dk, upstream, make_repo, tmp_path):
    root = make_repo('empty')
    dk.init(root, agents='codex')
    config = root / '.dk/config.local.toml'
    config.write_text('[extension]\napi_key="synthetic-secret-value"\n')
    offline = tmp_path / 'offline'
    with (dk.home / 'projects.txt').open('a') as stream:
        stream.write(str(offline) + '\n')
    current = root / '.dk/runs/current'
    current.mkdir(parents=True, exist_ok=True)
    (current / 'T777.json').write_text('{}')
    before = snapshot(root, skip=('.git/',))
    result, document = plan(dk, tmp_path, '--all', cwd=root)
    assert document['selected_roots'] == [str(root)], document['projects']
    assert set(document['shared_impact']['affected_roots']) == {str(root), str(offline)}
    assert document['excluded_roots'][0]['root'] == str(offline)
    assert any(item['code'] == 'upgrade.active-work' for item in document['findings'])
    assert 'synthetic-secret-value' not in json.dumps(document) + result.stdout + result.stderr
    assert snapshot(root, skip=('.git/',)) == before


@pytest.mark.parametrize('selectors', [('unknown',), ('duplicate',)])
def test_invalid_selection_never_writes_a_plan(dk, upstream, make_repo, tmp_path, selectors):
    root = make_repo('empty')
    dk.init(root)
    args = ['--project', str(tmp_path / 'unknown')] if selectors == ('unknown',) else ['--project', str(root), '--project', str(root / '.')]
    result, document = plan(dk, tmp_path, *args)
    assert result.returncode == 2 and document is None


def test_check_default_unknown_and_full_sha_existence(dk, upstream):
    _, commit = upstream
    before = snapshot(dk.user_home)
    for args in [(), ('--check',), ('--check', '--ref', commit)]:
        result = dk('--json', 'upgrade', *args, cwd=dk.user_home)
        assert result.returncode == 2 and result.result()['status'] == 'unavailable'
        assert result.result()['target']['source']['commit'] == commit
    assert snapshot(dk.user_home) == before
    absent = dk('--json', 'upgrade', '--check', '--ref', 'a' * 40, cwd=dk.user_home)
    assert absent.returncode == 2 and absent.result().get('update_available') is None


def test_check_current_and_same_version_update(dk, upstream):
    _, commit = upstream
    for old, expected in [(commit, 0), ('a' * 40, 1)]:
        result = invoke_python(dk, """import contextlib,io,json,sys
from dkify import cli,upgrade
current=upgrade.receipt('uv-tool')
current['source'].update(repository=upgrade.UPSTREAM,commit=sys.argv[1],version='3.10.1')
upgrade.installed_receipt=lambda: current
out=io.StringIO()
with contextlib.redirect_stdout(out): code=cli.main(['--json','upgrade','--check'])
print(json.dumps([code,json.loads(out.getvalue())]))
""", old)
        assert result[0] == expected
        assert result[1]['update_available'] == bool(expected)


def test_missing_target_protocol_is_honest(dk, upstream, tmp_path):
    source, _ = upstream
    (source / 'src/dkify/upgrade.py').write_text('# old candidate has no preview API\n')
    git(source, 'add', '.')
    git(source, 'commit', '-qm', 'pre-protocol candidate')
    result, document = plan(dk, tmp_path)
    assert result.returncode == 2 and document is None


def test_plan_rejects_existing_linked_and_unsafe_artifacts(dk, upstream, tmp_path):
    private = tmp_path / 'private'
    private.mkdir(mode=0o700)
    existing = private / 'review.json'
    existing.write_text('unrelated')
    for kind in ('existing', 'symlink', 'hardlink'):
        if kind == 'symlink':
            existing.unlink()
            existing.symlink_to(private / 'outside')
        elif kind == 'hardlink':
            existing.unlink()
            other = private / 'original'
            other.write_text('unrelated')
            os.link(other, existing)
        result = dk('--json', 'upgrade', '--plan', str(existing), cwd=dk.user_home)
        assert result.returncode == 2
    existing.unlink()
    private.chmod(0o755)
    result, document = plan(dk, tmp_path)
    assert result.returncode == 2 and document is None


def test_help_and_mode_selectors(dk):
    help_result = dk.ok('upgrade', '--help', cwd=dk.user_home)
    for option in ('--check', '--plan', '--ref', '--project', '--all'):
        assert option in help_result.stdout
    for args in [('--check', '--plan', 'x'), ('--all',), ('--check', '--project', 'x'), ('--apply', 'x')]:
        assert dk('upgrade', *args, cwd=dk.user_home).returncode == 2


@pytest.mark.parametrize('corruption', ['malformed', 'symlink', 'changed-source'])
def test_cached_candidate_is_revalidated(dk, upstream, tmp_path, corruption):
    result = dk('--json', 'upgrade', '--check', cwd=dk.user_home)
    assert result.result()['target']['source']['commit'] == upstream[1]
    index = dk.home / 'cache/upgrade' / (upstream[1] + '.json')
    saved = read(index)
    if corruption == 'malformed':
        index.write_text('{}')
    elif corruption == 'symlink':
        index.unlink()
        index.symlink_to(tmp_path / 'untrusted')
    else:
        (Path(saved['environment']) / 'pyproject.toml').write_text('changed cached content')
    refused = dk('--json', 'upgrade', '--check', cwd=dk.user_home)
    assert refused.returncode == 2
    assert 'target' not in refused.result()


def test_all_excludes_scratch_worktrees_but_retains_their_activity(dk, upstream, make_repo, tmp_path):
    root = make_repo('empty')
    dk.init(root, agents='codex')
    scratch = root / '.dk/runs/worker'
    git(root, 'worktree', 'add', '--detach', str(scratch))
    activity = scratch / '.dk/runs/current'
    activity.mkdir(parents=True)
    (activity / 'T888.json').write_text('{}')
    result, document = plan(dk, tmp_path, '--all')
    assert document['selected_roots'] == [str(root)]
    assert str(scratch) in document['shared_impact']['affected_roots']
    assert str(scratch) in [row['root'] for row in document['excluded_roots']]
    assert any(row['root'] == str(scratch) and row['code'] == 'upgrade.active-work' for row in document['findings'])


def test_exact_cached_source_allows_offline_plan_and_human_summary(dk, upstream, tmp_path):
    source, commit = upstream
    dk('--json', 'upgrade', '--check', '--ref', commit, cwd=dk.user_home)
    source.rename(source.with_name('offline-source'))
    destination = tmp_path / 'private/offline.json'
    result = dk('upgrade', '--plan', str(destination), '--ref', commit, cwd=dk.user_home)
    assert result.returncode == 2 and destination.is_file()
    assert read(destination)['target']['source']['commit'] == commit
    assert 'install: runtime / tool-install' in result.stdout
    assert 'upgrade.recovery-unproven' in result.stdout


def test_known_provenance_plan_reports_actionable_unresolved(dk, upstream, tmp_path):
    destination = tmp_path / 'private/known.json'
    result = invoke_python(dk, """import contextlib,io,json,sys
from dkify import cli,upgrade
current=upgrade.receipt('uv-tool')
current['source'].update(repository=upgrade.UPSTREAM,commit='a'*40,version='3.10.1')
upgrade.installed_receipt=lambda: current
out=io.StringIO()
with contextlib.redirect_stdout(out): code=cli.main(['--json','upgrade','--plan',sys.argv[1]])
print(json.dumps([code,[json.loads(line) for line in out.getvalue().splitlines()]]))
""", str(destination))
    assert result[0] == 1
    assert result[1][-1]['event'] == 'result'
    assert read(destination)['required_consents'] == ['shared-activation', 'unverified-consumers', 'validation-commands']
