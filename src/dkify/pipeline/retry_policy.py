"""Compatibility handles for standalone dkd policies; loading lives in dkd_loader."""
from __future__ import annotations

from types import ModuleType
from dkify.dkd_loader import packaged_dkd_module, packaged_dkd_path

def policy() -> ModuleType:
    """The shared retry/escalation policy (`dkd/retry_policy.py`)."""
    return packaged_dkd_module("retry_policy")


def lanes() -> ModuleType:
    """The shared model-lane vocabulary (`dkd/lanes.py`, #414)."""
    return packaged_dkd_module("lanes")


def declared_outputs() -> ModuleType:
    """The shared declared-output rule (`dkd/declared_outputs.py`, #435)."""
    return packaged_dkd_module("declared_outputs")


def worktree_setup() -> ModuleType:
    """The per-project worktree setup hook (`dkd/worktree_setup.py`, #424)."""
    return packaged_dkd_module("worktree_setup")
