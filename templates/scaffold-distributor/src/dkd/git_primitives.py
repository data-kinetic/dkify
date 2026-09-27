"""Small standalone git policies; callers own subprocess/environment handling. [NOLOG]"""
from __future__ import annotations


def head_from_result(proc, *, required: bool = False) -> str | None:
    if proc.returncode == 0:
        return proc.stdout.strip()
    if required:
        raise RuntimeError("not a git repo or HEAD missing")
    return None


def refuse_unscoped_rollback() -> None:
    raise RuntimeError("Unscoped rollback is unsupported; use rollback_scoped or the verified task lifecycle")
