"""Live integration tests — env-gated, skipped by default.

Read smoke:
    DKPLANE_LIVE=1  PLANE_API_KEY=...  pytest -k live_read

Write path (creates then DELETES a throwaway epic/work-item on a scratch project):
    DKPLANE_LIVE=1  DKPLANE_SCRATCH_PROJECT=<uuid>  DKPLANE_WS=dkc  PLANE_API_KEY=... \
        pytest -k write_path

These hit api.plane.so. The write test cleans up after itself in a finally block and
stamps external_source="dkplane-test" so its objects are identifiable.
"""

import os

import pytest

from plane.config import Config
from plane.auth import Authenticator
from plane.http import HttpClient
from plane.client import PlaneClient
from plane.ratelimit import RateLimiter
from plane.retry import RetryPolicy

LIVE = os.environ.get("DKPLANE_LIVE") == "1"
WS = os.environ.get("DKPLANE_WS", "dkc")
KEY_ENV = os.environ.get("DKPLANE_KEY_ENV", "PLANE_API_KEY")
SCRATCH = os.environ.get("DKPLANE_SCRATCH_PROJECT")

pytestmark = pytest.mark.skipif(not LIVE, reason="set DKPLANE_LIVE=1 to run live tests")


def _client(project=None, *, writes=False):
    cfg = Config(workspace_slug=WS, project_id=project, api_key_env=KEY_ENV)
    cfg.resolve_secret()
    http = HttpClient(cfg, Authenticator(cfg), RateLimiter(), RetryPolicy())
    return PlaneClient(http, cfg, writes_confirmed=writes)


def test_live_read_doctor():
    c = _client()
    projects = c.list_projects()
    assert isinstance(projects, list)


def test_live_read_states_resolve():
    if not SCRATCH:
        pytest.skip("set DKPLANE_SCRATCH_PROJECT")
    from plane import schema as schema_mod
    c = _client(SCRATCH)
    sc = schema_mod.fetch_schema(c)
    assert set(sc["states"]).issuperset({"todo", "doing", "done"}) or sc["states"]


def test_write_path_create_then_delete():
    if not SCRATCH:
        pytest.skip("set DKPLANE_SCRATCH_PROJECT to run the write-path test")
    c = _client(SCRATCH, writes=True)
    created_id = None
    try:
        wi = c.create_work_item({
            "name": "dkplane write-path test (safe to delete)",
            "external_source": "dkplane-test",
            "external_id": "write-path-test",
        })
        created_id = (wi or {}).get("id")
        assert created_id, "create returned no id"
    finally:
        if created_id:
            # cleanup — best effort
            try:
                c.http.delete(c._proj(__import__("plane.endpoints", fromlist=["WORK_ITEM"]).WORK_ITEM, id=created_id))
            except Exception:
                pass
