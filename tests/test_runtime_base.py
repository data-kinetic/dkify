"""Tests for the vendored dk_runtime base package (config + db SQLite fallback)."""

import importlib.util
import sys
from pathlib import Path

import pytest

RUNTIME_BASE = (
    Path(__file__).resolve().parent.parent
    / "templates"
    / "scaffold-runtime-base"
)


@pytest.fixture
def dk_runtime(monkeypatch):
    """Import the vendored dk_runtime package from templates."""
    monkeypatch.syspath_prepend(str(RUNTIME_BASE))
    # Fresh import each test to respect monkeypatched sys.path.
    for mod in list(sys.modules):
        if mod == "dk_runtime" or mod.startswith("dk_runtime."):
            del sys.modules[mod]
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("pandas")
    import dk_runtime  # noqa

    return dk_runtime


def _make_pack(tmp_path: Path, slug: str = "gtm") -> Path:
    pack = tmp_path / f".dk-{slug}"
    pack.mkdir()
    (pack / "config.yaml").write_text(
        "name: proj\n"
        "outputs:\n  practices:\n    model: outputs/gtm\n"
        "db:\n  engine: postgres\n"
        f"  sqlite_fallback: .dk-{slug}/data/{slug}.db\n"
    )
    return pack


def test_pack_context_resolves_root(tmp_path, dk_runtime, monkeypatch):
    pack = _make_pack(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = dk_runtime.PackContext("gtm")
    assert ctx.root == pack
    assert ctx.repo_root == tmp_path
    assert ctx.config()["name"] == "proj"


def test_env_local_reader(tmp_path, dk_runtime, monkeypatch):
    _make_pack(tmp_path)
    (tmp_path / ".env.local").write_text('export GTM_DB_NAME="mydb"\nFOO=bar\n')
    monkeypatch.chdir(tmp_path)
    ctx = dk_runtime.PackContext("gtm")
    assert ctx.env("GTM_DB_NAME") == "mydb"
    assert ctx.env("FOO") == "bar"
    assert ctx.env("MISSING", "def") == "def"


def test_outputs_dir_created(tmp_path, dk_runtime, monkeypatch):
    _make_pack(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = dk_runtime.PackContext("gtm")
    out = ctx.outputs_dir("model")
    assert out.is_dir()
    assert out == tmp_path / "outputs" / "gtm"


def test_db_falls_back_to_sqlite_and_writes(tmp_path, dk_runtime, monkeypatch):
    import pandas as pd

    _make_pack(tmp_path)
    monkeypatch.chdir(tmp_path)
    ctx = dk_runtime.PackContext("gtm")
    db = dk_runtime.Database(ctx)
    # No reachable Postgres in tests -> sqlite.
    assert db.kind() == "sqlite"

    df = pd.DataFrame({"metric": ["arr"], "value": [42]})
    n = db.write_table("metrics", df, run_date="2026-06-24")
    assert n == 1

    # Idempotent re-write replaces the run's rows.
    n2 = db.write_table("metrics", df, run_date="2026-06-24")
    assert n2 == 1
    from sqlalchemy import text

    with db.engine().connect() as c:
        count = c.execute(text("select count(*) from metrics")).scalar()
    assert count == 1


def test_render_substitutes_tokens(tmp_path, dk_runtime):
    out = dk_runtime.render("ARR is {{ metrics.arr }} for {{ name }}", {"metrics": {"arr": "1M"}, "name": "x"})
    assert out == "ARR is 1M for x"
