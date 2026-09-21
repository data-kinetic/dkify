"""Catalog acceptance contracts and hash-bound, explicitly supplied evidence. [NOLOG]"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

import typer
import yaml

fidelity_app = typer.Typer(help="Inventory capability acceptance contracts and retained evidence.")
FACETS = {"inputs", "outputs", "side_effects", "recovery"}

# Group contracts state acceptance obligations, not a claim that they passed.
GROUPS = {
    "planning": {
        "commands": "dk-constitution dk-specify dk-clarify dk-plan dk-tasks dk-analyze dk-checklist dk-stage",
        "inputs": ["Current brief, principles, existing feature artifacts and explicit clarifications"],
        "outputs": ["Consistent feature artifacts and an explicit completed/blocked assessment"],
        "side_effects": ["Declared project planning files only; preserve user context and unrelated edits"],
        "recovery": ["Resume from successful phases; retain blocked state and original artifacts"]},
    "execution": {
        "commands": "dk-auto dk-conductor dk-implement dk-swarm dk-distribute",
        "inputs": ["Refined task sequence, dependency graph, selected executor, budgets and required gates"],
        "outputs": ["Structured results, gate/reviewer evidence and committed owned work or honest deferred/failure status"],
        "side_effects": ["Provider spend, owned file edits, isolated worktrees and scoped commits"],
        "recovery": ["Preserve preexisting work and deferred diffs; scoped rollback, resumable terminal outcomes and idempotent export"]},
    "routing-and-graph": {
        "commands": "dk-allocate dk-graph",
        "inputs": ["Task dependencies, explicit model pins, context estimates, policy and measured capability evidence"],
        "outputs": ["Deterministic task graph or auditable routing recommendation with rejected alternatives"],
        "side_effects": ["Only requested graph/assignment artifacts; previews make no provider calls or writes"],
        "recovery": ["Fail on cycles or invalid policy; retain explicit pins and do not treat unknown cost as zero"]},
    "coordination": {
        "commands": "dk-bind dk-business dk-mesh dk-plane dk-taskstoissues",
        "inputs": ["Repository/organization identity, bindings, credentials and authorized remote operation"],
        "outputs": ["Validated mappings and acknowledged remote records with durable identifiers"],
        "side_effects": ["Authorized remote mutations and local durable coordination state; no credential logging"],
        "recovery": ["Idempotent retries, queued/unconfirmed state and reconciliation after lost acknowledgements"]},
    "quality-and-operations": {
        "commands": "dk-debug dk-nudge dk-sweep dk-tag",
        "inputs": ["Declared checks, target environment, active principles and actual observations"],
        "outputs": ["Reproducible findings, check results and verified fixes when authorized"],
        "side_effects": ["Documented probes and authorized fixes/issue records; previews remain observational"],
        "recovery": ["Surface failed probes as unknown, retain reproduction evidence and stop on unmet gates"]},
    "scaffolding": {
        "inputs": ["Catalog, profile, agent/pack selection, manifests and current file bytes"],
        "outputs": ["Complete generated surfaces and deterministic per-file upgrade classifications"],
        "side_effects": ["Owned generated/merged files; seeded user data is preserved; proposals are read-only"],
        "recovery": ["Three-way ownership checks, backups, omitted-pack preservation and convergent re-runs"]},
    "agent-adapters": {
        "inputs": ["Canonical command body, alias, result contract and declared adapter capabilities"],
        "outputs": ["Correct rendering/argv and separately captured structured result plus final message"],
        "side_effects": ["Declared prewrites and subprocess/provider calls only during execution"],
        "recovery": ["Fail unsupported flags/capabilities; preserve partial results; report missing structured output"]},
    "domain-packs": {
        "inputs": ["Pack manifest, declared services/environment and user-owned domain records"],
        "outputs": ["All declared pack commands, templates, runtime outputs and validation results"],
        "side_effects": ["Pack-owned scaffold/runtime and explicitly authorized domain operations"],
        "recovery": ["Preserve user data and unavailable/omitted packs; isolate failed dependencies and surface upgrade conflicts"]},
    "installation": {
        "inputs": ["Certified baseline, immutable artifact digest, provenance and existing installation extras"],
        "outputs": ["Verified staged installation, promotion receipt or explicit deferred/failure result"],
        "side_effects": ["Isolated environments and atomic launcher promotion; scheduling requires explicit opt-in"],
        "recovery": ["Managed-run leases, retained working environments and rollback without deleting active targets"]},
    "voice": {
        "inputs": ["Explicit capture gesture, microphone and configured local/cloud transcription backend"],
        "outputs": ["Editable transcript in the existing prompt; no implicit submission"],
        "side_effects": ["Bounded microphone capture; cloud audio only by explicit configuration"],
        "recovery": ["Cancellation/error releases capture, preserves existing prompt and clears temporary audio"]},
}
RUNTIME = {
    "scaffold": "scaffolding", "upgrade": "scaffolding", "fleet": "coordination",
    "credentials": "coordination", "telemetry": "coordination", "deployment": "installation",
    "global-update": "installation", "scheduler": "installation", "routing": "routing-and-graph",
    "headless-execution": "agent-adapters", "direct-provider-execution": "execution",
    "sandbox-e2b": "execution", "sandbox-arc": "execution", "reviewer": "execution",
    "budget-accounting": "execution", "ledger-and-resume": "execution",
    "goose-voice-linux": "voice", "goose-voice-macos": "voice",
}


def _observation(name: str, evidence: dict, root: Path) -> dict:
    row = evidence.get(name, {})
    if not isinstance(row, dict) or set(row) - {"status", "evidence", "note"}:
        raise ValueError(f"invalid evidence object for {name}")
    status = row.get("status", "not_exercised")
    if not isinstance(status, str) or status not in {"verified", "failed", "not_exercised"}:
        raise ValueError(f"invalid evidence status for {name}")
    refs = row.get("evidence", [])
    if not isinstance(refs, list) or (status == "not_exercised" and refs) or (status != "not_exercised" and not refs):
        raise ValueError(f"{name} needs evidence consistent with its status")
    covered, failures, seen = set(), False, set()
    for ref in refs:
        required = {"path", "sha256", "observed_at", "kind", "outcome", "facets"}
        if not isinstance(ref, dict) or set(ref) != required:
            raise ValueError(f"{name} evidence requires {', '.join(sorted(required))}")
        if not isinstance(ref["kind"], str) or not isinstance(ref["outcome"], str) or ref["kind"] not in {"test", "live", "hardware", "review"} or ref["outcome"] not in {"passed", "failed"}:
            raise ValueError(f"{name} evidence kind/outcome is invalid")
        facets = ref["facets"]
        if not isinstance(facets, list) or not facets or any(not isinstance(f, str) for f in facets) or not set(facets) <= FACETS or len(facets) != len(set(facets)):
            raise ValueError(f"{name} evidence facets are invalid")
        rel, digest = ref["path"], ref["sha256"]
        if not isinstance(rel, str) or not rel or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError(f"{name} needs a retained path and SHA-256")
        path = (root / rel).resolve()
        if Path(rel).is_absolute() or not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"{name} evidence must be a retained file within the evidence root")
        if str(path) in seen or "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} evidence is duplicated or its content hash differs")
        seen.add(str(path))
        try:
            observed = datetime.fromisoformat(ref["observed_at"].replace("Z", "+00:00"))
            if observed.tzinfo is None or observed > datetime.now(timezone.utc) + timedelta(minutes=5):
                raise ValueError()
        except (ValueError, AttributeError, TypeError):
            raise ValueError(f"{name} evidence needs a timezone-aware, nonfuture observation time") from None
        if ref["outcome"] == "passed":
            covered.update(facets)
        else:
            failures = True
    if status == "verified" and (failures or covered != FACETS):
        raise ValueError(f"{name} verification must cover inputs, outputs, side effects and recovery without failures")
    if status == "failed" and not failures:
        raise ValueError(f"{name} failed status needs a failed observation")
    if "note" in row and not isinstance(row["note"], str):
        raise ValueError(f"{name} note must be text")
    return {"status": status, "evidence": refs, "covered_facets": sorted(covered), "note": row.get("note", "")}


def inventory(templates: Path, evidence: dict | None = None, *, evidence_root: Path | None = None) -> dict:
    from dkify.commands import load_catalog, PROFILES
    from dkify.agents import INTEGRATIONS
    templates = templates.resolve()
    root = (evidence_root or templates.parent).resolve()
    evidence = {} if evidence is None else evidence
    if not isinstance(evidence, dict) or any(not isinstance(key, str) for key in evidence):
        raise ValueError("acceptance evidence must be an object keyed by capability identifier")
    command_groups = {command: name for name, contract in GROUPS.items() for command in contract.get("commands", "").split()}
    catalog = load_catalog(templates)
    unknown = {c.name for c in catalog} - command_groups.keys()
    if unknown:
        raise ValueError(f"Commands need an acceptance group: {', '.join(sorted(unknown))}")
    keys = set()
    def observation(key):
        keys.add(key)
        return _observation(key, evidence, root)
    commands = [{"name": c.name, "group": command_groups[c.name], "profiles": list(c.profiles), "phase": c.stage,
                 "declared_reads": list(c.reads), "declared_writes": list(c.writes),
                 "contract": f"commands/{c.name}.md", "agent_renderings": sorted(INTEGRATIONS),
                 **observation(c.name)} for c in catalog]
    profiles = [{"name": name, "group": "scaffolding", "commands": [c.name for c in catalog if name in c.profiles],
                 **observation("profile:" + name)} for name in PROFILES]
    agents = [{"name": name, "group": "agent-adapters", "declared_capabilities": asdict(cls.capabilities),
               "commands": [c.name for c in catalog], **observation("agent:" + name)} for name, cls in sorted(INTEGRATIONS.items())]
    packs = []
    for path in sorted((templates / "packs").glob("*/pack.yaml")):
        try:
            data = yaml.safe_load(path.read_text())
        except yaml.YAMLError:
            raise ValueError(f"invalid pack YAML: {path.parent.name}") from None
        if not isinstance(data, dict) or not isinstance(data.get("commands", []), list):
            raise ValueError(f"invalid pack contract: {path.parent.name}")
        declared = []
        for command in data.get("commands", []):
            if not isinstance(command, dict) or not isinstance(command.get("name"), str):
                raise ValueError(f"invalid pack command: {path.parent.name}")
            declared.append({"name": command["name"], **observation("pack-command:" + path.parent.name + ":" + command["name"])})
        packs.append({"name": path.parent.name, "group": "domain-packs", "contract": f"packs/{path.parent.name}/pack.yaml",
                      "commands": declared, "requires": data.get("requires", {}), "runtime": data.get("runtime", {}),
                      **observation("pack:" + path.parent.name)})
    renderings = [{"command": c.name, "agent": agent, "group": "agent-adapters",
                   **observation(f"rendering:{agent}:{c.name}")} for c in catalog for agent in sorted(INTEGRATIONS)]
    runtime = [{"name": name, "group": group, **observation(name)} for name, group in RUNTIME.items()]
    if set(evidence) - keys:
        raise ValueError(f"Unknown acceptance evidence keys: {', '.join(sorted(set(evidence) - keys))}")
    groups = [{"name": name, **{key: value for key, value in contract.items() if key != "commands"}} for name, contract in GROUPS.items()]
    observations = commands + profiles + agents + packs + runtime + renderings + [c for p in packs for c in p["commands"]]
    return {"schema": "dk.fidelity.v1", "groups": groups, "commands": commands, "profiles": profiles,
            "agents": agents, "packs": packs, "runtime": runtime, "renderings": renderings,
            "counts": {status: sum(o["status"] == status for o in observations) for status in ("verified", "failed", "not_exercised")},
            "note": "Statuses describe supplied hash-verified evidence only. Group contracts are acceptance obligations, not executed results; declarations are not live certification."}


@fidelity_app.command("report")
def report(evidence: Path | None = typer.Option(None, "--evidence")):
    """Evidence paths resolve relative to the supplied evidence JSON file."""
    from dkify.scaffold.init import _find_templates_dir
    try:
        data = json.loads(evidence.read_text()) if evidence else {}
        typer.echo(json.dumps(inventory(_find_templates_dir(), data, evidence_root=evidence.resolve().parent if evidence else None), indent=2))
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
