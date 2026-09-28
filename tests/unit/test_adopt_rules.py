"""3.x tags.yaml rules convert to 3.5 enforce legs; manual legs keep their note."""

from dkify.adopt import _rule


def test_manual_leg_keeps_its_note():
    assert _rule({"kind": "manual", "note": "run doppler-reconcile by hand"}) == {"manual": "run doppler-reconcile by hand"}


def test_unknown_kind_is_flagged():
    assert "not converted" in _rule({"kind": "budget"})["manual"]
