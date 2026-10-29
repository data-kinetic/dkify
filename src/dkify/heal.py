"""`dkify heal <run_id>`: validate a repair of a failed attempt before anything lands (FR-030). dkify never writes
the fix: the agent's `--patch`, or a recipe matching the failure's signature (BUILTIN_RECIPES, then `ops_dir/
heal-recipes.json` {"recipes": [{signature, patch, summary?}]}), is applied to the attempt rebuilt from its ref in
`.dk/runs/<run>/heal-wt`, and `task begin` + the FULL `task verify` run there. Only green writes heal.json
(dk.heal.patch.v1) and keeps refs/dkify/heals/<run>; only `--apply` lands it. Red writes nothing."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from dkify import __version__, config, emit, ledger, paths, proc, report, runlog, swarm, taskrun

BUILTIN_RECIPES: tuple[dict, ...] = ()  # none ship yet: a fix is project-specific until DK-OS learns one
CATEGORIES = ((r"^tag:", "tag_violation"), (r"lint|ruff|eslint|clippy|vet|fmt", "lint_failure"),
              (r"mypy|pyright|tsc|typecheck", "typecheck_failure"), (r"test|jest|spec", "test_failure"),
              (r"harness", "harness_failure"))
HealError = swarm.SwarmError  # a precondition failed: exit 2 with the message, which names the remedy


def category(gate: str) -> str:
    return next((c for pattern, c in CATEGORIES if re.search(pattern, gate)), "dkify_incident")


def scrub(text: str) -> str:
    """The contract's redaction: the shared secret patterns, then absolute and `~` paths."""
    from dkify import validate

    return re.sub(r"(?<![\w.])(?:~(?=/)|/(?!dev/null)(?=[\w.-]))[\w./-]*", "<path>", validate.redact(text))


def gate_name(name: object) -> str:
    return re.sub(r"[^A-Za-z0-9:._-]", "-", str(name or "gate")).lstrip(":._-")[:64] or "gate"


def summary_of(patch: str) -> str | None:
    """The first line of the patch's description (the text before its first diff header), if it has one."""
    head = re.split(r"^(?:diff --git|--- |Index: )", patch, maxsplit=1, flags=re.M)[0].splitlines()
    line = next((l.strip() for l in head if l.strip() and not l.startswith(("From ", "Date:", "From:"))), "")
    return re.sub(r"^(Subject:\s*)?(\[PATCH[^\]]*\]\s*)?", "", line) or None


def recipe(project: Path, sig: str) -> dict | None:
    found = list(BUILTIN_RECIPES)
    found += (paths.json_doc(config.ops_dir(project) / "heal-recipes.json") or {}).get("recipes") or []  # optional: dkify-ops writes it
    return next((r for r in found if isinstance(r, dict) and r.get("signature") == sig
                 and isinstance(r.get("patch"), str)), None)


def _dk(wt: Path, env: dict, *argv: str) -> tuple[int, dict]:
    """`dkify --json <argv>` in the heal worktree: its exit and its last result (or error) line."""
    code, out, _, _ = proc.run([sys.executable, "-m", "dkify", "--json", *argv], cwd=wt, env=env)
    for line in reversed(out.decode(errors="replace").splitlines()):
        try:
            doc = json.loads(line)
        except ValueError:
            continue
        if isinstance(doc, dict) and doc.get("event") in ("result", "error"):
            return code, doc
    return code, {}


def heal(project: Path, run_id: str, patch_file: str | None, apply: bool, keep: bool) -> int:
    bundle = runlog.runs_dir(project) / run_id
    if not re.fullmatch(r"[\w.-]+", run_id) or not bundle.is_dir():
        raise HealError(f"no run bundle at .dk/runs/{run_id} (not a run id, or `dkify report prune` removed it)")
    line = next((a for a in reversed(runlog.attempts(project)) if a.get("run_id") == run_id), {})
    ref = line.get("attempt_ref")
    if line.get("outcome") != "gate_failed" or not ref:
        raise HealError(f"run {run_id} is {line.get('outcome') or 'no recorded attempt'}"
                        + ("" if ref else " with no attempt ref") + "; heal rebuilds a gate_failed attempt from its ref")
    got = swarm.git(project, "rev-parse", "-q", "--verify", f"{ref}^", check=False)
    if got.returncode:
        raise HealError(f"{ref} is gone (`dkify report prune` removes old attempt refs); nothing to rebuild")
    pre, task, feature = got.stdout.strip(), line["task"], line["feature"]
    draft = report.issue_draft(project, run_id)
    sig, gate = draft["signature"], gate_name(draft["gate"])
    if patch_file:
        patch = Path(patch_file).read_text(encoding="utf-8")
        summary = summary_of(patch) or f"Applied the agent's patch for the failed {gate} gate."
    elif found := recipe(project, sig):
        patch, summary = found["patch"], str(found.get("summary") or f"Applied recipe {sig}.")
    else:
        raise HealError(f"no recipe for {sig} ({gate} failed): write a fix against {ref} and pass it with --patch FILE")
    if apply and swarm.git(project, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise HealError("--apply needs a clean checkout: commit or stash the changes first")
    cfg = config.load(project)[0]
    commands, timeout = swarm.setup_commands(cfg)
    wt = bundle / "heal-wt"
    env = {k: v for k, v in os.environ.items() if k not in ("DKIFY_SWARM_RUN", "DKIFY_WAVE")}  # the FULL gates
    swarm.git(project, "worktree", "remove", "--force", str(wt), check=False)  # an earlier heal's
    swarm.git(project, "worktree", "add", "-q", "--detach", str(wt), pre)
    emit.event("heal.start", f"heal {run_id}: {task} at {pre[:12]} in {wt.relative_to(project)}", run_id=run_id,
               task=task, signature=sig, gate=gate, source="patch" if patch_file else "recipe")
    try:
        if commands and (why := swarm.run_setup(wt, commands, timeout, env, bundle / "heal-setup.log")):
            raise HealError(f"[execution] worktree_setup failed in the heal worktree: {why}")
        code, out = _dk(wt, env, "task", "begin", task, "--feature", feature)
        if code:
            raise HealError(f"`task begin {task}` in the heal worktree: {out.get('message') or f'exit {code}'}")
        swarm.git(wt, "restore", f"--source={ref}", "--worktree", "--", ".")  # the attempt, deletions included
        applied = swarm.git(wt, "apply", "--whitespace=nowarn", "-", input=patch, check=False)
        started = time.monotonic()
        code, out = (1, {"reason": "the repair does not apply to the attempt: " + applied.stderr.strip()[:300]}) \
            if applied.returncode else _dk(wt, env, "task", "verify", task, "--feature", feature)
        if code or out.get("outcome") != "done":
            log = f" — see {wt / out['log']}" if keep and out.get("log") else " (--keep keeps the worktree and its logs)"
            emit.result({"run_id": run_id, "task": task, "outcome": "red", "reason": out.get("reason") or out.get(
                "message"), "log": out.get("log"), "heal_json": None},
                f"red: the repair did not pass ({out.get('reason') or out.get('message') or f'exit {code}'}){log}.\n"
                f"Nothing was written and your checkout is untouched. next: fix the patch, `dkify heal {run_id} --patch FILE`")
            return 1
        commit, heal_run = out["commit"], out["run_id"]
        feature_dir = wt / ".dk" / "specs" / feature
        tasks_md = feature_dir / "tasks.md"
        # #936: the verify wrote the tick file; heal is the host that folds it into the ledger row
        if tasks_md.is_file() and ledger.fold(feature_dir, tasks_md, [task]):
            attrib_h, env_h = swarm._attribution(project, cfg)
            swarm.git(wt, "add", "--", f".dk/specs/{feature}/tasks.md")
            swarm.git(wt, "commit", "-q", "-F", "-", env=env_h,
                      input=swarm._message(f"heal: tick {task}", heal_run, attrib_h))
            commit = swarm.git(wt, "rev-parse", "HEAD").stdout.strip()
        gates = json.loads(taskrun.marker(wt, task, "reported").read_text()).get("gates") or []
        doc = {"schema": "dk.heal.patch.v1", "run_id": heal_run, "healed_from_run_id": run_id, "task": task,
               "signature": sig, "category": category(gate), "failed_gate": gate,
               "normalised_error": scrub(draft["error"]).strip()[:1000] or f"{gate} failed",
               "remediation_summary": scrub(" ".join(summary.split()))[:500],
               "validation_proof": {"exit_code": 0, "gates_passed": [gate_name(g.get("name")) for g in gates
                                                                     if g.get("passed")],
                                    "duration_ms": int((time.monotonic() - started) * 1000),
                                    "dkify_version": __version__}}
        if len(redacted := scrub(patch)) <= 65536:
            doc["redacted_patch"] = redacted
        heal_ref = f"refs/dkify/heals/{run_id}"
        swarm.git(project, "update-ref", heal_ref, commit)
        runlog.write_json(bundle / "heal.json", doc)
        emit.event("heal.verified", f"  green: {task} passes every gate; commit {commit[:12]} kept at {heal_ref}",
                   run_id=run_id, heal_run_id=heal_run, commit=commit, gates=doc["validation_proof"]["gates_passed"])
    finally:
        if not keep:
            swarm.git(project, "worktree", "remove", "--force", str(wt), check=False)
            swarm.git(project, "worktree", "prune", check=False)
    landed = land(project, task, pre, commit) if apply else None
    payload = {"run_id": run_id, "task": task, "outcome": "healed", "commit": commit, "ref": heal_ref,
               "heal_json": f".dk/runs/{run_id}/heal.json", "applied": bool(landed), "head": landed}
    if apply and not landed:
        emit.result(payload, f"healed, but {commit[:12]} does not apply on the current branch; nothing changed. "
                    f"next: `git cherry-pick {heal_ref}` and resolve it yourself")
        return 1
    emit.result(payload, f"healed: {task} green with the repair; recorded .dk/runs/{run_id}/heal.json. " + (
        f"Landed as {landed[:12]}; {task} is closed." if landed else
        f"Commit {commit[:12]} is kept at {heal_ref}. next: `dkify heal {run_id} --apply` lands it (verifying again)"))
    return 0


def land(project: Path, task: str, pre: str, commit: str) -> str | None:
    """Fast-forward (HEAD still at pre_sha) or cherry-pick the heal commit; on success close the task's open
    attempt (the one a red verify reopened) and return the new HEAD. A conflict is aborted: None."""
    at_pre = swarm.git(project, "rev-parse", "HEAD").stdout.strip() == pre
    how = ("merge", "--ff-only", "-q", commit) if at_pre else ("cherry-pick", commit)
    if swarm.git(project, *how, check=False).returncode:
        if not at_pre:
            swarm.git(project, "cherry-pick", "--abort", check=False)
        return None
    (taskrun.current_dir(project) / f"{task}.json").unlink(missing_ok=True)
    head = swarm.git(project, "rev-parse", "HEAD").stdout.strip()
    emit.event("heal.applied", f"  landed {commit[:12]} as {head[:12]}; {task} closed", task=task, commit=head)
    return head


def cmd_heal(args: argparse.Namespace) -> int:
    project = paths.find_project()
    try:
        if project is None:
            raise HealError(paths.no_project())
        return heal(project, args.run_id, args.patch, args.apply, args.keep)
    except (HealError, OSError) as exc:
        emit.event("error", str(exc), log=False)
        return 2


def register(sub) -> None:
    text = ("validate a repair of a failed attempt in an isolated worktree with the full `task verify`; "
            "only green writes .dk/runs/<run_id>/heal.json, and only --apply lands the commit")
    p = sub.add_parser("heal", help=text, description=text)
    p.add_argument("run_id", help="the failed attempt's run id (its `run_id` in .dk/runs/tasks.jsonl)")
    p.add_argument("--patch", metavar="FILE", help="the agent's repair: a unified diff against the attempt's tree "
                   "(default: a recipe matching the failure's signature)")
    p.add_argument("--apply", action="store_true", help="when green, land the verified commit on the current branch "
                   "and close the task's open attempt")
    p.add_argument("--keep", action="store_true", help="keep the heal worktree (and its gate logs) at "
                   ".dk/runs/<run_id>/heal-wt")
    p.set_defaults(fn=cmd_heal)
