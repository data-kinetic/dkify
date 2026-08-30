"""ci — the dkify Customer-Intelligence pack runtime.

Ported from the `.ci/` harness; re-anchored onto the shared `dk_runtime` base via
`ci.context` (see context.py for the path/config/db refactor seam). The
anti-hallucination contract (reproducible metrics, schema validation, the dual
citation grammar, gated DAG) is preserved exactly — see `ci.selftest`.
"""

__version__ = "0.1.0"
