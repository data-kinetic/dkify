"""The evidence boundary between intent and executable tasks. [TESTE] [NOLOG]

Certificates live in the authoritative run store; artifacts are hashed inputs. A
legacy feature needs an explicit adoption, never a tasks-only compatibility bypass.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import subprocess
from pathlib import Path
from typing import Callable

from dkify.graph.fingerprint import FINGERPRINT, certificate_fingerprint, legacy_certificate_digest
from dkify.ledger import Ledger, Run, make_run_id, utc_now

PHASES = ("dk-specify", "dk-clarify", "dk-plan", "dk-tasks")
SCHEMA = "dk.refinement.v1"
#: How many CONTENT revisions of tasks.md (v1 fingerprint differs from today's) a legacy
#: certificate is searched through; tick-only revisions are free (`_legacy_rescued`).
LEGACY_HISTORY_LIMIT = 50

Reader = Callable[[Path], str]


class RefinementRequired(RuntimeError):
    """Task dispatch is forbidden until the feature has verified refinement evidence."""


def _read(path: Path) -> str:
    return path.read_text()


def _tasks_digest(text: str, scheme: str | None) -> str:
    if scheme == FINGERPRINT:
        return certificate_fingerprint(text)
    if scheme is None:
        return legacy_certificate_digest(text)
    raise RefinementRequired(
        f"Certificate fingerprint {scheme!r} was written by a newer dkify; upgrade dkify"
    )


def feature_dir(root: Path, feature: str) -> Path:
    base = (Path(root) / ".dk/specs").resolve()
    path = (base / feature).resolve()
    if path.parent != base or not feature or feature in (".", ".."):
        raise RefinementRequired("Feature must name one directory under .dk/specs")
    return path


def artifact_evidence(
    root: Path,
    feature: str,
    clarify_evidence: str | None = None,
    *,
    scheme: str | None = FINGERPRINT,
    read: Reader | None = None,
) -> dict[str, str]:
    """Digest per certified artifact. `scheme=None` is the pre-`FINGERPRINT` legacy digest.

    `read` supplies the bytes that are hashed (default: the working tree); the existence
    and Clarifications checks always look at disk.
    """
    read = read or _read
    directory = feature_dir(root, feature)
    files = [directory / name for name in ("spec.md", "plan.md", "tasks.md")]
    if clarify_evidence:
        clarification = (Path(root) / clarify_evidence).resolve()
        if not clarification.is_relative_to(directory):
            raise RefinementRequired(
                "Clarification evidence must be inside this feature directory"
            )
    else:
        clarification = directory / "spec.md"
    if clarification not in files:
        files.append(clarification)
    missing = [p.name for p in files if not p.is_file() or not p.read_text().strip()]
    if missing:
        raise RefinementRequired("Missing refinement artifacts: " + ", ".join(missing))
    if not clarify_evidence and not re.search(
        r"^#{1,6}\s+Clarifications\b",
        clarification.read_text(),
        re.MULTILINE | re.IGNORECASE,
    ):
        raise RefinementRequired(
            "Missing explicit clarification evidence: add a Clarifications section or pass --clarify-evidence"
        )
    from dkify.graph.build import task_rows
    if not task_rows((directory / "tasks.md").read_text()):
        raise RefinementRequired("tasks.md contains no canonical task rows")
    result = {}
    for path in files:
        text = read(path)
        rel = path.relative_to(Path(root).resolve()).as_posix()
        if path.name == "tasks.md":
            # Checkboxes, /dk-stage glyphs and routing markers change as tools work on the
            # file; task content is the certificate input (dkify.graph.fingerprint).
            result[rel] = _tasks_digest(text, scheme)
        else:
            result[rel] = hashlib.sha256(text.encode()).hexdigest()
    return result


def certify_refinement(
    root: Path,
    feature: str,
    *,
    clarify_evidence: str | None = None,
    parent_run_id: str | None = None,
    adopted: bool = False,
) -> str:
    """Record explicit adoption, or prove all four successful phases of one pipeline."""
    root = Path(root).resolve()
    ledger = Ledger(root)
    evidence = artifact_evidence(root, feature, clarify_evidence)
    if not adopted:
        if not parent_run_id:
            raise RefinementRequired(
                "Refinement certificate requires a parent pipeline run"
            )
        rows = [r for r in ledger.index() if r.get("parent_run_id") == parent_run_id]
        # A boundary a later phase explicitly CLOSED is not an open failure. `dk-specify`
        # routinely reports `blocked` while writing a perfectly good spec.md, and on resume the
        # `feature_absent` guard skips it without writing a new row (auto.py records
        # `PhaseOutcome(phase, None, "skipped", ...)` — the None means no ledger row). So its
        # only row under this parent stays `blocked` forever and certification could never pass:
        # the documented resume workflow was structurally uncertifiable, failing with "no
        # ordered successful ... evidence" while naming artifacts sitting on disk.
        #
        # Counting such a phase demands the SAME explicit evidence `clarification.unresolved()`
        # requires to clear a boundary — a later run recording questions_resolved > 0 with this
        # run_id in payload.resolved_blockers. An unclosed boundary still fails certification.
        resolved: set[str] = set()
        for row in rows:
            payload = ((ledger.load(row["run_id"]) or row).get("result") or {}).get("payload") or {}
            if (
                isinstance(payload.get("resolved_blockers"), list)
                and type(payload.get("questions_resolved")) is int
                and payload["questions_resolved"] > 0
            ):
                resolved.update(str(r) for r in payload["resolved_blockers"])
        successful = []
        for row in rows:
            if (
                row.get("command") in PHASES
                # `done_with_findings` IS a successful phase — `auto.py` commits its
                # artifacts, closes its boundary, and rolls it into a successful parent
                # (see its `outcome=` computation). Counting only `done` here meant one
                # phase reporting findings made the whole pipeline fail certification at
                # dk-tasks with "no ordered successful specify -> clarify -> plan -> tasks
                # evidence" — a blocked run whose message names artifacts that all exist.
                and (
                    row.get("outcome") in ("done", "done_with_findings")
                    or (row.get("outcome") == "blocked" and str(row.get("run_id")) in resolved)
                )
                and row["command"] not in successful
            ):
                successful.append(row["command"])
        if successful != list(PHASES):
            raise RefinementRequired(
                "Pipeline has no ordered successful specify → clarify → plan → tasks evidence"
            )
    rid = make_run_id(
        "dk-refinement-adopt" if adopted else "dk-refinement-certify", "dkify"
    )
    ledger.save(
        Run(
            run_id=rid,
            command="dk-refinement-adopt" if adopted else "dk-refinement-certify",
            kind="phase",
            feature=feature,
            parent_run_id=parent_run_id,
            started_at=utc_now(),
            ended_at=utc_now(),
            outcome="done",
            result={
                "refinement": {
                    "schema": SCHEMA,
                    "fingerprint": FINGERPRINT,
                    "mode": "adopt" if adopted else "pipeline",
                    "artifacts": evidence,
                    "clarify_evidence": clarify_evidence,
                    "phases": list(PHASES),
                },
            },
        )
    )
    return rid


#: `(root, rel, stored legacy digest) -> v1 fingerprint of the certified revision`. Sound
#: for the process lifetime: the legacy digest fixes the certified text up to checkboxes,
#: and the fingerprint ignores checkboxes. Never persisted (D7: no ledger writes).
_LEGACY_MEMO: dict[tuple[str, str, str], str] = {}

#: `_certificate_holds` reasons.
CONTENT, LEGACY_UNPROVEN, NEWER = "content", "legacy-unproven", "newer"


def _history_blobs(root: Path, rel: str):
    """Yield tasks.md at each revision that touched it, newest first, newline-normalised.

    One `git log` and one `git cat-file --batch` process, whatever the history length.
    Yields nothing when there is no git, the path is untracked, or history is truncated.
    """
    try:
        prefix = subprocess.run(
            ["git", "rev-parse", "--show-prefix"], cwd=root, capture_output=True, text=True, check=True
        ).stdout.strip()
        log = subprocess.run(
            ["git", "log", "--format=%H", "--", rel], cwd=root, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return
    revisions = log.stdout.split()
    if not revisions:
        return
    try:
        batch = subprocess.Popen(
            ["git", "cat-file", "--batch"], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
    except OSError:
        return
    try:
        for revision in revisions:
            # A child that dies mid-walk (killed, OOM, a broken repository) surfaces as a
            # BrokenPipeError on write or a short read. Either way the certified text was
            # not found — `_legacy_rescued` returns None — and nothing raises out of
            # `require_refinement`.
            try:
                batch.stdin.write(f"{revision}:{prefix}{rel}\n".encode())
                batch.stdin.flush()
                header = batch.stdout.readline().split()
            except (OSError, ValueError):
                return
            if len(header) != 3:  # "<spec> missing" (or a dead process)
                if not header:
                    return
                continue
            try:
                size = int(header[2])
                body = batch.stdout.read(size + 1)[:-1]
            except (OSError, ValueError):
                return
            if len(body) != size:  # truncated: the child died mid-object
                return
            # `read_text()` translated newlines when the legacy digest was taken; git does not.
            yield body.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    finally:
        # Each step independently: closing a pipe to a dead child raises BrokenPipeError,
        # and one failed step must neither skip the rest nor replace the real outcome.
        for step in (batch.stdin.close, batch.kill, batch.wait):
            with contextlib.suppress(Exception):
                step()


def _legacy_rescued(root: Path, rel: str, stored: str, current: str) -> bool | None:
    """A legacy certificate survives edits the v1 fingerprint ignores — proven, not assumed.

    Certificates written before `dk.tasks-fingerprint.v1` normalised only checkboxes, so a
    marker, a `[needs:]` edit or a `/dk-stage defer` voided them (DK-OS item 18). The
    certified text is recoverable when it was committed: find the revision whose legacy
    digest IS the stored one; it holds iff that revision's v1 fingerprint equals today's.

    Returns True (proven), False (found, and the content differs) or None (not found:
    never committed, beyond the budget, a shallow clone, or no git). Only revisions whose
    v1 fingerprint differs from today's count toward `LEGACY_HISTORY_LIMIT` — the tick
    `implement_task` commits per task is free, so a long run cannot age a certificate out.
    Read-only: the proof is memoised per process, never written to the ledger.
    """
    want = certificate_fingerprint(current)
    key = (str(Path(root).resolve()), rel, stored)
    if key in _LEGACY_MEMO:
        return _LEGACY_MEMO[key] == want
    budget = LEGACY_HISTORY_LIMIT
    for text in _history_blobs(root, rel):
        fingerprint = certificate_fingerprint(text)
        if fingerprint != want:
            if budget == 0:
                break
            budget -= 1
        if legacy_certificate_digest(text) == stored:
            _LEGACY_MEMO[key] = fingerprint
            return fingerprint == want
    return None


def _certificate_holds(
    root: Path, feature: str, certificate: dict, read: Reader | None = None
) -> tuple[bool, list[str], str | None]:
    """`(holds, changed artifact paths, reason)` for one certificate against the artifacts now.

    `reason` is CONTENT (an artifact's content changed), LEGACY_UNPROVEN (an unstamped
    certificate whose tasks.md differs and whose certified text cannot be found) or NEWER
    (a fingerprint this dkify does not know).
    """
    scheme = certificate.get("fingerprint")
    if scheme not in (None, FINGERPRINT):
        return False, [], NEWER
    stored = certificate.get("artifacts") or {}
    current = artifact_evidence(
        root, feature, certificate.get("clarify_evidence"), scheme=scheme, read=read
    )
    if stored == current:
        return True, [], None
    changed = sorted(k for k in set(stored) | set(current) if stored.get(k) != current.get(k))
    if scheme is None and len(changed) == 1 and changed[0].endswith("/tasks.md") and changed[0] in stored:
        rel = changed[0]
        rescued = _legacy_rescued(root, rel, stored[rel], (read or _read)(root / rel))
        if rescued:
            return True, [], None
        if rescued is None:
            return False, changed, LEGACY_UNPROVEN
    return False, changed, CONTENT


def require_refinement(
    root: Path,
    feature: str,
    *,
    evidence_root: Path | None = None,
    read: Reader | None = None,
) -> dict:
    """Fail before spending; worktree artifacts must match their source's certificate."""
    root = Path(root).resolve()
    # Check the essentials even when no prior certificate exists, for useful diagnostics.
    directory = feature_dir(root, feature)
    missing = [
        name
        for name in ("spec.md", "plan.md", "tasks.md")
        if not (directory / name).is_file()
    ]
    if missing:
        raise RefinementRequired(
            "Refinement required before task execution; missing " + ", ".join(missing)
        )
    ledger = Ledger(evidence_root or root)
    changed: list[str] = []
    reason: str | None = None
    newer: str | None = None
    for row in reversed(ledger.index()):
        if row.get("feature") != feature or row.get("command") not in (
            "dk-refinement-adopt", "dk-refinement-certify",
            "dk.refinement.adopt", "dk.refinement.certify",
        ):
            continue
        record = ledger.load(row["run_id"]) or {}
        certificate = (record.get("result") or {}).get("refinement") or {}
        if certificate.get("schema") != SCHEMA or record.get("outcome") != "done":
            continue
        holds, changed, reason = _certificate_holds(root, feature, certificate, read)
        if holds:
            return certificate
        newer = certificate.get("fingerprint")
        break  # never resurrect an older certificate after a more recent adoption changed
    recertify = (f"re-certify with `dkify graph adopt --feature {feature}` "
                 "(or let `dkify auto` re-certify)")
    if reason == NEWER:
        raise RefinementRequired(
            f"Refinement certificate is unusable: this certificate was written by a newer "
            f"dkify (fingerprint {newer!r}); upgrade dkify."
        )
    if reason == LEGACY_UNPROVEN:
        raise RefinementRequired(
            f"Refinement evidence is stale ({', '.join(changed)}): this certificate predates "
            f"{FINGERPRINT} and the certified tasks.md wasn't found in its last "
            f"{LEGACY_HISTORY_LIMIT} content revisions (never committed, shallow clone, or "
            f"no git), so marker edits can't be told from content changes; {recertify}."
        )
    where = ""
    if changed:
        # Name the file: checkboxes, /dk-stage deferrals and routing markers never void a
        # certificate, so what changed is content (e.g. a standalone `/dk-analyze --fix`;
        # inside `dkify auto` the final certification phase re-certifies it).
        where = (f" ({', '.join(changed)} changed since certification). Checkboxes, "
                 "/dk-stage deferrals and routing markers ([model:], [kind:], [needs:]) "
                 "never void a certificate, so this is a content change that must be "
                 "re-certified")
    raise RefinementRequired(
        f"Refinement evidence is missing or stale{where}. Run specify → clarify → plan → tasks "
        f"(`dkify auto` re-certifies at its final phase); for reviewed artifacts run "
        f"`dkify graph adopt --feature {feature}` "
        "(with --clarify-evidence when clarification is recorded separately)."
    )
