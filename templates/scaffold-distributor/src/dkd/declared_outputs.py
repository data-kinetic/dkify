"""The declared-output rule both execution paths share (#435). Standard library ONLY.

THE ONE COPY. A `change` row names its outputs in backticks (`declared_paths`). After the
agent runs, the engine (`dkify.pipeline.implement.implement_task`) compares them with the
files the task touched. dkd reaches that same check on its lane path, and its rollback
scope (`dkd.git.rollback`) asks the same "is this path one the row declared?" question.
dkify loads THIS file from the templates tree it ships
(`dkify.pipeline.retry_policy.declared_outputs()`), and dkd imports it as
`dkd.declared_outputs`, so the two can never decide differently.

THE RULE.
  * A row that touched NONE of its declared outputs is rejected. That is G3
    (FR-005/006/007): the agent did the wrong work, or none, and vacuous gates must not
    turn that into a done.
  * A row that touched AT LEAST ONE declared output is judged by its gates as usual. The
    declared outputs it left alone are returned as `untouched`, recorded on the run as
    `untouched_declared`, and shown to the operator as a warning. A declared file can
    legitimately need no change: an optional variable leaves a test env file alone, and
    a feature that needs no new dependency leaves `package.json` alone (T088/T107 in
    DK-OS-v3).

Nothing here does I/O or reads config: a caller passes values in.
"""

from __future__ import annotations

from collections.abc import Iterable


def satisfied(declared: str, touched: Iterable[str]) -> bool:
    """Did the run touch what the row said it would?

    A declared path is usually a file and compares exactly. It may also be a DIRECTORY:
    rows legitimately say `` `src/components/ui/` `` when the output is a set of files whose
    names the row has no business enumerating, and a directory can never equal a file path.
    A trailing slash therefore means "any file beneath this". A row may also name a
    directory without the slash; a child then counts only as `declared + "/"`, so a file
    path never silently swallows a same-named sibling.
    """
    touched = list(touched)
    if declared.endswith("/"):
        return any(rel.startswith(declared) for rel in touched)
    return declared in touched or any(rel.startswith(declared + "/") for rel in touched)


def untouched(declared: Iterable[str], touched: Iterable[str]) -> list[str]:
    """The declared outputs the run did not touch, in declaration order."""
    touched = list(touched)
    return [path for path in declared if not satisfied(path, touched)]


def rejects(declared: Iterable[str], touched: Iterable[str]) -> bool:
    """True when the row declares outputs and the run touched none of them."""
    declared = list(declared)
    return bool(declared) and len(untouched(declared, touched)) == len(declared)


def warning(task_id: str, paths: Iterable[str]) -> str:
    """The operator's line for a row that landed with declared outputs unchanged."""
    return f"{task_id} landed; declared but unchanged: {', '.join(paths)}"
