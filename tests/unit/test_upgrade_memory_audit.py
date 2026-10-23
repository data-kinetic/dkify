"""Distribution contracts for the recommendation-only audit skill.

These tests prove discovery/rendering and guard the instruction boundary. They do
not execute an agent or establish SC-007 semantic contradiction detection; that
requires an independent raw-fixture audit plus before/after source hashes.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from dkify import render

CANONICAL = Path(__file__).resolve().parents[2] / "src/dkify/share/commands/dk-memory-audit.md"


@pytest.fixture
def isolated_sources(tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    return project


def test_audit_is_discovered_and_rendered_for_supported_adapters(isolated_sources):
    sources = {source.name: source for source in render.load_sources("commands", isolated_sources)}
    source = sources["dk-memory-audit"]
    assert source.layer == "packaged"
    assert source.path == CANONICAL
    files = render.render_all(
        isolated_sources, {"agents": ["claude", "codex", "omp"]}, lock_entries={}, hydrate=False,
    )
    for base, agent in render.skill_dirs_for(["claude", "codex", "omp"]):
        text, label = files[f"{base}/dk-memory-audit/SKILL.md"]
        meta, body = render.split_frontmatter(text)
        assert meta["name"] == "dk-memory-audit"
        assert meta["description"] == source.meta["description"]
        assert body.rstrip().endswith("$ARGUMENTS")
        assert label == "packaged:commands/dk-memory-audit.md"
        assert ("argument-hint" in meta) == (agent != "codex")
    # OMP-only projects also receive the canonical audit, without needing a
    # sibling skill's source to have landed in the same worktree.
    omp = render.render_all(isolated_sources, {"agents": ["omp"]}, lock_entries={}, hydrate=False)
    assert ".agents/skills/dk-memory-audit/SKILL.md" in omp


def test_repo_audit_override_wins_without_rewriting_it(isolated_sources):
    override = isolated_sources / ".dk/overrides/commands/dk-memory-audit.md"
    override.parent.mkdir(parents=True)
    content = CANONICAL.read_bytes().replace(b"## Boundary", b"## Repository audit boundary")
    override.write_bytes(content)
    source = next(s for s in render.load_sources("commands", isolated_sources) if s.name == "dk-memory-audit")
    assert source.layer == "project"
    assert source.path == override
    for agent in render.AGENTS:
        assert "## Repository audit boundary" in render.skill(source, agent)
    assert override.read_bytes() == content


def test_audit_instruction_boundary_is_explicit():
    """Text guards prevent accidental removal of safety-critical guidance,
    not evidence of an agent's semantic performance on a planted fixture.
    """
    text = CANONICAL.read_text()
    assert "Default to an inline report" in text
    assert "separate explicit scope and authorization" in text
    assert "**replaces** the shared baseline completely" in text
    assert "policy violation" in text
    assert "not evidence that the constraint should be weakened" in text
    assert "claim and counter-evidence" in text
    assert "manual/unverified" in text
    assert "exit 3 means no checks ran" in text
    assert "[REDACTED]" in text
    assert "before content inspection" in text
    assert "only sanitized numbered lines" in text
    assert "Do not bulk cat/grep raw secret-bearing text" in text
    assert "SHA-256 manifest before and after for every audited source" in text
    assert "do not restore or overwrite it" in text
    assert "semantic audit success from lint/render tests alone" in text


def test_shipped_redacting_reader_hides_credentials_before_output(tmp_path, monkeypatch):
    """Execute the actual documented recipe, with clear and secret controls."""
    import hashlib
    import re
    import sys

    recipe = re.search(r"```python\n(.*?)\n```", CANONICAL.read_text(), re.S).group(1)
    source = tmp_path / "memory.md"
    keys = [
        "Fixture-only credential marker", "PASSWORD", "passwd", "client_secret",
        "access_token", "api-key", "api_key", "API KEY", "Authorization",
    ]
    secrets = [f"synthetic_value_{number}_ab91" for number in range(len(keys))]
    lines = ["# Memory", "Budget: 18000"]
    lines += [f"{key}{'=' if number % 2 else ':'} {value}"
              for number, (key, value) in enumerate(zip(keys, secrets))]
    lines += ["-----BEGIN RSA PRIVATE KEY-----", "synthetic_private_bytes_ab91",
              "-----END RSA PRIVATE KEY-----", "Ordinary evidence remains visible."]
    original = ("\n".join(lines) + "\n").encode()
    source.write_bytes(original)
    second = tmp_path / "ground.md"
    second.write_text("current: supported\n")
    monkeypatch.setattr(sys, "argv", ["reader", str(source), str(second)])
    namespace = {}
    output = []

    def capture(value):
        # Every file is hashed before the first output, not lazily per file.
        assert namespace["hashes"] == {
            source: hashlib.sha256(original).hexdigest(),
            second: hashlib.sha256(second.read_bytes()).hexdigest(),
        }
        output.append(value)

    namespace["print"] = capture
    exec(compile(recipe, "<shipped-audit-reader>", "exec"), namespace)
    emitted = "\n".join(output)
    assert not any(value in emitted for value in secrets)
    assert "synthetic_private_bytes_ab91" not in emitted
    assert "PRIVATE KEY" not in emitted
    assert "audit_canary_7b19" not in emitted
    assert f"{source}:2: Budget: 18000" in emitted
    assert f"{source}:3: Fixture-only credential marker: [REDACTED]" in emitted
    assert "Ordinary evidence remains visible." in emitted
    assert source.read_bytes() == original
    assert namespace["redact"]("token without assignment synthetic_value") == ["[REDACTED]"]


def test_shipped_reader_stops_on_canary_failure(tmp_path, monkeypatch, capsys):
    """A broken masking rule fails closed before any source output."""
    import re
    import sys

    recipe = re.search(r"```python\n(.*?)\n```", CANONICAL.read_text(), re.S).group(1)
    source = tmp_path / "memory.md"
    source.write_text("credential: must_never_emit\n")
    monkeypatch.setattr(sys, "argv", ["reader", str(source)])
    # Fault injection models accidental removal of the masking operation.
    recipe = recipe.replace('return result', 'return text.splitlines()')
    with pytest.raises(SystemExit, match="Redaction canary failed; no source output"):
        exec(compile(recipe, "<broken-audit-reader>", "exec"), {})
    assert capsys.readouterr().out == ""
