"""Compatibility shim — `dk_shared` moved into `dk_runtime`.

WHY THIS EXISTS. `facts_ledger`, `report` and `paths` were a project-owned package, kept
deliberately OUT of `.dk/runtime-base/` because vendoring that directory is rmtree-then-copy
and anything not upstreamed would be deleted by the next upgrade. That argument was correct at
the time. It is answered now: the code is upstream, so vendoring carries it rather than
destroying it, and `RuntimeBaseDivergence` stops the silent delete for anything that is not.

Kept for one release so the move is not a flag day for the projects that import it. A pack
importing `dk_shared.facts_ledger` keeps working and gets told where the module went.

MIGRATE BY REWRITING THE IMPORT:

    from dk_shared.facts_ledger import Ledgers   →   from dk_runtime.facts import Ledgers
    from dk_shared.report import money, table    →   from dk_runtime.report import money, table
    from dk_shared.paths import repo_root        →   from dk_runtime.paths import repo_root

Then delete the project's own `.dk/shared/` tree. Leaving it in place while this shim exists
means two importable copies of the same modules, which will drift — and a figure formatted by
the wrong copy is still a published figure.
"""

import sys
import warnings

from dk_runtime import facts as facts_ledger  # noqa: F401  — the module's old name
from dk_runtime import paths, report  # noqa: F401
from dk_runtime.facts import (  # noqa: F401
    CONFIDENCE_LEVELS,
    DEFAULT_MAX_AGE_DAYS,
    Ledger,
    LedgerError,
    LedgerKeyMissing,
    LedgerMalformed,
    LedgerMissing,
    LedgerSpec,
    Ledgers,
    cache_clear,
    load,
    parse_stamp,
)

warnings.warn(
    "dk_shared has moved into dk_runtime: import dk_runtime.facts / .report / .paths. "
    "This shim will be removed in a future release; delete .dk/shared/ once the imports "
    "are rewritten, so there is only one copy of these modules on the path.",
    DeprecationWarning,
    stacklevel=2,
)

# `import dk_shared.facts_ledger` (as opposed to `from dk_shared import facts_ledger`) needs the
# submodule registered under its old dotted name, or the import machinery goes looking for a
# file that is not there.
sys.modules.setdefault(f"{__name__}.facts_ledger", facts_ledger)
sys.modules.setdefault(f"{__name__}.report", report)
sys.modules.setdefault(f"{__name__}.paths", paths)

__all__ = [
    "facts_ledger",
    "report",
    "paths",
    "CONFIDENCE_LEVELS",
    "DEFAULT_MAX_AGE_DAYS",
    "Ledger",
    "LedgerError",
    "LedgerKeyMissing",
    "LedgerMalformed",
    "LedgerMissing",
    "LedgerSpec",
    "Ledgers",
    "cache_clear",
    "load",
    "parse_stamp",
]
