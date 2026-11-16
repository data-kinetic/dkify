"""A workflow lane: one configured agent, its pinned model, and the argv that runs it.

A workflow names a lane (`fast`, `mid`, `premium`, `judge`), never an agent or a model. A lane
resolves to the first agent in `agents` order whose `[lanes.<lane>.<agent>]` is set, so one
workflow runs on whatever the project pins (research R2). The argv mirrors the invocation
`nudge.generate` proved for each CLI, with the tools a step needs: the text-only restrictions are
dropped because a workflow step edits files.

`dispatch` runs the agent under `dkify.proc`, so the step leads a session of its own and a budget
breach ends its whole group instead of leaving a model call running.
"""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from dkify import proc

#: The order a lane resolves in when `agents` is not configured, matching config's own default.
AGENTS = ("claude", "codex", "omp")


class LaneError(ValueError):
    """A lane that cannot be turned into a running agent, with the one thing to fix."""


@dataclass(frozen=True, slots=True)
class Lane:
    """A resolved lane: its name, the agent that runs it, and the model that agent is pinned to."""

    name: str
    agent: str
    model: str


@dataclass(frozen=True, slots=True)
class Dispatch:
    """What a run of an agent's argv did: its exit, how long it took, and whether it hit its cap."""

    exit: int
    seconds: float
    timed_out: bool


def agents(cfg: dict) -> tuple[str, ...]:
    """The agents a lane may resolve to, in the order `agents` lists them."""
    configured = cfg.get("agents")
    if not isinstance(configured, list):
        return AGENTS
    return tuple(a for a in configured if isinstance(a, str)) or AGENTS


def resolve(cfg: dict, name: str) -> Lane | None:
    """The first configured agent with `[lanes.<name>.<agent>]` set, or None when the lane is
    unpinned."""
    section = cfg.get("lanes")
    pins = section.get(name) if isinstance(section, dict) else None
    pins = pins if isinstance(pins, dict) else {}
    for agent in agents(cfg):
        model = pins.get(agent)
        if isinstance(model, str) and model.strip():
            return Lane(name=name, agent=agent, model=model.strip())
    return None


def argv(lane: Lane, task: str) -> list[str]:
    """The agent's own non-interactive form: the task as its prompt, the lane's model, tools
    enabled."""
    if lane.agent == "omp":
        return ["omp", "-p", task, "--model", lane.model, "--auto-approve", "--no-session"]
    if lane.agent == "claude":
        # nudge's vetted isolation flags, without `--tools ""`: a step reads and edits the project.
        return ["claude", "-p", task, "--model", lane.model, "--output-format", "text",
                "--permission-mode", "acceptEdits", "--setting-sources", "", "--strict-mcp-config",
                "--no-session-persistence"]
    if lane.agent == "codex":
        return ["codex", "exec", task, "-m", lane.model, "-s", "workspace-write",
                "--skip-git-repo-check"]
    raise LaneError(f"lane {lane.name!r} resolves to unknown agent {lane.agent!r}; "
                    f"set [lanes.{lane.name}] for one of: {', '.join(AGENTS)}")


def available(lane: Lane) -> bool:
    """Whether the agent's binary is on PATH. A step cannot fail closed later than its first
    dispatch."""
    return shutil.which(lane.agent) is not None


def dispatch(lane: Lane, task: str, *, cwd: Path, timeout: float | None = None,
             env: dict[str, str] | None = None) -> Dispatch:
    """Run the lane's agent on `task` in `cwd`. Its output goes to the terminal, never into the
    record."""
    started = time.monotonic()
    code, _out, _err, timed_out = proc.run(argv(lane, task), cwd=cwd, env=env, timeout=timeout,
                                           stdout=None, stderr=None)
    return Dispatch(exit=code, seconds=round(time.monotonic() - started, 3), timed_out=timed_out)
