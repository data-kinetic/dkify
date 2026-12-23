"""dkify dashboard: one self-contained HTML file + data.json (dk.dashboard.v1)."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

import pytest

from obs_fixtures import FEATURE, attempt, git, project  # noqa: F401

from dkify import __version__, cli, report, tags

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SVG_SELF = {"line", "rect", "path", "circle"}


class Checker(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.external: list[str] = []
        self.seen: set[str] = set()
        self.data_script = ""
        self._in_data = False

    def handle_starttag(self, tag, attrs):
        self.seen.add(tag)
        attrs = dict(attrs)
        for key in ("src", "href"):
            if attrs.get(key, "").startswith(("http:", "https:", "//")):
                self.external.append(attrs[key])
        if tag == "link":
            self.external.append(str(attrs))
        if tag == "script" and attrs.get("id") == "dk-data":
            self._in_data = True
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.seen.add(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> (open: {self.stack[-3:]})")
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
            return
        self.stack.pop()
        self._in_data = False

    def handle_data(self, data):
        if self._in_data:
            self.data_script += data


def seed(root: Path) -> None:
    attempt(root, task="T001", attempt=1, lane="fast", outcome="done", commit="a1",
            plugin_gates={"jev": {"exit": 0, "verdict": "skipped", "skipped": "no_api_key"}})
    attempt(root, task="T002", attempt=1, lane="fast", outcome="gate_failed", run_id="20260928T100000-aaaaaa",
            gates=[{"name": "pytest", "exit": 1, "passed": False, "log": ".dk/runs/20260928T100000-aaaaaa/gates/pytest.log"}],
            plugin_gates={"jev": {"verdict": "pass"}})
    attempt(root, task="T003", attempt=1, lane="mid", outcome="awaiting_merge",
            plugin_gates={"jev": {"verdict": "uncertain"}})
    runs = root / ".dk" / "runs"
    (runs / "20260928T100000-aaaaaa" / "gates").mkdir(parents=True)
    (runs / "20260928T100000-aaaaaa" / "gates" / "pytest.log").write_text("E boom\n")
    (runs / "swarm-1").mkdir()
    (runs / "swarm-1" / "board.jsonl").write_text(
        json.dumps({"task": "T002", "worker": "w1", "status": "running"}) + "\n"
        + json.dumps({"task": "T002", "worker": "w1", "status": "red", "outcome": "gate_failed"}) + "\n"
        + json.dumps({"task": "T003", "worker": "w2", "status": "done"}) + "\n")
    (runs / "nudges.jsonl").write_text(json.dumps({"ts": "2026-09-28T10:05:00+0000", "feature": FEATURE,
                                                   "text": "Fix pytest in T002", "via": "claude", "delivered": "printed",
                                                   "mode": "suggest"}) + "\n")
    (runs / "events.jsonl").write_text(json.dumps({"ts": "x", "event": "task.begin", "task": "T002"}) + "\n")
    (root / ".dk" / "specs" / FEATURE / "memory" / "blockers.md").write_text(
        "## T006-B001 — Postgres </script><script>alert(1)</script> down\n**Status**: Active\n")


def test_dashboard_writes_valid_self_contained_html(project: Path) -> None:
    seed(project)
    assert cli.main(["dashboard"]) == 0
    dash = project / ".dk" / "runs" / "dashboard"
    html = (dash / "index.html").read_text()
    assert len(html.encode()) < 200 * 1024
    checker = Checker()
    checker.feed(html)
    checker.close()
    assert not checker.errors, checker.errors
    assert checker.stack == [], checker.stack
    assert not checker.external, checker.external  # no CDN, no external stylesheet
    assert {"html", "head", "body", "style", "script", "main"} <= checker.seen
    assert "prefers-color-scheme: dark" in html
    embedded = json.loads(checker.data_script)  # the inline copy parses (file:// has no fetch)
    assert embedded["schema"] == "dk.dashboard.v1"
    assert "<script>alert(1)" not in html  # data is escaped inside the script tag


def test_dashboard_data_schema(project: Path) -> None:
    seed(project)
    assert cli.main(["dashboard"]) == 0
    data = json.loads((project / ".dk" / "runs" / "dashboard" / "data.json").read_text())
    assert set(data) >= {"schema", "generated_at", "project", "feature", "pipeline", "counts", "waves", "board",
                         "failures", "metrics", "nudges", "blockers", "events"}
    assert data["schema"] == "dk.dashboard.v1" and data["feature"] == FEATURE
    assert data["pipeline"]["current_stage"] == 1
    assert data["pipeline"]["next_action"] == "Run `/dk-swarm` for wave 2 (T002, T003)."
    status = {t["id"]: t["status"] for w in data["waves"] for t in w["tasks"]}
    assert status == {"T001": "landed", "T002": "failed", "T003": "awaiting_merge", "T004": "waiting",
                      "T005": "held", "T006": "waiting"}
    waves = {t["id"]: w["wave"] for w in data["waves"] for t in w["tasks"]}
    assert waves["T001"] == 1 and waves["T002"] == 2 and waves["T004"] == 3
    assert data["board"][0]["run"] == "swarm-1"
    assert {r["task"]: r["status"] for r in data["board"][0]["rows"]} == {"T002": "red", "T003": "done"}
    failure = data["failures"][0]
    assert failure["task"] == "T002"
    href = failure["gates"][0]["href"]
    assert href == "../20260928T100000-aaaaaa/gates/pytest.log"
    assert (project / ".dk" / "runs" / "dashboard" / href).resolve().is_file()  # the relative link resolves
    assert set(data["metrics"]) >= {"first_pass_rate", "jev_agreement", "jev_matrix", "first_pass_by_day"}
    assert data["metrics"]["not_judged"] == {"count": 1, "latest": [  # a gate that did not judge is not left out
        {"feature": FEATURE, "task": "T001", "attempt": 1, "gate": "jev", "verdict": "skipped", "why": "no_api_key"}]}
    assert data["nudges"][0]["text"] == "Fix pytest in T002"
    assert "acted" in data["nudges"][0]  # the nudge names T002: was T002 acted on before the next one (#665)
    assert set(data["nudge_funnel"]) >= {"sent", "held", "handed_off", "calls_avoided", "median_generator_ms",
                                         "progress_followed", "target_acted", "named_target"}
    html = (project / ".dk" / "runs" / "dashboard" / "index.html").read_text()
    assert "model calls avoided" in html and "nudge_funnel" in html
    assert data["blockers"][0]["id"] == "T006-B001"


def test_dashboard_is_budgeted_with_lots_of_data(project: Path) -> None:
    for i in range(400):
        attempt(project, task=f"T{i:03d}", attempt=1, lane="fast", outcome="gate_failed",
                gates=[{"name": "pytest", "passed": False, "log": f".dk/runs/r{i}/gates/pytest.log"}])
    page, _ = report.write_dashboard(project, FEATURE)
    # the template itself stays small; data is capped (15 failures, 30 nudges, 20 events)
    assert page.stat().st_size < 200 * 1024


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.parametrize("json_mode", [False, True])
def test_dashboard_busy_port_is_a_precondition(project, monkeypatch, capsys, json_mode):
    """FR-001: a real bind conflict is actionable, never a dkify bug or browser launch."""
    import webbrowser

    from dkify import feedback

    monkeypatch.setattr(webbrowser, "open", lambda url: pytest.fail("opened browser after bind failure"))
    monkeypatch.setattr(feedback, "record", lambda *a, **kw: pytest.fail("recorded bind failure as a bug"))
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        port = occupied.getsockname()[1]
        argv = ["dashboard", "--serve", "--open", "--port", str(port)]
        assert cli.main((["--json"] if json_mode else []) + argv) == 2
    out, err = capsys.readouterr()
    assert "Traceback" not in out + err and "this is a bug" not in out + err
    assert f"127.0.0.1:{port}" in out and "--port 0" in out
    assert (project / ".dk/runs/dashboard/index.html").is_file()
    if json_mode:
        events = [json.loads(line) for line in out.splitlines()]
        assert events[-1]["event"] == "error"
        assert not any(event["event"] == "dashboard.serve" for event in events)


def test_dashboard_port_zero_opens_bound_url_and_closes(project, monkeypatch, capsys):
    """FR-001: --port 0 binds a real free socket; Ctrl-C releases it."""
    import http.server
    import webbrowser

    opened = []
    ports = []

    def stop(server):
        host, port = server.socket.getsockname()
        assert host == "127.0.0.1" and port > 0
        ports.append(port)
        assert opened == [f"http://127.0.0.1:{port}/dashboard/index.html"]
        raise KeyboardInterrupt

    monkeypatch.setattr(http.server.ThreadingHTTPServer, "serve_forever", stop)
    monkeypatch.setattr(webbrowser, "open", opened.append)
    assert cli.main(["dashboard", "--serve", "--open", "--port", "0"]) == 0
    assert opened[0] in capsys.readouterr().out
    with socket.socket() as reused:
        reused.bind(("127.0.0.1", ports[0]))


def test_dashboard_serve_refreshes_data(project: Path) -> None:
    seed(project)
    port = _free_port()
    src = Path(__file__).resolve().parents[2] / "src"
    env = {**os.environ, "PYTHONPATH": str(src)}
    proc = subprocess.Popen([sys.executable, "-m", "dkify", "dashboard", "--serve", "--port", str(port)],
                            cwd=project, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        body = None
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/dashboard/data.json", timeout=2) as resp:
                    body = json.loads(resp.read())
                break
            except OSError:
                time.sleep(0.1)
        assert body and body["schema"] == "dk.dashboard.v1"
        attempt(project, task="T006", attempt=1, lane="fast", outcome="done", commit=git(project, "rev-parse", "HEAD"))
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/dashboard/data.json", timeout=2) as resp:
            fresh = json.loads(resp.read())
        assert {t["id"]: t["status"] for w in fresh["waves"] for t in w["tasks"]}["T006"] == "landed"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as resp:
            assert b"dk-data" in resp.read()  # / redirects to the page
    finally:
        proc.terminate()
        proc.wait(timeout=5)


# ----------------------------------------------------------------------------- the Status UI (FR-026)

STATUS_KEYS = ("versions", "assumptions", "lane_benchmarks", "context_hygiene", "healed_runs", "tag_dictionary",
               "constitution_scores", "advisories")


def _ops(project: Path) -> Path:
    path = project / ".dk" / "runs" / "ops"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_status_ui_keys_are_present_and_none_safe_without_ops_files(project: Path) -> None:
    data = report.build_dashboard_data(project, FEATURE)
    assert set(data) >= set(STATUS_KEYS)
    v = data["versions"]
    assert v["dkify_version"] == __version__ and v["python_version"]
    assert v["dkos_connected"] is False and v["telemetry"] is None and v["harness"] == []
    assert "@" not in json.dumps(v)  # no email, no account: versions only
    assert data["assumptions"] == [] and data["healed_runs"] == [] and data["advisories"] == []
    assert data["lane_benchmarks"] == {"local": {"lanes": [], "first_pass_rate": None}, "baseline": None}
    assert data["context_hygiene"] == {"measured": 0, "cache_hit_rate": None, "compactions_per_task": None, "rereads": 0}
    shipped = tags.catalog()
    assert {t["id"] for t in data["tag_dictionary"]} == set(shipped)
    assert all(t["source"] == "dictionary" and t["active"] is False for t in data["tag_dictionary"])
    assert isinstance(data["constitution_scores"], list)
    for row in data["constitution_scores"]:
        assert set(row) == {"id", "title", "binding", "active", "score", "fleet_score"}


def test_status_ui_reads_ops_files_spec_heal_and_usage(project: Path) -> None:
    attempt(project, task="T001", attempt=1, lane="fast", outcome="done", duration_ms=1000)
    ops = _ops(project)
    cohort = lambda **kw: {"stack": "python", "lane": "fast", "model": "claude-haiku-5-5", "contributors": 10,  # noqa: E731
                           "first_pass_rate": 0.8, "cache_hit_rate": 0.6, "compactions_per_task": 0.8, "median_ms": 25000,
                           "cost_usd_per_task": 0.04, **kw}
    window = {"start": "2026-09-17T00:00:00Z", "end": "2026-10-17T00:00:00Z"}
    bench = {"schema": "dk.benchmarks.v1", "generated_at": "2026-10-17T00:00:00Z", "window": window, "threshold": 10,
             "cohorts": [cohort(), cohort(model="other", contributors=30, first_pass_rate=0.6, cache_hit_rate=None),
                         cohort(lane="mid", contributors=10, first_pass_rate=1.0), cohort(stack="node", contributors=99), "junk"]}
    (ops / "benchmarks.json").write_text(json.dumps(bench))
    advisory = {"fingerprint": "dkfp0123", "status": "fixed", "fixed_in": "3.9.1", "hint": "Upgrade dkify to 3.9.1 or later.",
                "advised_at": "2026-10-19T10:00:00Z"}
    older = {"fingerprint": "dkfp0456", "status": "open", "hint": "Under investigation.", "advised_at": "2026-10-18T10:00:00Z"}
    (ops / "advisories.json").write_text(json.dumps({"schema": "dk.incident.advisories.v1", "advisories": {
        "dkfp0456": older, "dkfp0123": advisory, "dkfp0789": "junk", "dkfp0999": {"status": "open"}}}))
    (ops / "community.json").write_text(json.dumps({"kind": "community", "api_base": "http://localhost:8080", "telemetry": "anonymized"}))
    heal = {"schema": "dk.heal.patch.v1", "run_id": "r9", "healed_from_run_id": "r2", "task": "T002",
            "signature": "dk-sig-9f3a81c420e1b7d2", "category": "test_failure", "failed_gate": "pytest",
            "normalised_error": "E", "remediation_summary": "fix", "redacted_patch": "x" * 60000,
            "validation_proof": {"exit_code": 0, "gates_passed": ["pytest"], "duration_ms": 5, "dkify_version": "3.9.0"}}
    (project / ".dk" / "runs" / "r9").mkdir()
    (project / ".dk" / "runs" / "r9" / "heal.json").write_text(json.dumps(heal))
    (project / ".dk" / "runs" / "r8").mkdir()
    (project / ".dk" / "runs" / "r8" / "heal.json").write_text(json.dumps({"schema": "dk.other.v1"}))
    (project / ".dk" / "runs" / "events.jsonl").write_text(
        json.dumps({"event": "task.usage", "tokens": {"prompt": 100, "cache_read": 300, "cache_write": None},
                    "compactions": [{"rereads_after": 2}]}) + "\n"
        + json.dumps({"event": "task.usage", "tokens": {"prompt": 100}, "compactions": []}) + "\n")
    (project / ".dk" / "specs" / FEATURE / "spec.md").write_text(
        "# Spec\n\n## Clarifications\n\n### Session 2026-10-18\n\n"
        "- Q: Per tenant? → A: yes (source: assumption) — keeps\n  isolation simple.\n"
        "- Q: Window? → A: 15 minutes (source: owner)\n\n## Assumptions\n\n- The IdP is reachable from CI.\n\n## Other\n\n- not one\n")
    (project / ".dk" / "config.toml").write_text(
        'agents = ["claude"]\nstack = "python"\n[tags.MYTAG]\ntitle = "Log a request id"\nseverity = "warn"\n'
        'enforce = [{grep = "request_id", scope = {include = ["src/**/*.py"]}}]\n')
    data = report.build_dashboard_data(project, FEATURE)
    assert data["lane_benchmarks"]["baseline"] == {  # FR-026: DK-OS's cohorts of this repo's stack, as frozen on #738
        "cohort": "python", "generated_at": "2026-10-17T00:00:00Z", "window": window, "threshold": 10,
        "baseline": {"first_pass_rate": 0.72, "cache_hit_rate": 0.6, "compactions_per_task": 0.8,
                     "lanes": {"fast": {"model": "other", "contributors": 30, "median_ms": 25000, "first_pass_rate": 0.6,
                                        "cost_usd": 0.04},
                               "mid": {"model": "claude-haiku-5-5", "contributors": 10, "median_ms": 25000,
                                       "first_pass_rate": 1.0, "cost_usd": 0.04}}}}
    assert data["lane_benchmarks"]["local"]["lanes"][0]["lane"] == "fast"
    assert data["lane_benchmarks"]["local"]["first_pass_rate"] == 1.0
    assert data["advisories"] == [advisory, older]  # keyed by fingerprint (seam D165), newest first, junk dropped
    assert data["versions"]["dkos_connected"] is True and data["versions"]["telemetry"] == "anonymized"
    assert [h["task"] for h in data["healed_runs"]] == ["T002"] and "redacted_patch" not in data["healed_runs"][0]
    assert data["context_hygiene"] == {"measured": 2, "cache_hit_rate": 0.6, "compactions_per_task": 0.5, "rereads": 2}
    assert data["assumptions"] == [
        {"text": "Q: Per tenant? → A: yes (source: assumption) — keeps isolation simple.", "source": "spec.md § Clarifications"},
        {"text": "The IdP is reachable from CI.", "source": "spec.md § Assumptions"}]
    mine = {t["id"]: t for t in data["tag_dictionary"]}["MYTAG"]
    assert mine == {"id": "MYTAG", "title": "Log a request id", "active": True, "configured": True, "source": "custom"}
    page, _ = report.write_dashboard(project, FEATURE)
    assert page.stat().st_size < 200 * 1024  # the heal patch never reaches the page


def test_status_ui_baseline_is_null_when_no_cohort_is_of_this_stack(project: Path) -> None:
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\nstack = "python"\n')
    (_ops(project) / "benchmarks.json").write_text(json.dumps({"schema": "dk.benchmarks.v1", "cohorts": [
        {"stack": "node", "lane": "fast", "contributors": 40, "first_pass_rate": 0.9}, {"stack": "python", "lane": None}]}))
    assert report.build_dashboard_data(project, FEATURE)["lane_benchmarks"]["baseline"] is None  # never a 0


def test_status_ui_tolerates_malformed_files(project: Path) -> None:
    ops = _ops(project)
    (ops / "benchmarks.json").write_text("{not json")
    (ops / "advisories.json").write_text(json.dumps({"schema": "dk.incident.advisories.v1", "advisories": [{"fingerprint": "dkfp0123"}]}))
    (ops / "community.json").write_text("[1, 2]")
    (project / ".dk" / "runs" / "r1").mkdir()
    (project / ".dk" / "runs" / "r1" / "heal.json").write_text("\x00garbage")
    (project / ".dk" / "runs" / "events.jsonl").write_text(json.dumps({"event": "task.usage", "tokens": {"prompt": "x"}}) + "\n")
    data = report.build_dashboard_data(project, FEATURE)
    assert data["lane_benchmarks"]["baseline"] is None and data["advisories"] == [] and data["healed_runs"] == []
    assert data["versions"]["telemetry"] is None and data["versions"]["dkos_connected"] is True
    assert data["context_hygiene"] is None  # a reader that cannot read says so; the rest still renders
    assert cli.main(["dashboard"]) == 0


def test_status_ui_template_renders_data_as_text_only(project: Path) -> None:
    seed(project)
    assert cli.main(["dashboard"]) == 0
    html = (project / ".dk" / "runs" / "dashboard" / "index.html").read_text()
    script = html.split('<script id="dk-data"', 1)[1]
    assert "innerHTML" not in html and "insertAdjacentHTML" not in html and "document.write" not in html
    assert "prefers-color-scheme: light" in html and "NOT VERIFIED" in html  # dark by default, light honoured
    for key in STATUS_KEYS + ("nudge_funnel",):
        assert f"d.{key}" in script, key
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", html.split('<script id="dk-data"', 1)[0])  # no hardcoded account
