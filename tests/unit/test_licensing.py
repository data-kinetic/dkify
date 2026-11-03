"""Keep the file-level license grants and actual distribution inputs consistent.

These metadata checks use no network or real home. The distribution acceptance
tests separately build real unpublished artifacts and check their exact bytes.
"""

from __future__ import annotations

import hashlib
import json
import shlex
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXPRESSION = "Apache-2.0 AND MIT-0"
LICENSE_INPUTS = {"LICENSE", "LICENSES/*.txt", "NOTICE", "LICENSING.md", "THIRD_PARTY_NOTICES.md", "REUSE.toml"}
SCAFFOLD_DIRS = {"commands", "agents", "hooks", "memory", "templates", "scripts"}


def project() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]


def annotations() -> list[dict]:
    data = tomllib.loads((ROOT / "REUSE.toml").read_text())
    assert data["version"] == 1
    return data["annotations"]


def scaffold_problems(paths: list[str]) -> list[str]:
    problems = []
    if len(paths) != len(set(paths)):
        problems.append("duplicate scaffold path")
    for rel in paths:
        path = Path(rel)
        if any(c in rel for c in "*?[]") or path.is_absolute() or ".." in path.parts:
            problems.append(f"not an exact relative path: {rel}")
        if not (ROOT / path).is_file():
            problems.append(f"missing scaffold: {rel}")
        parts = path.parts
        if rel != "src/dkify/share/config.defaults.toml" and not (
            parts[:3] == ("src", "dkify", "share") and len(parts) > 4 and parts[3] in SCAFFOLD_DIRS
        ):
            problems.append(f"outside reviewed scaffold directories: {rel}")
    return problems


def test_scaffold_license_is_an_exact_scoped_grant() -> None:
    rows = annotations()
    assert rows[0] == {
        "path": "**", "precedence": "closest",
        "SPDX-FileCopyrightText": "2026 Data Kinetic Corp", "SPDX-License-Identifier": "Apache-2.0",
    }
    mit = [r for r in rows if r["SPDX-License-Identifier"] == "MIT-0"]
    assert len(mit) == 1
    assert mit[0]["precedence"] == "closest"  # never erase an existing upstream file notice
    assert scaffold_problems(mit[0]["path"]) == []
    assert {
        "src/dkify/share/commands/dk-auto.md", "src/dkify/share/commands/dk-build.md",
        "src/dkify/share/templates/agents-block.md", "src/dkify/share/hooks/omp-dkify.ts",
        "src/dkify/share/agents/dk-worker.md", "src/dkify/share/templates/dashboard.html",
    } <= set(mit[0]["path"])
    assert all(r.get("precedence", "closest") == "closest" for r in rows)


@pytest.mark.parametrize("planted", [
    "src/dkify/share/**", "src/dkify/share/contracts/dkav3.app.v1.schema.json",
    "src/dkify/share/data/dk.run.v3.json", "src/dkify/cli.py", "../external.md",
])
def test_broad_or_implementation_grants_are_rejected(planted: str) -> None:
    assert scaffold_problems([planted])


def test_stale_or_duplicate_scaffold_entries_are_rejected() -> None:
    assert scaffold_problems(["src/dkify/share/templates/nonexistent.md"])
    rel = "src/dkify/share/templates/agents-block.md"
    assert scaffold_problems([rel, rel]) == ["duplicate scaffold path"]


def test_dkav3_imports_have_an_explicit_owner_authorized_grant() -> None:
    row = annotations()[-1]
    assert row["path"] == ["src/dkify/share/contracts/dkav3.app.v1.schema.json", "tests/fixtures/dkav3-conformance/**"]
    assert row["SPDX-License-Identifier"] == "Apache-2.0"
    assert row["SPDX-FileCopyrightText"] == "2026 Data Kinetic Corp"
    assert "2026-10-22" in row["SPDX-FileComment"]
    assert "authorized" in row["SPDX-FileComment"]
    # Adding licensing information must not mutate the pinned cross-repository schema. The pin moves only by
    # re-vendoring on purpose (007/T005 took platform-v1.1.0, the version with role_identifiers).
    data = (ROOT / "src/dkify/share/contracts/dkav3.app.v1.schema.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == "2c9be4e5957da3e8951ee0f5d18c513618334f911f83126a6cd50ff85b38862b"


def test_standard_texts_and_copyright_are_preserved() -> None:
    apache = (ROOT / "LICENSE").read_bytes()
    assert apache == (ROOT / "LICENSES/Apache-2.0.txt").read_bytes()
    assert hashlib.sha256(apache).hexdigest() == "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
    assert b"END OF TERMS AND CONDITIONS" in apache
    assert b"9. Accepting Warranty or Additional Liability" in apache
    mit = (ROOT / "LICENSES/MIT-0.txt").read_text()
    assert "Copyright 2026 Data Kinetic Corp" in mit
    assert "THE SOFTWARE IS PROVIDED" in mit
    assert "shall be included in all copies" not in mit  # MIT attribution must not be added to MIT-0
    assert "Copyright 2026 Data Kinetic Corp" in (ROOT / "NOTICE").read_text()


def test_package_metadata_carries_every_license_file() -> None:
    cfg = project()
    build = tomllib.loads((ROOT / "pyproject.toml").read_text())["build-system"]
    assert build["requires"] == ["hatchling>=1.27.0"]  # first backend release with final PEP 639 support
    assert cfg["license"] == EXPRESSION
    assert set(cfg["license-files"]) == LICENSE_INPUTS
    for pattern in cfg["license-files"]:
        assert list(ROOT.glob(pattern)), f"missing distribution license input: {pattern}"
    # A pending imported grant cannot silently disappear behind an Apache/MIT label.
    for row in annotations():
        identifier = row["SPDX-License-Identifier"]
        if identifier.startswith("LicenseRef-"):
            assert identifier in cfg["license"], "unresolved imported material must be disclosed in metadata"
            assert (ROOT / "LICENSES" / f"{identifier}.txt").is_file()


def context_problems(dockerfile: str, ignore: str, inputs: set[str]) -> list[str]:
    allowed = {line.strip() for line in ignore.splitlines() if line.strip().startswith("!")}
    build_sources, final_sources = set(), set()
    for line in dockerfile.splitlines():
        if not line.startswith("COPY "):
            continue
        fields = shlex.split(line)[1:]
        if fields[0] == "--from=build" and fields[-1].startswith("/usr/share/doc/dkify/"):
            final_sources.update(fields[1:-1])
        elif not fields[0].startswith("--"):
            build_sources.update(fields[:-1])
    problems = []
    for rel in inputs:
        parent = rel.split("/", 1)[0]
        if f"!{rel}" not in allowed and f"!{parent}/" not in allowed:
            problems.append(f"excluded input: {rel}")
        if rel not in build_sources and parent not in build_sources:
            problems.append(f"not copied into build: {rel}")
        if f"/src/{rel}" not in final_sources and f"/src/{parent}" not in final_sources:
            problems.append(f"not copied into image notices: {rel}")
    return problems


def test_container_label_and_build_context_match_package() -> None:
    dockerfile = (ROOT / "containers/dkify/Dockerfile").read_text()
    ignore = (ROOT / "containers/dkify/Dockerfile.dockerignore").read_text()
    inputs = {p.relative_to(ROOT).as_posix() for glob in project()["license-files"] for p in ROOT.glob(glob)}
    assert f'org.opencontainers.image.licenses="{project()["license"]}"' in dockerfile
    assert context_problems(dockerfile, ignore, inputs) == []
    assert "excluded input: NOTICE" in context_problems(dockerfile, ignore.replace("!NOTICE\n", ""), inputs)
    assert "not copied into build: NOTICE" in context_problems(dockerfile.replace("LICENSE NOTICE", "LICENSE"), ignore, inputs)
    assert "not copied into image notices: NOTICE" in context_problems(dockerfile.replace("/src/NOTICE ", ""), ignore, inputs)


def test_context_mode_wrapper_does_not_relicense_its_dependency() -> None:
    wrapper = json.loads((ROOT / "scripts/context_mode/package.json").read_text())
    lock = json.loads((ROOT / "scripts/context_mode/package-lock.json").read_text())["packages"]
    assert wrapper["private"] is True
    assert wrapper["license"] == lock[""]["license"] == "Apache-2.0"
    assert wrapper["dependencies"]["context-mode"] == lock["node_modules/context-mode"]["version"] == "1.0.169"
    assert lock["node_modules/context-mode"]["license"] == "Elastic-2.0"
    assert project()["dependencies"] == ["PyYAML>=6.0"]


def test_distribution_selection_retains_license_inputs_and_optional_stamp() -> None:
    build = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]
    assert build["ignore-vcs"] is True  # intentional nested .dk/.gitignore fixtures
    assert build["targets"]["wheel"]["packages"] == ["src/dkify"]
    selected = set(build["targets"]["sdist"]["only-include"])
    assert {"src/dkify", "pyproject.toml", "uv.lock", "README.md"} <= selected
    for pattern in project()["license-files"]:
        for path in ROOT.glob(pattern):
            rel = path.relative_to(ROOT)
            assert rel.as_posix() in selected or rel.parts[0] in selected
    for target in ("wheel", "sdist"):
        assert build["targets"][target]["artifacts"] == ["src/dkify/_build.json"]
