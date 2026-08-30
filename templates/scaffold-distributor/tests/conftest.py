"""Shared pytest fixtures for dkd tests."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow `from dkd import ...` from tests without an editable install.
SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
