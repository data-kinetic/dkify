"""App harness entities, parsed from `harness/<name>/harness.yaml` (spec 015 data model).

Read-only input to dkify: nothing here is ever written back under `harness/`. [NOHRN]
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class HarnessError:
    """One validation finding. Validation collects every one; it never stops at the first."""

    harness: str
    #: Where in the declaration, e.g. `skills[2].source`, or `harness.yaml` for the file.
    where: str
    message: str

    def __str__(self) -> str:
        return f"harness {self.harness}: {self.where}: {self.message}"


@dataclass(frozen=True)
class HarnessCli:
    #: A non-empty argv, run only by `dkify harness verify`, only as a subprocess.
    command: tuple[str, ...]
    contract: str


@dataclass(frozen=True)
class Skill:
    verb: str
    #: The declared path, relative to the harness directory.
    source: str
    #: The repo-relative path (`harness/dataset/skills/onboard/SKILL.md`); the manifest's `source`.
    source_rel: str
    #: The SKILL.md frontmatter `description`, stripped and non-empty.
    description: str
    #: `<name>-<verb>`: stored, shown, rendered and typed (amendment A001).
    command_id: str


@dataclass(frozen=True)
class AppHarness:
    name: str
    version: str
    requires_dkify: str
    requires_plugins: tuple[str, ...]
    cli: HarnessCli | None
    skills: tuple[Skill, ...]
    rules: str | None
    gates: tuple[str, ...]
    #: The absolute `harness/<name>` directory, for resolution only.
    root: Path
    #: The repo-relative `harness/<name>/harness.yaml`.
    manifest_path: str

    @property
    def owner(self) -> str:
        return f"app:{self.name}"
