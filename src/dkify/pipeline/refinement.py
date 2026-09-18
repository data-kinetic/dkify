"""The evidence boundary between intent and executable tasks. [TESTE] [NOLOG]

Certificates live in the authoritative run store; artifacts are hashed inputs. A
legacy feature needs an explicit adoption, never a tasks-only compatibility bypass.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from dkify.ledger import Ledger, Run, make_run_id, utc_now

PHASES = ("dk-specify", "dk-clarify", "dk-plan", "dk-tasks")
SCHEMA = "dk.refinement.v1"


class RefinementRequired(RuntimeError):
    """Task dispatch is forbidden until the feature has verified refinement evidence."""


def feature_dir(root: Path, feature: str) -> Path:
    base = (Path(root) / ".dk/specs").resolve()
    path = (base / feature).resolve()
    if path.parent != base or not feature or feature in (".", ".."):
        raise RefinementRequired("Feature must name one directory under .dk/specs")
    return path


def artifact_evidence(
    root: Path, feature: str, clarify_evidence: str | None = None
) -> dict[str, str]:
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
        text = path.read_text()
        if path.name == "tasks.md":
            # Execution checkboxes change as work lands; task content is the certificate input.
            text = re.sub(
                r"(^-\s+\[)[ xX](\]\s+T\d+\b)", r"\1 \2", text, flags=re.MULTILINE
            )
        result[path.relative_to(Path(root).resolve()).as_posix()] = hashlib.sha256(
            text.encode()
        ).hexdigest()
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
        successful = []
        for row in rows:
            if (
                row.get("command") in PHASES
                and row.get("outcome") == "done"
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
                    "mode": "adopt" if adopted else "pipeline",
                    "artifacts": evidence,
                    "clarify_evidence": clarify_evidence,
                    "phases": list(PHASES),
                },
            },
        )
    )
    return rid


def require_refinement(
    root: Path, feature: str, *, evidence_root: Path | None = None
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
        if certificate.get("artifacts") == artifact_evidence(
            root, feature, certificate.get("clarify_evidence")
        ):
            return certificate
        break  # never resurrect an older certificate after a more recent adoption changed
    raise RefinementRequired(
        "Refinement evidence is missing or stale. Run specify → clarify → plan → tasks; "
        f"for reviewed legacy artifacts run `dkify graph adopt --feature {feature}` "
        "(with --clarify-evidence when clarification is recorded separately)."
    )
