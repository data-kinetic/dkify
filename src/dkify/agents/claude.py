"""Claude Code integration — generates SKILL.md files in .claude/skills/."""

import copy
import json
import stat
from pathlib import Path

import yaml

from dkify.config import read_config

from dkify.agents.runtime import ArgvSpec, Capabilities, Envelope, InvocationSpec, Tier
from typing import ClassVar

from dkify.agents.base import command_body, AgentIntegration
from dkify.runtime.compaction import events_path, settings_fragment

MESH_SESSION_START_HOOK = {
    "matcher": ".*",
    "hooks": [
        {
            "type": "command",
            "command": "bash .dk/scripts/bash/mesh-status-brief.sh",
        }
    ],
}

DISTRIBUTOR_SESSION_START_HOOK = {
    "matcher": ".*",
    "hooks": [
        {
            "type": "command",
            "command": "bash .dk/scripts/bash/distributor-status-brief.sh",
        }
    ],
}


def _build_claude_settings(project_root: Path, *, config: dict | None = None) -> dict:
    """Build settings dict, conditionally adding mesh + distributor SessionStart hooks."""
    settings = copy.deepcopy(CLAUDE_SETTINGS)
    config_path = project_root / ".dk" / "config.yaml"
    if config is not None or config_path.exists():
        # T027. Same contract as the hand-rolled parse it replaces: unparseable
        # is `{}`, because a broken config must not stop a session hook.
        cfg = read_config(project_root) if config is None else config
        mesh_cfg = cfg.get("mesh") or {}
        if mesh_cfg.get("session_start_hook") and mesh_cfg.get("mode", "off") != "off":
            settings.setdefault("hooks", {}).setdefault("SessionStart", []).append(
                copy.deepcopy(MESH_SESSION_START_HOOK)
            )
        distributor_cfg = cfg.get("distributor") or {}
        if distributor_cfg.get("session_start_hook"):
            settings.setdefault("hooks", {}).setdefault("SessionStart", []).append(
                copy.deepcopy(DISTRIBUTOR_SESSION_START_HOOK)
            )
    return settings

PLAN_BEFORE_EDIT_HOOK = """\
#!/usr/bin/env bash
# plan-before-edit.sh — PreToolUse on Edit|Write. "Plan before code", enforced.
#
# WHAT WAS WRONG WITH IT (D209, 010 T130). It asked "does A plan exist ANYWHERE in this
# project?" — and the first thing it checked was `.dk/specs/*/plan.md`, which matches on
# the first feature that has ever been planned. So from the day feature 001 got a plan,
# every edit in the repo passed forever, including edits under a feature with no plan at
# all. A hook that cannot fail is not a gate, it is a comment.
#
# It also `cat > /dev/null`-ed its stdin, which is where the path being edited arrives.
# It had thrown away the one fact it needed to answer the question properly.
#
# WHAT IT DOES NOW. An edit under `.dk/specs/<feature>/` is judged by THAT feature's
# `plan.md` — the plan that actually governs the file being written. Anything outside
# `.dk/specs/` keeps the old project-wide search (T131).
#
# THE CARVE-OUT, AND WHY IT IS NOT A LOOPHOLE. Read literally, "block every edit under a
# plan-less feature" deadlocks the pipeline it exists to protect: `/dk-specify` could not
# write `spec.md` into a new feature, and `/dk-plan` could not write the very `plan.md`
# the hook is demanding. So the artifacts produced BEFORE a plan exists are exempt — and
# that list is not a guess, it is the `writes:` frontmatter of dk-specify, dk-clarify and
# dk-plan, copied. What remains gated is `tasks.md` and anything else, which is exactly
# right: tasks depend on a plan, and the pipeline order says so.
#
# HONEST LIMIT: for code paths (`src/`, `tests/`, …) this still only asks whether some
# plan exists somewhere, because T131 says to keep that behaviour. The hook is now a real
# gate for spec artifacts and remains advisory for code.
set -uo pipefail

payload=$(cat)

target=$(printf '%s' "$payload" | python3 -c \\
  'import json,sys; d=json.load(sys.stdin) or {}; print((d.get("tool_input") or {}).get("file_path",""))' \\
  2>/dev/null) || target=""

root=$(pwd)
rel=""
case "$target" in
  "$root"/*) rel="${target#"$root"/}" ;;
  /*)        rel="" ;;          # absolute, outside this project — cross-repo-edit.sh's job
  "")        rel="" ;;          # unparsable payload — fall through to the old check
  *)         rel="$target" ;;   # already relative
esac

# ---------- feature-scoped (T130) ----------
feature=""
rest=""
case "$rel" in
  .dk/specs/*/*)
    feature="${rel#.dk/specs/}"
    rest="${feature#*/}"
    feature="${feature%%/*}"
    ;;
esac

if [ -n "$feature" ]; then
  # Artifacts that legitimately precede a plan — the `writes:` of dk-specify, dk-clarify
  # and dk-plan. Blocking these would make the plan unwritable.
  case "$rest" in
    spec.md|plan.md|research.md|data-model.md|clarify.md|README.md) exit 0 ;;
    contracts/*|checklists/*|memory/*)                              exit 0 ;;
  esac

  [ -f ".dk/specs/$feature/plan.md" ] && exit 0

  echo "BLOCKED: feature '$feature' has no plan." >&2
  echo "  wanted: .dk/specs/$feature/plan.md" >&2
  echo "  editing: $rel" >&2
  echo "Run /dk-plan for this feature, or write the plan by hand, before its tasks." >&2
  echo "(spec.md, plan.md and the other planning artifacts are exempt — they are how a" >&2
  echo " plan comes to exist. tasks.md is not: tasks depend on a plan.)" >&2
  exit 1
fi

# ---------- project-wide, for everything outside .dk/specs/ (T131) ----------
plan_found=false

for f in .dk/specs/*/plan.md; do
  [ -f "$f" ] && plan_found=true && break
done

if [ "$plan_found" != true ]; then
  for f in .dk/plans/*.md; do
    [ -f "$f" ] && [ "$(basename "$f")" != "README.md" ] && plan_found=true && break
  done
fi

if [ "$plan_found" != true ]; then
  for f in .dk/bugs/*/report.md; do
    [ -f "$f" ] && plan_found=true && break
  done
fi

if [ "$plan_found" != true ] && [ -d ".claude/plans" ] && [ "$(ls -A .claude/plans/ 2>/dev/null)" ]; then
  plan_found=true
fi

if [ "$plan_found" != true ] && { [ -f "todo.md" ] || [ -f "TODO.md" ]; }; then
  plan_found=true
fi

if [ "$plan_found" != true ]; then
  for f in *.plan.md; do
    [ -f "$f" ] && plan_found=true && break
  done
fi

[ "$plan_found" = true ] && exit 0

echo "BLOCKED: No plan file found. Write a plan before editing code." >&2
echo "Preferred locations (under .dk/, keeps root clean):" >&2
echo "  .dk/specs/<feature>/plan.md    (feature work)" >&2
echo "  .dk/plans/<topic>.md           (ad-hoc work)" >&2
echo "  .dk/bugs/<desc>/report.md      (bug investigations)" >&2
echo "Also accepted: .claude/plans/*, todo.md, *.plan.md" >&2
exit 1
"""

TAG_CHECK_HOOK = """\
#!/usr/bin/env bash
# tag-check.sh — run the project's principle tags against what just changed.
#
# WHY THIS EXISTS ALONGSIDE plan-before-edit.sh
#
# `plan-before-edit.sh` is a PER-FEATURE gate: an edit under `.dk/specs/<feature>/` is
# judged by that feature's own `plan.md`. It used to be a once-ever gate — any plan file
# anywhere satisfied it, so `/dk-specify` creating one on day one made it pass forever,
# for every file, in every feature (D209; fixed in 010 T130). Outside `.dk/specs/` it is
# still the project-wide check, deliberately (T131), so for code paths it remains
# advisory. And it matches only `Edit|Write`, so `sed -i` still walks straight past it.
#
# This one is per-change. It runs after each edit, scoped to the files git reports as
# changed, and blocks on an `error`-severity tag failure — which is what `.dk/tags.yaml`
# claims those tags do.
#
# Scoped to `--changed` deliberately: running every project-wide grep on each Write would
# make the hook slower than the edit it is checking.
set -uo pipefail

command -v dkify >/dev/null 2>&1 || exit 0     # not installed here; do not block work
[ -f .dk/tags.yaml ] || exit 0                 # no tags declared

out=$(dkify tag check --changed --severity error --quiet 2>&1)
status=$?
if [ "$status" -ne 0 ]; then
  echo "BLOCKED by a principle tag:" >&2
  echo "$out" >&2
  echo "" >&2
  echo "Fix the violation, or if the tag is wrong, change it in .dk/tags.yaml —" >&2
  echo "do not switch a tag off to land work." >&2
  exit 1
fi
exit 0
"""

SESSION_NAME_HOOK = """\
#!/usr/bin/env bash
# session-name.sh — SessionStart. Two jobs, and it is careful to do only what it can.
#
# 1. WRITE THE LINEAGE LEDGER. `~/.dk/sessions.jsonl` is append-only and is written HERE,
#    by the hook, never by an agent narrating what it thinks happened. Asking a session what
#    it used to be called returns that session's own account of itself, which is the
#    unverifiable answer a roster surfaces as `says it was X until Nm ago`. A record written
#    mechanically reconstructs lineage without trusting any self-report, and survives a
#    session that dies abruptly.
#
# 2. TELL THE AGENT WHAT ITS NAME SHOULD BE. It cannot set it: the session name lives in the
#    agent harness, and on Claude Code the only writable surface is the session's own job
#    state, which is protected against being written from inside the session. So this
#    derives org/program/project from the landing repo and prints it, leaving `focus` — the
#    one segment a machine cannot know — to the human.
#
# It never blocks. A SessionStart hook that can fail a session start over a naming
# convention is a worse problem than an unnamed session.
set -uo pipefail

payload=$(cat)
command -v dkify >/dev/null 2>&1 || exit 0

session_id=$(printf '%s' "$payload" | python3 -c \\
  'import json,sys; print((json.load(sys.stdin) or {}).get("session_id",""))' 2>/dev/null) || exit 0
[ -n "$session_id" ] || exit 0

prefix=$(dkify namespace resolve 2>/dev/null)
status=$?

# Branch on the EXIT STATUS, never on whether $prefix looks empty: `namespace resolve`
# prints its failure explanation on stdout, so a failed call still captures text.
#
# Exit 2 is typer's "No such command" — an installed dkify older than the one that shipped
# `namespace`. That is NOT an unregistered repo, and conflating them would send every
# project on a stale CLI hunting through a registry that is not the problem. Which is every
# scaffolded project until it upgrades.
if [ "$status" -eq 2 ]; then
  echo "session naming: this dkify has no 'namespace' command, so no name can be derived."
  echo "Reinstall dkify from main, then run 'dkify namespace name --focus <mandate>'."
  exit 0
fi

if [ "$status" -eq 0 ] && [ -n "$prefix" ]; then
  dkify namespace record spawn --ref "$session_id" --name "$prefix" >/dev/null 2>&1 || true
  echo "session naming: this repo is ${prefix}. Your session name should be"
  echo "  ${prefix}/<focus>   — focus is your standing mandate, not the task in front of you."
  echo "Run 'dkify namespace name --focus <mandate>' to compose and validate it."
else
  echo "session naming: this repo is not in ~/.dk/namespace.yaml, so no name can be derived."
  echo "Run 'dkify namespace resolve' for the entry to add. Do not guess a project."
fi
exit 0
"""

SESSION_END_HOOK = """\
#!/usr/bin/env bash
# session-end.sh — SessionEnd. Writes the `close` record, and is the ONLY thing that does.
#
# WHY THIS IS A HOOK AND NOT A COMMAND AN AGENT CALLS. `close` means "this session ended",
# which is an observable fact. It does not mean "I believe my mandate is complete", which is
# an assertion a session makes about itself — and plan 6.7 is explicit that the ledger exists
# precisely so lineage does not depend on that kind of self-report.
#
# The distinction is not theoretical. The session that built this feature recorded its own
# `close` the moment it judged itself finished. In-scope work then arrived, and DK053 reported
# it as past its exit criteria while it was doing exactly what its mandate covered — a false
# positive produced by the author of the check, on the author's own session, within the hour.
#
# A session cannot observe its own ending. This hook can.
set -uo pipefail

payload=$(cat)
command -v dkify >/dev/null 2>&1 || exit 0

session_id=$(printf '%s' "$payload" | python3 -c \\
  'import json,sys; print((json.load(sys.stdin) or {}).get("session_id",""))' 2>/dev/null) || exit 0
[ -n "$session_id" ] || exit 0

dkify namespace session-end --ref "$session_id" >/dev/null 2>&1 || true
exit 0
"""

CROSS_REPO_EDIT_HOOK = """\
#!/usr/bin/env bash
# cross-repo-edit.sh — PreToolUse on Edit|Write.
#
# Plan 6.2, hard trigger 1: about to edit a path OUTSIDE the current project's repos list.
# This is the `Dkify upgrade` failure exactly — one session name spanning dkify, carbon and
# hydrogen — and it is the only one of the three hard triggers that a machine can catch at
# the moment it happens rather than in the post-mortem.
#
# It WARNS, it does not block. `org`/`project` are immutable for the life of a session, so
# the correct response is usually a new session — but that is a judgment about whether the
# work is instrumental or independent (plan 6.3), and a hook cannot make it. Blocking would
# also break the legitimate case the plan names: a project whose repos list is simply
# incomplete. Sharing the PreToolUse position with plan-before-edit.sh, which DOES block,
# keeps the distinction visible: that one enforces a rule, this one raises a question.
set -uo pipefail

payload=$(cat)
command -v dkify >/dev/null 2>&1 || exit 0

target=$(printf '%s' "$payload" | python3 -c \\
  'import json,sys; d=json.load(sys.stdin) or {}; print((d.get("tool_input") or {}).get("file_path",""))' \\
  2>/dev/null) || exit 0
[ -n "$target" ] || exit 0

dkify namespace owns "$target" --quiet >/dev/null 2>&1
case $? in
  0|2) exit 0 ;;   # same project, or unanswerable — carry on
esac

{
  echo "CROSS-REPO WRITE: $target is outside this session's project."
  echo ""
  echo "org, program and project are immutable for the life of a session, so work that"
  echo "lands in another project is a NEW session, not a rename. Before continuing, decide:"
  echo "  instrumental — a prerequisite of this mandate?  Carry on and note the excursion."
  echo "  independent  — a different deliverable?         Propose a spawn, offering both"
  echo "                                                  background and interactive."
  echo ""
  echo "Run 'dkify namespace resolve $target' to see which project owns it."
} >&2
exit 0
"""

#: Every hook script Claude's scaffold installs, as (filename, constant name, body).
#
# ONE list, because there used to be two. `scaffold_extras()` wrote the files at `init` and
# `scaffold.artifacts._claude_artifacts()` planned them for `upgrade`, both hand-maintained,
# and the naming scheme's three hooks were added to the first only. `init` got five, every
# existing project kept two, `upgrade --check` said "Up to date", and the generated
# settings.json referenced scripts that were never written. Two lists that must agree will
# not, so there is now one and both consumers render from it.
CLAUDE_HOOK_SCRIPTS: tuple[tuple[str, str, str], ...] = (
    ("plan-before-edit.sh", "PLAN_BEFORE_EDIT_HOOK", PLAN_BEFORE_EDIT_HOOK),
    ("tag-check.sh", "TAG_CHECK_HOOK", TAG_CHECK_HOOK),
    ("session-name.sh", "SESSION_NAME_HOOK", SESSION_NAME_HOOK),
    ("session-end.sh", "SESSION_END_HOOK", SESSION_END_HOOK),
    ("cross-repo-edit.sh", "CROSS_REPO_EDIT_HOOK", CROSS_REPO_EDIT_HOOK),
)

CLAUDE_SETTINGS = {
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "Edit|Write",
                "hooks": [
                    {
                        "type": "command",
                        "command": "bash .claude/hooks/plan-before-edit.sh",
                    },
                    # Same position, different job: plan-before-edit BLOCKS an unplanned
                    # edit; this one WARNS that the edit leaves the session's project. The
                    # spawn-or-continue call is a judgment (plan 6.3) a hook cannot make.
                    {
                        "type": "command",
                        "command": "bash .claude/hooks/cross-repo-edit.sh",
                    },
                ],
            }
        ],
        "SessionStart": [
            {
                "matcher": ".*",
                "hooks": [
                    {
                        "type": "command",
                        "command": "bash .claude/hooks/session-name.sh",
                    }
                ],
            }
        ],
        # The other half of the pair. `close` is written HERE and nowhere else — a session
        # cannot observe its own ending, so it must not be the thing that reports it.
        "SessionEnd": [
            {
                "matcher": ".*",
                "hooks": [
                    {
                        "type": "command",
                        "command": "bash .claude/hooks/session-end.sh",
                    }
                ],
            }
        ],
        # PostToolUse, not PreToolUse: the tags check what the code IS, so it has to run
        # after the write. This is the per-change gate `plan-before-edit.sh` could never
        # be — that one passes forever once any plan file exists anywhere.
        "PostToolUse": [
            {
                "matcher": "Edit|Write|MultiEdit",
                "hooks": [
                    {
                        "type": "command",
                        "command": "bash .claude/hooks/tag-check.sh",
                    }
                ],
            }
        ],
    }
}


def _count(value) -> int | None:
    """A token count, or None. A bool is not an integer here, and neither is a negative."""
    return value if type(value) is int and value >= 0 else None


def _disjoint(output, thinking) -> tuple[int | None, int | None]:
    """`(completion, thinking)` from one output count and the thinking reported beside it.

    Anthropic's output count INCLUDES the thinking, and the ledger's buckets are disjoint,
    so thinking is subtracted out (DKOSPLAT-86). A count that cannot be split leaves the
    output whole and thinking unknown. The one copy of this rule: `usage` and every
    `modelUsage` entry go through it.
    """
    output = _count(output)
    if output is None or type(thinking) is not int or not 0 <= thinking <= output:
        return output, None
    return output - thinking, thinking


def _usage_counts(usage) -> tuple[int | None, ...]:
    """`(prompt, cache_read, cache_write, completion, thinking)` from the main-model `usage`.

    The fallback: `usage` covers the model that carried the run and omits side-task
    models. A count that cannot be read is None, never 0 (FR-003).
    """
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("output_tokens_details")
    completion, thinking = _disjoint(
        usage.get("output_tokens"),
        details.get("thinking_tokens") if isinstance(details, dict) else None)
    return (_count(usage.get("input_tokens")), _count(usage.get("cache_read_input_tokens")),
            _count(usage.get("cache_creation_input_tokens")), completion, thinking)


def _summed_model_usage(model_usage) -> tuple[int | None, ...] | None:
    """The same five counts summed over every model in `modelUsage`, or None to fall back.

    Only when every entry carries all four counts as integers: a partial sum would mix
    sources without saying so (FR-002). Thinking is split per model; one model whose
    thinking cannot be split makes the run's thinking unknown and keeps that model's
    output whole in completion.
    """
    keys = ("inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens", "outputTokens")
    if not isinstance(model_usage, dict) or not model_usage:
        return None
    entries = list(model_usage.values())
    if not all(isinstance(e, dict) and all(_count(e.get(k)) is not None for k in keys)
               for e in entries):
        return None
    splits = [_disjoint(e["outputTokens"], e.get("thinkingTokens")) for e in entries]
    thinking = None if any(t is None for _, t in splits) else sum(t for _, t in splits)
    return (*(sum(e[k] for e in entries) for k in keys[:3]),
            sum(c for c, _ in splits), thinking)


def _models_by_use(model_usage) -> tuple[str, ...]:
    """The model ids in an envelope's `modelUsage`, the one that carried the run first.

    Claude Code keys `modelUsage` by the concrete model id and runs side tasks on a small
    model, so one run can list several (DKOSPLAT-85). The run's model is the one that did
    most of the work: highest `costUSD` when every entry has one, otherwise most tokens.
    The token count includes cache reads and writes, because the main model's fresh input
    can be smaller than a side task's. Ties keep the envelope's order. An entry that
    cannot be read names no model.
    """
    import math

    if not isinstance(model_usage, dict):
        return ()
    entries = [(model, usage) for model, usage in model_usage.items()
               if isinstance(model, str) and model and isinstance(usage, dict)]

    def number(value):
        ok = type(value) in (int, float) and math.isfinite(value) and value >= 0
        return value if ok else None

    def tokens(usage):
        return sum(number(usage.get(key)) or 0 for key in (
            "inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"))

    by_cost = all(number(usage.get("costUSD")) is not None for _, usage in entries)

    def weight(entry):
        usage = entry[1]
        return (number(usage["costUSD"]), tokens(usage)) if by_cost else (tokens(usage),)

    return tuple(model for model, _ in sorted(entries, key=weight, reverse=True))


class ClaudeIntegration(AgentIntegration):
    @property
    def key(self) -> str:
        return "claude"

    @property
    def args_placeholder(self) -> str:
        return "$ARGUMENTS"

    def command_dir(self, project_root: Path) -> Path:
        return project_root / ".claude" / "skills"

    def command_path(self, project_root: Path, command_name: str) -> Path:
        return self.command_dir(project_root) / command_name / "SKILL.md"

    def context_file_path(self, project_root: Path) -> Path:
        """`AGENTS.md`, like cursor, codex and opencode (#299).

        Claude Code reads `AGENTS.md` itself when a project has no `CLAUDE.md` (v2.1.277), so
        a second, full copy of the block in `CLAUDE.md` is a duplicate that drifts — and,
        while it exists, it is the file Claude reads INSTEAD of AGENTS.md. For an older
        Claude Code, `claude.context_file: CLAUDE.md` in `.dk/config.yaml` keeps rendering
        it (`scaffold.context.claude_md_wanted`).
        """
        from dkify.scaffold.context import claude_md_wanted

        name = "CLAUDE.md" if claude_md_wanted(project_root) else "AGENTS.md"
        return project_root / name


    capabilities: ClassVar[Capabilities] = Capabilities(
        tier=Tier.A,
        headless=True,
        structured_stdout=True,     # --output-format json | stream-json
        worktree_native=True,       # -w/--worktree
        session_resume=True,        # --resume, --fork-session
        budget_flag=True,           # --max-budget-usd — the ONLY agent with one
        hooks=True,
        mcp=True,
        context_mode=True,          # the pinned context-mode MCP server + hooks (FR-023)
    )

    def headless_invoke(self, spec: InvocationSpec) -> ArgvSpec:
        self.supports(spec)
        body = spec.body if not spec.arguments else spec.body.replace("$ARGUMENTS", spec.arguments)
        argv = [self.cli_binary, "-p", body + self.result_instruction(spec),
                "--output-format", "json"]
        # DKOSPLAT-83. A headless run is a worker, not the developer's session. A bare
        # `claude -p` loads the user scope: `~/.claude` settings with their plugins and
        # hooks, user MCP servers and the account's claude.ai connectors, and a worker runs
        # with --dangerously-skip-permissions, so every tool they bring is one it can call
        # unasked. It keeps the project's own config: project and local settings carry the
        # plan gate and tag hooks, and the project `.mcp.json` the dkify and pack servers.
        # Both flags predate --max-budget-usd (2.0.28), so they add no version floor.
        argv += ["--setting-sources", "project,local"]
        # `--mcp-config <configs...>` is variadic, so it goes after the positional prompt
        # and an option follows it. The path is absolute because claude resolves a relative
        # one against its own cwd. Strict with no file: no MCP server at all.
        mcp = self.mcp_config_path(Path(spec.cwd or ".").absolute())
        if mcp.is_file():
            argv += ["--mcp-config", str(mcp)]
        argv.append("--strict-mcp-config")
        # 017 B9: the compaction recorders ride in a per-run settings file beside the
        # result, never in `CLAUDE_SETTINGS` or a project settings file, which every
        # interactive session in a scaffolded project would load (FR-008). Absolute for
        # the same reason as `--mcp-config`.
        run_dir = spec.result_path.absolute().parent
        settings = run_dir / "claude-settings.json"
        prewrite = {str(settings): json.dumps(
            settings_fragment(events_path(run_dir)), indent=2) + "\n"}
        argv += ["--settings", str(settings)]
        # The model asked for, so the start record names it. `sonnet` is a floating CLI
        # alias; the envelope's `modelUsage` names the model that ran (DKOSPLAT-85).
        metadata = {}
        if spec.model:
            metadata["model"] = str(self.resolve_model(spec.model, spec.cwd))
            argv += ["--model", metadata["model"]]
        if spec.budget_usd is not None:
            argv += ["--max-budget-usd", f"{spec.budget_usd:.2f}"]
        if spec.worktree is not None and spec.worktree.path is None:
            argv += ["--worktree", spec.worktree.name]
        if spec.resume_token:
            argv += ["--resume", spec.resume_token]
        if spec.autonomous:
            argv.append("--dangerously-skip-permissions")
        # Auto-memory is not a setting source: without this a worker still reads and writes
        # `~/.claude/projects/<cwd>/memory/`, which every later session there loads.
        return ArgvSpec(argv=argv, cwd=spec.cwd, env={"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"},
                       prewrite=prewrite, metadata=metadata)

    def idle_signal(self, spec: InvocationSpec, argv: ArgvSpec) -> str | None:
        """`--output-format json` prints nothing until the end, but claude appends every
        turn to its session log, which `transcript_probe` watches (#373)."""
        return "transcript"

    def transcript_probe(self, spec: InvocationSpec, argv: ArgvSpec):
        """A probe of THIS agent's session log, for the idle timeout (#373).

        Claude keeps `<session-id>.jsonl` per session under
        `$CLAUDE_CONFIG_DIR/projects/<cwd, non-alphanumerics as ->/` (default
        `~/.claude`), and its subagents' logs under `<session-id>/subagents/`. Called
        before the agent starts: logs already there belong to other sessions and are
        ignored, so only logs created after the launch count, with everything under
        their session directories (and the resumed session's, if any). Another session
        started in the same cwd during the run could still count; that can only delay an
        idle stop, never cause one. Returns a callable giving `(path, size, mtime_ns)`
        for each matching log, with `.found()` true once one has been seen.
        """
        import os
        import re

        cwd = argv.cwd or spec.cwd
        if cwd is None:
            return None
        base = self._projects_dir()
        dirs = sorted({base / re.sub(r"[^A-Za-z0-9]", "-", str(p))
                       for p in (Path(cwd), Path(cwd).resolve())})

        def sessions():
            for d in dirs:
                try:
                    yield from (e for e in os.scandir(d)
                                if e.name.endswith(".jsonl") and e.is_file())
                except OSError:
                    continue

        def logs_under(path, budget=2_000):
            stack = [path]
            while stack and budget > 0:
                try:
                    entries = list(os.scandir(stack.pop()))
                except OSError:
                    continue
                for entry in entries:
                    budget -= 1
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                    elif entry.name.endswith(".jsonl"):
                        yield entry

        before = {e.path for e in sessions()}
        resumed = f"{spec.resume_token}.jsonl" if spec.resume_token else None
        seen_any = []

        def probe():
            marks = []
            for entry in sessions():
                if entry.path in before and entry.name != resumed:
                    continue
                for log in (entry, *logs_under(entry.path[:-len(".jsonl")])):
                    try:
                        st = log.stat()
                    except OSError:
                        continue
                    marks.append((log.path, st.st_size, st.st_mtime_ns))
            if marks:
                seen_any.append(True)
            return tuple(sorted(marks))

        probe.found = lambda: bool(seen_any) or bool(probe())
        return probe

    @staticmethod
    def _projects_dir() -> Path:
        """Where Claude Code keeps its session logs: `$CLAUDE_CONFIG_DIR/projects`."""
        import os

        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"

    def session_logs(self, session) -> list[Path]:
        """The session log(s) Claude Code wrote for `session`, in any project directory.

        Found by name, because a task worktree's log sits under the worktree's encoded
        path, not the project's. The one lookup both `tool_calls` and the compaction
        reader use. [NODUP] Raises `Unmeasured` when there is no session id, when it is
        not one Claude writes (it is globbed), or when no log by that name exists.
        """
        import re

        from dkify.agents.runtime import Unmeasured

        if not session:
            raise Unmeasured(
                "no Claude session id was recorded for this run: an interactive run, or "
                "one that stopped before claude reported")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", str(session)):
            raise Unmeasured("the recorded session id is not a Claude session id")
        logs = sorted(self._projects_dir().glob(f"*/{session}.jsonl"))
        if not logs:
            raise Unmeasured(
                f"Claude's session log {session}.jsonl is gone (Claude Code deletes old "
                f"sessions after cleanupPeriodDays) or is under another CLAUDE_CONFIG_DIR")
        return logs

    def tool_calls(self, record: dict, project_root: Path):
        """This run's tool calls (a `ToolLog`), from Claude Code's own session log
        (DKOSPLAT-87).

        `claude -p` writes `<session-id>.jsonl` like an interactive session does, and the
        envelope's `session_id` is the run's `session_token`. The log is found by that
        name in any project directory, because a task worktree's sits under the
        worktree's encoded path, not the project's.

        Three things narrow it to what this run put into its own context:

          * the main conversation only. A subagent has its own context and its own log
            (`<session-id>/subagents/`), and older releases wrote its turns inline with
            `isSidechain`. Neither is opened or counted.
          * entries stamped inside the run's `[started_at, ended_at]`, because
            `--resume` appends to the session it resumes.
          * each `tool_use` block once, by its id.

        Names and paths only. From each `tool_use` the reader keeps the tool's name and,
        for a read (a tool whose name says read and that names a file), the path and
        the integer `offset`/`limit` as lines. Inputs, results and messages share the
        lines and are dropped as they are parsed. [PRIVY] [NOLOG]

        A `Bash` call is a shell call. Its command goes through `shell_reads`, resolved
        against the entry's `cwd`, which keeps only the paths and line ranges of the
        plain reads in it (`cat`, `head`, `tail`, `nl`, `sed -n`). Headless runs read
        through the shell a lot: in one project's 248 headless runs, 196 used `cat`,
        `sed` or `head` on files. A command the parser cannot account for leaves the
        score a lower bound, and the score says so.
        """
        from datetime import UTC, datetime

        from dkify.agents.runtime import ToolCall, ToolLog, offset_span
        from dkify.agents.shell_reads import shell_reads

        logs = self.session_logs(record.get("session_token"))

        def stamp(value):
            try:
                at = datetime.fromisoformat(str(value))
            except (TypeError, ValueError):
                return None
            return at if at.tzinfo else at.replace(tzinfo=UTC)

        start, end = stamp(record.get("started_at")), stamp(record.get("ended_at"))
        calls, seen = [], set()
        for log in logs:
            with log.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    if (not isinstance(entry, dict) or entry.get("type") != "assistant"
                            or entry.get("isSidechain")):
                        continue
                    at = stamp(entry.get("timestamp"))
                    if at is not None and ((start and at < start) or (end and at > end)):
                        continue
                    message = entry.get("message")
                    content = message.get("content") if isinstance(message, dict) else None
                    for block in content if isinstance(content, list) else ():
                        if not isinstance(block, dict) or block.get("type") != "tool_use":
                            continue
                        if block.get("id") is not None:
                            if block["id"] in seen:
                                continue
                            seen.add(block["id"])
                        name = str(block.get("name") or "")
                        args = block.get("input") if isinstance(block.get("input"), dict) else {}
                        path = next((args[k] for k in ("file_path", "notebook_path", "path")
                                     if isinstance(args.get(k), str) and args[k]), None)
                        if "read" in name.lower() and path:
                            calls.append(ToolCall(name, path,
                                                  offset_span(args.get("offset"), args.get("limit"))))
                        elif name == "Bash":
                            command = args.get("command")
                            found = shell_reads(command if isinstance(command, str) else "",
                                                cwd=entry.get("cwd") if isinstance(entry.get("cwd"), str) else None)
                            calls.append(ToolCall(name, shell=True, shell_reads=found.reads,
                                                  shell_partial=found.partial,
                                                  classified=found.classified))
                        else:
                            calls.append(ToolCall(name))
        return ToolLog("claude session log", tuple(calls))

    def parse_envelope(self, stdout: str, stderr: str, returncode: int) -> Envelope:
        import json as _json

        try:
            data = _json.loads(stdout)
        except (ValueError, TypeError):
            return Envelope(ok=returncode == 0, exit_code=returncode, note="stdout was not JSON")
        if isinstance(data, list):
            data = data[-1] if data else {}
        counts = _summed_model_usage(data.get("modelUsage"))
        source = "modelUsage"
        if counts is None:
            counts, source = _usage_counts(data.get("usage")), "usage"
        prompt, cache_read, cache_write, completion, thinking = counts
        return Envelope(
            ok=returncode == 0 and not data.get("is_error"),
            exit_code=returncode,
            session_id=data.get("session_id"),
            models=_models_by_use(data.get("modelUsage")),
            duration_ms=data.get("duration_ms"),
            prompt_tokens=prompt,
            completion_tokens=completion,
            thinking_tokens=thinking,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            usage_source=source,
            total_cost_usd=data.get("total_cost_usd"),
            turns=data.get("num_turns"),
        )

    def render_command(self, command_name: str, description: str, body: str) -> str:
        body = command_body(body)
        return f"""---
name: {json.dumps(command_name)}
description: {json.dumps(description)}
---

{body}
"""

    def scaffold_extras(self, project_root: Path) -> list[str]:
        """Generate Claude-specific hook, skill, and settings files."""
        created = []

        # .claude/settings.json — hook configuration (mesh SessionStart is conditional)
        settings_path = project_root / ".claude" / "settings.json"
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps(_build_claude_settings(project_root), indent=2) + "\n")
        created.append(str(settings_path.relative_to(project_root)))

        # .claude/hooks/* — from CLAUDE_HOOK_SCRIPTS, the same list `upgrade` plans from
        for name, _const, body in CLAUDE_HOOK_SCRIPTS:
            hook_path = project_root / ".claude" / "hooks" / name
            hook_path.parent.mkdir(parents=True, exist_ok=True)
            hook_path.write_text(body)
            hook_path.chmod(hook_path.stat().st_mode | stat.S_IEXEC)
            created.append(str(hook_path.relative_to(project_root)))

        # `.claude/skills/lessons-learned/SKILL.md` used to be written here. It is now rendered
        # for EVERY agent from `base.SHARED_SKILLS` through the ordinary command path — it was
        # never a Claude capability, it was a dk capability that only Claude could see.

        return created

    def mcp_config_path(self, project_root: Path) -> Path | None:
        return project_root / ".mcp.json"

    def scaffold_mcp(self, project_root: Path, servers: dict) -> list[str]:
        """Merge servers into project-root .mcp.json (Claude Code project scope).
        Separate file from settings.json, so independent of the merge there.
        """
        from dkify.agents.base import _rel, merge_json_mcp

        # `type` is the transport for both kinds; a stdio server carries command/args/env
        # instead of a url. The command stays RELATIVE — Claude Code runs with the project root
        # as its working directory, and a relative path is the one that survives a clone.
        shaped = {}
        for n, s in servers.items():
            if s.get("transport") == "stdio":
                entry = {"type": "stdio", "command": _rel(s["command"], project_root)}
                if s.get("args"):
                    entry["args"] = s["args"]
                if s.get("env"):
                    entry["env"] = s["env"]
            else:
                entry = {"type": s["transport"], "url": s["url"]}
            shaped[n] = entry
        path = project_root / ".mcp.json"
        if merge_json_mcp(path, "mcpServers", shaped):
            return [str(path.relative_to(project_root))]
        return []
