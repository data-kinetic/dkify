"""The run ledger — one durable record per invocation, for every part of the harness.

Before v1.0 the only typed execution record in the system belonged to the distributor,
which was off by default and used by nothing else. Everything else improvised:

  * `dk-auto` kept its audit trail IN MEMORY and wrote it at the very last step, so a
    session that died mid-run lost the whole thing and had no way to resume.
  * `dk-implement` tracked per-task state as `[ ]` -> `[x]` in markdown, with the
    `T0XX:` commit-message prefix as the only machine-recoverable record — a convention
    the shipped tasks template does not enforce, and which live spec 002 already breaks
    by using `T1..T39`.
  * `dk-swarm` IPC'd by grepping `SWARM_RESULT:` out of `/tmp/swarm-<name>.log`, then
    fell back to mining `git log`.

The distributor's format was already right: atomic tmp+`os.replace`, append-with-flush
JSONL, `[NOLOG]` redaction, globally unique ids, and `superseded_by` linking retry
chains. So this is that format lifted into core rather than a third one invented — with
one addition that makes it a tree instead of a flat directory.

`parent_run_id` IS THE ADDITION. One `dk-auto` run parents five phase runs; one
`dk-swarm` run parents N workers, each parenting task runs. That is what makes resume
possible (a phase boundary is a process boundary with a record on both sides), what lets
`dk-swarm` stop parsing logs, and what the hosted telemetry projection walks.
"""

from dkify.ledger.schema import (
    SCHEMA,
    Outcome,
    Run,
    RunKind,
    TokenUsage,
    make_run_id,
    utc_now,
)
from dkify.ledger.store import Ledger, redact

__all__ = [
    "SCHEMA",
    "Ledger",
    "Outcome",
    "Run",
    "RunKind",
    "TokenUsage",
    "make_run_id",
    "redact",
    "utc_now",
]
