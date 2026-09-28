"""Immutable, machine-local provider runtimes. No installation during inspection. [NOLOG]

Dependencies follow the packaged dkd metadata. They refresh on identity changes or
explicit --force, never opportunistically during a run. Old generations are retained.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import sysconfig
import uuid

from dkify import __version__

MARKER = '.dkify-runtime.json'
RECIPE = 'venv-pip-base-noneditable-v1'


class RuntimeUnavailable(RuntimeError):
    pass


def runtime_dir(version: str = __version__) -> Path:
    return Path.home() / '.dk' / 'runtimes' / f'dkd-{version}'


def python_abi() -> str:
    return f'{sys.implementation.name}-{sys.version_info.major}.{sys.version_info.minor}-{sysconfig.get_config_var("SOABI")}'


def source_dir() -> Path:
    from dkify.scaffold.init import SCAFFOLD_DISTRIBUTOR_DIR, _find_templates_dir
    return _find_templates_dir() / SCAFFOLD_DISTRIBUTOR_DIR


def _base_interpreter(selected: Path) -> str:
    """The interpreter a child venv will use, distinct from a copied launcher."""
    if selected == Path(sys.executable).resolve():
        return str(Path(sys._base_executable).resolve())
    code = "import os,sys; print(os.path.realpath(sys._base_executable))"
    env = {k: v for k, v in os.environ.items() if k not in {'PYTHONPATH', 'PYTHONHOME'}}
    try:
        result = subprocess.run([str(selected), '-I', '-B', '-c', code], env=env,
                                capture_output=True, text=True, timeout=30, check=True)
        base = result.stdout.strip()
        if not base or not Path(base).is_file():
            raise ValueError("No base interpreter executable reported")
        return str(Path(base).resolve(strict=True))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeUnavailable('Selected Python failed its base interpreter check') from exc


def identity() -> dict:
    from dkify.scaffold.manifest import tree_hash
    src = source_dir()
    requested = os.environ.get('DKIFY_PYTHON', sys.executable)
    selected = Path(shutil.which(requested) or requested).resolve()
    # Hash all packaging inputs as well as src; dependency and build metadata count.
    return {'version': __version__, 'source_digest': tree_hash(src / 'src'),
            'package_digest': tree_hash(src), 'python': python_abi(),
            'interpreter': str(selected), 'base_interpreter': _base_interpreter(selected),
            'recipe': RECIPE}


def _probe(path: Path) -> dict:
    code = ("import json,sys,sysconfig,dkd,dkd.cli,dkd.agent.executor,importlib.metadata as m; "
            "import openai,tiktoken,unidiff,jsonschema,tenacity; "
            "print(json.dumps({'python':'%s-%s.%s-%s' % (sys.implementation.name,"
            "sys.version_info.major,sys.version_info.minor,sysconfig.get_config_var('SOABI')),"
            "'dkd':dkd.__file__,'interpreter':__import__('os').path.realpath(sys._base_executable),'dependencies':{d.metadata['Name']:d.version for d in m.distributions()}}))")
    env = {k: v for k, v in os.environ.items() if k not in {'PYTHONPATH', 'PYTHONHOME'}}
    try:
        result = subprocess.run([str(path / 'bin/python'), '-I', '-B', '-c', code],
                                env=env, capture_output=True, text=True, timeout=30, check=True)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeUnavailable('Central dkd runtime failed its import/ABI check') from exc


def _ready(path: Path, expected: dict) -> Path | None:
    try:
        path = path.resolve(strict=True)
        metadata = json.loads((path / MARKER).read_text())
        if not isinstance(metadata, dict) or any(metadata.get(k) != v for k, v in expected.items()):
            return None
        binary = path / 'bin/dkd'
        if not os.access(binary, os.X_OK) or not os.access(path / 'bin/python', os.X_OK):
            return None
        # pip's long-path shell trampoline also embeds the immutable interpreter.
        if str(path / 'bin/python') not in binary.read_text()[:1024]:
            return None
        probe = _probe(path)
        if (probe['python'] != expected['python'] or probe['interpreter'] != expected['base_interpreter']
                or not Path(probe['dkd']).resolve().is_relative_to(path)):
            return None
        return path
    except (OSError, ValueError, KeyError, RuntimeError):
        return None


def ready() -> Path | None:
    """Inspect the current generation without locks, writes, prompts or installation.

    An interpreter that fails its identity probe means the runtime is not ready; an
    inspect must answer None, not raise into doctor, routing or status callers.
    """
    try:
        expected = identity()
    except (RuntimeUnavailable, OSError):
        return None
    return _ready(runtime_dir(), expected)


def _build(path: Path, expected: dict) -> dict:
    path = path.resolve()
    interpreter = os.environ.get('DKIFY_PYTHON', sys.executable)
    env = {k: v for k, v in os.environ.items() if k not in {'PYTHONPATH', 'PYTHONHOME'}}
    subprocess.run([interpreter, '-m', 'venv', str(path)], env=env, check=True)
    subprocess.run([str(path / 'bin/python'), '-m', 'pip', 'install', str(source_dir())],
                   env=env, check=True)
    probe = _probe(path)
    if (probe['python'] != expected['python'] or probe['interpreter'] != expected['base_interpreter']
                or not Path(probe['dkd']).resolve().is_relative_to(path)):
        raise RuntimeUnavailable('Distributor Python ABI differs from this engine')
    return probe['dependencies']


def ensure(*, bootstrap: bool | None, force: bool = False) -> Path:
    """Return an immutable path, publishing only complete installations under a lock."""
    expected = identity()
    current = _ready(runtime_dir(), expected)
    if current and not force:
        return current
    if bootstrap is None:
        from dkify.distributor import _is_interactive
        import typer
        bootstrap = _is_interactive() and typer.confirm('Build the central dkd runtime now?', default=True)
    if not bootstrap:
        raise RuntimeUnavailable('Central dkd runtime is not ready; run dkify distributor bootstrap or pass --bootstrap')
    public = runtime_dir()
    public.parent.mkdir(parents=True, exist_ok=True)
    with (public.parent / f'.{public.name}.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = _ready(public, expected)
        if current and not force:
            return current
        digest = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()[:16]
        generation = (public.parent / f'.{public.name}-{digest}-{uuid.uuid4().hex}').resolve()
        # Build at its permanent location: console script shebangs never move.
        generation.mkdir()
        dependencies = _build(generation, expected)
        if identity() != expected:
            raise RuntimeUnavailable("Packaged dkd changed during installation; retry bootstrap")
        with (generation / MARKER).open('w') as marker:
            json.dump({**expected, 'dependencies': dependencies}, marker, sort_keys=True)
            marker.flush()
            os.fsync(marker.fileno())
        if _ready(generation, expected) is None:
            raise RuntimeUnavailable('Built dkd runtime is incomplete; previous runtime retained')
        directory_fd = os.open(generation, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        pointer = public.parent / f'.publish-{uuid.uuid4().hex}'
        pointer.symlink_to(generation.name, target_is_directory=True)
        try:
            if public.exists() and not public.is_symlink():
                # Preserve old physical venvs IN PLACE: moving would invalidate shebangs.
                raise RuntimeUnavailable(f'{public} is a legacy physical runtime directory; preserve it and move it aside before bootstrap')
            os.replace(pointer, public)
            fd = os.open(public.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            pointer.unlink(missing_ok=True)
        return generation


def retained() -> list[Path]:
    parent = runtime_dir().parent
    if not parent.is_dir():
        return []
    current = runtime_dir().resolve()
    return sorted(p for p in parent.iterdir()
                  if p.is_dir() and (p.name.startswith('dkd-') or p.name.startswith('.dkd-'))
                  and p.resolve() != current)
