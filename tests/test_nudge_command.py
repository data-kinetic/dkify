"""`dk-nudge` ships by default, and keeps the constraint that makes it safe.

Two properties, both of which can be lost by an edit that looks harmless.
"""

from __future__ import annotations

from pathlib import Path

from dkify.commands import DEFAULT_PROFILE, load_catalog

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
BODY = (TEMPLATES / "commands" / "dk-nudge.md").read_text(encoding="utf-8")

#: Whitespace-normalised, so these assertions survive a paragraph being rewrapped. The first
#: version matched raw text and failed on "reports\ngreen forever" — a test that breaks when
#: someone reflows a line teaches people to delete the test.
FLAT = " ".join(BODY.split())


def _spec():
    return next(s for s in load_catalog(TEMPLATES) if s.name == "dk-nudge")


def test_it_installs_without_being_asked_for():
    """A watchdog nobody has is a watchdog nobody runs.

    It is in the DEFAULT profile deliberately: the command is inert until someone schedules
    it, so shipping it costs nothing, and needing to discover a profile flag first is how a
    useful default goes unused.
    """
    assert DEFAULT_PROFILE in _spec().profiles


def test_the_default_interval_is_fifteen_minutes():
    """Stated in the body, because the body is what the model reads.

    Long enough that idle ticks cost little, short enough to catch a stall before anyone is
    wondering why the page is blank.
    """
    assert "Default: 15" in FLAT or "**15m**" in FLAT


def test_the_no_deprecation_constraint_survives():
    """THE load-bearing paragraph, pinned so an edit cannot quietly remove it.

    Without it the command is worse than nothing: a loop under instruction to make ticks
    green, with permission to edit the evidence, will eventually delete the assertion that
    was telling the truth. The pressure to do that arrives exactly when someone is tired of
    the noise, which is the moment a written rule is worth having.
    """
    assert "NO FEATURE DEPRECATION" in FLAT
    for forbidden in ("weaken", "STOP and report"):
        assert forbidden in FLAT, f"the constraint no longer mentions {forbidden!r}"


def test_it_refuses_to_run_without_a_real_check():
    """A loop that checks nothing reports green forever — and is trusted while doing it.

    This is the same failure as a test suite that collects zero tests and exits 0, which is
    why the command says so in both places.
    """
    assert "STOP and say so" in FLAT
    assert "reports green forever" in FLAT


def test_it_separates_a_stalled_process_from_an_absent_one():
    """The distinction the restart decision turns on, and the one a port check cannot make.

    A wedged process still accepts the connection and then hangs, so "the port is open" is
    true of both a healthy server and a dead one.
    """
    assert "app-stalled" in FLAT
    assert "Never restart something healthy" in FLAT
