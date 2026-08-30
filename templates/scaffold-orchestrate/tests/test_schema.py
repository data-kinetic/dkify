"""schema.fetch_schema — resilient to absent optional endpoints; require_writable."""

import pytest

from plane import schema as schema_mod
from plane.errors import NotFoundError, ConfigError


class FakeClient:
    def __init__(self, *, states, types=None, props=None, types_404=False, props_404=False):
        self._states = states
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


STATES = [{"name": "Backlog", "id": "s1"}, {"name": "In Progress", "id": "s2"},
          {"name": "Done", "id": "s3"}]


def test_fetch_tolerates_404_on_optional_endpoints():
    c = FakeClient(states=STATES, types_404=True, props_404=True)
    sc = schema_mod.fetch_schema(c)
    assert sc["states"] == {"todo": "s1", "doing": "s2", "done": "s3"}
    assert sc["work_item_type_id"] is None
    assert sc["properties"] == {}
    assert sc["custom_properties_available"] is False


def test_require_writable_passes_when_states_resolve():
    c = FakeClient(states=STATES)
    schema_mod.require_writable(schema_mod.fetch_schema(c))  # no raise


def test_require_writable_fails_closed_on_missing_state():
    c = FakeClient(states=[{"name": "Backlog", "id": "s1"}])  # no doing/done
    with pytest.raises(ConfigError):
        schema_mod.require_writable(schema_mod.fetch_schema(c))


def test_maps_custom_property_options():
    props = [{"display_name": "Risk", "id": "p1", "property_type": "dropdown",
              "options": [{"name": "High", "id": "o1"}]}]
    c = FakeClient(states=STATES, props=props)
    sc = schema_mod.fetch_schema(c)
    assert sc["properties"]["risk"]["options"]["high"] == "o1"
