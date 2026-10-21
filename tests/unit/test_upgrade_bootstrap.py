"""Distribution evidence must describe bytes, not installer success alone."""
import base64
import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile

import pytest

from dkify import upgrade_bootstrap as b


def distribution(site, name, version='1.0', tag='py3-none-any'):
    metadata = f'{name}-{version}.dist-info'
    package = 'yaml' if name == 'pyyaml' else name
    files = {f'{package}/__init__.py': b'actual package bytes\n',
             f'{metadata}/WHEEL': f'Wheel-Version: 1.0\nTag: {tag}\n'.encode(),
             f'{metadata}/METADATA': f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n'.encode()}
    if name == 'dkify':
        files[f'{metadata}/entry_points.txt'] = b'[console_scripts]\ndkify = dkify.cli:main\n'
    records = io.StringIO()
    writer = csv.writer(records)
    for rel, data in files.items():
        path = site / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o644)
        writer.writerow([rel, 'sha256=' + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode(), len(data)])
    writer.writerow([metadata + '/RECORD', '', ''])
    (site / metadata / 'RECORD').write_text(records.getvalue())
    return site / metadata


@pytest.fixture
def site(tmp_path):
    site = tmp_path.resolve() / 'site'
    distribution(site, 'dkify')
    distribution(site, 'pyyaml', tag='cp312-cp312-macosx_11_0_arm64')
    return site


def test_retains_exact_native_tag_bytes_modes_without_stamp(site, tmp_path):
    artifacts = b.retain_distributions(site, tmp_path.resolve() / 'wheels')
    b.verify_snapshot(site, artifacts)
    native = next(a for a in artifacts if 'pyyaml' in a['path'])
    assert native['path'].endswith('cp312-cp312-macosx_11_0_arm64.whl')
    with zipfile.ZipFile(native['path']) as wheel:
        assert wheel.read('yaml/__init__.py') == (site / 'yaml/__init__.py').read_bytes()
    assert not (site / 'dkify/_build.json').exists()
    (site / 'dkify/_build.json').write_text('{}')
    with pytest.raises(ValueError, match='file set'):
        b.verify_snapshot(site, artifacts)


@pytest.mark.parametrize('damage', ['hash', 'escape', 'duplicate', 'link', 'unhashed'])
def test_invalid_source_record_rejected(site, tmp_path, damage):
    record = site / 'dkify-1.0.dist-info/RECORD'
    if damage == 'hash':
        (site / 'dkify/__init__.py').write_text('changed')
    elif damage == 'escape':
        record.write_text(record.read_text() + '../../outside,sha256=none,1\n')
    elif damage == 'duplicate':
        record.write_text(record.read_text() * 2)
    elif damage == 'link':
        (site / 'dkify/__init__.py').unlink()
        (site / 'dkify/__init__.py').symlink_to(site / 'yaml/__init__.py')
    else:
        record.write_text(record.read_text().replace('sha256=', 'sha1='))
    with pytest.raises(ValueError):
        b.retain_distributions(site, tmp_path.resolve() / 'wheels')


def test_missing_dependency_and_extra_closure_rejected(site, tmp_path):
    distribution(site, 'surprise')
    with pytest.raises(ValueError, match='closure'):
        b.retain_distributions(site, tmp_path.resolve() / 'wheels')


def test_isolated_environment_has_no_inherited_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv('UV_INDEX_URL', 'https://secret@example.com')
    root = tmp_path.resolve()
    env = b.isolated_environment(root / 'home', root / 'tools', root / 'bin', root / 'cache')
    assert 'UV_INDEX_URL' not in env
    assert 'PYTHONPATH' not in env
    assert env['UV_PYTHON_DOWNLOADS'] == 'never'
    assert env['DKIFY_HOME'].startswith(str(root))


@pytest.mark.parametrize('change', ['extra-file', 'symlink-directory', 'directory-mode', 'extra-directory'])
def test_snapshot_rejects_unrecorded_nodes_and_modes(site, tmp_path, change):
    artifacts = b.retain_distributions(site, tmp_path.resolve() / 'wheels')
    if change == 'extra-file':
        (site / 'dkify/unrecorded.py').write_text('unreviewed')
    elif change == 'symlink-directory':
        (site / 'dkify/foreign').symlink_to(site / 'yaml', target_is_directory=True)
    elif change == 'directory-mode':
        (site / 'dkify').chmod(0o700)
    else:
        (site / 'dkify/extra').mkdir()
    with pytest.raises(ValueError):
        b.verify_snapshot(site, artifacts)


def test_activation_support_is_exact_measured_boundary(monkeypatch):
    import platform

    monkeypatch.setattr(platform, 'system', lambda: 'Darwin')
    monkeypatch.setattr(platform, 'machine', lambda: 'arm64')
    monkeypatch.setattr(platform, 'mac_ver', lambda: ('26.5.1', (), ''))
    evidence = {'uv_version': 'uv 0.12.6 (7938ca5d5 2026-08-25 aarch64-apple-darwin)',
                'runtime_versions': ['3.12.14', '6.0.3']}
    assert b.activation_support(evidence)['supported']
    evidence['runtime_versions'][0] = '3.12.15'
    assert not b.activation_support(evidence)['supported']
    evidence['runtime_versions'][0] = '3.12.14'
    evidence['uv_version'] = 'uv 0.12.7'
    assert not b.activation_support(evidence)['supported']


def test_standard_owned_tool_directory_modes_are_preserved(tmp_path):
    root = tmp_path.resolve()
    (root / 'tools').mkdir(mode=0o755)
    (root / 'bin').mkdir(mode=0o755)
    b.isolated_environment(root / 'home', root / 'tools', root / 'bin', root / 'cache')
    assert (root / 'bin').stat().st_mode & 0o777 == 0o755
