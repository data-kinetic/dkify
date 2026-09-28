"""schema.fetch_schema — resilient to absent optional endpoints; require_writable."""

import pytest

from plane import schema as schema_mod
from plane.errors import NotFoundError, ConfigError


class FakeClient:
    def __init__(self, *, states, types=None, props=None, types_404=False, props_404=False,
                 labels=None):
        self._states = states
        self._labels = labels or []
        self._types = types or []
        self._props = props or []
        self._types_404 = types_404
        self._props_404 = props_404

    def list_states(self):
        return self._states

    def list_work_item_types(self):
        if self._types_404:
            raise NotFoundError("404")
        return self._types

    def get_work_item_type(self, tid):
        return {"id": tid, "name": "Task"}

    def list_custom_properties(self):
        if self._props_404:
            raise NotFoundError("404")
        return self._props

    def list_labels(self):
        return self._labels


STATES = [{"name": "Backlog", "id": "s1"}, {"name": "In Progress", "id": "s2"},
          {"name": "Verifying", "id": "s4"}, {"name": "Done", "id": "s3"}]


def test_fetch_tolerates_404_on_optional_endpoints():
    c = FakeClient(states=STATES, types_404=True, props_404=True)
    sc = schema_mod.fetch_schema(c)
    assert sc["states"] == {"todo": "s1", "doing": "s2", "verifying": "s4", "done": "s3"}
    assert sc["work_item_type_id"] is None
    assert sc["properties"] == {}
    assert sc["custom_properties_available"] is False


def test_require_writable_passes_when_states_resolve():
    c = FakeClient(states=STATES)
    schema_mod.require_writable(schema_mod.fetch_schema(c))  # no raise


def test_require_writable_fails_closed_on_missing_state():
    c = FakeClient(states=[{"name": "Backlog", "id": "s1"}])  # no doing
    with pytest.raises(ConfigError):
        schema_mod.require_writable(schema_mod.fetch_schema(c))


def test_maps_custom_property_options():
    props = [{"display_name": "Risk", "id": "p1", "property_type": "dropdown",
              "options": [{"name": "High", "id": "o1"}]}]
    c = FakeClient(states=STATES, props=props)
    sc = schema_mod.fetch_schema(c)
    assert sc["properties"]["risk"]["options"]["high"] == "o1"


# -- completed_ids: the states the Done guard refuses (FR-014, R3, A-001) --------------

GROUPED = [{"name": "Todo", "id": "s1", "group": "unstarted"},
           {"name": "In Progress", "id": "s2", "group": "started"},
           {"name": "Shipped", "id": "s3", "group": "completed"},
           {"name": "Released", "id": "s4", "group": "completed"},
           {"name": "Closed", "id": "s5", "group": "cancelled"}]


def test_completed_ids_resolve_by_group():
    sc = schema_mod.fetch_schema(FakeClient(states=GROUPED))
    assert sc["completed_ids"] == ["s3", "s4"]


def test_completed_ids_ignore_a_done_name_outside_the_completed_group():
    """"Closed" is a `done` name candidate, but cancelled here: not Done."""
    assert "s5" not in schema_mod.completed_state_ids(GROUPED)


def test_completed_ids_fall_back_to_name_without_groups():
    states = STATES + [{"name": "Closed", "id": "s4"}, {"name": "Shipped", "id": "s5"}]
    sc = schema_mod.fetch_schema(FakeClient(states=states))
    assert sc["completed_ids"] == ["s3", "s4"]


def test_completed_state_ids_carry_the_state_name():
    assert schema_mod.completed_state_ids(GROUPED) == {"s3": "Shipped", "s4": "Released"}


def test_cancelled_ids_resolve_by_group_else_by_name():
    """Push leaves a cancelled item alone, so the cache records them like completed."""
    assert schema_mod.fetch_schema(FakeClient(states=GROUPED))["cancelled_ids"] == ["s5"]
    states = STATES + [{"name": "Canceled", "id": "s6"}, {"name": "Closed", "id": "s7"}]
    assert schema_mod.fetch_schema(FakeClient(states=states))["cancelled_ids"] == ["s6"]


# -- Verifying (030 T005, R4, FR-013) ----------------------------------------------------

@pytest.mark.parametrize("name", ["Verifying", "In Verification", "validating"])
def test_verifying_state_resolves_by_name_candidate(name):
    states = [{"name": "Todo", "id": "s1"}, {"name": "Doing", "id": "s2"},
              {"name": name, "id": "sv"}]
    assert schema_mod.fetch_schema(FakeClient(states=states))["states"]["verifying"] == "sv"


def test_require_writable_needs_no_done_state():
    """Done is the validator's: a project without it is writable (FR-013)."""
    states = [{"name": "Todo", "id": "s1"}, {"name": "In Progress", "id": "s2"},
              {"name": "Verifying", "id": "sv"}]
    schema_mod.require_writable(schema_mod.fetch_schema(FakeClient(states=states)))


def test_verifying_label_is_the_fallback_without_the_state():
    states = [{"name": "Todo", "id": "s1"}, {"name": "In Progress", "id": "s2"}]
    labels = [{"name": "dk:managed", "id": "l1"}, {"name": "dk:verifying", "id": "lv"}]
    sc = schema_mod.fetch_schema(FakeClient(states=states, labels=labels))
    assert "verifying" not in sc["states"]
    assert sc["verifying_label_id"] == "lv"
    schema_mod.require_writable(sc)  # no raise: the label carries it


def test_require_writable_fails_closed_without_state_or_label():
    """A ticked task with nowhere to go would silently stay in Todo."""
    states = [{"name": "Todo", "id": "s1"}, {"name": "In Progress", "id": "s2"},
              {"name": "Done", "id": "s3"}]
    with pytest.raises(ConfigError, match="dk:verifying"):
        schema_mod.require_writable(schema_mod.fetch_schema(FakeClient(states=states)))


def test_labels_endpoint_404_is_tolerated():
    class NoLabels(FakeClient):
        def list_labels(self):
            raise NotFoundError("404")
    sc = schema_mod.fetch_schema(NoLabels(states=STATES))
    assert sc["verifying_label_id"] is None
