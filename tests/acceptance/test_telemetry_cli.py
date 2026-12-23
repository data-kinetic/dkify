"""`dkify telemetry check`: a collector config's resource attributes against the shipped dk.telemetry.v1.

Black-box: the installed binary runs in a throwaway repo behind the socket guard, and every finding names a file and a
line. The fixtures are the unit ones, so each refusal is read beside a passing control at the same contract version
(FR-011, FR-012).
"""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "unit" / "fixtures" / "telemetry"
MISSING = "dk.org"
UNKNOWN = "dk.runid"


def copied(repo: Path, name: str) -> str:
    """One fixture written into the repo, so a finding names a path the project holds; its text back for the lines."""
    text = (FIXTURES / name).read_text(encoding="utf-8")
    (repo / name).write_text(text, encoding="utf-8")
    return text


def line_of(text: str, needle: str) -> int:
    """The 1-based line the first row holding `needle` sits on: a finding's line is read, not guessed."""
    return next(number for number, row in enumerate(text.splitlines(), 1) if needle in row)


def configmap(inner: str) -> str:
    """`inner` as the collector config a mounted ConfigMap carries: one YAML entry under `data`."""
    body = "".join(f"    {row}\n" if row.strip() else "\n" for row in inner.splitlines())
    return f"apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: otel-config\ndata:\n  collector.yaml: |\n{body}"


def findings(res) -> list[str]:
    """The human lines that carry a finding (the only ones naming a file and a line)."""
    return [row for row in res.stdout.splitlines() if ".yaml:" in row]


def test_the_verb_names_its_paths(dk, make_repo):
    repo = make_repo("empty")
    out = dk.ok("telemetry", "check", "--help", cwd=repo).stdout
    assert "PATH" in out and "*.yaml" in out


def test_a_missing_attribute_names_the_file_and_line(dk, make_repo):
    repo = make_repo("empty")
    text = copied(repo, "collector-missing.yaml")
    res = dk("telemetry", "check", "collector-missing.yaml", cwd=repo)
    assert res.returncode == 2
    printed = findings(res)
    assert len(printed) == 1, res.stdout
    assert f"collector-missing.yaml:{line_of(text, 'processors:')}:" in printed[0]
    assert f"{MISSING} is required by dk.telemetry.v1" in printed[0]


def test_an_unknown_attribute_names_the_file_and_line(dk, make_repo):
    repo = make_repo("empty")
    text = copied(repo, "collector-unknown.yaml")
    res = dk("telemetry", "check", "collector-unknown.yaml", cwd=repo)
    assert res.returncode == 2
    printed = findings(res)
    assert len(printed) == 1, res.stdout
    assert f"collector-unknown.yaml:{line_of(text, UNKNOWN)}:" in printed[0]
    assert f"{UNKNOWN} is not in dk.telemetry.v1" in printed[0]
    assert "did you mean dk.run_id?" in printed[0]  # the typo is a name away from the real attribute


def test_the_valid_fixture_exits_zero(dk, make_repo):
    repo = make_repo("empty")
    copied(repo, "collector-valid.yaml")
    res = dk("telemetry", "check", "collector-valid.yaml", cwd=repo)
    assert res.returncode == 0
    assert "1 file(s) satisfy dk.telemetry.v1" in res.stdout


def test_the_json_payload_carries_the_findings(dk, make_repo):
    repo = make_repo("empty")
    text = copied(repo, "collector-missing.yaml")
    res = dk("telemetry", "check", "collector-missing.yaml", "--json", cwd=repo)
    assert res.returncode == 2
    payload = res.result()
    assert payload["command"] == "telemetry"
    assert payload["check"] == {"files": 1, "findings": 1, "contract": {"id": "dk.telemetry.v1", "version": 1}}
    assert payload["findings"] == [
        {"rule": "missing", "attribute": MISSING, "path": "collector-missing.yaml",
         "line": line_of(text, "processors:")}
    ]
    events = [event for event in res.events() if event.get("event") == "telemetry.finding"]
    assert [(event["rule"], event["attribute"], event["path"], event["line"]) for event in events] == [
        ("missing", MISSING, "collector-missing.yaml", line_of(text, "processors:"))
    ]


def test_a_configmap_is_unwrapped_and_its_line_is_the_files(dk, make_repo):
    repo = make_repo("empty")
    text = configmap((FIXTURES / "collector-missing.yaml").read_text(encoding="utf-8"))
    (repo / "configmap.yaml").write_text(text, encoding="utf-8")
    res = dk("telemetry", "check", "configmap.yaml", "--json", cwd=repo)
    assert res.returncode == 2
    assert res.result()["findings"] == [
        {"rule": "missing", "attribute": MISSING, "path": "configmap.yaml", "line": line_of(text, "    processors:")}
    ]


def test_the_default_targets_the_generated_configmaps(dk, make_repo):
    repo = make_repo("empty")
    dk.init(repo)
    tenant = repo / "infra/platform/observability/tenant/collector/configmap.yaml"
    alloy = repo / "infra/platform/observability/alloy/configmap.yaml"
    tenant.parent.mkdir(parents=True)
    alloy.parent.mkdir(parents=True)
    tenant.write_text(configmap((FIXTURES / "collector-valid.yaml").read_text(encoding="utf-8")), encoding="utf-8")
    alloy.write_text(  # Alloy's config is not YAML: the check reports it skipped, never parses it as a collector
        "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: alloy-config\ndata:\n  config.alloy: |\n"
        '    otelcol.receiver.otlp "default" {\n'
        "      grpc {\n"
        '        endpoint = "0.0.0.0:4317"\n'
        "      }\n"
        "    }\n",
        encoding="utf-8",
    )
    res = dk("telemetry", "check", "--json", cwd=repo)
    assert res.returncode == 0, res.stdout + res.stderr
    payload = res.result()
    assert payload["check"]["files"] == 2
    assert payload["findings"] == []
    assert any(event.get("event") == "telemetry.skip" for event in res.events())


def test_a_directory_is_searched_for_yaml(dk, make_repo):
    repo = make_repo("empty")
    (repo / "collectors").mkdir()
    for name in ("collector-valid.yaml", "collector-unknown.yaml"):
        (repo / "collectors" / name).write_text((FIXTURES / name).read_text(encoding="utf-8"), encoding="utf-8")
    res = dk("telemetry", "check", "collectors", "--json", cwd=repo)
    assert res.returncode == 2
    payload = res.result()
    assert payload["check"]["files"] == 2
    assert [f["path"] for f in payload["findings"]] == ["collectors/collector-unknown.yaml"]


def test_an_unparsable_path_is_a_precondition_failure(dk, make_repo):
    repo = make_repo("empty")
    (repo / "broken.yaml").write_text("processors: [unclosed\n", encoding="utf-8")
    res = dk("telemetry", "check", "broken.yaml", cwd=repo)
    assert res.returncode == 2
    assert "broken.yaml is not YAML" in res.stdout


def test_an_absent_path_is_a_precondition_failure(dk, make_repo):
    repo = make_repo("empty")
    res = dk("telemetry", "check", "absent.yaml", cwd=repo)
    assert res.returncode == 2
    assert "no such collector config: absent.yaml" in res.stdout


def test_the_check_makes_no_network_call(dk, make_repo):
    repo = make_repo("empty")
    copied(repo, "collector-valid.yaml")
    res = dk("telemetry", "check", "collector-valid.yaml", cwd=repo)
    assert res.returncode == 0
    assert not dk.socket_log.exists(), f"the socket guard logged a connect:\n{res.stdout}"


def test_a_deleted_required_attribute_is_reported_as_dropped(dk, make_repo):
    repo = make_repo("empty")
    text = copied(repo, "collector-dropped.yaml")
    res = dk("telemetry", "check", "collector-dropped.yaml", "--json", cwd=repo)
    assert res.returncode == 2
    assert res.result()["findings"] == [
        {"rule": "dropped", "attribute": "dk.run_id", "path": "collector-dropped.yaml",
         "line": line_of(text, 'delete_key(attributes, "dk.run_id")')}
    ]


def test_a_block_scalar_statement_names_the_lines_own_row(dk, make_repo):
    repo = make_repo("empty")
    text = copied(repo, "collector-block-scalar.yaml")
    res = dk("telemetry", "check", "collector-block-scalar.yaml", "--json", cwd=repo)
    assert res.returncode == 2
    finding = res.result()["findings"][0]
    assert finding["rule"] == "unknown" and finding["attribute"] == "dk.nope"
    assert finding["line"] == line_of(text, 'dk.nope'), "a block scalar's content is reported where it sits"


def test_an_inline_configmap_reports_the_values_own_line(dk, make_repo):
    repo = make_repo("empty")
    text = (FIXTURES / "collector-inline-configmap.yaml").read_text(encoding="utf-8")
    (repo / "inline.yaml").write_text(text, encoding="utf-8")
    res = dk("telemetry", "check", "inline.yaml", "--json", cwd=repo)
    assert res.returncode == 2
    unknown = [f for f in res.result()["findings"] if f["rule"] == "unknown"]
    assert [f["attribute"] for f in unknown] == ["dk.nope"]
    assert unknown[0]["line"] == line_of(text, "collector.yaml:"), "a quoted value is reported on its own key's line"


def test_the_generated_tenant_config_satisfies_the_contract(dk, make_repo):
    hub = Path(__file__).resolve().parents[5]
    generated = hub / "infra" / "platform" / "observability" / "tenant" / "collector" / "configmap.yaml"
    if not generated.is_file():
        pytest.skip("monorepo-only: requires infra/platform/observability collector configmap from the dk monorepo")
    repo = make_repo("empty")
    (repo / "generated.yaml").write_text(generated.read_text(encoding="utf-8"), encoding="utf-8")
    res = dk("telemetry", "check", "generated.yaml", cwd=repo)
    assert res.returncode == 0, res.stdout
    assert "satisfy dk.telemetry.v1" in res.stdout
