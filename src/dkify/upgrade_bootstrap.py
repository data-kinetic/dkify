"""Durable upgrade storage; stdlib only so the external helper can retain this module."""
from contextlib import contextmanager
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
