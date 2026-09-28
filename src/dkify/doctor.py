"""dkify doctor: every finding names its fix. Exit 0 = nothing to fix, 1 = something to fix."""

from __future__ import annotations

import shutil
from pathlib import Path

from dkify import __version__, config, emit, paths

AGENT_BINARIES = {"claude": "claude", "codex": "codex", "omp": "omp"}
AGENTS_BLOCK_BUDGET = 8 * 1024


def run(project: Path | None) -> int:
    findings: list[tuple[str, str, str]] = []  # (level, what, fix)

    def check(ok: bool, level: str, what: str, fix: str) -> None:
        if not ok:
            findings.append((level, what, fix))

    check(shutil.which("git") is not None, "error", "git is not on PATH", "install git")
    share_version = paths.central_share() / "VERSION"
    check(share_version.is_file(), "warn", "central share missing (~/.dk/share)", "run `dkify setup`")
    if share_version.is_file():
        found = share_version.read_text().strip()
        check(found == __version__, "warn", f"central share is {found}, dkify is {__version__}", "run `dkify setup`")

    if project is not None:
        try:
            cfg, _ = config.load(project)
        except config.ConfigError as exc:
            findings.append(("error", f"config does not parse: {exc}", "fix the TOML syntax"))
            cfg = {}
        for problem in config.unknown_keys(project):
            findings.append(("warn", f"unknown config key {problem}", "remove it, or check `dkify config explain`"))
        for agent in cfg.get("agents", []):
            binary = AGENT_BINARIES.get(agent)
            check(binary is None or shutil.which(binary) is not None, "warn",
                  f"agent `{agent}` is configured but `{binary}` is not on PATH", f"install {agent} or remove it from agents")
        agents_md = project / "AGENTS.md"
        if agents_md.is_file():
            text = agents_md.read_text()
            if "<!-- dk:generated:start -->" in text:
                block = text.split("<!-- dk:generated:start -->", 1)[1].split("<!-- dk:generated:end -->", 1)[0]
                check(len(block.encode()) <= AGENTS_BLOCK_BUDGET, "warn",
                      f"AGENTS.md dkify block is {len(block.encode())} bytes (budget {AGENTS_BLOCK_BUDGET})",
                      "trim share/templates/agents-block.md or its override")
        from dkify import scaffold

        emit_json, emit.JSON = emit.JSON, True  # silence the dry run's own lines
        try:
            import contextlib, io

            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                drift = scaffold.sync(project, check=True)
        finally:
            emit.JSON = emit_json
        check(drift == 0, "warn", "agent surfaces are out of date", "run `dkify sync`")

    for level, what, fix in findings:
        emit.event("doctor.finding", f"{level:5}  {what}\n       fix: {fix}", level=level, what=what, fix=fix, log=False)
    errors = sum(1 for f in findings if f[0] == "error")
    emit.result({"findings": len(findings), "errors": errors},
                "doctor: all clear" if not findings else f"doctor: {len(findings)} finding(s), {errors} error(s)")
    return 1 if findings else 0
