"""Private-source CLI controls; all Git traffic is redirected to a synthetic local mirror."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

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


def test_mutation_modes_require_exact_review_and_never_prompt(dk, upstream, tmp_path):
    _, document = plan(dk, tmp_path)
    destination = tmp_path / 'private/review.json'
    for args in [('--apply', str(destination)), ('--apply', str(destination), '--yes', '--ref', 'main'),
                 ('--apply', str(destination), '--yes', '--all'), ('--resume', '../elsewhere', '--yes'),
                 ('--apply', str(destination), '--rollback', 'x', '--yes')]:
        result = dk('--json', 'upgrade', *args, cwd=dk.user_home)
        assert result.returncode == 2
    result = dk('--json', 'upgrade', '--apply', str(destination), '--yes', cwd=dk.user_home)
    assert result.returncode == 2
    assert 'runtime' in result.stdout.lower() or 'provenance' in result.stdout.lower()


@pytest.fixture
def actual_cli(dk, upstream, tmp_path):
    """Real uv tool, actual package and native PyYAML; only upstream Git is redirected."""
    from test_upgrade_recovery import prepare, run_helper
    from dkify import upgrade_bootstrap as b
    source, _ = upstream
    for name in ('pyproject.toml', 'README.md'):
        shutil.copyfile(REPO / name, source / name)
    # Real source installs require the same license payloads as a complete checkout.
    metadata = tomllib.loads((source / 'pyproject.toml').read_text())['project']
    for pattern in metadata.get('license-files', []):
        for original in REPO.glob(pattern):
            destination = source / original.relative_to(REPO)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, destination)
    git(source, 'add', '.')
    git(source, 'commit', '-qm', 'buildable target')
    commit = git(source, 'rev-parse', 'HEAD').strip()
    isolated = tmp_path / 'actual'
    isolated.mkdir()
    evidence, request, command = prepare(isolated)
    result = run_helper(command, request)
    assert result[0] == 0, result
    if not b.activation_support(b.load_evidence(evidence))['supported']:
        pytest.skip('CLI activation is limited to the measured platform/uv/native ABI; portable recovery tests still run')
    environment = isolated / 'tools/dkify'
    site = environment / b.load_evidence(evidence)['site_relative']
    metadata = next(site.glob('dkify-*.dist-info'))
    # Test-source attestation: agreeing uv/PEP610 Git identity, real unmodified package bytes.
    (metadata / 'direct_url.json').write_text(json.dumps({'url': 'https://github.com/data-kinetic/dkify',
        'vcs_info': {'vcs': 'git', 'commit_id': 'a' * 40}}))
    receipt_path = environment / 'uv-receipt.toml'
    receipt_path.write_text(re.sub(r'path = "[^"]+"', 'git = "https://github.com/data-kinetic/dkify#' + 'a' * 40 + '"', receipt_path.read_text(), count=1))
    dk.env['PATH'] = str(isolated / 'bin') + os.pathsep + dk.env['PATH']
    dk.env['UV_TOOL_DIR'] = str(isolated / 'tools')
    dk.env['UV_TOOL_BIN_DIR'] = str(isolated / 'bin')
    dk.env['UV_CACHE_DIR'] = str(isolated / 'cache')
    dk.env['PYTHONDONTWRITEBYTECODE'] = '1'
    def invoke(*args):
        return subprocess.run([str(isolated / 'bin/dkify'), '--json', 'upgrade', *args], cwd=dk.user_home,
            env=dk.env, capture_output=True, text=True, timeout=180)
    return invoke, commit, environment


def test_actual_cli_first_cold_plan_preserves_entire_runtime(actual_cli, tmp_path):
    invoke, commit, environment = actual_cli
    # No installed --check/--plan invocation precedes this snapshot. Include
    # bytecode, all other runtime files and modes; no cache exclusion/prewarm.
    assert not list(environment.rglob("*.pyc"))
    before = snapshot(environment, skip=())
    destination = tmp_path / 'private/cold.json'
    reviewed = invoke('--plan', str(destination))
    assert reviewed.returncode == 1, reviewed.stdout + reviewed.stderr
    document = read(destination)
    assert document['target']['source']['commit'] == commit
    assert document['current']['source']['commit'] == 'a' * 40
    assert snapshot(environment, skip=()) == before


def test_actual_cli_apply_repeat_resume_rollback_and_retained_provenance(actual_cli, dk, tmp_path):
    from dkify import upgrade_bootstrap as b
    invoke, commit, environment = actual_cli
    dk.home.mkdir(exist_ok=True)
    machine_config = dk.home / 'config.toml'
    machine_config.write_text('# Keep explicit choices and comments.\nagents = []\n')
    settings_before = machine_config.read_bytes(), machine_config.stat().st_mode
    destination = tmp_path / 'private/actual.json'
    reviewed = invoke('--plan', str(destination))
    assert destination.exists(), reviewed.stdout + reviewed.stderr
    document = read(destination)
    assert document['current']['source']['commit'] == 'a' * 40, reviewed.stdout
    assert any(item.startswith('runtime-inputs:') for item in document['current']['reconstruction']['evidence'])
    assert {'machine-share', 'hook-shim'} <= {a['surface'] for a in document['actions']}
    result = invoke('--apply', str(destination), '--yes')
    assert result.returncode == 0, result.stdout + result.stderr
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    outcome = rows[-1]
    assert outcome['state'] == 'complete' and outcome['runtime_status'] == 'verified', result.stdout + result.stderr
    assert outcome['deferred_actions'] == []
    run_id = outcome['run_id']
    journal = dk.home / 'upgrades' / run_id
    persisted = read(journal / 'run.json')
    assert persisted['state'] == 'complete' and persisted['runtime_status'] == 'verified'
    settings_action = next(a for a in document['actions'] if a['migration_id'] == 'settings.review.v1')
    settings_records = [a for a in persisted['actions'] if a['action_id'] == settings_action['id']]
    assert len(settings_records) == 1
    record = settings_records[0]
    assert record['state'] == 'verified'
    assert record['before'] == record['after'] == settings_action['before'] == settings_action['after']
    assert record['backup_path'] is None and record['backup_digest'] is None
    assert record['validations'] == [{'id': 'config-load', 'status': 'passed',
        'evidence': ['Target classified settings; explicit values and inheritance preserved'], 'findings': []}]
    assert (machine_config.read_bytes(), machine_config.stat().st_mode) == settings_before
    assert read(dk.home / 'share/.dkify-share.json')['commit'] == commit
    # Recreate the durable boundary after runtime activation and before share rename.
    os.replace(dk.home / 'share', journal / 'machine-share-new')
    publication = read(journal / 'publication.json')
    publication['machine-share']['state'] = 'intent'
    b.durable_json(journal / 'publication.json', publication)
    resumed = invoke('--resume', run_id, '--yes')
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    resumed_outcome = json.loads(resumed.stdout.splitlines()[-1])
    assert resumed_outcome['changed'] is True
    assert resumed_outcome['state'] == 'complete' and resumed_outcome['runtime_status'] == 'verified'
    assert resumed_outcome['deferred_actions'] == []
    assert [a for a in read(journal / 'run.json')['actions'] if a['action_id'] == settings_action['id']] == settings_records
    assert (machine_config.read_bytes(), machine_config.stat().st_mode) == settings_before
    before = snapshot(dk.home, skip=('upgrades/',))
    for args in [('--apply', str(destination), '--yes'), ('--resume', run_id, '--yes')]:
        repeat = invoke(*args)
        assert repeat.returncode == 0, repeat.stdout + repeat.stderr
        repeated_outcome = json.loads(repeat.stdout.splitlines()[-1])
        assert repeated_outcome['changed'] is False
        assert repeated_outcome['state'] == 'complete' and repeated_outcome['runtime_status'] == 'verified'
        assert repeated_outcome['deferred_actions'] == []
        assert [a for a in read(journal / 'run.json')['actions'] if a['action_id'] == settings_action['id']] == settings_records
        assert snapshot(dk.home, skip=('upgrades/',)) == before
    checked = invoke('--check', '--ref', commit)
    assert json.loads(checked.stdout.splitlines()[-1])['current']['source']['commit'] == commit, checked.stdout
    restored = invoke('--rollback', run_id, '--yes')
    assert restored.returncode == 0, restored.stdout + restored.stderr
    assert (machine_config.read_bytes(), machine_config.stat().st_mode) == settings_before
    checked = invoke('--check', '--ref', commit)
    assert json.loads(checked.stdout.splitlines()[-1])['current']['source']['commit'] == 'a' * 40, checked.stdout
    assert not (dk.home / 'share').exists() and not (dk.home / 'bin/dkify').exists()
    assert len((journal / 'events.jsonl').read_text().splitlines()) >= 6
    # Both CLI entry points and the retained controller must refuse forward
    # retries before consent, reconciliation or any journal/artifact writes.
    from dkify import upgrade as u
    before = snapshot(dk.home)
    runtime_before = snapshot(environment)
    for args in [('--apply', str(destination)), ('--resume', run_id)]:
        for consent in ((), ('--yes',)):
            refused = invoke(*args, *consent)
            outcome = json.loads(refused.stdout.splitlines()[-1])
            assert refused.returncode == 2, refused.stdout + refused.stderr
            assert outcome['code'] == 'upgrade.stale-plan' and outcome['changed'] is False
            assert outcome['state'] == 'restored' and outcome['runtime_status'] == 'restored'
            assert outcome['status'] == 'blocked' and 'new reviewed plan' in outcome['reason']
            assert 'upgrade.review' not in refused.stdout
            assert snapshot(dk.home) == before
            assert snapshot(environment) == runtime_before
    # Include an interrupted final rollback journal: the runtime proof alone
    # must prevent reactivation even when the final state was not yet saved.
    for state in ('restored', 'recovery-required'):
        document = read(journal / 'run.json')
        document['state'] = state
        b.durable_json(journal / 'run.json', document)
        before = snapshot(dk.home)
        for operation in ('apply', 'resume'):
            command = u.controller_command(u.Journal(journal), operation)
            refused = subprocess.run(command, cwd=dk.user_home, env=dict(dk.env, DKIFY_UPGRADE_JSON='1'),
                text=True, capture_output=True, timeout=180)
            outcome = json.loads(refused.stdout.splitlines()[-1])
            assert refused.returncode == 2, refused.stdout + refused.stderr
            assert outcome['code'] == 'upgrade.stale-plan' and outcome['changed'] is False
            assert outcome['state'] == state and outcome['runtime_status'] == 'restored'
            assert snapshot(dk.home) == before
            assert snapshot(environment) == runtime_before
    repeated = invoke('--rollback', run_id, '--yes')
    assert repeated.returncode == 0, repeated.stdout + repeated.stderr
    outcome = json.loads(repeated.stdout.splitlines()[-1])
    assert outcome['state'] == 'restored' and outcome['changed'] is False


def test_actual_cli_rejects_rehashed_actions_consents_and_runtime_drift(actual_cli, dk, tmp_path):
    from dkify import upgrade as u
    invoke, _, environment = actual_cli
    destination = tmp_path / 'private/guards.json'
    invoke('--plan', str(destination))
    original = read(destination)
    before = snapshot(environment, skip=('__pycache__/',))
    for change in ('action', 'consent', 'source'):
        modified = copy.deepcopy(original)
        if change == 'action':
            next(a for a in modified['actions'] if a['id'] == 'machine-share')['after']['digest'] = 'sha256:' + 'b' * 64
        elif change == 'consent':
            modified['required_consents'].remove('unverified-consumers')
        else:
            modified['target']['artifact_digest'] = 'sha256:' + 'b' * 64
        modified['action_digest'] = u.action_digest(modified)
        destination.write_text(json.dumps(modified))
        result = invoke('--apply', str(destination), '--yes')
        assert result.returncode == 2, result.stdout + result.stderr
        assert snapshot(environment, skip=('__pycache__/',)) == before
    destination.write_text(json.dumps(original))
    metadata = next(environment.glob('lib/python*/site-packages/*yaml*.dist-info/METADATA'))
    metadata.write_bytes(metadata.read_bytes() + b'\nChanged-After-Review: true\n')
    result = invoke('--apply', str(destination), '--yes')
    assert result.returncode == 2 and 'runtime inputs changed' in result.stdout, result.stdout + result.stderr
    assert not list((dk.home / 'upgrades').glob('upgrade-*'))


def test_actual_cli_blocks_new_activity_in_excluded_registered_worktree(actual_cli, dk, make_repo, tmp_path):
    invoke, _, _ = actual_cli
    root = make_repo('empty')
    dk.init(root, agents='codex')
    scratch = root / '.dk/runs/worker'
    git(root, 'worktree', 'add', '--detach', str(scratch))
    destination = tmp_path / 'private/activity.json'
    invoke('--plan', str(destination))
    assert {str(root), str(scratch)} <= {row['root'] for row in read(destination)['excluded_roots']}
    active = scratch / '.dk/runs/current'
    active.mkdir(parents=True)
    (active / 'T999.json').write_text('{}')
    result = invoke('--apply', str(destination), '--yes')
    assert result.returncode == 2 and 'active work' in result.stdout, result.stdout + result.stderr
    assert not list((dk.home / 'upgrades').glob('upgrade-*'))


def test_actual_cli_direct_controller_restores_when_cli_is_missing(actual_cli, dk, tmp_path):
    invoke, _, environment = actual_cli
    dk.home.mkdir(exist_ok=True)
    (dk.home / 'config.toml').write_text('agents = []\n')
    destination = tmp_path / 'private/missing.json'
    invoke('--plan', str(destination))
    applied = invoke('--apply', str(destination), '--yes')
    outcome = json.loads(applied.stdout.splitlines()[-1])
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert outcome['state'] == 'complete' and outcome['runtime_status'] == 'verified', applied.stdout + applied.stderr
    assert outcome['deferred_actions'] == []
    journal = dk.home / 'upgrades' / outcome['run_id']
    from dkify import upgrade as u
    command = u.controller_command(u.Journal(journal), 'resume')
    command[4] = command[4].replace('raise SystemExit(controller_main',
        'import dkify.upgrade as u,os,signal\nu.publish_machine=lambda *a,**k: os.kill(os.getpid(),signal.SIGTERM)\nraise SystemExit(controller_main')
    signalled = subprocess.run(command, cwd=dk.user_home, env=dict(dk.env, DKIFY_UPGRADE_JSON='1'),
        text=True, capture_output=True, timeout=180)
    assert signalled.returncode == 143, signalled.stdout + signalled.stderr
    assert json.loads(signalled.stdout.splitlines()[-1])['changed'] is False
    assert read(journal / 'run.json')['state'] == 'recovery-required'
    assert 'upgrade.interrupted' in (journal / 'events.jsonl').read_text()
    resumed = invoke('--resume', outcome['run_id'], '--yes')
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    resumed_outcome = json.loads(resumed.stdout.splitlines()[-1])
    assert resumed_outcome['state'] == 'complete' and resumed_outcome['runtime_status'] == 'verified'
    assert resumed_outcome['deferred_actions'] == []
    shutil.rmtree(environment)
    result = subprocess.run(['/bin/sh', str(journal / 'recovery-command.txt')], cwd=dk.user_home,
        env=dk.env, text=True, capture_output=True, timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    assert read(journal / 'run.json')['runtime_status'] == 'restored'
    assert (environment / 'bin/dkify').exists()
    assert not (dk.home / 'share').exists()
    for relative in ('dkify/upgrade.py', next(str(p.relative_to(journal / 'controller')) for p in (journal / 'controller/yaml').glob('*.so'))):
        path = journal / 'controller' / relative
        original = path.read_bytes()
        path.write_bytes(original + b'changed retained controller')
        refused = invoke('--rollback', outcome['run_id'], '--yes')
        assert refused.returncode == 2 and 'snapshot differs' in refused.stdout, refused.stdout + refused.stderr
        path.write_bytes(original)


def test_existing_run_review_preconditions_and_partial_rollback(actual_cli, dk, make_repo, tmp_path):
    invoke, _, environment = actual_cli
    root = make_repo('empty')
    dk.init(root, agents='codex')
    (dk.home / 'bin/dkify').unlink(missing_ok=True)
    machine_config = dk.home / 'config.toml'
    machine_config.write_text('unknown_setting = "preserve-private-value"\n')
    settings_before = machine_config.read_bytes()
    destination = tmp_path / 'private/existing.json'
    invoke('--plan', str(destination))
    plan = read(destination)
    applied = invoke('--apply', str(destination), '--yes')
    original = json.loads(applied.stdout.splitlines()[-1])
    assert applied.returncode == 1, applied.stdout + applied.stderr
    assert original['state'] == 'partial' and original['runtime_status'] == 'verified', applied.stdout + applied.stderr
    assert original['deferred_actions'] == ['machine-settings']
    assert any(f['code'] == 'doctor.config-unknown' and f['root'] is None for f in original['findings'])
    assert 'preserve-private-value' not in json.dumps(plan) + applied.stdout + applied.stderr
    assert machine_config.read_bytes() == settings_before
    run_id = original['run_id']
    directory = dk.home / 'upgrades' / run_id
    assert not any(a['action_id'] == 'machine-settings' for a in read(directory / 'run.json')['actions'])
    before = snapshot(dk.home)
    for operation in ('resume', 'rollback'):
        refused = invoke('--' + operation, run_id)
        assert refused.returncode == 2, refused.stdout + refused.stderr
        review = next(json.loads(line)['review'] for line in refused.stdout.splitlines()
                      if json.loads(line).get('event') == 'upgrade.review')
        assert review['operation'] == operation
        assert review['target'] == plan['current' if operation == 'rollback' else 'target']['source']
        rows = {row['id']: row for row in review['actions']}
        assert rows['shared-runtime']['outcome'] == ('remaining' if operation == 'rollback' else 'completed')
        assert rows['shared-runtime']['backup']['valid'] is True
        assert rows['machine-share']['outcome'] == ('remaining' if operation == 'rollback' else 'completed')
        if operation == 'rollback':
            assert rows['machine-share']['kind'] == 'restore'
            assert rows['machine-share']['after'] == next(a['before'] for a in plan['actions'] if a['id'] == 'machine-share')
            assert rows['machine-share']['backup']['valid'] is True
        else:
            assert rows['machine-settings']['outcome'] == 'deferred'
        assert snapshot(dk.home) == before
    # Rejections on an already partially applied run retain prior recovery/findings.
    config = root / '.dk/config.toml'
    saved = config.read_bytes()
    config.write_bytes(saved + b'\n# later configuration edit\n')
    refused = invoke('--resume', run_id, '--yes')
    outcome = json.loads(refused.stdout.splitlines()[-1])
    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert outcome['code'] == 'upgrade.stale-plan' and outcome['changed'] is False
    assert outcome['state'] == 'partial' and outcome['runtime_status'] == 'verified'
    assert outcome['recovery'] == original['recovery']
    assert all(finding in outcome['findings'] for finding in original['findings'])
    config.write_bytes(saved)
    active = root / '.dk/runs/current/T999.json'
    active.parent.mkdir(parents=True, exist_ok=True)
    active.write_text('{}')
    refused = invoke('--rollback', run_id, '--yes')
    outcome = json.loads(refused.stdout.splitlines()[-1])
    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert outcome['code'] == 'upgrade.active-work' and outcome['changed'] is False
    assert outcome['state'] == 'partial' and outcome['recovery'] == original['recovery']
    persisted = read(directory / 'run.json')
    assert persisted['state'] == 'partial' and persisted['findings'] == original['findings']
    active.unlink()
    # Shim restoration succeeds before the edited share blocks rollback. Retrying
    # that conflict changes nothing, despite the prior invocation's partial writes.
    owned = dk.home / 'share/config.defaults.toml'
    owned.write_bytes(owned.read_bytes() + b'\n# user edit\n')
    runtime_before = snapshot(environment)
    refused = invoke('--rollback', run_id)
    review = next(json.loads(line)['review'] for line in refused.stdout.splitlines()
                  if json.loads(line).get('event') == 'upgrade.review')
    row = next(row for row in review['actions'] if row['id'] == 'machine-share')
    assert row['outcome'] == 'conflict' and row['backup']['valid'] is True
    for changed in (True, False):
        refused = invoke('--rollback', run_id, '--yes')
        outcome = json.loads(refused.stdout.splitlines()[-1])
        assert refused.returncode == 1, refused.stdout + refused.stderr
        assert outcome['changed'] is changed
        assert outcome['state'] == 'recovery-required' and outcome['runtime_status'] == 'verified'
        assert all(finding in outcome['findings'] for finding in original['findings'])
        assert snapshot(environment) == runtime_before
        assert owned.read_bytes().endswith(b'# user edit\n')
        assert machine_config.read_bytes() == settings_before


def test_operation_consent_cancellation_uses_same_review(monkeypatch, capsys):
    from dkify import emit, upgrade as u
    review = {'operation': 'rollback', 'target': {'commit': 'a' * 40}, 'actions': []}
    monkeypatch.setattr(emit, 'JSON', False)
    monkeypatch.setattr(sys.stdin, 'isatty', lambda: True)
    monkeypatch.setattr(sys.stdout, 'isatty', lambda: True)
    prompts = []
    def decline(prompt):
        prompts.append(prompt)
        return 'no'
    monkeypatch.setattr('dkify.upgrade_ui.read_line', decline)
    assert u.consent(review, False) is False
    assert prompts == ['Rollback this exact shared-machine scope? Type yes: ']
    assert json.dumps(review, sort_keys=True, separators=(',', ':')) in capsys.readouterr().out
