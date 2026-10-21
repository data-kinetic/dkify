"""T003 structural vectors and canonicalization oracle, not a production upgrade engine.

Future producers must match these controls and add real filesystem/installer proofs.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from dkify import usage

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / 'tests/fixtures/upgrade'
KINDS = ('install', 'plan', 'run')


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def schema(kind):
    return load(REPO / f'schemas/dk.upgrade.{kind}.v1.json')


def vectors(kind):
    return load(FIXTURES / f'{kind}.v1.json')


def mutate(base, changes):
    document = copy.deepcopy(base)
    for change in changes:
        node = document
        for key in change['path'][:-1]:
            node = node[key]
        node[change['path'][-1]] = change['value']
    return document


def canonical_payload(plan):
    """Independent test oracle: all arrays in v1 are sets; dependency IDs carry order."""
    def normalize(value):
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            return sorted((normalize(item) for item in value), key=encode)
        return value

    def encode(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)

    payload = copy.deepcopy(plan)
    for key in ('plan_id', 'created_at', 'planner_version', 'action_digest'):
        payload.pop(key)
    for key in ('current', 'target'):
        payload[key].pop('created_at')
    return encode(normalize(payload))


def digest(plan):
    return 'sha256:' + hashlib.sha256(canonical_payload(plan).encode('utf-8')).hexdigest()


@pytest.mark.parametrize('kind', KINDS)
def test_schemas_use_the_checked_stdlib_subset(kind):
    doc = schema(kind)
    assert doc['title'] == f'dk.upgrade.{kind}.v1'
    assert doc['properties']['schema'] == {'const': doc['title']}
    assert doc['$id'] == f"https://schemas.datakinetic.com/dkify/{doc['title']}.json"
    assert usage.problems({}, doc)
    assert (REPO / f"schemas/{doc['title']}.json").read_text() == json.dumps(doc, indent=2, ensure_ascii=False) + '\n'


@pytest.mark.parametrize('kind', KINDS)
def test_every_fixture_control_accepts_or_rejects(kind):
    cases = vectors(kind)
    for vector in cases['valid']:
        assert usage.problems(vector['document'], schema(kind)) == [], vector['name']
    for vector in cases['invalid']:
        assert vector['changes'], vector['name']
        document = mutate(cases['valid'][vector['base']]['document'], vector['changes'])
        assert usage.problems(document, schema(kind)), vector['name']


def test_canonical_control_is_exact_utf8_and_digest():
    control = load(FIXTURES / 'canonical.v1.json')
    plan = vectors('plan')['valid'][0]['document']
    assert canonical_payload(plan) == control['payload']
    assert digest(plan) == control['action_digest'] == plan['action_digest']


def test_metadata_and_display_order_do_not_change_reviewed_identity():
    plan = vectors('plan')['valid'][0]['document']
    changed = copy.deepcopy(plan)
    changed.update(plan_id='random-new-id', created_at='2026-12-01T01:00:00Z', planner_version='next')
    changed['current']['created_at'] = changed['target']['created_at'] = changed['created_at']
    def reverse(value):
        if isinstance(value, dict):
            for item in value.values():
                reverse(item)
        elif isinstance(value, list):
            value.reverse()
            for item in value:
                reverse(item)
    reverse(changed)
    assert digest(plan) == digest(changed)


@pytest.mark.parametrize('changes', [
    [{'path': ['target', 'source', 'commit'], 'value': 'c' * 40}],
    [{'path': ['input_fingerprints', 0, 'digest'], 'value': 'sha256:' + 'c' * 64}],
    [{'path': ['input_fingerprints', 0, 'mode'], 'value': '0600'}],
    [{'path': ['input_fingerprints', 0, 'state'], 'value': 'absent'}],
    [{'path': ['selected_roots'], 'value': []}],
    [{'path': ['excluded_roots', 0, 'reason'], 'value': 'explicitly excluded'}],
    [{'path': ['required_consents'], 'value': []}],
    [{'path': ['actions', 0, 'after', 'digest'], 'value': 'sha256:' + 'c' * 64}],
    [{'path': ['actions', 0, 'migration_id'], 'value': 'another-migration.v1'}],
    [{'path': ['projects', 0, 'settings', 0, 'new_effective_json'], 'value': '["claude"]'}],
])
def test_target_inputs_selection_actions_and_consent_are_bound(changes):
    plan = vectors('plan')['valid'][0]['document']
    assert digest(mutate(plan, changes)) != digest(plan)


def test_structural_validity_is_not_consent_or_migration_authority():
    """Controls for the runtime checks specified in diagnostics.md; not an apply implementation."""
    plan = vectors('plan')['valid'][0]['document']
    forged = mutate(plan, [{'path': ['actions', 0, 'migration_id'], 'value': 'unshipped.v1'}])
    forged['action_digest'] = digest(forged)
    assert usage.problems(forged, schema('plan')) == []
    assert forged['actions'][0]['migration_id'] not in {'config.example-rename.v1'}
    assert digest(forged) != plan['action_digest']  # recomputation cannot confer prior consent
    run = vectors('run')['valid'][0]['document']
    assert run['consent']['action_digest'] != forged['action_digest']
    duplicate = copy.deepcopy(plan)
    duplicate['actions'].append(copy.deepcopy(duplicate['actions'][0]))
    assert usage.problems(duplicate, schema('plan')) == []
    ids = [action['id'] for action in duplicate['actions']]
    assert len(ids) != len(set(ids))  # required semantic refusal, even with a recomputed digest


def test_partial_trust_is_not_a_complete_success():
    run = vectors('run')['valid'][0]['document']
    assert run['state'] == 'partial' and run['projects'][0]['status'] == 'awaiting-trust'
    finding = run['projects'][0]['findings'][0]
    assert finding['code'] == 'doctor.hook-trust-required'
    assert finding['repair_class'] == 'manual'
    assert {item['kind'] for item in run['next_actions']} == {'alignment-skill', 'memory-audit-skill'}


def test_unknown_receipt_does_not_fabricate_recovery_proof():
    receipt = vectors('install')['valid'][1]['document']
    assert receipt['method'] == 'unknown'
    assert set(receipt['source'].values()) == {None}
    assert receipt['reconstruction']['verified'] is False
    assert receipt['reconstruction']['artifacts'] == []


def test_all_three_contracts_remain_data_only_closed_objects():
    forbidden = {'command', 'shell', 'script', 'python', 'eval', 'argv', 'environment_variables'}
    def inspect(node):
        if not isinstance(node, dict):
            return
        if node.get('type') == 'object':
            assert node['additionalProperties'] is False
            assert set(node['required']) == set(node['properties'])
            assert not forbidden.intersection(node['properties'])
            for child in node['properties'].values():
                inspect(child)
        if 'items' in node:
            inspect(node['items'])
    for kind in KINDS:
        inspect(schema(kind))


def test_catalog_covers_every_typed_diagnostic():
    catalog = (REPO / '.dk/specs/821-guided-upgrade/contracts/diagnostics.md').read_text()
    codes = schema('plan')['properties']['findings']['items']['properties']['code']['enum']
    assert len(codes) == len(set(codes))
    for code in codes:
        assert f'`{code}`' in catalog
    assert schema('run')['properties']['findings']['items'] == schema('plan')['properties']['findings']['items']


def test_catalog_expansion_is_complete_in_every_embedded_finding_contract():
    import re
    catalog = (REPO / '.dk/specs/821-guided-upgrade/contracts/diagnostics.md').read_text()
    codes = set(re.findall(r'\| `((?:doctor|upgrade)\.[a-z-]+)` \|', catalog))
    def walk(node):
        if isinstance(node, dict):
            if 'code' in node.get('properties', {}) and 'severity' in node['properties']:
                assert set(node['properties']['code']['enum']) == codes
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(schema('plan'))
    walk(schema('run'))


def test_live_producer_shapes_match_source_contract(tmp_path, monkeypatch):
    from _entries import git
    from dkify import emit, paths, scaffold, upgrade
    monkeypatch.setenv('DKIFY_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('DKIFY_NO_EVENTS', '1')
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', '/dev/null')
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    root = tmp_path / 'app'
    root.mkdir()
    git(root, 'init', '-q')
    git(root, '-c', 'user.name=Test', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false',
        'commit', '--allow-empty', '-m', 'fixture')
    emit.configure(json_mode=False, project=None)
    assert scaffold.init(root, ['codex']) == 0
    paths.dk_home().mkdir(exist_ok=True)
    (paths.dk_home() / 'projects.txt').write_text(str(root) + '\n')
    (root / 'AGENTS.md').unlink()
    result = upgrade.preview_v1({'root': str(root)})
    assert result['actions'] and result['ownership_valid'], result
    properties = schema('plan')['properties']
    row = upgrade.inventory()[0]
    for key in ('settings', 'findings', 'ownership_valid', 'configured_agents', 'available_agents', 'format', 'dirty_paths'):
        row[key] = result[key]
    assert usage.problems(row, properties['projects']['items']) == []
    for group in ('actions', 'input_fingerprints', 'findings'):
        for value in result[group]:
            assert usage.problems(value, properties[group]['items']) == [], value
