"""Durable upgrade storage; stdlib only so the external helper can retain this module."""
from contextlib import contextmanager, nullcontext
import fcntl
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile


def safe_path(path: Path) -> None:
    """Reject links, foreign owners and writable non-sticky ancestors before IO."""
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Upgrade path must be absolute and normalized')
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        directory = stat.S_ISDIR(info.st_mode)
        if (not directory and not stat.S_ISREG(info.st_mode)) or info.st_uid not in (0, os.getuid()):
            raise ValueError('Unsafe upgrade path type or owner')
        if not directory and (info.st_nlink != 1 or info.st_mode & 0o7000):
            raise ValueError('Unsafe upgrade file links or mode')
        if directory and info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX:
            raise ValueError('Writable upgrade ancestry')


def fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def private_directory(path: Path) -> None:
    safe_path(path)
    if not path.exists():
        if not path.parent.exists():
            private_directory(path.parent)
        path.mkdir(mode=0o700)
        fsync_directory(path.parent)
    info = path.stat()
    if not path.is_dir() or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError('Upgrade directory must be owned and private (0700)')


def private_file(path: Path) -> None:
    safe_path(path)
    info = path.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
        raise ValueError('Upgrade file must be owned and private (0600)')



def read_private(path: Path) -> bytes:
    private_file(path)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        data = stream.read()
        private_file(path)
        current = path.stat()
        if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) != (
                current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns):
            raise ValueError('Replaced upgrade artifact during read')
        return data

def require_space(path: Path, size: int) -> None:
    if size < 0 or shutil.disk_usage(path).free < size + 1024 * 1024:
        raise OSError('Insufficient upgrade recovery space')


def durable_write(path: Path, data: bytes, mode: int = 0o600, *, before_replace=None) -> None:
    """Complete bytes and explicit mode reach disk before atomic publication and parent fsync."""
    safe_path(path)
    require_space(path.parent, len(data))
    descriptor, temporary = tempfile.mkstemp(prefix='.upgrade-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        safe_path(path)
        if before_replace:
            before_replace()
        os.replace(temporary, path)
        fsync_directory(path.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def durable_json(path: Path, document: dict) -> None:
    private_directory(path.parent)
    if path.exists():
        private_file(path)
    durable_write(path, (json.dumps(document, sort_keys=True, ensure_ascii=True, allow_nan=False) + '\n').encode())


@contextmanager
def upgrade_locks(home: Path, roots=()):
    """Persistent nonblocking flock files; closing preserves locks inherited by a helper."""
    import hashlib

    directory = home / 'upgrades'
    private_directory(directory)
    names = ['machine'] + sorted({hashlib.sha256(str(root).encode()).hexdigest() for root in roots})
    descriptors = []
    try:
        for name in names:
            path = directory / (name + '.lock')
            safe_path(path)
            try:
                descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            except FileExistsError:
                descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
            else:
                os.fchmod(descriptor, 0o600)
            descriptors.append(descriptor)
            private_file(path)
            opened = os.fstat(descriptor)
            current = path.stat()
            if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
                raise ValueError('Replaced upgrade lock')
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield descriptors[0]
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def digest(data: bytes) -> str:
    import hashlib

    return 'sha256:' + hashlib.sha256(data).hexdigest()


def installed_bytes(path: Path) -> bytes:
    """Installed uv cache files may be hardlinked; never follow a source symlink."""
    safe_path(path.parent)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o7022:
        raise ValueError('Unsafe installed distribution file')
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        if os.fstat(stream.fileno()) != info:
            raise ValueError('Installed distribution changed during read')
        return stream.read()


def retain_distributions(site: Path, directory: Path) -> list[dict]:
    """Validate installed RECORDs and retain private, ABI-preserving recovery wheels."""
    import base64
    import configparser
    import csv
    from email.parser import BytesParser
    import hashlib
    import io
    import re
    import zipfile

    private_directory(directory)
    result = []
    for metadata in sorted(site.glob('*.dist-info')):
        name = metadata.name[:-10]
        if not re.fullmatch(r'(dkify|pyyaml)-[A-Za-z0-9_.]+', name, re.I):
            raise ValueError('Unsupported installed dependency closure')
        rows = list(csv.reader(installed_bytes(metadata / 'RECORD').decode().splitlines()))
        wheel = BytesParser().parsebytes(installed_bytes(metadata / 'WHEEL'))
        tags = wheel.get_all('Tag', [])
        if not tags or any(not re.fullmatch(r'[A-Za-z0-9_.]+-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+', t) for t in tags):
            raise ValueError('Missing or invalid wheel compatibility tags')
        payload, snapshot = {}, {}
        seen = set()
        for row in rows:
            if len(row) != 3 or row[0] in seen:
                raise ValueError('Malformed or duplicate installed RECORD')
            rel, hashed, size = row
            seen.add(rel)
            if rel == '../../../bin/dkify' and name.lower().startswith('dkify-'):
                continue  # uv regenerates the declared console entrypoint
            parts = Path(rel).parts
            if not parts or str(Path(rel)) != rel or Path(rel).is_absolute() or '..' in parts or '\\' in rel:
                raise ValueError('Installed RECORD path escapes site-packages')
            if '__pycache__' in parts or rel.endswith('.pyc'):
                continue
            if parts[0] == metadata.name and parts[-1] in ('RECORD', 'INSTALLER', 'REQUESTED', 'direct_url.json', 'uv_cache.json'):
                continue
            data = installed_bytes(site / rel)
            encoded = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()
            if hashed != 'sha256=' + encoded or size != str(len(data)):
                raise ValueError('Installed RECORD hash or size mismatch: ' + rel)
            mode = stat.S_IMODE((site / rel).stat().st_mode)
            payload[rel] = (data, mode)
            snapshot[rel] = {'digest': digest(data), 'mode': mode}
        for required in ('WHEEL', 'METADATA'):
            if metadata.name + '/' + required not in payload:
                raise ValueError('Missing distribution metadata')
        if name.lower().startswith('dkify-'):
            entrypoints = configparser.ConfigParser()
            entrypoints.read_string(payload[metadata.name + '/entry_points.txt'][0].decode())
            if (entrypoints.sections() != ['console_scripts']
                    or dict(entrypoints['console_scripts']) != {'dkify': 'dkify.cli:main'}):
                raise ValueError('Unsupported dkify console entrypoints')
        record = io.StringIO()
        writer = csv.writer(record, lineterminator='\n')
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for rel, (data, mode) in sorted(payload.items()):
                entry = zipfile.ZipInfo(rel)
                entry.external_attr = (stat.S_IFREG | mode) << 16
                archive.writestr(entry, data)
                encoded = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()
                writer.writerow([rel, 'sha256=' + encoded, len(data)])
            record_name = metadata.name + '/RECORD'
            writer.writerow([record_name, '', ''])
            archive.writestr(record_name, record.getvalue())
        path = directory / (name + '-' + tags[0] + '.whl')
        durable_write(path, buffer.getvalue())
        directories = {}
        for top in {Path(rel).parts[0] for rel in snapshot if not Path(rel).parts[0].endswith('.dist-info')}:
            for item in [site / top, *(site / top).rglob('*')]:
                if '__pycache__' not in item.parts and item.is_dir():
                    safe_path(item)
                    directories[str(item.relative_to(site))] = stat.S_IMODE(item.stat().st_mode)
        result.append({'path': str(path), 'digest': digest(buffer.getvalue()), 'files': snapshot,
                       'directories': directories})
    if len(result) != 2 or not any(Path(r['path']).name.lower().startswith('dkify-') for r in result):
        raise ValueError('Recovery requires exactly dkify and PyYAML')
    return result


def verify_snapshot(site: Path, artifacts: list[dict]) -> None:
    """Verify retained package bytes and modes, including absent build stamps."""
    expected = {}
    for artifact in artifacts:
        expected.update(artifact['files'])
    actual, directories = set(), {}
    for top in {Path(rel).parts[0] for rel in expected if not Path(rel).parts[0].endswith('.dist-info')}:
        safe_path(site / top)
        directories[top] = stat.S_IMODE((site / top).stat().st_mode)
        for path in (site / top).rglob('*'):
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError('Unsafe installed snapshot node')
            rel = str(path.relative_to(site))
            if '__pycache__' in path.parts or path.suffix == '.pyc':
                continue
            if path.is_dir():
                directories[rel] = stat.S_IMODE(path.stat().st_mode)
                continue
            actual.add(rel)
    packages = {rel for rel in expected if not Path(rel).parts[0].endswith('.dist-info')}
    expected_directories = {rel: mode for artifact in artifacts for rel, mode in artifact['directories'].items()}
    if directories != expected_directories or actual != packages:
        raise ValueError('Installed package file set differs from retained evidence')
    for rel, entry in expected.items():
        path = site / rel
        if digest(installed_bytes(path)) != entry['digest'] or stat.S_IMODE(path.stat().st_mode) != entry['mode']:
            raise ValueError('Installed snapshot differs: ' + rel)



def environment_image(environment: Path, bin_dir: Path) -> dict:
    """Known uv-owned tree, with generated install locations normalized for reconstruction."""
    import base64
    import csv
    import hashlib
    import io

    image = {}
    safe_path(environment)
    paths = ([environment, *environment.rglob('*')] if environment.exists() else [])
    launcher = bin_dir / 'dkify'
    if launcher.exists() or launcher.is_symlink():
        paths.append(launcher)
    for path in paths:
        rel = '@launcher' if path == launcher else str(path.relative_to(environment))
        info = path.lstat()
        if '__pycache__' in path.parts and (path.suffix == '.pyc' or stat.S_ISDIR(info.st_mode)):
            continue
        row = {'mode': stat.S_IMODE(info.st_mode)}
        if stat.S_ISLNK(info.st_mode):
            target = os.readlink(path)
            if '${ENV}' in target:
                raise ValueError('Ambiguous runtime link')
            row['link'] = target.replace(str(environment), '${ENV}')
        elif stat.S_ISDIR(info.st_mode):
            row['directory'] = True
        else:
            data = installed_bytes(path)
            if rel == 'bin/dkify':
                headers = [f'#!{environment}/bin/python\n',
                           f"#!/bin/sh\n'''exec' '{environment}/bin/python' \"$0\" \"$@\"\n' '''\n"]
                prefix = next((header.encode() for header in headers if data.startswith(header.encode())), None)
                if prefix is None:
                    raise ValueError('Unknown generated dkify launcher')
                data = b'generated-python-entrypoint\n' + data[len(prefix):]
            if rel.startswith('bin/') or rel in ('pyvenv.cfg', 'uv-receipt.toml'):
                if b'${ENV}' in data or b'${BIN}' in data:
                    raise ValueError('Ambiguous generated runtime locations')
                data = data.replace(str(environment).encode(), b'${ENV}').replace(str(bin_dir).encode(), b'${BIN}')
            if path.name == 'RECORD' and path.parent.name.endswith('.dist-info'):
                rows = list(csv.reader(data.decode().splitlines()))
                if any(len(row) != 3 for row in rows) or len({row[0] for row in rows}) != len(rows):
                    raise ValueError('Malformed generated RECORD')
                for record in rows:
                    if record[0] == '../../../bin/dkify':
                        launcher_data = installed_bytes(environment / 'bin/dkify')
                        hashed = base64.urlsafe_b64encode(hashlib.sha256(launcher_data).digest()).rstrip(b'=').decode()
                        if record[1:] != ['sha256=' + hashed, str(len(launcher_data))]:
                            raise ValueError('Generated launcher RECORD was modified')
                        record[1:] = ['generated-launcher', '']
                stream = io.StringIO()
                csv.writer(stream).writerows(rows)
                data = stream.getvalue().encode()
            row['digest'] = digest(data)
        image[rel] = row
    return image


def check_environment(evidence: dict) -> None:
    """Absence can be an interrupted install; changed or unknown existing nodes are conflicts."""
    images = evidence['environment_images']
    if 'candidate' in evidence:
        images = [*images, evidence['candidate']['environment_image']]
    installed = evidence['installed']
    current = environment_image(Path(installed['environment']), Path(installed['executable']).parent)
    for rel, row in current.items():
        if not any(image.get(rel) == row for image in images):
            raise ValueError('Runtime recovery conflict; preserve subsequent edit: ' + rel)

def isolated_environment(directory: Path, tool: Path, bin_dir: Path, cache: Path) -> dict:
    """No inherited indexes, credentials, Python injection or user uv configuration."""
    for path in (directory, cache):
        private_directory(path)
    for path in (tool, bin_dir):
        safe_path(path)
        if not path.exists():
            private_directory(path)
        if not path.is_dir() or path.stat().st_uid != os.getuid():
            raise ValueError('Tool directories must be owned regular directories')
    return {'HOME': str(directory), 'DKIFY_HOME': str(directory / 'dk'), 'PATH': '/usr/bin:/bin',
            'UV_TOOL_DIR': str(tool), 'UV_TOOL_BIN_DIR': str(bin_dir), 'UV_CACHE_DIR': str(cache),
            'UV_PYTHON_DOWNLOADS': 'never', 'UV_NO_CONFIG': '1', 'DKIFY_NO_EVENTS': '1',
            'XDG_CONFIG_HOME': str(directory / 'config'), 'XDG_DATA_HOME': str(directory / 'data'),
            'XDG_CACHE_HOME': str(directory / 'cache'), 'PYTHONDONTWRITEBYTECODE': '1'}


def checked(argv: list[str], *, cwd: Path, env: dict, stdin=-3) -> bytes:
    from dkify import proc

    code, out, err, timed = proc.run(argv, cwd=cwd, env=env, stdin=stdin, timeout=300, reap=0)
    if code or timed:
        raise RuntimeError('Upgrade child failed: ' + err.decode(errors='replace')[-2000:])
    return out


def install_argv(evidence: dict, wheel: str) -> list[str]:
    return [evidence['uv']['path'], '--no-config', '--offline', 'tool', 'install', '--force',
            '--no-index', '--no-python-downloads', '--python', evidence['python']['path'],
            '--find-links', str(Path(evidence['artifacts'][0]['path']).parent), wheel]


def probe_runtime(environment: Path, evidence: dict, env: dict) -> None:
    site = environment / evidence['site_relative']
    verify_snapshot(site, evidence['artifacts'])
    output = checked([str(environment / 'bin/python'), '-I', '-B', '-c',
                      'import sys,yaml; from yaml import _yaml; print(sys.version.split()[0]); print(yaml.__version__)'],
                     cwd=environment.parent, env=env).decode().splitlines()
    if output != evidence['runtime_versions']:
        raise ValueError('Restored interpreter or native PyYAML version differs')
    checked([str(environment / 'bin/dkify'), '--version'], cwd=environment.parent, env=env)


def prepare_recovery(directory: Path, installed: dict, site: Path, python: Path, uv: Path) -> Path:
    """Retain verified bytes and prove real offline reconstruction before any live mutation.

    Caller validates installed provenance and binds runtime inputs to its reviewed plan.
    The original receipt stays external: unstamped legacy packages remain unstamped.
    """
    from dkify import emit, upgrade

    if (installed.get('method') != 'uv-tool' or not installed.get('source', {}).get('commit')
            or not installed.get('artifact_digest')
            or not upgrade._trusted(installed['source'].get('repository'))
            or not upgrade.COMMIT.fullmatch(installed['source']['commit'])):
        raise ValueError('Validated uv provenance is required')
    private_directory(directory)
    python, uv = python.resolve(), uv.resolve()
    original = Path(installed['environment'])
    if python.is_relative_to(original) or directory.is_relative_to(original):
        raise ValueError('Recovery interpreter and helper must survive tool replacement')
    if upgrade._content_digest(site / 'dkify', bytecode=True, allow_hardlinks=True) != installed['artifact_digest']:
        raise ValueError('Installed package differs from reviewed receipt')
    artifacts = retain_distributions(site, directory / 'wheels')
    verify_snapshot(site, artifacts)
    evidence = {'schema': 'dk.upgrade.bootstrap.v1', 'installed': installed, 'artifacts': artifacts,
                'python': {'path': str(python), 'digest': digest(installed_bytes(python))},
                'uv': {'path': str(uv), 'digest': digest(installed_bytes(uv))},
                'site_relative': str(Path('lib') / site.parent.name / 'site-packages'),
                'runtime_versions': [], 'verified': False}
    env = isolated_environment(directory / 'probe-home', directory / 'probe-tools',
                               directory / 'probe-bin', directory / 'probe-cache')
    evidence['uv_version'] = checked([str(uv), '--version'], cwd=directory, env=env).decode().strip()
    evidence['runtime_versions'] = checked([str(python), '-I', '-B', '-c',
        'import sys; print(sys.version.split()[0])'], cwd=directory, env=env).decode().splitlines()
    from email.parser import BytesParser

    metadata = next(site.glob('*yaml*.dist-info/METADATA'))
    evidence['runtime_versions'].append(BytesParser().parsebytes(installed_bytes(metadata))['Version'])
    old = next(a['path'] for a in artifacts if Path(a['path']).name.lower().startswith('dkify-'))
    checked(install_argv(evidence, old), cwd=directory, env=env)
    probe_runtime(directory / 'probe-tools/dkify', evidence, env)
    restored = directory / 'probe-tools/dkify' / evidence['site_relative'] / 'dkify'
    if upgrade._content_digest(restored, bytecode=True, allow_hardlinks=True) != installed['artifact_digest']:
        raise ValueError('Reconstruction differs from reviewed package digest')
    expected = environment_image(directory / 'probe-tools/dkify', directory / 'probe-bin')
    original_image = environment_image(original, Path(installed['executable']).parent)
    for rel, row in original_image.items():
        metadata = any(part.endswith('.dist-info') for part in Path(rel).parts) or rel == 'uv-receipt.toml'
        equivalent = metadata and 'digest' in row and row['mode'] == expected.get(rel, {}).get('mode')
        if rel == 'pyvenv.cfg':
            configs = [dict(line.split(' = ', 1) for line in (root / rel).read_text().splitlines())
                       for root in (original, directory / 'probe-tools/dkify')]
            homes = [Path(cfg.pop('home')).resolve() for cfg in configs]
            equivalent = homes[0] == homes[1] and configs[0] == configs[1] and row['mode'] == expected[rel]['mode']
        if rel.startswith('bin/python') and 'link' in row:
            equivalent = ((original / rel).resolve() == (directory / 'probe-tools/dkify' / rel).resolve()
                          and row['mode'] == expected.get(rel, {}).get('mode'))
        if rel not in expected or not equivalent and row != expected[rel]:
            raise ValueError('Existing tool contains unowned or modified content: ' + rel)
    evidence['environment_images'] = [expected, original_image]
    helper = directory / 'helper/dkify'
    private_directory(helper)
    for name in ('upgrade_bootstrap.py', 'proc.py', 'emit.py'):
        durable_write(helper / name, Path(__file__).with_name(name).read_bytes())
    durable_write(helper / '__init__.py', b'')
    evidence['helper'] = {p.name: digest(read_private(p)) for p in helper.iterdir()}
    evidence['verified'] = True
    path = directory / 'evidence.json'
    durable_json(path, evidence)
    emit.event('upgrade.prepared', 'Offline recovery reconstruction verified', evidence=str(path))
    return path




def activation_support(evidence: dict) -> dict:
    """Measured boundary; a successful reconstruction alone never expands platform support."""
    import platform

    supported = (platform.system() == 'Darwin' and platform.machine() == 'arm64'
                 and platform.mac_ver()[0] == '26.5.1'
                 and evidence.get('uv_version') == 'uv 0.12.6 (7938ca5d5 2026-08-25 aarch64-apple-darwin)'
                 and evidence.get('runtime_versions') in (['3.12.14', '6.0.3'], ['3.14.7', '6.0.3']))
    return {'supported': supported, 'reason': 'Measured live uv interruption and offline recovery' if supported
            else 'Unmeasured platform, uv, interpreter or dependency; manual activation required'}

def build_install(evidence: dict, target: dict, directory: Path, prefix: str = 'candidate') -> tuple[dict, Path]:
    """Build the reviewed source (a staged target) in a private copy under `directory` and install it into
    `<directory>/<prefix>-tools` with the recorded uv and Python: (its isolated environment, its site-packages).
    The source must still match the target's digest and the installed stamp its commit. Build dependencies may need
    network; the install itself is offline. Shared by the upgrade candidate and `dkify versions add` (#901)."""
    from dkify import upgrade

    source = Path(target['environment'])
    if upgrade._content_digest(source) != target['artifact_digest']:
        raise ValueError('Reviewed candidate source changed')
    work = directory / f'{prefix}-source'
    shutil.copytree(source, work)
    if upgrade._content_digest(work) != target['artifact_digest']:
        raise ValueError('Candidate source changed during copy')
    shutil.rmtree(work / '.git')
    stamp = {'sha': target['source']['commit'], 'ref': target['source']['requested_ref'],
             'repository': target['source']['repository']}
    durable_write(work / 'src/dkify/_build.json', json.dumps(stamp).encode(), mode=0o644)
    env = isolated_environment(directory / f'{prefix}-home', directory / f'{prefix}-tools',
                               directory / f'{prefix}-bin', directory / f'{prefix}-cache')
    output = directory / f'{prefix}-build'
    private_directory(output)
    checked([evidence['uv']['path'], '--no-config', 'build', '--wheel', '--no-python-downloads',
             '--python', evidence['python']['path'], '--out-dir', str(output), str(work)], cwd=directory, env=env)
    wheels = list(output.glob('dkify-*.whl'))
    if len(wheels) != 1 or upgrade._content_digest(source) != target['artifact_digest']:
        raise ValueError('Candidate build did not preserve reviewed source')
    checked(install_argv(evidence, str(wheels[0])), cwd=directory, env=env)
    site = directory / f'{prefix}-tools/dkify' / evidence['site_relative']
    if json.loads(installed_bytes(site / 'dkify/_build.json')) != stamp:
        raise ValueError('Built candidate source stamp differs')
    return env, site


def prepare_candidate(evidence_path: Path, target: dict) -> None:
    """Build the reviewed source in a separate private copy; build dependencies may need network."""
    from dkify import upgrade

    evidence = load_evidence(evidence_path)
    directory = evidence_path.parent
    env, site = build_install(evidence, target, directory)
    candidate = dict(evidence, artifacts=retain_distributions(site, directory / 'candidate-wheels'))
    probe_runtime(directory / 'candidate-tools/dkify', candidate, env)
    receipt = dict(evidence['installed'], source=target['source'],
                   artifact_digest=upgrade._content_digest(site / 'dkify', bytecode=True, allow_hardlinks=True),
                   share=dict.fromkeys(evidence['installed']['share']))
    env['UV_CACHE_DIR'] = str(directory / 'candidate-reinstall-cache')
    private_directory(Path(env['UV_CACHE_DIR']))
    wheel = next(a['path'] for a in candidate['artifacts'] if Path(a['path']).name.lower().startswith('dkify-'))
    checked(install_argv(candidate, wheel), cwd=directory, env=env)
    probe_runtime(directory / 'candidate-tools/dkify', candidate, env)
    evidence['candidate'] = {'target': target, 'artifacts': candidate['artifacts'], 'installed': receipt,
                            'environment_image': environment_image(directory / 'candidate-tools/dkify',
                                                                   directory / 'candidate-bin')}
    durable_json(evidence_path, evidence)

def load_evidence(path: Path) -> dict:
    evidence = json.loads(read_private(path))
    if evidence.get('schema') != 'dk.upgrade.bootstrap.v1' or not evidence.get('verified'):
        raise ValueError('Unverified recovery evidence')
    for key in ('python', 'uv'):
        row = evidence[key]
        if digest(installed_bytes(Path(row['path']))) != row['digest']:
            raise ValueError('Retained executable changed')
    for label, artifacts in [('wheels', evidence['artifacts']),
                             ('candidate-wheels', evidence.get('candidate', {}).get('artifacts', []))]:
        for row in artifacts:
            wheel = Path(row['path'])
            if wheel.parent != path.parent / label or digest(read_private(wheel)) != row['digest']:
                raise ValueError('Retained recovery wheel changed')
    helper = path.parent / 'helper/dkify'
    if set(evidence['helper']) != {'__init__.py', 'upgrade_bootstrap.py', 'proc.py', 'emit.py'}:
        raise ValueError('Incomplete stable helper')
    for name, hashed in evidence['helper'].items():
        if digest(read_private(helper / name)) != hashed:
            raise ValueError('Stable helper changed')
    return evidence


def helper_command(evidence_path: Path, operation: str, request: Path) -> list[str]:
    """Direct recovery route; usable even when the installed old CLI lacks upgrade."""
    evidence = load_evidence(evidence_path)
    code = """import hashlib,json,pathlib,sys,types
root=pathlib.Path(sys.argv.pop(1))
expected=json.loads(sys.argv.pop(1))
content={}
for name,hashed in expected.items():
 path=root/'dkify'/name
 if path.is_symlink(): raise ValueError('Linked stable helper')
 data=path.read_bytes()
 if 'sha256:'+hashlib.sha256(data).hexdigest()!=hashed: raise ValueError('Stable helper changed')
 content[name]=data
for name in ('__init__','emit','proc','upgrade_bootstrap'):
 key='dkify' if name=='__init__' else 'dkify.'+name
 module=types.ModuleType(key)
 module.__file__=str(root/'dkify'/(name+'.py'))
 module.__package__='dkify'
 if name=='__init__': module.__path__=[str(root/'dkify')]
 sys.modules[key]=module
 if name!='__init__': setattr(sys.modules['dkify'],name,module)
 exec(compile(content[name+'.py'],module.__file__,'exec'),module.__dict__)
raise SystemExit(sys.modules['dkify.upgrade_bootstrap'].helper_main())
"""
    return [evidence['python']['path'], '-I', '-B', '-c', code, str(evidence_path.parent / 'helper'),
            json.dumps(evidence['helper'], sort_keys=True), operation, str(request)]


def retained_source(evidence_path: Path, site: Path, requirement: dict, direct: dict) -> dict:
    """T012 provenance seam: bind both uv/PEP610 paths and exact installed bytes."""
    evidence = load_evidence(evidence_path)
    for material in [evidence, *([evidence['candidate']] if 'candidate' in evidence else [])]:
        wheel = next(a['path'] for a in material['artifacts'] if Path(a['path']).name.lower().startswith('dkify-'))
        if requirement == {'name': 'dkify', 'path': wheel} and direct == {'url': Path(wheel).as_uri(), 'archive_info': {}}:
            verify_snapshot(site, material['artifacts'])
            return material['installed']
    raise ValueError('Recovered installation provenance contradicts retained evidence')


def recovery_request(evidence_path: Path, home: Path, *, activate=False) -> tuple[Path, list[str]]:
    """Persist and report the direct recovery route before activation can begin."""
    import shlex
    from dkify import emit

    evidence = load_evidence(evidence_path)
    directory = evidence_path.parent
    tool = Path(evidence['installed']['environment']).parent
    bin_dir = Path(evidence['installed']['executable']).parent
    env = isolated_environment(directory / 'recovery-home', tool, bin_dir,
                               directory / ('recovery-cache-' + os.urandom(8).hex()))
    if activate:
        read_private(directory / 'recover.json')
    artifacts = evidence['candidate']['artifacts'] if activate else evidence['artifacts']
    wheel = next(a['path'] for a in artifacts if Path(a['path']).name.lower().startswith('dkify-'))
    path = directory / ('activate.json' if activate else 'recover.json')
    if path.exists():
        raise FileExistsError('Recovery request already exists; retain its original launch identity')
    durable_json(path, {'evidence': str(evidence_path), 'home': str(home), 'environment': env, 'wheel': wheel,
                        'action': 'activate' if activate else 'recover'})
    command = helper_command(evidence_path, 'activate' if activate else 'recover', path)
    if not activate:
        durable_write(directory / 'recovery-command.txt', (shlex.join(command) + '\n').encode())
    emit.event('upgrade.recovery', ('Activation command: ' if activate else 'Direct recovery command: ')
               + shlex.join(command), command=command)
    return path, command

def helper_main() -> int:
    """Only stable stdlib/proc/emit imports; all mutable install work lives in a recorded session."""
    import sys
    from dkify import emit, proc

    operation, request_path = sys.argv[1:]
    request_path = Path(request_path)
    request = json.loads(read_private(request_path))
    evidence_path = Path(request['evidence'])
    evidence = load_evidence(evidence_path)
    recovery_evidence = evidence
    if request_path.parent != evidence_path.parent:
        raise ValueError('Runtime request escapes retained evidence')
    state_path = evidence_path.parent / 'runtime-state.json'
    home = Path(request['home'])
    lock = home / 'upgrades/machine.lock'
    if request['action'] not in ('activate', 'recover'):
        raise ValueError('Unknown runtime operation')
    if request['action'] == 'activate':
        read_private(evidence_path.parent / 'recover.json')
        if not activation_support(evidence)['supported']:
            raise ValueError('Automatic activation lacks interruption proof on this platform/uv')
        evidence = dict(evidence, artifacts=evidence['candidate']['artifacts'])
    wheel = next(a['path'] for a in evidence['artifacts'] if Path(a['path']).name.lower().startswith('dkify-'))
    if request['wheel'] != wheel:
        raise ValueError('Recovery request is not the retained old artifact')
    directory = evidence_path.parent
    tool = Path(evidence['installed']['environment']).parent
    bin_dir = Path(evidence['installed']['executable']).parent
    cache = Path(request['environment']['UV_CACHE_DIR'])
    if cache.parent != directory or not cache.name.startswith('recovery-cache-'):
        raise ValueError('Recovery cache escapes private evidence')
    expected_env = isolated_environment(directory / 'recovery-home', tool, bin_dir, cache)
    if request['environment'] != expected_env:
        raise ValueError('Recovery environment differs from retained locations')
    if operation == 'worker':
        private_file(lock)
        opened, expected = os.fstat(0), lock.stat()
        if (opened.st_dev, opened.st_ino) != (expected.st_dev, expected.st_ino):
            raise ValueError('Missing inherited machine lock')
        fcntl.flock(0, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(read_private(state_path))
        if state != {'request': digest(read_private(request_path)), 'request_path': str(request_path), 'status': 'starting'}:
            raise ValueError('Unexpected installer launch state')
        check_environment(recovery_evidence)
        state.update(status='running', pgid=os.getpgrp())
        durable_json(state_path, state)
        argv = install_argv(evidence, request['wheel'])
        os.execve(argv[0], argv, request['environment'])
    if operation != request['action']:
        raise ValueError('Runtime operation differs from retained request')
    inherited = False
    if lock.exists():
        private_file(lock)
        opened, expected = os.fstat(0), lock.stat()
        inherited = (opened.st_dev, opened.st_ino) == (expected.st_dev, expected.st_ino)
    with (nullcontext(0) if inherited else upgrade_locks(home)) as descriptor:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if state_path.exists():
            state = json.loads(read_private(state_path))
            prior = Path(state['request_path'])
            if (prior.parent != evidence_path.parent or state['request'] != digest(read_private(prior))
                    or state['status'] == 'starting'):
                raise ValueError('Ambiguous interrupted launch; manual recovery required')
            if state.get('pgid') and proc.alive(state['pgid']):
                raise ValueError('Installer group still exists; recovery is blocked')
        wheel = next(a['path'] for a in evidence['artifacts'] if Path(a['path']).name.lower().startswith('dkify-'))
        if request['wheel'] != wheel:
            raise ValueError('Recovery request is not the retained old artifact')
        tool = Path(request['environment']['UV_TOOL_DIR'])
        if tool / 'dkify' != Path(evidence['installed']['environment']):
            raise ValueError('Recovery tool location differs from the retained receipt')
        check_environment(recovery_evidence)
        if (tool / 'dkify').exists() and not (tool / 'dkify/pyvenv.cfg').is_file():  # uv would take it for a system Python
            shutil.rmtree(tool / 'dkify')
        if any(cache.iterdir()):
            shutil.rmtree(cache)
            private_directory(cache)
        durable_json(state_path, {'request': digest(read_private(request_path)), 'request_path': str(request_path), 'status': 'starting'})
        emit.event('upgrade.recovery', 'Installing verified runtime offline', action=request['action'])
        checked(helper_command(evidence_path, 'worker', request_path), cwd=request_path.parent,
                env=request['environment'], stdin=descriptor)
        probe_runtime(tool / 'dkify', evidence, request['environment'])
        state = json.loads(read_private(state_path))
        state['status'] = 'verified'
        durable_json(state_path, state)
        emit.result({'status': 'activated' if request['action'] == 'activate' else 'restored'},
                    'Runtime installed and verified')
    return 0
