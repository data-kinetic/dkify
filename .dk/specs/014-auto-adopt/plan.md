# Plan — 014-auto-adopt (`dkify auto adopt`, #244)

> **Execution note for `dkify implement`.** This plan is carried over verbatim from the
> controller's implementation plan; the task rows in `tasks.md` map 1:1 to **Task 1**
> and **Task 2** below. Each task section holds the exact test code, implementation
> code, files and expected test counts — implement the task exactly as written there.
> Two adaptations for this pipeline:
>
> - **Do not run the plan's "Commit" steps.** `dkify implement` commits on green (author
>   and trailer from `.dk/memory/attribution.md`) and rolls back on red. Leave work
>   uncommitted.
> - Ignore the "REQUIRED SUB-SKILL" line below; `/dk-implement` is the workflow here.
>
> The Clarifications section of `spec.md` records the controller's rulings on the
> plan's open points (clarify adoption rule, graph never adopted, `auto status`).

---

# `dkify auto adopt` (#244) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an operator attach the feature directory that an interrupted `dk-specify` left behind to its pipeline run. After that, `dkify auto resume` carries on from the first phase whose artifact is missing and never cuts a second feature.

**Architecture:** A new `adopt_feature()` in `src/dkify/pipeline/auto.py` runs every check before it writes anything. It writes `result.payload.feature` into the run's latest `dk-specify` attempt, or into a new audited `adopted` attempt when there is none, so `_feature_from` finds the feature. It then walks the pipeline in order and records `done` for each phase whose `_PHASE_ARTIFACT` is already in the feature directory, stopping at the first one that is missing. Records go through `upsert_payload` + `Ledger.repair_projections`, the same write path `reconcile_phase` uses. A thin `dkify auto adopt` command in `src/dkify/auto_cli.py` supplies `actor=getpass.getuser()`, the same source `auto reconcile` uses. The two "unacknowledged prior work" messages now name the command.

**Tech Stack:** Python ≥ 3.11, Typer + Rich CLI, SQLite-backed ledger (`dkify.store.runs`), pytest with `typer.testing.CliRunner`.

**Spec:** `/private/tmp/claude-501/-Users-nicholas-Code/951a628d-f87b-43de-8809-64fe6175e391/scratchpad/2026-09-22-dkify-242-246-delivery-plan.md`, section "PR3 — #244 `dkify auto adopt`" and Risk 2; issue https://github.com/data-kinetic/dkify/issues/244, including its correction comment. The comment says resume already refuses to re-run specify (`auto.py:380-388`), so the only missing piece is a way to write the feature into the ledger.

## Global Constraints

- Python ≥ 3.11; runs through uv; tests `pytest -q` in a clean environment
- Every new config key is declared in `config/registry.py` so `config validate` and `doctor` report typos (this PR adds **no** config key)
- Changes to `templates/` reach every project on `dkify upgrade`, so each one needs an upgrade test on an existing scaffold (this PR changes **no** template)
- Defaults must keep today's behaviour exactly. A project that sets no new key behaves as it does now.
- One PR per issue, each mergeable on its own, in the order below
- Risk 2, **Adopting the wrong directory.** A typo in `--feature` must fail, not create an empty feature. Check the directory exists and contains `spec.md`.
- No new storage path: ledger writes go through `dkify.store.runs.upsert_payload` and `Ledger.repair_projections(apply=True)`, exactly as `reconcile_phase` (`src/dkify/pipeline/auto.py:58-102`) does.
- Operator verdicts carry a named actor, a timestamp and a mandatory non-empty reason (spec 009 T056, and `reconcile_phase`). `actor` comes from `getpass.getuser()` (`src/dkify/auto_cli.py:193-195`).
- `adopt` makes no git commit, so spec 011 (commit identity) does not apply to it. The commits this plan makes follow the repo's `CLAUDE.md` Attribution section: author `Dkify by Data Kinetic <dkify@datakinetic.com>`, and the message ends with exactly the trailer shown in each commit step. Never add a `Co-Authored-By: Claude …` line.
- Test command, run from the worktree root: `uv run --quiet --python 3.12 --extra dev pytest -q <paths>`.
- Known, unrelated failure on `main` at `e694244` in this environment: `tests/test_direct_runtime.py::test_parent_observes_budget_halt_from_real_direct_child` (`budget_halt` vs `model_error`). It fails before any change. Do not fix it here.

## Review Focus

1. **Running `adopt` twice.** An operator re-runs it after a success, or after resume has already started. Expected: nothing new is recorded, it returns `[]`, and the CLI says there is nothing new to adopt. Pinned by `test_adopt_twice_records_nothing_new` (Task 1).
2. **The run already has a different feature.** Adopting `002-other` into a run whose specify recorded `001-first` would split one run across two features. Expected: refused with the recorded feature named. Pinned by `test_adopt_refuses_a_different_feature_than_the_run_recorded` (Task 1).
3. **A hand-written spec.md already has a `## Clarifications` section, or clarify left an open boundary.** spec.md is the artifact for both specify and clarify, so existence alone cannot mean clarify ran, and adopt must never close a blocked clarification. Expected: clarify is adopted only with the section and no unresolved boundary. Pinned by `test_adopt_stops_at_the_first_missing_artifact` and `test_adopt_does_not_close_an_unresolved_clarify_boundary` (Task 1).
4. **The operator spells the directory differently:** bare name, relative path, trailing slash, or absolute path. Expected: all four resolve to the same feature. `..` escapes and nested dirs are refused. Pinned by `test_adopt_accepts_a_name_a_relative_path_or_an_absolute_path` and `test_adopt_refuses_a_path_not_directly_under_specs` (Task 1).
5. **Every artifact is present.** Expected: adoption walks specify → clarify → plan → tasks and stops before graph, because `graph.json` lives in `.dk/graph/`, never in the feature directory. Resume then starts at `dk-graph`. Pinned by `test_adopt_walks_every_present_artifact_and_leaves_graph_to_resume` (Task 1).

---

## File Structure

| File | Change | Responsibility |
|---|---|---|
| `src/dkify/pipeline/auto.py` | Modify: imports (lines 25-26); new functions after `_completed` (after line 243); two messages (lines 386-389, 477) | `adopt_feature` and its three private helpers; the resume/specify messages |
| `src/dkify/auto_cli.py` | Modify: import (line 15); new `adopt` command before `show` (line 202) | CLI surface; supplies `actor` |
| `tests/test_auto_pipeline.py` | Modify: imports (lines 12, 25); append a `# ---------- adopt … (#244) ----------` section at the end (after line 783) | Reuses the existing `project` fixture, `FakeInvoker`, `_Completed`, `_commands` and `runner` |
| `docs/user-guide/auto.md` | Modify: command block (line 13) and the Resume section (after line 114) | User-facing description |
| `docs/user-guide/commands.md` | Modify: after line 71 | One-line command reference |

Two tasks. Task 1 holds the ledger behaviour: validation, the audit record, stopping at a gap, and the end-to-end resume. Task 2 holds the operator surface: the CLI, the error text and the docs. A reviewer could accept the ledger semantics and reject the wording or CLI shape, or the other way round.

---

### Task 1: `adopt_feature()` records the feature and every phase whose artifact already exists

**Files:**
- Modify: `src/dkify/pipeline/auto.py:25-26` (imports), insert after `:243` (end of `_completed`, before the `#: SEV-1: pipeline state …` comment)
- Test: `tests/test_auto_pipeline.py` (imports at `:12` and `:25`; new section appended at the end)

**Interfaces:**
- Consumes (existing, unchanged): `Ledger`, `Run`, `make_run_id`, `utc_now` (`dkify.ledger`); `feature_file(root, feature, relative) -> Path | None` and `unresolved(ledger, parent_id) -> dict | None` (`dkify.pipeline.clarification`, already imported in `auto.py:38`); `_feature_from(ledger, parent_run_id) -> str | None`; `_completed(ledger, parent_run_id) -> set[str]`; `load_pipeline(project_root) -> Pipeline`; `_PHASE_ARTIFACT: dict[str, str]`; `dkify.store.runs.upsert_payload(project_root, payload: dict, *, source: str) -> None`; `dkify.commands.canonical_name(name: str) -> str`.
- Produces: `adopt_feature(project_root: Path, run_id: str, feature_dir: str, *, reason: str, actor: str) -> list[str]`, which returns the adopted **commands** in pipeline order, e.g. `["dk-specify"]`. It raises `PipelineError` with these exact message stems, which Task 2's CLI prints unchanged:
  - `"adoption requires a non-empty reason"`
  - `f"no dk-auto pipeline run {run_id}"`
  - `f"{feature_dir} is not a feature directory directly under .dk/specs/"`
  - `f"{feature_dir} is a symlink or not a valid feature name; adopt a real directory under .dk/specs/"`
  - `f"no feature directory .dk/specs/{name}; check the name. Nothing was adopted."`
  - `f".dk/specs/{name} has no spec.md; write it before adopting"`
  - `f"run {run_id} already has feature {existing}; refusing to adopt {feature}"`
- Audit record shape: one entry appended to `result.reconciliations`. It is a superset of `reconcile_phase`'s `{"actor", "at", "reason", "outcome"}`, plus `"action": "adopt"`, `"artifact": "<posix path relative to project root>"` and `"sha256": "<hex>"`. The adopted record also gets `result.payload.feature`, the artifact added to `result.artifacts`, and `outcome = "done"`. A record created because no attempt existed gets `kind="phase"`, `result.reported_outcome = "adopted"` and `result.summary = "Adopted by an operator; no agent process ran."`. The ledger is written with `source="adopt"`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_auto_pipeline.py`, change the import at line 12 from `import json` to:

```python
import hashlib
import json
```

and the import at line 25 from `from dkify.pipeline.auto import reconcile_phase` to:

```python
from dkify.pipeline.auto import adopt_feature, reconcile_phase
```

Then append at the end of the file:

```python


# ---------- adopt: a feature an interrupted specify left behind (#244) ----------

def _interrupted_specify(project, feature="001-partial"):
    """Specify dies after create-new-feature.sh made the directory, before any result:
    the ledger holds a `no_result` attempt with no feature and no files."""
    def partial(agent, command, **kwargs):
        (project / ".dk/specs" / feature).mkdir(parents=True)
        run = Run(run_id=make_run_id(command, agent), command=command,
                  parent_run_id=kwargs["parent_run_id"], outcome="no_result")
        Ledger(project).save(run)
        return _Completed(run)
    rid, _ = run_pipeline(project, agent="goose", brief="Original", invoke=partial)
    return rid


def _spec_attempts(project, rid):
    ledger = Ledger(project)
    return [ledger.load(r["run_id"]) for r in ledger.children(rid) if r["command"] == "dk-specify"]


def test_adopt_then_resume_starts_at_clarify_and_creates_no_second_feature(project):
    """The #244 dead end, end to end. Without adopt, resume refuses ("unacknowledged
    prior work") and reconcile cannot see the hand-written spec."""
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Hand-written spec\n")

    adopted = adopt_feature(project, rid, ".dk/specs/001-partial",
                            reason="specify was interrupted; spec written by hand", actor="tester")

    # spec.md proves specify, not clarify: a spec with no Clarifications section
    # leaves clarify for resume to run.
    assert adopted == ["dk-specify"]
    resumed = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=resumed)
    assert "dk-specify" not in _commands(resumed)
    assert _commands(resumed)[0] == "dk-clarify"
    assert dict(resumed.calls)["dk-clarify"] == "001-partial"
    assert sorted(p.name for p in (project / ".dk/specs").iterdir()) == ["001-partial"]


def test_adopt_writes_the_feature_into_the_interrupted_attempt_with_an_audit(project):
    rid = _interrupted_specify(project)
    spec = project / ".dk/specs/001-partial/spec.md"
    spec.write_text("# Hand-written spec\n")

    adopt_feature(project, rid, "001-partial", reason="hand-written", actor="tester")

    [attempt] = _spec_attempts(project, rid)
    assert attempt["outcome"] == "done"
    assert attempt["result"]["payload"]["feature"] == "001-partial"
    audit = attempt["result"]["reconciliations"][-1]
    assert audit["actor"] == "tester"
    assert audit["reason"] == "hand-written"
    assert audit["outcome"] == "done"
    assert audit["artifact"] == ".dk/specs/001-partial/spec.md"
    assert audit["sha256"] == hashlib.sha256(spec.read_bytes()).hexdigest()
    # The projection is repaired, as reconcile does.
    assert json.loads(Ledger(project).run_path(attempt["run_id"]).read_text())["outcome"] == "done"


def test_adopt_creates_an_audited_attempt_when_specify_never_started(project):
    rid = make_run_id("dk-auto", "goose")
    Ledger(project).save(Run(run_id=rid, command="dk-auto"))
    feature = project / ".dk/specs/004-manual"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n")

    assert adopt_feature(project, rid, ".dk/specs/004-manual", reason="manual", actor="tester") == ["dk-specify"]

    [attempt] = _spec_attempts(project, rid)
    assert attempt["result"]["reported_outcome"] == "adopted"
    assert attempt["result"]["payload"]["feature"] == "004-manual"
    assert attempt["result"]["reconciliations"][-1]["actor"] == "tester"


def test_adopt_stops_at_the_first_missing_artifact(project):
    rid = _interrupted_specify(project)
    feature = project / ".dk/specs/001-partial"
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")
    (feature / "tasks.md").write_text("- [ ] T001 Build\n")   # plan.md is missing

    adopted = adopt_feature(project, rid, "001-partial", reason="hand-written", actor="tester")

    assert adopted == ["dk-specify", "dk-clarify"]
    resumed = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=resumed)
    assert _commands(resumed)[0] == "dk-plan"


def test_adopt_walks_every_present_artifact_and_leaves_graph_to_resume(project):
    rid = _interrupted_specify(project)
    feature = project / ".dk/specs/001-partial"
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n\nDecided.\n")
    (feature / "plan.md").write_text("# Plan\n")
    (feature / "tasks.md").write_text("- [ ] T001 Build the feature — `src/app.py`\n")

    adopted = adopt_feature(project, rid, "001-partial", reason="all by hand", actor="tester")

    # graph.json lives in .dk/graph/, never in the feature directory, so adoption
    # always stops before dk-graph.
    assert adopted == ["dk-specify", "dk-clarify", "dk-plan", "dk-tasks"]
    resumed = FakeInvoker()
    run_pipeline(project, agent="goose", resume_run_id=rid, invoke=resumed)
    assert _commands(resumed)[0] == "dk-graph"


def test_adopt_twice_records_nothing_new(project):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")
    adopt_feature(project, rid, "001-partial", reason="first", actor="tester")

    assert adopt_feature(project, rid, "001-partial", reason="again", actor="tester") == []
    [attempt] = _spec_attempts(project, rid)
    assert [a["reason"] for a in attempt["result"]["reconciliations"]] == ["first"]


def test_adopt_refuses_a_different_feature_than_the_run_recorded(project):
    inv = FakeInvoker(outcomes={"dk-plan": "model_error"},
                      artifacts={"dk-specify": [".dk/specs/001-first/spec.md"]})
    rid, _ = run_pipeline(project, agent="claude", brief="b.md", invoke=inv)
    other = project / ".dk/specs/002-other"
    other.mkdir(parents=True)
    (other / "spec.md").write_text("# Other\n")

    with pytest.raises(PipelineError, match="already has feature 001-first"):
        adopt_feature(project, rid, "002-other", reason="wrong one", actor="tester")


def test_adopt_does_not_close_an_unresolved_clarify_boundary(project):
    rid = make_run_id("dk-auto", "goose")
    ledger = Ledger(project)
    ledger.save(Run(run_id=rid, command="dk-auto"))
    ledger.save(Run(run_id=make_run_id("dk-specify", "goose"), command="dk-specify",
                    parent_run_id=rid, outcome="done", ended_at=utc_now(),
                    files_touched=[".dk/specs/003-open/spec.md"]))
    ledger.save(Run(run_id=make_run_id("dk-clarify", "goose"), command="dk-clarify",
                    parent_run_id=rid, outcome="blocked", ended_at=utc_now(),
                    blockers=["Which reviewer?"]))
    feature = project / ".dk/specs/003-open"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n\n## Clarifications\n")
    (feature / "plan.md").write_text("# Plan\n")

    assert adopt_feature(project, rid, "003-open", reason="try to skip", actor="tester") == []


@pytest.mark.parametrize("spelling", ["001-partial", ".dk/specs/001-partial", ".dk/specs/001-partial/", "absolute"])
def test_adopt_accepts_a_name_a_relative_path_or_an_absolute_path(project, spelling):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")
    feature_dir = str(project / ".dk/specs/001-partial") if spelling == "absolute" else spelling

    assert adopt_feature(project, rid, feature_dir, reason="r", actor="tester") == ["dk-specify"]


def test_adopt_refuses_a_symlinked_feature(project, tmp_path_factory):
    rid = _interrupted_specify(project)
    outside = tmp_path_factory.mktemp("elsewhere")
    (outside / "spec.md").write_text("# Not ours\n")
    (project / ".dk/specs/002-link").symlink_to(outside, target_is_directory=True)

    with pytest.raises(PipelineError, match="symlink"):
        adopt_feature(project, rid, ".dk/specs/002-link", reason="r", actor="tester")
    assert _spec_attempts(project, rid)[0]["outcome"] == "no_result"


@pytest.mark.parametrize("where", ["outside", "dotdot", "nested"])
def test_adopt_refuses_a_path_not_directly_under_specs(project, tmp_path_factory, where):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")
    outside = tmp_path_factory.mktemp("outside")
    (outside / "spec.md").write_text("# Not ours\n")
    (project / ".dk/specs/001-partial/memory").mkdir()
    (project / ".dk/specs/001-partial/memory/spec.md").write_text("# Nested\n")
    feature_dir = {"outside": str(outside),
                   "dotdot": ".dk/specs/../../elsewhere",
                   "nested": ".dk/specs/001-partial/memory"}[where]

    with pytest.raises(PipelineError, match="directly under .dk/specs/"):
        adopt_feature(project, rid, feature_dir, reason="r", actor="tester")
    assert _spec_attempts(project, rid)[0]["outcome"] == "no_result"


def test_adopt_refuses_a_typo_and_creates_nothing(project):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")

    with pytest.raises(PipelineError, match="no feature directory .dk/specs/001-partail"):
        adopt_feature(project, rid, ".dk/specs/001-partail", reason="r", actor="tester")
    assert not (project / ".dk/specs/001-partail").exists()
    assert _spec_attempts(project, rid)[0]["outcome"] == "no_result"


def test_adopt_refuses_a_feature_without_spec(project):
    rid = _interrupted_specify(project)   # directory exists, spec.md was never written

    with pytest.raises(PipelineError, match="has no spec.md"):
        adopt_feature(project, rid, "001-partial", reason="r", actor="tester")


@pytest.mark.parametrize("reason", ["", "   "])
def test_adopt_requires_a_reason(project, reason):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")

    with pytest.raises(PipelineError, match="non-empty reason"):
        adopt_feature(project, rid, "001-partial", reason=reason, actor="tester")


@pytest.mark.parametrize("kind", ["missing", "not-a-pipeline"])
def test_adopt_refuses_an_unknown_run(project, kind):
    rid = "nope"
    if kind == "not-a-pipeline":
        rid = make_run_id("dk-plan", "goose")
        Ledger(project).save(Run(run_id=rid, command="dk-plan"))
    feature = project / ".dk/specs/001-partial"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# Spec\n")

    with pytest.raises(PipelineError, match=f"no dk-auto pipeline run {rid}"):
        adopt_feature(project, rid, "001-partial", reason="r", actor="tester")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --quiet --python 3.12 --extra dev pytest -q tests/test_auto_pipeline.py`
Expected: collection error, `ImportError: cannot import name 'adopt_feature' from 'dkify.pipeline.auto'`, `1 error`.

- [ ] **Step 3: Implement `adopt_feature`**

In `src/dkify/pipeline/auto.py`, replace the import lines 25-26

```python
import re
import json
```

with

```python
import hashlib
import os
import re
import json
```

Then insert this block directly after `_completed` (after its `return out`, line 243) and before the `#: SEV-1: pipeline state …` comment:

```python


#: The heading `/dk-clarify` maintains in spec.md (templates/commands/dk-clarify.md,
#: step 5) and that `clarification._section` writes under. Its presence is the only
#: on-disk evidence that clarify ran, because spec.md is ALSO specify's artifact.
_CLARIFICATIONS = re.compile(r"(?m)^## Clarifications[ \t]*$")


def adopt_feature(project_root: Path, run_id: str, feature_dir: str, *,
                  reason: str, actor: str) -> list[str]:
    """Record an existing feature directory as this run's feature (#244).

    An interrupted `dk-specify` can leave `.dk/specs/<feature>/` behind with no
    `payload.feature` and no `files_touched`, so `_feature_from` never finds it and
    `resume` refuses to cut a second feature. This writes the feature into the run's
    latest specify attempt (or an audited new one), then records each following phase
    whose artifact already exists as done, in pipeline order, stopping at the first
    one whose artifact is missing. Returns the commands it adopted, in order.

    Every check runs before the first write, so a typo adopts nothing.
    """
    if not reason.strip():
        raise PipelineError("adoption requires a non-empty reason")
    project_root = Path(project_root)
    ledger = Ledger(project_root)
    parent = ledger.load(run_id)
    if parent is None or parent.get("command") not in ("dk-auto", "dk.auto"):
        raise PipelineError(f"no dk-auto pipeline run {run_id}")
    feature = _adoptable_feature(project_root, feature_dir)
    existing = _feature_from(ledger, run_id)
    if existing and existing != feature:
        raise PipelineError(f"run {run_id} already has feature {existing}; refusing to adopt {feature}")
    phases = load_pipeline(project_root).phases
    done = _completed(ledger, run_id)
    stamp = utc_now().isoformat()
    adopted: list[str] = []
    for phase in phases:
        if phase.command in done and existing == feature:
            continue
        artifact = _adoptable_artifact(project_root, ledger, run_id, feature, phase.command)
        if artifact is None:
            break
        _record_adoption(project_root, ledger, run_id, phase.command, feature, artifact,
                         reason=reason, actor=actor, stamp=stamp)
        adopted.append(phase.command)
    ledger.repair_projections(apply=True)
    return adopted


def _adoptable_feature(project_root: Path, feature_dir: str) -> str:
    """The feature name, once `feature_dir` is proven to be a real directory
    directly under `.dk/specs/` with a spec.md in it."""
    specs = Path(os.path.normpath(project_root / ".dk" / "specs"))
    raw = Path(feature_dir)
    if raw.is_absolute():
        candidate = raw
    elif len(raw.parts) > 1:
        candidate = project_root / raw
    else:
        candidate = specs / raw
    candidate = Path(os.path.normpath(candidate))
    if candidate.parent != specs:
        raise PipelineError(f"{feature_dir} is not a feature directory directly under .dk/specs/")
    name = candidate.name
    # Same rules as the memory writer: a valid name, and no symlink anywhere between
    # the file and the project root.
    spec = feature_file(project_root, name, "spec.md")
    if spec is None:
        raise PipelineError(
            f"{feature_dir} is a symlink or not a valid feature name; adopt a real directory under .dk/specs/")
    if not spec.parent.is_dir():
        raise PipelineError(f"no feature directory .dk/specs/{name}; check the name. Nothing was adopted.")
    if not spec.is_file():
        raise PipelineError(f".dk/specs/{name} has no spec.md; write it before adopting")
    return name


def _adoptable_artifact(project_root: Path, ledger: Ledger, run_id: str,
                        feature: str, command: str) -> Path | None:
    """The artifact that lets `command` count as done, or None to stop adopting."""
    name = _PHASE_ARTIFACT.get(command.removeprefix("dk-"))
    path = feature_file(project_root, feature, name) if name else None
    if path is None or not path.is_file():
        return None
    if command == "dk-clarify":
        # spec.md existing proves specify, not clarify. Require the section clarify
        # maintains, and never paper over a boundary clarify left open.
        if unresolved(ledger, run_id) or not _CLARIFICATIONS.search(
                path.read_text(encoding="utf-8", errors="replace")):
            return None
    return path


def _record_adoption(project_root: Path, ledger: Ledger, run_id: str, command: str,
                     feature: str, artifact: Path, *, reason: str, actor: str, stamp: str) -> None:
    """Mark the latest `command` attempt done, or create an audited adopted one.

    Written the way `reconcile_phase` writes: `upsert_payload`, with the verdict
    appended to `result.reconciliations`. The caller repairs projections once.
    """
    from dkify.commands import canonical_name
    from dkify.store.runs import upsert_payload
    attempts = [ledger.load(row["run_id"]) or row for row in ledger.children(run_id)
                if canonical_name(str(row.get("command") or "")) == command and not row.get("dry_run")]
    if attempts:
        record = attempts[-1]
    else:
        record = Run(run_id=make_run_id(command), command=command, kind="phase",
                     parent_run_id=run_id, started_at=utc_now(),
                     result={"reported_outcome": "adopted",
                             "summary": "Adopted by an operator; no agent process ran."}).to_dict()
    rel = artifact.relative_to(project_root).as_posix()
    result = dict(record.get("result") or {})
    payload = result.get("payload")
    result["payload"] = {**(payload if isinstance(payload, dict) else {}), "feature": feature}
    result["artifacts"] = list(dict.fromkeys([*(result.get("artifacts") or []), rel]))
    result["reconciliations"] = [*(result.get("reconciliations") or []), {
        "actor": actor, "at": stamp, "reason": reason, "outcome": "done", "action": "adopt",
        "artifact": rel, "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
    }]
    record["result"] = result
    record["outcome"] = "done"
    record["ended_at"] = record.get("ended_at") or stamp
    upsert_payload(project_root, record, source="adopt")
```

Notes for the implementer, so you don't "fix" these:
- `upsert_payload`'s `ON CONFLICT` does not update the `feature` column, and that's fine. `_feature_from` reads `result.payload.feature` from the JSON payload, which *is* updated. The parent run's `feature` is set when resume closes the parent (`auto.py:551`).
- The run index is ordered by `COALESCE(ended_at, started_at, ingested_at)`, and `_completed` keeps the latest row per command. Setting `ended_at` on the interrupted attempt keeps it the latest `dk-specify` row.
- Do not route through `Ledger.save`. It would also enqueue operational sync and telemetry export, which `reconcile_phase` deliberately does not do for operator verdicts.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --quiet --python 3.12 --extra dev pytest -q tests/test_auto_pipeline.py`
Expected: `73 passed` (51 existing + 22 new), plus the existing `DeprecationWarning`s from the dotted-declaration test. No failures.

- [ ] **Step 5: Commit**

```bash
git add src/dkify/pipeline/auto.py tests/test_auto_pipeline.py
git commit --author="Dkify by Data Kinetic <dkify@datakinetic.com>" -F - <<'EOF'
feat(auto): adopt_feature records a feature an interrupted specify left behind (#244)

Writes payload.feature into the run's latest specify attempt (or an audited
adopted one) so _feature_from finds it, then marks each phase whose artifact
already exists as done, with actor, reason and sha256, stopping at the first
gap. Validates the directory first: directly under .dk/specs/, no symlink,
contains spec.md. A typo adopts nothing.

Buy the ticket. Take the ride.

Co-Authored-By: Dkify <dkify@datakinetic.com>
EOF
```

---

### Task 2: `dkify auto adopt` CLI, messages that name it, and docs

**Files:**
- Modify: `src/dkify/auto_cli.py:15` (import); insert a new command before `@auto_app.command("show")` at `:202`
- Modify: `src/dkify/pipeline/auto.py:386-389` (the resume `PipelineError`), `:477` (the in-run blocked detail). Before editing, find both by their text; Task 1 moved them down by about 128 lines.
- Modify: `docs/user-guide/auto.md:13` and the Resume section (after the paragraph ending "Blocked runs exit nonzero.", line 114); `docs/user-guide/commands.md:71`
- Test: `tests/test_auto_pipeline.py` (append after Task 1's section)

**Interfaces:**
- Consumes: `adopt_feature(project_root: Path, run_id: str, feature_dir: str, *, reason: str, actor: str) -> list[str]` and the `PipelineError` messages listed in Task 1; test helpers `_interrupted_specify(project, feature="001-partial") -> str` and `_spec_attempts(project, rid) -> list[dict]` from Task 1's test section.
- Produces: CLI `dkify auto adopt <run_id> --feature <dir> --reason <text>`. Exit 0 on success or nothing-new, exit 1 on `PipelineError`, exit 2 (Typer) on a missing option. The resume error and the blocked specify outcome both contain `dkify auto adopt <run_id> --feature`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_auto_pipeline.py`:

```python


def test_resume_after_interrupted_specify_names_adopt_as_the_fix(project):
    rid = _interrupted_specify(project)
    def never(*args, **kwargs):
        pytest.fail("Must not start another non-idempotent specify")
    with pytest.raises(PipelineError, match=rf"dkify auto adopt {rid} --feature"):
        run_pipeline(project, agent="goose", resume_run_id=rid, invoke=never)


def test_interrupted_specify_outcome_names_adopt(project):
    def partial(agent, command, **kwargs):
        (project / ".dk/specs/001-partial").mkdir(parents=True)
        run = Run(run_id=make_run_id(command, agent), command=command,
                  parent_run_id=kwargs["parent_run_id"], outcome="no_result")
        Ledger(project).save(run)
        return _Completed(run)
    rid, outcomes = run_pipeline(project, agent="goose", brief="Original", invoke=partial)
    assert outcomes[0].status == "blocked"
    assert f"dkify auto adopt {rid} --feature" in outcomes[0].detail


def test_cli_adopt_records_the_invoking_user(project, monkeypatch):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")
    monkeypatch.setattr("getpass.getuser", lambda: "operator")

    result = runner.invoke(app, ["auto", "adopt", rid, "--feature", ".dk/specs/001-partial",
                                 "--reason", "spec written by hand"])

    out = " ".join(result.output.split())   # Rich wraps at the terminal width
    assert result.exit_code == 0, result.output
    assert "adopted dk-specify" in out
    assert f"dkify auto resume {rid}" in out
    [attempt] = _spec_attempts(project, rid)
    assert attempt["result"]["reconciliations"][-1]["actor"] == "operator"


def test_cli_adopt_says_when_there_is_nothing_new(project):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")
    args = ["auto", "adopt", rid, "--feature", "001-partial", "--reason", "hand-written"]
    assert runner.invoke(app, args).exit_code == 0

    result = runner.invoke(app, args)

    assert result.exit_code == 0
    assert "Nothing new to adopt" in " ".join(result.output.split())


def test_cli_adopt_requires_reason(project):
    rid = _interrupted_specify(project)
    result = runner.invoke(app, ["auto", "adopt", rid, "--feature", ".dk/specs/001-partial"])
    assert result.exit_code == 2
    assert "Missing option '--reason'" in result.output


def test_cli_adopt_reports_a_typo_and_exits_nonzero(project):
    rid = _interrupted_specify(project)
    (project / ".dk/specs/001-partial/spec.md").write_text("# Spec\n")
    result = runner.invoke(app, ["auto", "adopt", rid, "--feature", ".dk/specs/001-partail",
                                 "--reason", "r"])
    assert result.exit_code == 1
    assert "Nothing was adopted" in " ".join(result.output.split())
    assert not (project / ".dk/specs/001-partail").exists()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --quiet --python 3.12 --extra dev pytest -q tests/test_auto_pipeline.py -k "names_adopt or cli_adopt"`
Expected: `6 failed`:
- the two message tests fail with `Regex pattern did not match` / `assert 'dkify auto adopt …' in 'Specify left unacknowledged branch/feature work; reconcile before retrying.'`
- the four CLI tests fail because the output says `No such command 'adopt'` (exit code 2, so `test_cli_adopt_requires_reason` fails on the `Missing option` assertion)

- [ ] **Step 3: Implement the CLI command and the messages**

In `src/dkify/auto_cli.py`, change line 15 from `from dkify.pipeline.auto import reconcile_phase` to:

```python
from dkify.pipeline.auto import adopt_feature, reconcile_phase
```

Insert immediately before `@auto_app.command("show")`:

```python
@auto_app.command("adopt")
def cmd_adopt(
    run_id: str = typer.Argument(..., help="The pipeline run. `dkify auto status` lists them."),
    feature: str = typer.Option(..., "--feature", help="An existing feature directory, e.g. .dk/specs/001-name."),
    reason: str = typer.Option(..., "--reason", help="Why. Recorded with your user name, and required."),
) -> None:
    """Adopt the feature an interrupted specify left behind, so resume continues from it."""
    import getpass
    try:
        adopted = adopt_feature(_root(), run_id, feature, reason=reason, actor=getpass.getuser())
    except PipelineError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    if not adopted:
        console.print("[dim]Nothing new to adopt; the run already records these phases.[/dim]")
        return
    console.print(f"[green]adopted[/green] {', '.join(adopted)}")
    console.print(f"  Next:  dkify auto resume {run_id} --agent <agent>", markup=False)


```

In `src/dkify/pipeline/auto.py`, inside `run_pipeline`, replace

```python
                raise PipelineError(
                    "Specify has unacknowledged prior work. Preserve and reconcile its existing "
                    "branch/feature and result before retrying; no new specify process was started."
                )
```

with

```python
                raise PipelineError(
                    "Specify has unacknowledged prior work; no new specify process was started. "
                    "To keep the feature it created, write its spec.md, then run "
                    f"`dkify auto adopt {parent_id} --feature .dk/specs/<dir> --reason '<why>'` "
                    "and resume. Otherwise preserve its branch, feature and result for reconciliation."
                )
```

and replace

```python
                    outcome.detail = "Specify left unacknowledged branch/feature work; reconcile before retrying."
```

with

```python
                    outcome.detail = (
                        "Specify left unacknowledged branch/feature work. To keep it: "
                        f"dkify auto adopt {parent_id} --feature .dk/specs/<dir> --reason '<why>'"
                    )
```

The new resume message still contains `unacknowledged prior work`. The existing tests `test_no_result_feature_stub_is_not_recreated_on_resume` and `test_legacy_uncertainty_cannot_be_blessed_by_repeated_resume` match on that phrase and must keep passing.

- [ ] **Step 4: Update the docs**

In `docs/user-guide/auto.md`, in the first code block, add this line after `dkify auto resume <run_id>          # continue from the first incomplete phase`:

```
dkify auto adopt <run_id> --feature .dk/specs/<dir> --reason '<why>'   # keep a feature an interrupted specify left
```

In the same file's `## Resume` section, directly after the paragraph that ends "Blocked runs exit nonzero.", insert:

````markdown
If that feature directory is the one you want, write or finish its `spec.md`, then
adopt it:

```bash
dkify auto adopt <run_id> --feature .dk/specs/<dir> --reason 'specify was interrupted; spec written by hand'
dkify auto resume <run_id> --agent <agent>
```

`adopt` checks that the directory is directly under `.dk/specs/`, is not a symlink,
and contains `spec.md`. If any check fails, including a typo in the name, nothing is adopted. It records the feature on
the run, then marks each phase whose artifact is already in the directory as done, in
pipeline order. Each record carries your user name, the reason and the artifact's sha256.
It stops at the first phase whose artifact is missing, and resume continues from there.
`spec.md` counts for clarify only when it has a `## Clarifications` section and clarify
has no open boundary. Graph is never adopted, because `graph.json` lives in `.dk/graph/`.
````

In `docs/user-guide/commands.md`, after line 71 (`dkify auto resume <run_id>       # from the first incomplete phase`), add:

```
dkify auto adopt <run_id> --feature <dir> --reason <why>   # keep a feature an interrupted specify left
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run --quiet --python 3.12 --extra dev pytest -q tests/test_auto_pipeline.py`
Expected: `79 passed` (73 from Task 1 + 6 new).

Then run the full suite once:
Run: `uv run --quiet --python 3.12 --extra dev pytest -q`
Expected: about 7 minutes. Everything passes except the one known failure from Global Constraints, `tests/test_direct_runtime.py::test_parent_observes_budget_halt_from_real_direct_child`. Any other failure comes from this change and must be fixed.

- [ ] **Step 6: Manual smoke check of the CLI help**

Run: `uv run --quiet --python 3.12 --extra dev dkify auto adopt --help`
Expected: a Rich help panel listing argument `run_id <str> [required]` and options `--feature <str> [required]` and `--reason <str> [required]`.

- [ ] **Step 7: Commit**

```bash
git add src/dkify/auto_cli.py src/dkify/pipeline/auto.py tests/test_auto_pipeline.py docs/user-guide/auto.md docs/user-guide/commands.md
git commit --author="Dkify by Data Kinetic <dkify@datakinetic.com>" -F - <<'EOF'
feat(auto): `dkify auto adopt <run> --feature <dir> --reason <text>` (#244)

The operator surface for adopt_feature. The actor is getpass.getuser(), as
for `auto reconcile`. The "unacknowledged prior work" resume error and the
blocked specify outcome now name `dkify auto adopt` as the way forward,
instead of pointing at reconcile, which cannot see a spec the interrupted
attempt never recorded.

Buy the ticket. Take the ride.

Co-Authored-By: Dkify <dkify@datakinetic.com>
EOF
```
