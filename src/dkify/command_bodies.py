"""One core instruction source; catalog admission remains separate. [NOLOG]"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Literal

from dkify.commands import canonical_name, legacy_name, load_catalog
from dkify.scaffold import manifest

MIGRATION = 'command-bodies-v1'


@dataclass(frozen=True)
class Resolved:
    text: str
    source: Literal['override', 'wheel', 'legacy']
    path: Path
    sha256: str


@dataclass(frozen=True)
class Selected:
    source: Literal['override', 'wheel', 'legacy']
    path: Path


def body(project_root: Path, name: str, *, templates_dir: Path | None = None) -> Resolved:
    """Resolve exact bytes after selecting the shared instruction source."""
    selected = select(project_root, name, templates_dir=templates_dir)
    raw = selected.path.read_bytes()
    return Resolved(raw.decode('utf-8'), selected.source, selected.path,
                    hashlib.sha256(raw).hexdigest())


def select(project_root: Path, name: str, *, templates_dir: Path | None = None) -> Selected:
    """Select provenance/path without reading selected project instruction bytes.

    Hosted execution validates this path before allowing body reads. Catalog and
    manifest metadata are still read; selection does not establish execution trust.
    """
    from dkify.scaffold.init import _find_templates_dir
    if not isinstance(name, str) or '/' in name or '\\' in name or '..' in name:
        raise ValueError(f'Invalid command name: {name!r}')
    name = canonical_name(name)
    templates_dir = templates_dir or _find_templates_dir()
    if name not in {s.name for s in load_catalog(templates_dir)}:
        raise ValueError(f'Unknown core command: {name!r}')
    root = Path(project_root)
    candidates = [(root / '.dk/overrides/commands' / f'{name}.md', 'override')]
    state = manifest.load(root)
    if state.state == 'future':
        raise ValueError('Command manifest was written by a newer dkify')
    if MIGRATION not in state.migrations:
        candidates.extend((root / '.dk/commands' / f'{n}.md', 'legacy')
                          for n in (name, legacy_name(name)))
    candidates.append((templates_dir / 'commands' / f'{name}.md', 'wheel'))
    for path, source in candidates:
        if path.exists() or path.is_symlink():
            return Selected(source, path)
    raise FileNotFoundError(f'No command body for {name}')


def digest(templates_dir: Path) -> str:
    """Hash sorted direct core command paths and byte hashes; excludes references."""
    h = hashlib.sha256()
    for path in sorted((templates_dir / 'commands').glob('*.md')):
        h.update(path.relative_to(templates_dir).as_posix().encode())
        h.update(b'\0')
        h.update(hashlib.sha256(path.read_bytes()).hexdigest().encode())
        h.update(b'\0')
    return h.hexdigest()
