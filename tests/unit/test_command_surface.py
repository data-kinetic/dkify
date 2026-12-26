"""The command surface is a decision, not an accident.

`dkify --help` is what a station, a skill or a person reads before calling anything, so it is pinned here: adding or
removing a verb is an edit to this file, and every verb must be one a test passes.
"""

from __future__ import annotations

import re
from pathlib import Path

from dkify import cli

SURFACE = (
    "access", "api", "app", "auth", "check", "ci", "clean", "config", "connect", "constitution", "dashboard", "disconnect", "doctor", "eval",
    "factory", "feature", "feedback", "gates", "graph", "ground", "harness", "heal", "health", "hook", "init", "intent", "land", "model",
    "nudge", "onboard", "ops",
    "path",
    "plugin", "preflight", "registry", "release", "report", "routine", "secrets", "setup", "stage", "swarm", "sync", "tag", "task", "tasks", "telemetry", "upgrade",
    "usage", "watch",
    "workflow",
)
TESTS = Path(__file__).resolve().parents[1]


def registered() -> set[str]:
    parser = cli.build_parser()
    sub = next(action for action in parser._actions if getattr(action, "choices", None))
    return set(sub.choices)


def test_the_command_surface_is_what_we_say_it_is():
    assert sorted(registered()) == list(SURFACE)


def test_a_removed_verb_is_not_registered():
    assert "marketplace" not in registered()


def test_every_command_is_asked_for_by_a_test():
    """A command no test ever passes is a command nobody can vouch for."""
    missing = []
    for command in SURFACE:
        pattern = re.compile(rf"""["']{re.escape(command)}["']""")
        found = any(pattern.search(path.read_text(errors="ignore"))
                    for path in TESTS.rglob("test_*.py") if path.resolve() != Path(__file__).resolve())
        if not found:
            missing.append(command)
    assert missing == [], f"no test passes these commands: {missing}"


def test_watch_and_the_dashboard_stay_with_their_tests():
    """FR-009: the two survivors are kept because their tests are, not because nobody noticed them."""
    for command, test in (("watch", TESTS / "unit/test_watch.py"), ("dashboard", TESTS / "unit/test_dashboard.py")):
        assert command in registered()
        assert test.is_file(), f"{command} is registered but {test.name} is gone"


def test_land_lists_its_two_verbs():
    """FR-012: `dkify land --help` names `issues` and `pr`, with help text for every flag."""
    parser = cli.build_parser()
    sub = next(action for action in parser._actions if getattr(action, "choices", None))
    land = sub.choices["land"]
    verbs = next(action for action in land._actions if getattr(action, "choices", None))
    assert sorted(verbs.choices) == ["issues", "pr"]
    issues, pr = verbs.choices["issues"], verbs.choices["pr"]
    assert {a.dest for a in issues._actions} >= {"feature", "dry_run"}
    assert {a.dest for a in pr._actions} >= {"feature", "yes", "timeout"}
    for verb in (issues, pr):
        assert all(a.help for a in verb._actions), "never a flag without --help text"
    assert "issues" in land.format_help() and "pr" in land.format_help()
