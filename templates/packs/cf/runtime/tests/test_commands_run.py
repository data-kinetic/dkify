"""Every read-only command imports and runs against a seeded store.

This exists because two commands in the deployment this was ported from broke and the suite
stayed green: one raised `NameError` on an import that was never updated, the other a
`KeyError` reading the shape of a module that had been deleted. Both were found by running
the pipeline by hand, which is not a test.

Neither failure needed deep coverage to catch. They needed *something* to execute the code
path once. That is all this file does: it does not assert what the commands compute, only
that each one still runs end to end. A shallow check that runs everything catches a class of
breakage no amount of depth elsewhere will, because depth elsewhere never touches these
lines at all.

**The rows are load-bearing.** The first version of this file ran against an *empty* store,
and when the import bug was reintroduced to check the test could catch it, it passed — with
no transactions the loop bodies never execute, so the broken line is never reached. A smoke
test that imports every module and executes none of them cannot fail. So the fixture seeds an
account and transactions in both directions: enough for every classification loop, roll-
forward and rollup to run at least one iteration.

**Deliberately excluded** are commands that reach the network, a browser, or the operator's
own files. They are listed by name rather than filtered by a pattern, so excluding one stays
a decision someone made.
"""
from __future__ import annotations

import pytest

from conftest import insert_account, insert_txns

from cf.__main__ import _COMMANDS

#: Commands this file cannot run, and why. Every entry reaches outside the store — none is
#: excluded for being awkward.
CANNOT_RUN_OFFLINE = {
    "link": "starts a Plaid Link HTTP server and blocks",
    "unlink": "mutates linked items; needs a real token store",
    "sync": "calls the Plaid API",
    "ingest": "reads operator-supplied statement files",
}

RUNNABLE = sorted(_COMMANDS - set(CANNOT_RUN_OFFLINE))


def test_every_command_is_either_runnable_or_explained():
    """A new command must be added to one list or the other. Left out of both it would be
    silently untested, which is the state the two broken commands were in."""
    assert set(RUNNABLE) | set(CANNOT_RUN_OFFLINE) == _COMMANDS


def test_there_is_something_to_run():
    """Guards the parametrize below against an empty list — zero collected cases is a green
    suite, and this file's whole value is that it executes something."""
    assert RUNNABLE


#: Modules that resolve an output directory through a name they imported, rather than through
#: the module. Patching `_ctx.practice_dir` would not reach a module that did
#: `from ._ctx import practice_dir` — it binds its own reference at import — so each importer
#: is redirected by name. Getting this wrong is not hypothetical: in the deployment, the first
#: version of this fixture wrote fixture figures into the repo's real `outputs/`.
_PRACTICE_DIR_IMPORTERS = ("close", "report", "spend")


@pytest.fixture
def seeded_store(store_conn):
    """One account and a few transactions — enough that every loop body runs once."""
    insert_account(store_conn, "acct-1", "Primary checking", "0001", 50_000.0)
    insert_txns(store_conn, [
        {"transaction_id": "t1", "date": "2026-06-05", "name": "SLACK T014CCH50J2",
         "merchant_name": "Slack", "amount": 1_200.00, "pfc_primary": "GENERAL_SERVICES"},
        {"transaction_id": "t2", "date": "2026-06-12", "name": "AWS EMEA BILLING",
         "merchant_name": "Amazon Web Services", "amount": 800.00,
         "pfc_primary": "GENERAL_SERVICES"},
        # A duplicate-shaped pair (same amount, same vendor, three days apart) so the
        # duplicate detector's inner loop runs rather than being skipped.
        {"transaction_id": "t3", "date": "2026-06-15", "name": "AWS EMEA BILLING",
         "merchant_name": "Amazon Web Services", "amount": 800.00,
         "pfc_primary": "GENERAL_SERVICES"},
        {"transaction_id": "t4", "date": "2026-06-20", "name": "WIRE IN ORIG:EXAMPLE CUSTOMER",
         "in_amt": 20_000.00, "pfc_primary": "INCOME"},
        {"transaction_id": "t5", "date": "2026-06-30", "name": "ONLINE TRANSFER TO SAVINGS",
         "amount": 5_000.00, "pfc_primary": "TRANSFER_OUT"},
    ])
    return store_conn


@pytest.fixture
def sandboxed(monkeypatch, tmp_path):
    """Every directory a command writes to, inside `tmp_path`.

    Without this a smoke run regenerates the project's real reports from fixture data — which
    looks like nothing at all until someone reads one.
    """
    monkeypatch.chdir(tmp_path)
    for module in _PRACTICE_DIR_IMPORTERS:
        monkeypatch.setattr(f"cf.{module}.practice_dir", lambda name: tmp_path, raising=True)
    return tmp_path


def test_the_sandbox_covers_every_module_that_writes(sandboxed):
    """Guards the fixture above. A new module resolving its own output directory would
    otherwise be caught only by noticing a real file had changed."""
    import ast
    import importlib
    from pathlib import Path

    import cf

    source_dir = Path(cf.__file__).resolve().parent
    importers = {
        path.stem
        for path in source_dir.glob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.ImportFrom)
        and any(alias.name == "practice_dir" for alias in node.names)
    }

    assert importers == set(_PRACTICE_DIR_IMPORTERS), (
        f"modules resolving an output directory have changed: {sorted(importers)}"
    )
    for module in _PRACTICE_DIR_IMPORTERS:
        assert importlib.import_module(f"cf.{module}").practice_dir("x") == sandboxed


@pytest.mark.parametrize("command", RUNNABLE)
def test_the_command_runs(command, seeded_store, sandboxed):
    """Runs it. Asserts only that it neither raises nor reports failure.

    Not a claim that the output is right — that belongs to the targeted suites. This is the
    check that the code path executes at all.
    """
    from cf import __main__ as cli

    try:
        exit_code = cli.main([command])
    except SystemExit as exc:                     # argparse's clean exits
        exit_code = exc.code

    assert exit_code in (0, None), f"`cf {command}` exited {exit_code}"
