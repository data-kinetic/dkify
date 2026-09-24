"""Tools surfaced to the model: read_file, apply_patch, list_dir, grep, run_bash.

[NOPSH] enforced via sandbox denylist.
[NOLOG] handled at the recorder layer; tools may receive secrets in args.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkd.config import Sandbox
from dkd.envscrub import agent_tool_env, project_env

# OpenAI-style tool schemas — the literal `tools` array passed to chat.completions.create.
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file from the repo. Optional 1-indexed start/end line range.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start": {"type": "integer", "minimum": 1},
                    "end": {"type": "integer", "minimum": 1},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apply_patch",
            "description": "Apply a unified diff to the working tree using `git apply --3way`.",
            "parameters": {
                "type": "object",
                "properties": {"diff": {"type": "string"}},
                "required": ["diff"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List entries in a repo-relative directory, one per line.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grep",
            "description": "Recursive ripgrep-style search. Returns up to 200 matching lines.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                    "path": {"type": "string"},
                    "glob": {"type": "string"},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "str_replace_editor",
            "description": (
                "Replace the unique occurrence of `old_str` with `new_str` in `path`. "
                "Use this for single-line / block replacements where exact quoting is "
                "easier than producing a unified diff. For multi-line / structural "
                "edits prefer apply_patch. Errors when old_str is missing or appears "
                "more than once — provide more context to make the match unique."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_str": {"type": "string"},
                    "new_str": {"type": "string"},
                },
                "required": ["path", "old_str", "new_str"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_bash",
            "description": (
                "Run a bash command from the repo root. Subject to the sandbox denylist. "
                "Returns combined stdout+stderr (last 8 KB) and exit code."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cmd": {"type": "string"},
                    "timeout_s": {"type": "integer", "minimum": 1, "maximum": 600},
                },
                "required": ["cmd"],
            },
        },
    },
]


class SandboxViolation(RuntimeError):
    pass


_TEXT_MATCH_HINT = (
    "if this was only text inside a quoted string or a search pattern, use the "
    "grep/read_file tools instead"
)

GLOBAL_INSTALL_REFUSAL = (
    "global package installs and interpreter changes are not allowed; the gate toolchain "
    "is the venv on your PATH (.dk/.venv or $DK_VENV); if a tool or dependency is "
    "missing, report it as a blocker instead. " + _TEXT_MATCH_HINT
)

#: Always enforced by `run_bash`, on top of the project's configurable denylist: a
#: project's `distributor.yaml` predates these and can drop any of its own patterns.
#: Live transcripts show the agent reaching for exactly these when a gate failed for an
#: environmental reason. Word-bounded and conservative, and deliberately NOT a shell
#: parser: quoting is not understood, so the refusal says what to do if the match was only
#: text. A plain `pip install` inside the task's OWN venv is not refused —
#: `PIP_REQUIRE_VIRTUALENV` and the venv-first PATH (`envscrub.agent_tool_env`) handle it.
_CMD_START = r"(?:^|[;&|(`\n]|\$\()\s*"
#: Wrappers that run their argument as the command: `env sudo`, `xargs sudo`, `time sudo`.
_WRAPPERS = r"(?:(?:env|command|exec|nohup|time|xargs)(?:\s+-\S+)*\s+)*"
GLOBAL_INSTALL_PATTERNS: tuple[str, ...] = (
    r"--break-system-packages\b",
    r"\bpip(?:3(?:\.\d+)?)?\s+install\b[^;&|\n]*\s--user\b",
    r"\bpyenv\s+(?:local|global|install)\b",
    r"\bbrew\s+(?:install|upgrade|uninstall)\b",
    r"\buv\s+tool\s+install\b",
    r"\buv\s+pip\s+install\b[^;&|\n]*\s--system\b",
    r"\bpipx\s+install\b",
    # The npm family, globally.
    r"\bnpm\s+(?:-g|--global)\s+(?:i|install|add)\b",
    r"\bnpm\s+(?:i|install|add)\b[^;&|\n]*\s(?:-g|--global)\b",
    r"\b(?:pnpm|bun)\s+add\b[^;&|\n]*\s(?:-g|--global)\b",
    r"\byarn\s+global\s+add\b",
    # Privilege escalation, bare, path-prefixed (`/usr/bin/sudo`) or behind a wrapper.
    _CMD_START + _WRAPPERS + r"(?:\S*/)?(?:sudo|doas)\b",
    _CMD_START + _WRAPPERS + r"(?:\S*/)?su\s+(?:-\S+\s+)*-c\b",
    # Tampering with the tool env's pip guard.
    r"\bPIP_(?:REQUIRE_VIRTUALENV|BREAK_SYSTEM_PACKAGES|USER)\s*=",
    r"\bunset\s+PIP_",
    r"(?:^|\s)-u\s+PIP_",
    r"\bpip\b[^\n]*--isolated\b",
)

WORKTREE_INSTALL_REFUSAL = (
    "this task runs in a worktree that shares the main checkout's venv; installing would "
    "change it for every task. The gates already import this worktree's code (src is on "
    "PYTHONPATH). If a dependency is missing, report it as a blocker. " + _TEXT_MATCH_HINT
)

#: Refused only when the venv is BORROWED (a `--parallel` worktree task, `gate_root` set
#: and not the task's own root). `pip install -e .` there repointed MAIN's editable install
#: at the worktree, which `remove_worktree(force=True)` then deleted — leaving the user's
#: venv importing from a missing path — and parallel tasks could pip into it at once.
BORROWED_VENV_INSTALL_PATTERNS: tuple[str, ...] = (
    r"\bpip(?:3(?:\.\d+)?)?\s+install\b",
    r"\buv\s+(?:pip\s+install|sync|add)\b",
)


@dataclass
class ToolContext:
    repo_root: Path
    sandbox: Sandbox
    #: The checkout whose venv this task's tools borrow — the MAIN repo for a `--parallel`
    #: worktree task (the same `gate_root` its gates use). None: the task's own root.
    gate_root: Path | None = None

    def _venv_is_borrowed(self) -> bool:
        return (self.gate_root is not None
                and Path(self.gate_root).resolve() != Path(self.repo_root).resolve())

    def _resolve(self, path: str) -> Path:
        p = (self.repo_root / path).resolve()
        try:
            p.relative_to(self.repo_root.resolve())
        except ValueError as e:
            raise SandboxViolation(f"path escapes repo root: {path}") from e
        return p

    def read_file(self, path: str, start: int | None = None, end: int | None = None) -> str:
        p = self._resolve(path)
        text = p.read_text(encoding="utf-8")
        if start is None and end is None:
            return text
        lines = text.splitlines(keepends=True)
        s = (start or 1) - 1
        e = end if end is not None else len(lines)
        return "".join(lines[s:e])

    def list_dir(self, path: str) -> str:
        p = self._resolve(path)
        if not p.is_dir():
            raise FileNotFoundError(f"not a directory: {path}")
        return "\n".join(sorted(entry.name for entry in p.iterdir()))

    def grep(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        cmd = ["grep", "-rn", "-E", pattern]
        if glob:
            cmd.extend(["--include", glob])
        cmd.append(str(self._resolve(path)))
        proc = subprocess.run(  # noqa: S603 — args are list, no shell
            cmd, capture_output=True, text=True, cwd=self.repo_root, timeout=30, check=False,
            env=project_env(),
        )
        out = proc.stdout.splitlines()[:200]
        return "\n".join(out) if out else "(no matches)"

    def apply_patch(self, diff: str) -> str:
        # 003: --recount forgives off-by-one hunk counts; --ignore-whitespace
        # forgives trailing-newline / extra-whitespace differences. Cheap models
        # frequently produce diffs with these defects; the underlying change
        # is correct — the diff syntax just needs to be lenient.
        # --3way (preserved) surfaces partial conflicts as merge markers.
        # --whitespace=fix (preserved) normalizes indentation differences.
        proc = subprocess.run(
            [
                "git",
                "apply",
                "--3way",
                "--whitespace=fix",
                "--recount",
                "--ignore-whitespace",
                "-",
            ],
            input=diff,
            capture_output=True,
            text=True,
            cwd=self.repo_root,
            timeout=60,
            check=False,
            env=project_env(),  # `git apply` is harmless, but the rule is one rule
        )
        if proc.returncode != 0:
            return f"PATCH_FAILED exit={proc.returncode}\n{proc.stderr}"
        return "PATCH_APPLIED"

    def str_replace_editor(self, path: str, old_str: str, new_str: str) -> str:
        """Replace the unique occurrence of `old_str` with `new_str` in `path`.

        Returns:
          - `OLD_STR_NOT_FOUND: pattern not present in <path>` when count == 0
          - `OLD_STR_AMBIGUOUS: pattern occurred N times in <path>; ...` when count > 1
          - `STR_REPLACED` on success.

        Per FR-002, the error messages do NOT include surrounding file content;
        the model can call read_file for context. This is defense in depth for
        [NOLOG] — file content could echo a secret pattern.
        """
        p = self._resolve(path)
        if not p.is_file():
            return f"FILE_NOT_FOUND: {path}"
        text = p.read_text(encoding="utf-8")
        count = text.count(old_str)
        if count == 0:
            return f"OLD_STR_NOT_FOUND: pattern not present in {path}"
        if count > 1:
            return (
                f"OLD_STR_AMBIGUOUS: pattern occurred {count} times in {path}; "
                "provide more context to make the match unique"
            )
        # Exactly one occurrence — substitute via str.replace with count=1.
        new_text = text.replace(old_str, new_str, 1)
        p.write_text(new_text, encoding="utf-8")
        return "STR_REPLACED"

    def run_bash(self, cmd: str, timeout_s: int | None = None) -> str:
        for pat in self.sandbox.denylist_patterns:
            if re.search(pat, cmd):
                raise SandboxViolation(f"command matched denylist /{pat}/: {cmd!r}")
        for pat in GLOBAL_INSTALL_PATTERNS:
            if re.search(pat, cmd):
                raise SandboxViolation(f"{GLOBAL_INSTALL_REFUSAL} (refused: {cmd!r})")
        if self._venv_is_borrowed():
            for pat in BORROWED_VENV_INSTALL_PATTERNS:
                if re.search(pat, cmd):
                    raise SandboxViolation(f"{WORKTREE_INSTALL_REFUSAL} (refused: {cmd!r})")
        timeout = timeout_s or 60
        proc = subprocess.run(  # noqa: S602 — shell=True needed for user-provided cmd
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            cwd=self.repo_root,
            timeout=timeout,
            check=False,
            # The project's own toolchain (pytest, mypy, …): never the engine's import paths,
            # and never a global install (`agent_tool_env`).
            env=agent_tool_env(self.repo_root, gate_root=self.gate_root),
        )
        combined = (proc.stdout + proc.stderr)[-8192:]
        return f"EXIT {proc.returncode}\n{combined}"


def dispatch(ctx: ToolContext, name: str, args: dict[str, Any]) -> str:
    """Invoke a tool by name. Returns the string the model will see."""
    if name == "read_file":
        return ctx.read_file(**args)
    if name == "list_dir":
        return ctx.list_dir(**args)
    if name == "grep":
        return ctx.grep(**args)
    if name == "apply_patch":
        return ctx.apply_patch(**args)
    if name == "str_replace_editor":
        return ctx.str_replace_editor(**args)
    if name == "run_bash":
        return ctx.run_bash(**args)
    raise ValueError(f"unknown tool {name!r}")
