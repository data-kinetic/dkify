"""No-follow retirement of legacy trees with verified, durable backups. [NOLOG]"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import stat
import uuid


@dataclass
class RetireReport:
    deleted: list[str] = field(default_factory=list)
    backed_up: dict[str, str] = field(default_factory=dict)
    kept: list[str] = field(default_factory=list)
    backup_slot: str | None = None


@contextmanager
def _parent(root: Path, rel: str, *, create: bool = False):
    """Anchor every operation at the project; never follow a relative ancestor."""
    parts = Path(rel).parts
    if not parts or any(p in ('.', '..') for p in parts) or Path(rel).is_absolute():
        raise OSError(f'unsafe relative path: {rel}')
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            if create:
                try:
                    os.mkdir(part, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, parts[-1]
    finally:
        os.close(fd)


def _state_at(fd: int, name: str, rel: str):
    """Inspect the exact entry addressed by a held parent, including parent identity."""
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    identity = (info.st_dev, info.st_ino, info.st_mode, info.st_size,
                info.st_mtime_ns, info.st_ctime_ns)
    if stat.S_ISLNK(info.st_mode):
        value = os.readlink(name, dir_fd=fd)
    elif stat.S_ISREG(info.st_mode):
        source = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(source, 'rb') as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != identity[:2]:
                raise OSError(f'source changed: {rel}')
            value = hashlib.file_digest(stream, 'sha256').hexdigest()
        after = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if identity != (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                        after.st_mtime_ns, after.st_ctime_ns):
            raise OSError(f'source changed: {rel}')
    elif stat.S_ISDIR(info.st_mode):
        value = None
    else:
        raise OSError(f'unsupported entry type: {rel}')
    parent = os.fstat(fd)
    return identity, value, (parent.st_dev, parent.st_ino)


def _state(root: Path, rel: str):
    with _parent(root, rel) as (fd, name):
        return _state_at(fd, name, rel)


def _inventory(root: Path, rel: str):
    files, directories = {}, {}

    def visit(path):
        state = _state(root, path)
        if stat.S_ISDIR(state[0][2]):
            directories[path] = state[0][:2]
            with _parent(root, path) as (fd, name):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    if (os.fstat(child).st_dev, os.fstat(child).st_ino) != state[0][:2]:
                        raise OSError(f'directory changed: {path}')
                    names = sorted(os.listdir(child))
                finally:
                    os.close(child)
            for name in names:
                visit(f'{path}/{name}')
        else:
            files[path] = state
    visit(rel)
    return files, directories


def _same_directories(root, directories, path):
    for parent in Path(path).parents:
        rel = str(parent)
        if rel not in directories:
            continue
        identity = directories[rel]
        state = _state(root, rel)
        if state[0][:2] != identity or not stat.S_ISDIR(state[0][2]):
            raise OSError(f'directory changed: {rel}')


def _copy(root, rel, saved, expected):
    """Copy and verify through the same held source and destination parents."""
    with _parent(root, rel) as (src_fd, src_name), _parent(root, saved, create=True) as (dest_fd, dest_name):
        if _state_at(src_fd, src_name, rel) != expected:
            raise OSError(f'source changed before backup: {rel}')
        if stat.S_ISLNK(expected[0][2]):
            os.symlink(expected[1], dest_name, dir_fd=dest_fd)
        else:
            source = os.open(src_name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=src_fd)
            with os.fdopen(source, 'rb') as src:
                opened = os.fstat(src.fileno())
                if (opened.st_dev, opened.st_ino, opened.st_mode) != expected[0][:3]:
                    raise OSError(f'source changed before backup: {rel}')
                dest = os.open(dest_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                               stat.S_IMODE(expected[0][2]), dir_fd=dest_fd)
                with os.fdopen(dest, 'wb') as out:
                    import shutil
                    shutil.copyfileobj(src, out)
                    out.flush()
                    os.fsync(out.fileno())
        os.fsync(dest_fd)
        actual = _state_at(dest_fd, dest_name, saved)
        if (stat.S_IFMT(actual[0][2]), actual[1]) != (stat.S_IFMT(expected[0][2]), expected[1]):
            raise OSError(f'backup verification failed: {rel}')
        if _state_at(src_fd, src_name, rel) != expected:
            raise OSError(f'source changed during backup: {rel}')
    if _state(root, rel) != expected:
        raise OSError(f'source changed during backup: {rel}')


def _unlink(root, rel, expected):
    with _parent(root, rel) as (fd, name):
        if _state_at(fd, name, rel) != expected:
            raise OSError(f'source changed before removal: {rel}')
        os.unlink(name, dir_fd=fd)
        os.fsync(fd)


def _rmdir(root, rel, identity):
    with _parent(root, rel) as (fd, name):
        state = _state_at(fd, name, rel)
        if state[0][:2] != identity:
            raise OSError(f'directory changed before removal: {rel}')
        os.rmdir(name, dir_fd=fd)
        os.fsync(fd)


def retire_tree(root: Path, rel: str, register: dict[str, frozenset[str]], dry: bool) -> RetireReport:
    """Retire a tree; unknown bytes/links are saved before ANY source deletion.

    Refuse a linked root, unsafe ancestors, special files and changed sources.
    Failures are named in ``kept`` so the caller cannot advance the version pin.
    Partial deletion is retryable: published backups are never reused/overwritten.
    """
    result = RetireReport()
    try:
        try:
            initial = _state(root, rel)
        except FileNotFoundError:
            return result
        if not stat.S_ISDIR(initial[0][2]):
            raise OSError(f'unsafe tree root: {rel}')
        files, directories = _inventory(root, rel)
        unknown = {path: state for path, state in files.items()
                   if not stat.S_ISREG(state[0][2]) or
                   state[1] not in register.get(str(Path(path).relative_to(rel)), ())}
        result.deleted = [path for path in files if path not in unknown]
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        slot = ('.dk/.upgrade-backup/<UTC-stamp>' if dry else
                f'.dk/.upgrade-backup/{stamp}-{uuid.uuid4().hex}')
        result.backed_up = {path: f'{slot}/{path}' for path in unknown}
        if dry:
            # Validate backup ancestry even during CHECK, without creating anything.
            from dkify.scaffold.safe_paths import safe_project_path
            if unknown and not safe_project_path(root, root / slot):
                raise OSError('unsafe backup ancestry: .dk/.upgrade-backup')
            return result
        if unknown:
            # Exclusive slot creation refuses collisions, including broken links.
            with _parent(root, slot, create=True) as (fd, name):
                os.mkdir(name, mode=0o700, dir_fd=fd)
                result.backup_slot = slot
                os.fsync(fd)
            for path, state in unknown.items():
                _same_directories(root, directories, path)
                _copy(root, path, f'{slot}/.pending/{path}', state)
            # Reverify every staged entry, including earlier copies, before publication.
            for path, state in unknown.items():
                saved = _state(root, f'{slot}/.pending/{path}')
                if (stat.S_IFMT(saved[0][2]), saved[1]) != (stat.S_IFMT(state[0][2]), state[1]):
                    raise OSError(f'backup verification failed: {path}')
            # Verify the entire original inventory before publishing/deleting anything.
            if _inventory(root, rel) != (files, directories):
                raise OSError(f'tree changed during backup: {rel}')
            pending_rel = f'{slot}/.pending'
            pending_state = _state(root, pending_rel)
            component = Path(rel).parts[0]
            component_state = _state(root, f'{pending_rel}/{component}')
            with _parent(root, pending_rel) as (fd, name):
                if _state_at(fd, name, pending_rel) != pending_state:
                    raise OSError('backup staging directory changed before publication')
                pending = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    if _state_at(pending, component, f'{pending_rel}/{component}') != component_state:
                        raise OSError('backup staging contents changed before publication')
                    os.rename(component, component, src_dir_fd=pending, dst_dir_fd=fd)
                    os.fsync(fd)
                    os.fsync(pending)
                finally:
                    os.close(pending)
                os.rmdir(name, dir_fd=fd)
        for path, state in files.items():
            _same_directories(root, directories, path)
            if path in unknown:
                saved = _state(root, result.backed_up[path])
                if (stat.S_IFMT(saved[0][2]), saved[1]) != (stat.S_IFMT(state[0][2]), state[1]):
                    raise OSError(f'published backup changed: {path}')
            _unlink(root, path, state)
        for path in sorted(directories, key=lambda p: len(Path(p).parts), reverse=True):
            _rmdir(root, path, directories[path])
    except OSError as exc:
        result.kept.append(f'{rel}: {exc}')
    return result
