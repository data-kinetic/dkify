"""Stage = one Plane work item (DKOSPLAT-60).

Where a feature's stages come from: `load_stage_view` reads `dkify feature verify F
--json` and falls back to the stage-status.md headings on any failure, saying which
source it used (R5, FR-012). A fake `dkify` on PATH stands in for each dkify.

What the planner does with them: `build_plan` emits one `stage:F/<n>` work item per
stage under the epic, parents each task to its stage's item, is a no-op on re-run, and
under `stage_items: link-only` reports unlinked stages as `unmapped` (FR-011, FR-016).

The verbs around them: `link` adopts a hand-seeded item by `<PROJECT>-<seq>`, `ref`
prints that reference from the API, and `reconcile --merged` lands a merged item in
Verifying without `dk:in-flight` (FR-015, FR-016). No network, no creds.
"""

import json
import os
import stat
import textwrap

import pytest

from plane.errors import ConfigError
from plane.local import artifacts
from plane.local.artifacts import Stage, StageView, load_feature, load_stage_view
from plane.local.maptable import MapTable
from plane.sync import plan as planner, reconcile

STAGE_STATUS = textwrap.dedent("""\
    # Stage Status — demo

    **Current stage pointer**: Stage 2

    Stage 1 ✅  Stage 2 ⏳  Stage 3 ⏳

    ## Stage 1 — Foundation ✅
    ## Stage 2 — Stories ⏳
    ⏳ Stage 3: Polish
""")


def _v2_doc(**stage1):
    s1 = {"id": 1, "title": "Foundation", "state": "closed", "task_ids": ["T001", "T002"],
          "deferred_task_ids": [], "closure": "verified"}
    s1.update(stage1)
    return {"schema": "dk.stage-status.v2", "feature": "demo", "default_branch": "main",
            "stages": [s1,
                       {"id": 2, "title": "Stories", "state": "open", "task_ids": ["T003"],
                        "deferred_task_ids": [], "closure": "open"}]}


@pytest.fixture
def feature_dir(tmp_path):
    d = tmp_path / "proj" / ".dk" / "specs" / "demo"
    d.mkdir(parents=True)
    (d / "stage-status.md").write_text(STAGE_STATUS, encoding="utf-8")
    return str(d)


@pytest.fixture
def fake_dkify(tmp_path, monkeypatch):
    """Install `dkify` ahead of the system dirs on PATH; returns a writer for its body."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    monkeypatch.setenv("PATH", os.pathsep.join([str(bindir), "/usr/bin", "/bin"]))

    def install(body):
        exe = bindir / "dkify"
        exe.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        return exe
    return install


def _emit(tmp_path, doc):
    out = tmp_path / "view.json"
    out.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    return f'echo "$PWD $*" > "{tmp_path}/argv"\ncat "{out}"\n'


def test_dkify_view_supplies_task_ranges_and_evidence_closure(feature_dir, fake_dkify, tmp_path):
    fake_dkify(_emit(tmp_path, _v2_doc()))
    view = load_stage_view(feature_dir)

    assert view.stage_source == "dkify"
    assert view.closure_source == "evidence"
    assert view.task_parents_mapped is True
    assert view.reason is None
    assert [(s.sid, s.title, s.task_ids, s.closure, s.closed) for s in view.stages] == [
        ("1", "Foundation", ["T001", "T002"], "verified", True),
        ("2", "Stories", ["T003"], "open", False),
    ]
    # Run from the project root, for this feature.
    cwd, argv = (tmp_path / "argv").read_text().strip().split(" ", 1)
    assert os.path.realpath(cwd) == os.path.realpath(tmp_path / "proj")
    assert argv == "feature verify demo --json"


def test_claimed_closure_is_reported_not_upgraded(feature_dir, fake_dkify, tmp_path):
    fake_dkify(_emit(tmp_path, _v2_doc(closure="claimed")))
    view = load_stage_view(feature_dir)
    assert view.closure_source == "evidence"
    assert view.stages[0].closure == "claimed"
    assert view.stages[0].closed is True


def test_view_without_closure_uses_the_mark(feature_dir, fake_dkify, tmp_path):
    doc = _v2_doc()
    for s in doc["stages"]:
        del s["closure"]
    fake_dkify(_emit(tmp_path, doc))
    view = load_stage_view(feature_dir)
    assert view.stage_source == "dkify"
    assert view.task_parents_mapped is True
    assert view.closure_source == "mark"
    assert "closure" in view.reason
    assert [s.closed for s in view.stages] == [True, False]


def _assert_headings(view):
    assert view.stage_source == "headings"
    assert view.closure_source == "mark"
    assert view.task_parents_mapped is False
    assert [(s.sid, s.title, s.closed, s.task_ids, s.closure) for s in view.stages] == [
        ("1", "Foundation", True, [], None),
        ("2", "Stories", False, [], None),
        ("3", "Polish", False, [], None),
    ]


def test_no_dkify_on_path_falls_back_to_headings(feature_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert view.reason == "dkify not on PATH"


def test_older_dkify_without_feature_verify_falls_back_to_headings(feature_dir, fake_dkify):
    # Before Stage 2 merges, typer rejects the unknown command with exit 2 -- this is
    # its stderr verbatim, usage first and the error boxed.
    fake_dkify(textwrap.dedent("""\
        cat >&2 <<'OUT'
        Usage: dkify feature [OPTIONS] COMMAND [ARGS]...
        Try 'dkify feature --help' for help.
        ╭─ Error ──────────────────────────────────────╮
        │ No such command 'verify'.                    │
        ╰──────────────────────────────────────────────╯
        OUT
        exit 2
    """))
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert view.reason == "`dkify feature verify` exited 2: No such command 'verify'."


def test_nonzero_exit_without_stderr_falls_back(feature_dir, fake_dkify):
    fake_dkify("exit 1\n")
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert view.reason == "`dkify feature verify` exited 1"


@pytest.mark.parametrize("payload", ["not json", {"schema": "dk.stage-status.v2"},
                                     {"stages": [{"title": "no id"}]}, {"stages": ["x"]}])
def test_unreadable_output_falls_back(feature_dir, fake_dkify, tmp_path, payload):
    fake_dkify(_emit(tmp_path, payload))
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert view.reason.startswith("`dkify feature verify --json` output unreadable")


def test_timeout_falls_back(feature_dir, fake_dkify, monkeypatch):
    monkeypatch.setattr(artifacts, "STAGE_VIEW_TIMEOUT", 0.2)
    fake_dkify("sleep 5\n")
    view = load_stage_view(feature_dir)
    _assert_headings(view)
    assert "timed out" in view.reason


def test_missing_stage_status_is_an_empty_view(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    d = tmp_path / "specs" / "none"
    d.mkdir(parents=True)
    view = load_stage_view(str(d))
    assert view.stages == []
    assert view.stage_source == "headings"


# -- the planner: one work item per stage (FR-011, FR-016) --------------------------

TASKS = textwrap.dedent("""\
    # Tasks
    - [x] T001 Scaffold
    - [x] T002 Wire it
    - [x] T003 First story
    - [ ] T004 Second story
    - [ ] T005 Polish
""")

STATES = {"states": {"todo": "s-todo", "doing": "s-doing", "verifying": "s-ver"},
          "properties": {}}
LABEL_ONLY = {"states": {"todo": "s-todo", "doing": "s-doing"},
              "verifying_label_id": "l-ver", "properties": {}}


def _view(closure_source="evidence", closure1="verified"):
    """Three stages from dkify: 1 verified, 2 open with a ticked task, 3 untouched."""
    return StageView(
        stages=[Stage("1", "Foundation", closed=True, task_ids=["T001", "T002"],
                      closure=closure1),
                Stage("2", "Stories", task_ids=["T003", "T004"], closure="open"),
                Stage("3", "Polish", task_ids=["T005"], closure="open")],
        stage_source="dkify", closure_source=closure_source, task_parents_mapped=True)


@pytest.fixture
def feat(tmp_path):
    d = tmp_path / "specs" / "demo"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text(TASKS, encoding="utf-8")
    (d / "stage-status.md").write_text(STAGE_STATUS, encoding="utf-8")
    return load_feature(str(tmp_path / "specs"), "demo")


def _map(tmp_path, cache=STATES, links=()):
    mt = MapTable(str(tmp_path / "map.yaml"))
    mt.set_schema_cache(cache)
    for ref, pid in links:
        mt.upsert(ref, plane_type="epic" if ref.startswith("specs/") and ref.endswith("/")
                  else "work_item", plane_id=pid, etag="t0")
    return mt


def _by_ref(actions):
    return {a.local_ref: a for a in actions}


def test_fresh_plan_is_epic_then_one_item_per_stage_then_tasks(feat, tmp_path):
    actions, conflicts, report = planner.build_plan(feat, {}, _map(tmp_path),
                                                    stage_view=_view())
    assert not conflicts
    assert [a.local_ref for a in actions] == [
        "specs/demo/", "stage:demo/1", "stage:demo/2", "stage:demo/3",
        *(f"specs/demo/tasks.md#T00{n}" for n in range(1, 6))]
    assert all(a.plane_type != "cycle" and "cycle" not in a.op for a in actions)

    by = _by_ref(actions)
    assert [by[f"stage:demo/{n}"].payload["name"] for n in "123"] == [
        "demo · Stage 1 — Foundation", "demo · Stage 2 — Stories", "demo · Stage 3 — Polish"]
    # verified -> Verifying, a ticked task -> doing, else todo; never Done
    assert [by[f"stage:demo/{n}"].payload["state"] for n in "123"] == [
        "s-ver", "s-doing", "s-todo"]
    # the epic does not exist yet: every stage names it by ref, the push fills the id
    for n in "123":
        assert by[f"stage:demo/{n}"].parent_ref == "specs/demo/"
        assert "parent" not in by[f"stage:demo/{n}"].payload
    assert {tid: by[f"specs/demo/tasks.md#{tid}"].parent_ref
            for tid in ("T001", "T002", "T003", "T004", "T005")} == {
        "T001": "stage:demo/1", "T002": "stage:demo/1", "T003": "stage:demo/2",
        "T004": "stage:demo/2", "T005": "stage:demo/3"}

    assert report["stage_count"] == 3
    assert report["unmapped"] == []
    assert (report["stage_source"], report["closure_source"],
            report["task_parents_mapped"], report["stage_view_reason"]) == (
        "dkify", "evidence", True, None)


def test_known_parents_are_written_as_ids(feat, tmp_path):
    mt = _map(tmp_path, links=[("specs/demo/", "e1"), ("stage:demo/2", "w-s2")])
    remote = {"w-s2": {"id": "w-s2", "state": {"id": "s-doing"}, "parent": "e1"}}
    actions, _, _ = planner.build_plan(feat, remote, mt, stage_view=_view())
    by = _by_ref(actions)
    assert by["stage:demo/1"].payload["parent"] == "e1"
    assert by["stage:demo/1"].parent_ref is None
    assert by["specs/demo/tasks.md#T003"].payload["parent"] == "w-s2"
    assert by["specs/demo/tasks.md#T001"].parent_ref == "stage:demo/1"


def test_claimed_closure_is_not_verifying(feat, tmp_path):
    """A ✅ the evidence calls `claimed` is not proof: the stage stays `doing`."""
    actions, _, _ = planner.build_plan(feat, {}, _map(tmp_path),
                                       stage_view=_view(closure1="claimed"))
    assert _by_ref(actions)["stage:demo/1"].payload["state"] == "s-doing"


def test_mark_closure_uses_the_check(feat, tmp_path):
    actions, _, _ = planner.build_plan(feat, {}, _map(tmp_path),
                                       stage_view=_view(closure_source="mark", closure1=None))
    assert _by_ref(actions)["stage:demo/1"].payload["state"] == "s-ver"


def test_closed_stage_without_a_verifying_state_gets_the_label(feat, tmp_path):
    actions, _, _ = planner.build_plan(feat, {}, _map(tmp_path, LABEL_ONLY),
                                       stage_view=_view())
    s1 = _by_ref(actions)["stage:demo/1"].payload
    assert "state" not in s1 and s1["labels"] == ["l-ver"]


def test_headings_view_parents_tasks_to_the_epic_and_says_why(feat, tmp_path):
    """No task ranges (dkify missing): stages still land, tasks stay under the epic."""
    mt = _map(tmp_path, links=[("specs/demo/", "e1")])
    actions, _, report = planner.build_plan(feat, {}, mt)      # no view: the headings
    by = _by_ref(actions)
    assert [by[f"stage:demo/{n}"].payload["state"] for n in "123"] == [
        "s-ver", "s-todo", "s-todo"]                            # ✅ mark on stage 1
    assert all(by[f"specs/demo/tasks.md#T00{n}"].payload["parent"] == "e1"
               for n in range(1, 6))
    assert report["stage_source"] == "headings"
    assert report["task_parents_mapped"] is False
    assert report["stage_view_reason"]


class _RecordingClient:
    """Stands in for PlaneClient: remembers every create body, serves them back."""

    def __init__(self):
        self.n = 0
        self.remote = {}
        self.writes = []

    def iter_work_items(self, **kw):
        assert "parent" in kw["fields"]
        return iter(dict(v) for v in self.remote.values())

    def completed_states(self):
        return {}

    def cancelled_states(self):
        return {}

    def _made(self, kind, body):
        self.n += 1
        pid = f"{kind}{self.n}"
        self.writes.append(("create", pid, dict(body)))
        self.remote[pid] = {"id": pid, "name": body.get("name"),
                            "state": {"id": body.get("state")},
                            "labels": body.get("labels") or [],
                            "parent": body.get("parent"), "updated_at": "t0"}
        return {"id": pid, "updated_at": "t0"}

    def create_epic(self, body):
        pid = self._made("e", body)
        del self.remote[pid["id"]]          # epics are not work items
        return pid

    def create_work_item(self, body):
        return self._made("w", body)

    def patch_work_item(self, wid, body):
        self.writes.append(("patch", wid, dict(body)))
        self.remote[wid].update(body)
        return {"id": wid, "updated_at": "t0"}


def test_one_push_parents_everything_and_a_second_is_a_no_op(feat, tmp_path):
    mt = _map(tmp_path)
    c = _RecordingClient()
    res = reconcile.sync(c, feat, mt, dry_run=False, stage_view=_view())
    assert not res.get("errors")
    ids = {l["local_ref"]: l["plane_id"] for l in mt.links()}
    bodies = {pid: body for _, pid, body in c.writes}

    epic = ids["specs/demo/"]
    for n in "123":
        assert bodies[ids[f"stage:demo/{n}"]]["parent"] == epic
    for tid, stage in [("T001", 1), ("T002", 1), ("T003", 2), ("T004", 2), ("T005", 3)]:
        assert bodies[ids[f"specs/demo/tasks.md#{tid}"]]["parent"] == ids[f"stage:demo/{stage}"]

    # Keyed by local_ref, never by title: renaming the stage in Plane changes nothing.
    c.remote[ids["stage:demo/1"]]["name"] = "renamed by hand"
    c.writes.clear()
    again = reconcile.sync(c, feat, mt, dry_run=False, stage_view=_view())
    assert again["planned"] == [] and c.writes == []


def test_a_new_stage_reparents_an_already_linked_task(feat, tmp_path):
    """T003 exists under the epic; its stage item is new -- one push moves it."""
    mt = _map(tmp_path, links=[("specs/demo/", "e1"), ("specs/demo/tasks.md#T003", "w3")])
    c = _RecordingClient()
    c.remote["w3"] = {"id": "w3", "name": None, "state": {"id": "s-todo"},
                      "labels": [], "parent": "e1", "updated_at": "t0"}
    view = StageView(stages=[Stage("2", "Stories", task_ids=["T003"], closure="open")],
                     stage_source="dkify", closure_source="evidence",
                     task_parents_mapped=True)
    feat.tasks = [t for t in feat.tasks if t.tid == "T003"]
    feat.tasks[0].done = False
    reconcile.sync(c, feat, mt, dry_run=False, stage_view=view)
    stage_id = mt.get("stage:demo/2")["plane_id"]
    assert ("patch", "w3", {"parent": stage_id}) in c.writes


def test_a_hand_seeded_stage_is_updated_not_duplicated(feat, tmp_path):
    """stage:demo/2 was linked to DKOSPLAT-61: its state moves, its name stays."""
    mt = _map(tmp_path, links=[("specs/demo/", "e1"), ("stage:demo/2", "w61")])
    remote = {"w61": {"id": "w61", "name": "DKOSPLAT-61 hand-written",
                      "state": {"id": "s-todo"}, "labels": [], "parent": "e-other",
                      "updated_at": "t0"}}
    actions, conflicts, _ = planner.build_plan(feat, remote, mt, stage_view=_view())
    s2 = [a for a in actions if a.local_ref == "stage:demo/2"]
    assert len(s2) == 1 and s2[0].op == "patch_work_item" and s2[0].plane_id == "w61"
    assert s2[0].payload == {"state": "s-doing", "parent": "e1"}
    assert not conflicts


def test_link_only_creates_no_stage_item_and_reports_unmapped(feat, tmp_path):
    mt = _map(tmp_path, links=[("specs/demo/", "e1"), ("stage:demo/2", "w61")])
    remote = {"w61": {"id": "w61", "state": {"id": "s-doing"}, "parent": "e1"}}
    actions, _, report = planner.build_plan(feat, remote, mt, stage_view=_view(),
                                            stage_items="link-only")
    assert not any(a.local_ref.startswith("stage:") for a in actions)
    assert report["unmapped"] == ["stage:demo/1", "stage:demo/3"]
    assert report["stage_items"] == "link-only"
    by = _by_ref(actions)
    # the linked stage still parents its tasks; the unmapped ones fall back to the epic
    assert by["specs/demo/tasks.md#T003"].payload["parent"] == "w61"
    assert by["specs/demo/tasks.md#T001"].payload["parent"] == "e1"
    assert by["specs/demo/tasks.md#T005"].payload["parent"] == "e1"


def test_task_items_none_plans_no_task_items_and_stages_carry_progress(feat, tmp_path):
    """`task_items: none`: tasks stay in tasks.md. Even a task item a past push made is
    left alone, and each stage's status still follows its tasks."""
    mt = _map(tmp_path, links=[("specs/demo/", "e1"), ("specs/demo/tasks.md#T001", "w1")])
    remote = {"w1": {"id": "w1", "state": {"id": "s-todo"}, "parent": "e1"}}
    actions, _, report = planner.build_plan(feat, remote, mt, stage_view=_view(),
                                            task_items="none")
    assert [a.local_ref for a in actions] == ["stage:demo/1", "stage:demo/2", "stage:demo/3"]
    assert [a.payload["state"] for a in actions] == ["s-ver", "s-doing", "s-todo"]
    assert report["task_items"] == "none" and report["task_count"] == 5


def test_unknown_task_items_value_is_refused(feat, tmp_path):
    with pytest.raises(ConfigError, match="task_items"):
        planner.build_plan(feat, {}, _map(tmp_path), task_items="skip")


def test_cached_completed_ids_alone_leave_a_done_item_alone(feat, tmp_path):
    """The planner also honours the schema cache's `completed_ids` when no live set is
    passed: an item in Done gets no status patch, and the report names it."""
    mt = _map(tmp_path, dict(STATES, completed_ids=["s-done"]),
              links=[("specs/demo/", "e1"), ("stage:demo/1", "w1")])
    remote = {"w1": {"id": "w1", "state": {"id": "s-done"}, "labels": [], "parent": "e1"}}
    actions, _, report = planner.build_plan(feat, remote, mt, stage_view=_view())
    assert [a for a in actions if a.plane_id == "w1"] == []
    assert report["done_left_alone"] == [{
        "local_ref": "stage:demo/1", "plane_id": "w1",
        "reason": "already Done (validator-owned); state left alone"}]


def test_unknown_stage_items_value_is_refused(feat, tmp_path):
    with pytest.raises(ConfigError, match="stage_items"):
        planner.build_plan(feat, {}, _map(tmp_path), stage_items="cycle")


class _DryRunHTTP:
    class _L:
        def snapshot(self):
            return {"remaining": 59, "reset": None}

    limiter = _L()

    def get(self, path, *, fields=None, expand=None):
        return []

    def post(self, *a):
        raise AssertionError("dry run wrote")

    patch = delete = post


@pytest.mark.parametrize("stage_items,expected_stage_creates,unmapped", [
    ("create", 3, []),
    # nothing is linked: under link-only the epic is not created either
    ("link-only", 0, ["specs/demo/", "stage:demo/1", "stage:demo/2", "stage:demo/3"]),
])
def test_cli_dry_run_push_plans_stage_items(feat, tmp_path, monkeypatch, capsys,
                                            fake_dkify, stage_items,
                                            expected_stage_creates, unmapped):
    """`push --dry-run --json` loads the stage view itself and honours --stage-items."""
    import yaml
    from plane import cli

    view = _v2_doc()
    view["stages"].append({"id": 3, "title": "Polish", "state": "open",
                           "task_ids": ["T005"], "deferred_task_ids": [], "closure": "open"})
    fake_dkify(_emit(tmp_path, view))
    monkeypatch.setenv("PLANE_API_KEY", "test-key")
    monkeypatch.setattr(cli, "HttpClient", lambda *a, **k: _DryRunHTTP())
    map_path = tmp_path / "map.yaml"
    map_path.write_text(yaml.safe_dump({"version": 1, "writes_confirmed": True,
                                        "links": [], "schema_cache": STATES}))
    rc = cli.main(["push", "--dry-run", "--json", "--feature", "demo",
                   "--workspace", "dkc", "--project", "p1", "--map", str(map_path),
                   "--specs-root", str(tmp_path / "specs"), "--stage-items", stage_items])
    out = json.loads(capsys.readouterr().out)
    if stage_items == "link-only":      # nothing is linked: refused, with the plan attached
        assert rc == 7 and out["error"]["kind"] == "unmapped", out
        result = out["partial"]
    else:
        assert rc == 0, out
        result = out["result"]
    planned = result["planned"]
    stage_creates = [a for a in planned if a["local_ref"].startswith("stage:")]
    assert len(stage_creates) == expected_stage_creates
    assert not any(a["plane_type"] == "cycle" for a in planned)
    report = result["report"]
    assert report["unmapped"] == unmapped
    assert report["stage_source"] == "dkify"
    assert {a["local_ref"]: a["parent_ref"] for a in planned}["specs/demo/tasks.md#T003"] == (
        "stage:demo/2" if stage_items == "create" else None)
    epic_created = any(a["op"] == "create_epic" for a in planned)
    assert epic_created == (stage_items == "create")


def test_cli_dry_run_push_with_task_items_none(feat, tmp_path, monkeypatch, capsys,
                                               fake_dkify):
    import yaml
    from plane import cli

    fake_dkify(_emit(tmp_path, _v2_doc()))
    monkeypatch.setenv("PLANE_API_KEY", "test-key")
    monkeypatch.setattr(cli, "HttpClient", lambda *a, **k: _DryRunHTTP())
    map_path = tmp_path / "map.yaml"
    map_path.write_text(yaml.safe_dump({"version": 1, "writes_confirmed": True,
                                        "links": [], "schema_cache": STATES}))
    rc = cli.main(["push", "--dry-run", "--json", "--feature", "demo",
                   "--workspace", "dkc", "--project", "p1", "--map", str(map_path),
                   "--specs-root", str(tmp_path / "specs"), "--task-items", "none"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0, out
    assert [a["local_ref"] for a in out["result"]["planned"]] == [
        "specs/demo/", "stage:demo/1", "stage:demo/2"]
    assert out["result"]["report"]["task_items"] == "none"


def test_exit_gate_sc004_three_stage_dry_run(feat, tmp_path, monkeypatch, capsys, fake_dkify):
    """SC-004, the DKOSPLAT-60 exit gate: a dry run against a 3-stage feature plans 3 stage
    items under the epic, every task under its stage, zero cycles and zero Done-group states
    — with a completed state present in the project, so "zero" is a refusal, not an absence."""
    import yaml
    from plane import cli

    view = _v2_doc()
    view["stages"][1]["task_ids"] = ["T003", "T004"]
    view["stages"].append({"id": 3, "title": "Polish", "state": "open",
                           "task_ids": ["T005"], "deferred_task_ids": [], "closure": "open"})
    fake_dkify(_emit(tmp_path, view))
    monkeypatch.setenv("PLANE_API_KEY", "test-key")
    monkeypatch.setattr(cli, "HttpClient", lambda *a, **k: _DryRunHTTP())
    cache = dict(STATES, completed_ids=["s-done"])
    map_path = tmp_path / "map.yaml"
    map_path.write_text(yaml.safe_dump({"version": 1, "writes_confirmed": True,
                                        "links": [], "schema_cache": cache}))
    rc = cli.main(["push", "--dry-run", "--json", "--feature", "demo",
                   "--workspace", "dkc", "--project", "p1", "--map", str(map_path),
                   "--specs-root", str(tmp_path / "specs")])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0, out
    planned = out["result"]["planned"]
    parents = {a["local_ref"]: a["parent_ref"] for a in planned}

    stages = sorted(r for r in parents if r.startswith("stage:"))
    assert stages == ["stage:demo/1", "stage:demo/2", "stage:demo/3"]
    assert all(parents[s] == "specs/demo/" for s in stages)
    assert {r.rsplit("#", 1)[1]: p for r, p in parents.items() if "#" in r} == {
        "T001": "stage:demo/1", "T002": "stage:demo/1",
        "T003": "stage:demo/2", "T004": "stage:demo/2", "T005": "stage:demo/3"}
    assert [a for a in planned if a["plane_type"] == "cycle"] == []
    states = {a["local_ref"]: a["payload"].get("state") for a in planned}
    assert [r for r, s in states.items() if s in cache["completed_ids"]] == []
    assert states["stage:demo/1"] == "s-ver"   # the verified stage lands in Verifying


# -- the verbs: link, ref, reconcile --merged (FR-015, FR-016) ------------------------

PLANE_STATES = [{"id": "s-todo", "name": "Todo", "group": "unstarted"},
                {"id": "s-doing", "name": "In Progress", "group": "started"},
                {"id": "s-ver", "name": "Verifying", "group": "started"},
                {"id": "s-done", "name": "Done", "group": "completed"}]
PLANE_LABELS = [{"id": "l-fly", "name": "dk:in-flight"}, {"id": "l-ver", "name": "dk:verifying"},
                {"id": "l-x", "name": "customer"}]


class _PlaneHTTP:
    """A bound Plane project, DKOSPLAT: serves GETs, records PATCHes, refuses the rest."""

    limiter = _DryRunHTTP._L()

    def __init__(self, items, identifier="DKOSPLAT"):
        self.items = {i["id"]: dict(i) for i in items}
        self.identifier = identifier
        self.gets = []
        self.patches = []

    def get(self, path, *, fields=None, expand=None):
        from plane.errors import NotFoundError
        self.gets.append((path, fields))
        base = path.split("?")[0]
        if base.endswith("/projects/p1/"):
            return {"id": "p1", "identifier": self.identifier}
        if "/projects/" not in base and "/work-items/" in base:
            # get work item by identifier: workspaces/<slug>/work-items/<PROJECT>-<seq>/
            ref = base.rstrip("/").rsplit("/", 1)[1]
            for i in self.items.values():
                if ref == f"{self.identifier}-{i.get('sequence_id')}":
                    return dict(i)
            raise NotFoundError(f"no work item {ref}", http_status=404)
        if base.endswith("/work-items/"):
            return [dict(i) for i in self.items.values()]
        if "/work-items/" in base:
            wid = base.rstrip("/").rsplit("/", 1)[1]
            if wid not in self.items:
                raise NotFoundError(f"no work item {wid}", http_status=404)
            return dict(self.items[wid])
        if base.endswith("/labels/"):
            return PLANE_LABELS
        if base.endswith("/states/"):
            return PLANE_STATES
        raise AssertionError(f"unexpected GET {path}")

    def patch(self, path, body):
        wid = path.rstrip("/").rsplit("/", 1)[1]
        self.patches.append((wid, dict(body)))
        self.items[wid].update(body)
        return {"id": wid, "updated_at": "t1"}

    def post(self, *a):
        raise AssertionError("unexpected POST")

    delete = post


ITEMS = [{"id": "w60", "name": "Stage one", "sequence_id": 60},
         {"id": "w61", "name": "DKOSPLAT-61 hand-written", "sequence_id": 61}]


@pytest.fixture
def plane(tmp_path, monkeypatch, capsys):
    """Run the CLI against a `_PlaneHTTP`; returns (rc, envelope, http, map path)."""
    import yaml
    from plane import cli

    monkeypatch.setenv("PLANE_API_KEY", "test-key")
    map_path = tmp_path / "map.yaml"

    def run(argv, *, items=ITEMS, links=(), cache=STATES, bound=True, identifier="DKOSPLAT"):
        http = _PlaneHTTP(items, identifier)
        monkeypatch.setattr(cli, "HttpClient", lambda *a, **k: http)
        if not map_path.exists():
            map_path.write_text(yaml.safe_dump({
                "version": 1, "writes_confirmed": True,
                "binding": {"workspace_slug": "dkc", "project_id": "p1"} if bound else {},
                "links": [{"local_ref": r, "plane_id": pid,
                           "plane_type": "epic" if r.endswith("/") else "work_item"}
                          for r, pid in links],
                "schema_cache": cache}))
        rc = cli.main(argv + ["--json", "--map", str(map_path),
                              "--specs-root", str(tmp_path / "specs")])
        captured = capsys.readouterr()
        run.stderr = captured.err
        return rc, json.loads(captured.out), http, map_path

    return run


def test_link_adopts_a_hand_seeded_item_by_identifier_and_sequence_id(feat, tmp_path, plane):
    rc, out, http, map_path = plane(["link", "stage:demo/2", "DKOSPLAT-61"])
    assert rc == 0, out
    assert out["result"] == {"local_ref": "stage:demo/2", "ref": "DKOSPLAT-61",
                             "plane_id": "w61", "previous_plane_id": None,
                             "shared_with": []}
    # one direct fetch by identifier; the project's work items are never listed
    assert [p.split("?")[0] for p, _ in http.gets
            if "/work-items/" in p] == ["api/v1/workspaces/dkc/work-items/DKOSPLAT-61/"]
    mt = MapTable.load(str(map_path))
    assert mt.get("stage:demo/2")["plane_id"] == "w61"

    # The next push updates the adopted item rather than creating a second stage 2.
    mt.upsert("specs/demo/", plane_type="epic", plane_id="e1")
    remote = {"w61": {"id": "w61", "state": {"id": "s-todo"}, "parent": None}}
    actions, _, _ = planner.build_plan(feat, remote, mt, stage_view=_view())
    s2 = [a for a in actions if a.local_ref == "stage:demo/2"]
    assert [(a.op, a.plane_id) for a in s2] == [("patch_work_item", "w61")]


@pytest.mark.parametrize("ref,identifier", [("DKOSPLAT-99", "DKOSPLAT"),   # no such seq
                                            ("DKOSPLAT-61", "OTHER")])     # other project
def test_link_an_unknown_reference_exits_1_and_writes_nothing(plane, ref, identifier):
    rc, out, _, map_path = plane(["link", "stage:demo/2", ref], identifier=identifier)
    assert rc == 1 and out["error"]["kind"] == "unknown_ref"
    assert MapTable.load(str(map_path)).get("stage:demo/2") is None


def test_link_without_a_binding_exits_2(plane):
    rc, out, _, _ = plane(["link", "stage:demo/2", "DKOSPLAT-61"], bound=False)
    assert rc == 2 and "binding" in out["error"]["message"]


@pytest.mark.parametrize("argv", [["link", "specs/demo/tasks.md#T001", "DKOSPLAT-61"],
                                  ["link", "specs/demo", "DKOSPLAT-61"],
                                  ["link", "stage:demo/2", "61"],
                                  ["link", "stage:demo/2"]])
def test_link_refuses_malformed_arguments(plane, argv):
    rc, out, _, _ = plane(argv)
    assert rc == 2 and out["error"]["kind"] == "bad_args"


def test_link_lets_several_stages_share_one_item(feat, plane):
    """S2 and S3 are both tracked by DKOSPLAT-77: the second link is allowed and says so."""
    items = ITEMS + [{"id": "w77", "name": "DKOSPLAT-77 hand-written", "sequence_id": 77}]
    rc, out, _, map_path = plane(["link", "stage:demo/3", "DKOSPLAT-77"], items=items,
                                 links=[("specs/demo/", "e1"), ("stage:demo/2", "w77")])
    assert rc == 0, out
    assert out["result"]["shared_with"] == ["stage:demo/2"]
    mt = MapTable.load(str(map_path))
    assert mt.get("stage:demo/3")["plane_id"] == "w77"

    # The push plans the shared item once, with one status for both stages: S2 has a
    # ticked task and S3 none, so the item is `doing`. Nothing is created for S3, and
    # every task of either stage hangs on the one item.
    remote = {"w77": {"id": "w77", "name": "DKOSPLAT-77 hand-written",
                      "state": {"id": "s-todo"}, "labels": [], "parent": "e1"}}
    actions, conflicts, report = planner.build_plan(feat, remote, mt, stage_view=_view(),
                                                    stage_items="link-only")
    on_77 = [a for a in actions if a.plane_id == "w77"]
    assert [(a.op, a.local_ref, a.payload) for a in on_77] == [
        ("patch_work_item", "stage:demo/2", {"state": "s-doing"})]
    assert not any(a.op == "create_work_item" and a.local_ref.startswith("stage:")
                   for a in actions)
    by = _by_ref(actions)
    assert {t: by[f"specs/demo/tasks.md#{t}"].payload["parent"]
            for t in ("T003", "T004", "T005")} == {"T003": "w77", "T004": "w77", "T005": "w77"}
    assert report["shared_stage_items"] == {"w77": ["stage:demo/2", "stage:demo/3"]}
    assert not conflicts

    # Once it is `doing`, a second push leaves it alone: no flip-flop between the stages,
    # and it is never renamed after either of them.
    remote["w77"]["state"] = {"id": "s-doing"}
    actions, _, _ = planner.build_plan(feat, remote, mt, stage_view=_view(),
                                       stage_items="link-only")
    assert [a for a in actions if a.plane_id == "w77"] == []


@pytest.mark.parametrize("canons,expected", [
    (["verifying", "verifying"], "verifying"),
    (["verifying", "doing"], "doing"),
    (["verifying", "todo"], "doing"),
    (["todo", "todo"], "todo"),
    (["doing", "todo"], "doing"),
])
def test_a_shared_item_is_verifying_only_when_every_stage_is(canons, expected):
    from plane.sync import diff
    assert diff.shared_stage_status(canons) == expected


@pytest.mark.parametrize("local_ref,holder", [
    ("stage:demo/2", "specs/demo/tasks.md#T001"),   # a stage onto a task's item
    ("stage:demo/2", "specs/demo/"),                # a stage onto the epic
    ("specs/demo/", "stage:demo/1"),                # the epic onto a stage's item
])
def test_link_refuses_sharing_that_is_not_stage_with_stage(plane, local_ref, holder):
    rc, out, _, map_path = plane(["link", local_ref, "DKOSPLAT-61"], links=[(holder, "w61")])
    assert rc == 7 and out["error"]["kind"] == "conflict"
    assert holder in out["error"]["message"]
    assert MapTable.load(str(map_path)).get(local_ref) is None


def test_link_adopts_an_existing_epic(feat, plane):
    """The feature's epic (`specs/<F>/`) can be linked too, so push creates no second."""
    items = ITEMS + [{"id": "w59", "name": "dkv3 fortnight", "sequence_id": 59}]
    rc, out, _, map_path = plane(["link", "specs/demo/", "DKOSPLAT-59"], items=items)
    assert rc == 0, out
    mt = MapTable.load(str(map_path))
    assert (mt.get("specs/demo/")["plane_id"], mt.get("specs/demo/")["plane_type"]) == (
        "w59", "epic")

    actions, _, report = planner.build_plan(feat, {}, mt, stage_view=_view())
    assert not any(a.op == "create_epic" for a in actions)
    assert report["epic_exists"] is True
    assert all(_by_ref(actions)[f"stage:demo/{n}"].payload["parent"] == "w59" for n in "123")


def test_link_dry_run_leaves_the_map_alone(plane):
    rc, out, _, map_path = plane(["link", "stage:demo/2", "DKOSPLAT-61", "--dry-run"])
    assert rc == 0 and out["dry_run"] is True and out["result"]["plane_id"] == "w61"
    assert MapTable.load(str(map_path)).get("stage:demo/2") is None


@pytest.mark.parametrize("target", ["w61", "stage:demo/2"])
def test_ref_prints_the_reference_from_the_api(plane, target):
    rc, out, http, _ = plane(["ref", target, "--subject", "feat(plane): stage items"],
                             links=[("stage:demo/2", "w61")])
    assert rc == 0, out
    assert out["result"] == {"ref": "DKOSPLAT-61", "plane_id": "w61",
                             "pr_title": "[DKOSPLAT-61] feat(plane): stage items"}
    assert http.patches == []


def test_ref_of_an_unknown_item_exits_1(plane):
    rc, out, _, _ = plane(["ref", "w404"])
    assert rc == 1 and out["error"]["kind"] == "unknown_ref"


# reconcile, like push, takes the binding from the skill's flags
BOUND = ["--workspace", "dkc", "--project", "p1"]
MERGED = [{"id": "w61", "sequence_id": 61, "state": "s-doing", "labels": ["l-fly", "l-x"]}]


@pytest.mark.parametrize("cache,expected", [
    (STATES, {"state": "s-ver", "labels": ["l-x"]}),
    # no Verifying state: the item keeps its state and carries dk:verifying (FR-013)
    (LABEL_ONLY, {"labels": ["l-x", "l-ver"]}),
])
def test_reconcile_moves_a_merged_item_to_verifying_and_drops_in_flight(
        feat, plane, cache, expected):
    rc, out, http, map_path = plane(
        ["reconcile", *BOUND, "--feature", "demo", "--merged", "DKOSPLAT-61"],
        items=MERGED, cache=cache)
    assert rc == 0, out
    assert http.patches == [("w61", expected)]
    assert out["result"]["delivered"] == [{"target": "DKOSPLAT-61", "plane_id": "w61",
                                           "patch": expected, "applied": True}]
    assert out["dry_run"] is False

    # Idempotent: an item already in Verifying without dk:in-flight is left alone.
    rc, out, http, _ = plane(["reconcile", *BOUND, "--feature", "demo", "--merged", "w61"],
                             items=[{**MERGED[0], **expected}], cache=cache)
    assert rc == 0 and http.patches == []
    assert out["result"]["delivered"][0]["patch"] == {}


def test_reconcile_merged_dry_run_patches_nothing(feat, plane):
    rc, out, http, _ = plane(["reconcile", *BOUND, "--feature", "demo", "--merged", "w61",
                              "--dry-run"], items=MERGED)
    assert rc == 0 and http.patches == []
    assert out["result"]["delivered"][0]["applied"] is False
    assert out["dry_run"] is True


def test_reconcile_never_moves_a_merged_item_to_done(feat, plane):
    """A cache that maps Verifying onto a completed state is refused by the Done guard."""
    wrong = {**STATES, "states": {**STATES["states"], "verifying": "s-done"}}
    rc, out, http, _ = plane(["reconcile", *BOUND, "--feature", "demo", "--merged", "w61"],
                             items=MERGED, cache=wrong)
    assert out["error"]["kind"] == "done_state_refused"
    assert http.patches == []


# -- Nick's seeded DKOSPLAT project: no duplicates (PR #501 review) -------------------
# The project already holds an epic item and one hand-made item per stage group:
# DKOSPLAT-60, -61, -64, -75 and -77, with S2, S3 and S7 all tracked by -77. With
# `stage_items: link-only` and `task_items: none`, as this repo configures, a push may
# update those items but must never create one.

SEEDED = [{"id": "w59", "name": "dkv3 fortnight", "sequence_id": 59},
          *({"id": f"w{n}", "name": f"DKOSPLAT-{n} hand-written", "sequence_id": n,
             "state": {"id": "s-todo"}, "labels": [], "parent": "w59"}
            for n in (60, 61, 64, 75, 77))]
SEEDED_LINKS = {"1": 60, "2": 77, "3": 77, "4": 61, "5": 64, "6": 75, "7": 77}


def _seven_stage_view(tmp_path, fake_dkify):
    doc = _v2_doc()
    doc["stages"] = [{"id": n, "title": f"Stage {n}", "state": "open",
                      "task_ids": [f"T00{n}"] if n <= 5 else [], "deferred_task_ids": [],
                      "closure": "open"} for n in range(1, 8)]
    fake_dkify(_emit(tmp_path, doc))


def _seed_links(plane, stages):
    rc, out, _, _ = plane(["link", "specs/demo/", "DKOSPLAT-59"], items=SEEDED)
    assert rc == 0, out
    for sid in stages:
        rc, out, _, _ = plane(["link", f"stage:demo/{sid}", f"DKOSPLAT-{SEEDED_LINKS[sid]}"],
                              items=SEEDED)
        assert rc == 0, out


# This repo's own `plane:` settings, as `.dk/config.yaml` carries them.
REPO_PLANE_BLOCK = {"enabled": False, "stage_maps_to": "work_item",
                    "stage_items": "link-only", "task_items": "none"}


def _repo_config():
    """Write the config into the directory the CLI runs from (the project root)."""
    import yaml
    os.makedirs(".dk", exist_ok=True)
    with open(".dk/config.yaml", "w", encoding="utf-8") as fh:
        yaml.safe_dump({"plane": REPO_PLANE_BLOCK}, fh)


def _seeded_push(plane, *flags):
    """A BARE push (no item flags) unless `flags` override the config."""
    return plane(["push", *BOUND, "--feature", "demo", *flags], items=SEEDED)


def test_seeded_project_fully_linked_plans_zero_new_items(feat, tmp_path, fake_dkify, plane):
    _repo_config()
    _seven_stage_view(tmp_path, fake_dkify)
    _seed_links(plane, SEEDED_LINKS)

    rc, out, _, _ = _seeded_push(plane, "--dry-run")

    assert rc == 0, out
    result = out["result"]
    creates = [a for a in result["planned"] if a["op"].startswith("create")]
    assert creates == []
    # every planned action updates one of the seeded items, each at most once
    targets = [a["plane_id"] for a in result["planned"]]
    assert set(targets) <= {"w60", "w61", "w64", "w75", "w77"}
    assert len(targets) == len(set(targets))
    assert all("name" not in a["payload"] for a in result["planned"])
    report = result["report"]
    assert (report["stage_items"], report["task_items"]) == ("link-only", "none")
    assert report["unmapped"] == [] and report["unmapped_remedy"] == []
    assert report["shared_stage_items"] == {
        "w77": ["stage:demo/2", "stage:demo/3", "stage:demo/7"]}


@pytest.mark.parametrize("dry_run", [True, False], ids=["dry-run", "push"])
def test_seeded_project_with_an_unlinked_stage_refuses_and_says_how(
        feat, tmp_path, fake_dkify, plane, dry_run):
    """link-only never creates, so an unlinked stage stops the push: exit 7 (conflict,
    needs a human), nothing written, and the `plane-cli link` to run on stderr and in the
    JSON (`partial.report.unmapped_remedy`)."""
    _repo_config()
    _seven_stage_view(tmp_path, fake_dkify)
    _seed_links(plane, [s for s in SEEDED_LINKS if s != "5"])

    rc, out, http, _ = _seeded_push(plane, *(["--dry-run"] if dry_run else []))

    assert rc == 7, out
    assert out["ok"] is False and out["error"]["kind"] == "unmapped"
    assert "stage:demo/5" in out["error"]["message"]
    assert http.patches == []                       # and _PlaneHTTP refuses any POST
    report = out["partial"]["report"]
    assert report["unmapped"] == ["stage:demo/5"]
    [remedy] = report["unmapped_remedy"]
    assert "plane-cli link stage:demo/5 <PROJECT>-<seq>" in remedy
    assert "plane-cli link stage:demo/5 <PROJECT>-<seq>" in plane.stderr
    assert [a for a in out["partial"]["planned"] if a["op"].startswith("create")] == []


def test_an_explicit_flag_overrides_the_config(feat, tmp_path, fake_dkify, plane):
    """The config says link-only; `--stage-items create` wins, so S5 gets an item."""
    _repo_config()
    _seven_stage_view(tmp_path, fake_dkify)
    _seed_links(plane, [s for s in SEEDED_LINKS if s != "5"])

    rc, out, _, _ = _seeded_push(plane, "--dry-run", "--stage-items", "create")

    assert rc == 0, out
    creates = [a["local_ref"] for a in out["result"]["planned"] if a["op"].startswith("create")]
    assert creates == ["stage:demo/5"]              # task_items still `none`, from the config
    assert out["result"]["report"]["stage_items"] == "create"


def test_without_config_or_flags_the_default_is_create(feat, tmp_path, fake_dkify, plane):
    _seven_stage_view(tmp_path, fake_dkify)

    rc, out, _, _ = _seeded_push(plane, "--dry-run")

    assert rc == 0, out
    report = out["result"]["report"]
    assert (report["stage_items"], report["task_items"]) == ("create", "create")


def test_link_only_does_not_create_an_unlinked_epic(feat, tmp_path):
    """Stage items hang on the epic: creating a new one under link-only would move every
    hand-seeded stage item beneath a duplicate. The epic is reported instead."""
    mt = _map(tmp_path, links=[("stage:demo/2", "w61")])
    remote = {"w61": {"id": "w61", "state": {"id": "s-doing"}, "parent": "e-seeded"}}
    actions, _, report = planner.build_plan(feat, remote, mt, stage_view=_view(),
                                            stage_items="link-only", task_items="none")
    assert actions == []
    assert report["unmapped"] == ["specs/demo/", "stage:demo/1", "stage:demo/3"]
    assert "plane-cli link specs/demo/ <PROJECT>-<seq>" in report["unmapped_remedy"][0]


@pytest.mark.parametrize("verb", ["pull", "reconcile"])
def test_pull_and_reconcile_read_the_config_too(feat, tmp_path, fake_dkify, plane, verb):
    """Both report, neither refuses: an unlinked stage is listed, not an error."""
    _repo_config()
    _seven_stage_view(tmp_path, fake_dkify)

    rc, out, http, _ = plane([verb, *BOUND, "--feature", "demo"], items=SEEDED)

    assert rc == 0, out
    report = out["result"]["report"] if verb == "pull" else out["result"]["drift"]["report"]
    assert (report["stage_items"], report["task_items"]) == ("link-only", "none")
    assert http.patches == []
