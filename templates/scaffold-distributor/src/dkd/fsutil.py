"""Durable same-directory atomic text publication. [NOLOG]"""
from __future__ import annotations
import os
import tempfile
from pathlib import Path


def atomic_write(path: Path, payload: str) -> None:
    """Flush file, replace, then flush directory; report every durability failure.

    Before replace, the old destination survives. After replace, a directory fsync
    failure leaves the complete new destination in place and still raises. Only our
    temporary file may be cleaned up, never the destination.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False,
                                         encoding="utf-8", suffix=".tmp") as fh:
            tmp = Path(fh.name)
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
