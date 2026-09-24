"""The evidence boundary between intent and executable tasks. [TESTE] [NOLOG]

Certificates live in the authoritative run store; artifacts are hashed inputs. A
legacy feature needs an explicit adoption, never a tasks-only compatibility bypass.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Callable

from dkify.graph.fingerprint import FINGERPRINT, certificate_fingerprint, legacy_certificate_digest
from dkify.ledger import Ledger, Run, make_run_id, utc_now

PHASES = ("dk-specify", "dk-clarify", "dk-plan", "dk-tasks")
SCHEMA = "dk.refinement.v1"
#: How many tasks.md revisions a legacy certificate is searched for (`_legacy_rescued`).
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


def _legacy_rescued(root: Path, rel: str, stored: str, current: str) -> bool:
    """A legacy certificate survives edits the v1 fingerprint ignores — proven, not assumed.

    Certificates written before `dk.tasks-fingerprint.v1` normalised only checkboxes, so a
    marker, a `[needs:]` edit or a `/dk-stage defer` voided them (DK-OS item 18). The
    certified text is recoverable when it was committed: find the revision whose legacy
    digest IS the stored one, then accept iff its v1 fingerprint equals today's.
    Uncommitted certified text cannot be recovered, and stays stale. Read-only: nothing is
    written to the ledger, so the next check repeats the (bounded) search.
    """
    try:
        log = subprocess.run(
            ["git", "log", f"-n{LEGACY_HISTORY_LIMIT}", "--format=%H", "--", rel],
            cwd=root, capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    want = certificate_fingerprint(current)
    for revision in log.stdout.split():
        shown = subprocess.run(["git", "show", f"{revision}:{rel}"], cwd=root, capture_output=True)
        if shown.returncode:
            continue
        # `read_text()` translated newlines when the legacy digest was taken; git does not.
        text = shown.stdout.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
        if legacy_certificate_digest(text) == stored:
            return certificate_fingerprint(text) == want
    return False


def _certificate_holds(
    root: Path, feature: str, certificate: dict, read: Reader | None = None
) -> tuple[bool, list[str]]:
    """`(holds, changed artifact paths)` for one certificate against the artifacts now."""
    scheme = certificate.get("fingerprint")
    if scheme not in (None, FINGERPRINT):
        return False, [f"certificate fingerprint {scheme!r} (written by a newer dkify)"]
    stored = certificate.get("artifacts") or {}
    current = artifact_evidence(
        root, feature, certificate.get("clarify_evidence"), scheme=scheme, read=read
    )
    if stored == current:
        return True, []
    changed = sorted(k for k in set(stored) | set(current) if stored.get(k) != current.get(k))
    if scheme is None and len(changed) == 1 and changed[0].endswith("/tasks.md") and changed[0] in stored:
        rel = changed[0]
        if _legacy_rescued(root, rel, stored[rel], (read or _read)(root / rel)):
            return True, []
    return False, changed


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
        holds, changed = _certificate_holds(root, feature, certificate, read)
        if holds:
            return certificate
        break  # never resurrect an older certificate after a more recent adoption changed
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
