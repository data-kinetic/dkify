"""Cross-agent parity for the distributor's command surface, in the project that vendors it.

AN INVERTED DEPENDENCY, DELIBERATELY KEPT. This module lives inside the vendored `dkd` tree but
asserts things about the HOST project's rendered agent commands. That is backwards for a
library — and it is the only place the property can be checked, because the property IS the
relationship: every agent configured on this project must describe the same dispatcher, with
the same safety invariants, naming the same command.

THREE THINGS THIS USED TO GET WRONG, all from encoding one deployment instead of the host:

  1. It named four agent files outright — claude, codex, gemini, qwen. dkify supports six, and
     a project configures whichever subset it wants. On a `--ai goose` project the test failed
     because `.claude/skills/` did not exist, which is not a defect in anything. The agents are
     now read from `.dk/config.yaml`, and their paths from the integrations registry, so a
     project is measured against its own configuration.

  2. It required the literal `dkd run` / `dkd route` / `dkd allocate`. **dkify's surface is
     `dkify distributor …`** — that is what every command template, the CLI reference and the
     pack manifests say, and `dkify distributor` is the wrapper that calls `dkd`. Asserting the
     inner tool's name meant the check failed against correct templates. Both spellings are
     accepted below, because a project may legitimately document either, but the wrapper is
     what dkify ships and what a fresh render will contain.

  3. It required the string "Buy the ticket. Take the ride." — flavour text from the
     originating deployment's own templates, present in no dkify template. A parity test whose
     needle exists in none of the files it checks fails for every project forever.

What is worth pinning, and is: the three safety markers ([NOPSH] no force-push, [NOMDL] no
model substitution, [FAMLY] no same-family self-review), an invocation pattern, and that the
agents rendered from ONE template really did come out saying the same thing.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

# `.dk/distributor/tests/` → the project root. The distributor is vendored to a fixed depth by
# `dkify upgrade`, so this is stable; it is asserted below rather than assumed, because a wrong
# root makes every file "missing" and the whole module fails for one reason.
REPO_ROOT = Path(__file__).resolve().parents[3]

#: The safety invariants every agent's copy must carry. These are the reason the command exists
#: in the form it does; a render that lost one would be a render that lost a guardrail.
INVARIANTS = ("[NOPSH]", "[NOMDL]", "[FAMLY]")

#: Accepted spellings of the dispatcher invocation. `dkify distributor` is canonical — the
#: wrapper dkify ships and documents — and `dkd` is the tool it calls, which a project may
#: reasonably name directly.
_INVOCATION = re.compile(r"\b(?:dkify\s+distributor|dkd)\s+(run|route|allocate)\b")


def _config() -> dict:
    p = REPO_ROOT / ".dk" / "config.yaml"
    if not p.is_file():
        pytest.skip(f"not inside a dk project (no {p})")
    return yaml.safe_load(p.read_text()) or {}


def _agents() -> list[str]:
    agents = _config().get("ai") or []
    return [agents] if isinstance(agents, str) else list(agents)


def _command_paths(command: str) -> list[tuple[str, Path]]:
    """(agent, rendered command file) for every agent configured on this project.

    Paths come from the integrations registry rather than a hardcoded table, so an agent added
    to dkify is covered here without anyone remembering to edit this file — the same reason
    `dkify check` stopped keeping its own map of agent binaries.
    """
    try:
        from dk_cli.integrations import INTEGRATIONS
    except ImportError:
        pytest.skip("dk_cli is not importable from this environment")
    out = []
    for agent in _agents():
        cls = INTEGRATIONS.get(agent)
        if cls is None:
            continue
        out.append((agent, cls().command_path(REPO_ROOT, command)))
    return out


def _rendered(command: str) -> list[tuple[str, Path, str]]:
    present = [(a, p, p.read_text()) for a, p in _command_paths(command) if p.is_file()]
    if not present:
        pytest.skip(f"no agent has {command} rendered in this project")
    return present


def test_the_repo_root_resolved_to_a_real_project() -> None:
    """One clear failure beats every other test failing for the same hidden reason."""
    assert (REPO_ROOT / ".dk").is_dir(), (
        f"resolved the project root to {REPO_ROOT}, which has no .dk/ — the vendored tree is "
        f"not at the depth this module assumes"
    )


@pytest.mark.parametrize("command", ["dk.distribute", "dk.allocate"])
def test_every_configured_agent_has_the_command(command: str) -> None:
    missing = [a for a, p in _command_paths(command) if not p.is_file()]
    assert not missing, f"{command} is missing for: {', '.join(missing)} — run `dkify upgrade`"


@pytest.mark.parametrize("command", ["dk.distribute", "dk.allocate"])
def test_every_agent_names_the_dispatcher(command: str) -> None:
    for agent, path, text in _rendered(command):
        assert _INVOCATION.search(text), (
            f"{agent}: {path.name} never names `dkify distributor run|route|allocate` "
            f"(nor the underlying `dkd`) — the command describes a dispatcher it does not invoke"
        )


def test_every_agent_carries_the_safety_invariants() -> None:
    for agent, path, text in _rendered("dk.distribute"):
        missing = [n for n in INVARIANTS if n not in text]
        assert not missing, f"{agent}: {path.name} lost {missing} — those are the guardrails"


@pytest.mark.parametrize("command", ["dk.distribute", "dk.allocate"])
def test_the_agents_agree_with_each_other(command: str) -> None:
    """Rendered from one template, so the instruction body must be the same everywhere.

    Compared on the invariant markers and the invocation verbs rather than byte-for-byte: the
    formats genuinely differ (SKILL.md frontmatter, TOML, a goose recipe's YAML), and a
    byte-identity assertion across formats can only be satisfied by two agents that share one.
    """
    seen: dict[str, set] = {}
    for agent, _path, text in _rendered(command):
        seen[agent] = {n for n in INVARIANTS if n in text} | {
            m.group(1) for m in _INVOCATION.finditer(text)
        }
    if len(seen) < 2:
        pytest.skip("only one agent configured; nothing to compare")
    reference = next(iter(seen.values()))
    disagree = {a: sorted(v ^ reference) for a, v in seen.items() if v != reference}
    assert not disagree, f"agents disagree about {command}: {disagree}"
