"""Tools surfaced to the model: read_file, apply_patch, list_dir, grep, run_bash.

[NOPSH] enforced via sandbox denylist.
[NOLOG] handled at the recorder layer; tools may receive secrets in args.
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkd.config import Sandbox
from dkd.envscrub import agent_tool_env, project_env

#: Directories whose CONTENTS are pipeline machinery, not task material: run history,
#: dependency venvs, VCS internals, and language/tooling caches. An implementer that
#: reads or greps into these burns turns and tokens on data about past runs instead of
#: the task — one live verify run spent ~25 of 30 turns reading `.dk/telemetry/runs/*`,
#: transcripts, `.dk/runs/*/result.json`, graph.json and gates.yaml before hitting
#: max_turns; a separate live run grep'd into `.dk/telemetry/runs/*.transcript.jsonl`
#: and re-sent a ~76k-token match every turn until the provider cut it off with a 402.
#: `.dk/specs/` and `.dk/memory/` are deliberately NOT here — they are legitimate context.
_EXCLUDED_DIR_NAMES = frozenset({
    ".git", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache",
})
#: Exact repo-root-relative paths (as part-tuples), so excluding "telemetry" or "runs"
#: does not also swallow a legitimately named `dkd/telemetry/` SOURCE package or a
#: project's own `runs/` directory outside `.dk/`. Covers dkd's own ephemeral task
#: worktrees too: `create_worktree` puts them at `.dk/telemetry/worktrees/<run_id>/`.
_EXCLUDED_ROOT_PREFIXES: tuple[tuple[str, ...], ...] = (
    (".dk", "telemetry"),
    (".dk", "runs"),
    (".dk", "distributor", ".venv"),
    (".dk", ".venv"),
)

EXCLUDED_PATH_MESSAGE = "pipeline-internal; not part of the task"

#: Any single tool result is capped before it re-enters the conversation and gets
#: re-sent on every subsequent turn — the token-cost mechanism a live incident measured
#: (one oversized grep match cost ~76k tokens/turn for the rest of the run).
TOOL_RESULT_MAX_CHARS = 20_000


def _is_pipeline_excluded(rel_parts: tuple[str, ...]) -> bool:
    # macOS's default filesystem is case-insensitive but case-PRESERVING: `.DK/Runs/x`
    # and `.dk/runs/x` can be the same file on disk, but `Path.resolve()` does not
    # normalize the casing the model happened to type. Compare case-folded so a
    # differently-cased spelling cannot walk past the exclusion.
    folded = tuple(part.casefold() for part in rel_parts)
    if any(part in _EXCLUDED_DIR_NAMES for part in folded):
        return True
    return any(folded[: len(prefix)] == prefix for prefix in _EXCLUDED_ROOT_PREFIXES)


def cap_tool_result(text: str, *, limit: int = TOOL_RESULT_MAX_CHARS) -> tuple[str, bool]:
    """Cap a tool result before it re-enters the loop's conversation.

    Returns `(possibly-truncated text, was it truncated)`. Keeps the head — the part a
    model most likely asked for, the start of a file or the first matches — and appends
    a note naming how much was cut and how to narrow the next call.
    """
    if len(text) <= limit:
        return text, False
    remaining = len(text) - limit
    note = (f"\n[truncated: {remaining} more chars; narrow your search (path/pattern) "
            "or read a specific file range]")
    return text[:limit] + note, True


#: `grep`'s own per-LINE cap, on top of its 200-line cap and the general
#: `TOOL_RESULT_MAX_CHARS` cap on the joined result. A live incident: dkd's grep was
#: plain `grep -rn`, so a matching line inside a `.transcript.jsonl` file is a whole
#: JSON telemetry event — tens of KB — and 200 of those is megabytes, well past the
#: whole-result cap doing anything but chopping the last few lines off. Each line is
#: capped independently so ONE huge line cannot dominate the result.
GREP_LINE_MAX_CHARS = 300


def _truncate_grep_line(line: str, *, limit: int = GREP_LINE_MAX_CHARS) -> str:
    if len(line) <= limit:
        return line
    return line[:limit] + "…[line truncated]"


def _grep_line_path(line: str) -> str:
    """The `path` half of a `path:lineno:content` grep result line."""
    return line.split(":", 1)[0]


#: A pattern using one of these needs a PCRE engine (`\b`, `\w`, `\s` and friends are not
#: POSIX ERE — GNU grep's `-E` supports them as an extension, but `git grep -E` on macOS
#: (Homebrew git 2.52, tested) silently matches NOTHING for them, so `\bparse_rows\b`
#: comes back "(no matches)" — false evidence of absence for a verify task. `\<`/`\>`
#: (GNU word-boundary anchors) have the same failure mode there.
_PCRE_ONLY_ESCAPES_RE = re.compile(r"\\[bBwWsS<>]")


def _needs_perl_regex(pattern: str) -> bool:
    return bool(_PCRE_ONLY_ESCAPES_RE.search(pattern))


def _git_exclude_pathspecs() -> list[str]:
    """`:(exclude)` pathspecs for `git grep`, so it never READS an excluded file in the
    first place (the output-side `_is_excluded` filter in `_git_grep_lines` stays too,
    as a backstop for whatever this list misses or gets wrong). `.git` is left out: git
    never searches its own internals regardless."""
    specs = [f":(exclude){'/'.join(prefix)}" for prefix in _EXCLUDED_ROOT_PREFIXES]
    specs += [
        f":(exclude,glob)**/{name}/**" for name in sorted(_EXCLUDED_DIR_NAMES) if name != ".git"
    ]
    return specs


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

    def _is_excluded(self, p: Path) -> bool:
        try:
            rel = p.resolve().relative_to(self.repo_root.resolve())
        except ValueError:
            return False
        return _is_pipeline_excluded(rel.parts)

    def read_file(self, path: str, start: int | None = None, end: int | None = None) -> str:
        p = self._resolve(path)
        if self._is_excluded(p):
            return EXCLUDED_PATH_MESSAGE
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
        if self._is_excluded(p):
            return EXCLUDED_PATH_MESSAGE
        return "\n".join(
            sorted(entry.name for entry in p.iterdir() if not self._is_excluded(entry))
        )

    def _walk_included_files(self, root: Path, glob: str | None) -> list[Path]:
        """Files under `root`, skipping excluded directories DURING traversal (never
        descending into them) rather than filtering their contents out afterward.

        Directory-name pruning alone misses a SYMLINKED file that lives in an included
        directory but resolves into an excluded one (`os.walk` does not follow
        symlinked directories by default, but a symlinked FILE still shows up in
        `filenames` as-is) — each file gets its own `_is_excluded` check too, which
        resolves the symlink before comparing.
        """
        files: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dpath = Path(dirpath)
            dirnames[:] = [d for d in dirnames if not self._is_excluded(dpath / d)]
            for fname in filenames:
                fpath = dpath / fname
                if self._is_excluded(fpath):
                    continue
                if glob and not fnmatch.fnmatch(fname, glob):
                    continue
                files.append(fpath)
        return files

    def _in_git_repo(self) -> bool:
        try:
            proc = subprocess.run(  # noqa: S603 — args are list, no shell
                ["git", "-C", str(self.repo_root), "rev-parse", "--is-inside-work-tree"],
                capture_output=True, text=True, timeout=5, check=False, env=project_env(),
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return proc.returncode == 0 and proc.stdout.strip() == "true"

    def _git_grep_perl_supported(self) -> bool:
        """Probed once per `ToolContext` and cached: does this git's `grep -P` work at
        all? Homebrew git on macOS ships without PCRE support in some builds, and even
        where `-E` "succeeds" it silently drops `\\b`/`\\w`/`\\s` matches rather than
        erroring — so a positive/negative result from `-E` cannot be used to detect
        support. The pathspec is a glob matching no real file, so this never actually
        reads repo content (works on a fresh, zero-commit repo too) — a clean `-q` exit
        of 0 or 1 means `-P` was accepted as a flag; anything else (128, typically) means
        git rejected it outright."""
        cached = getattr(self, "_perl_supported_cache", None)
        if cached is None:
            try:
                proc = subprocess.run(  # noqa: S603 — args are list, no shell
                    ["git", "-C", str(self.repo_root), "grep", "-P", "-q", "-e", "^$",
                     "--", "*.dkd-perl-probe-nonexistent"],
                    capture_output=True, text=True, timeout=5, check=False, env=project_env(),
                )
                cached = proc.returncode in (0, 1)
            except (OSError, subprocess.TimeoutExpired):
                cached = False
            self._perl_supported_cache = cached
        return cached

    def _git_grep_lines(self, pattern: str, root: Path, glob: str | None) -> list[str]:
        """`.gitignore`-aware search: tracked files plus untracked-but-not-ignored ones
        (`--untracked --exclude-standard`), which is exactly the split a live incident
        needed — a project's own `.dk/telemetry`/`.dk/runs` are commonly gitignored, so
        this alone keeps them out, cheaply, at git's own traversal. `:(exclude)`
        pathspecs (`_git_exclude_pathspecs`) keep git from reading an excluded file even
        when it ISN'T gitignored; the output is filtered against the same exclusion list
        again as a backstop for whatever a pathspec gets wrong.

        Regex engine: prefers `-P` (Perl-compatible — `\\b`/`\\w`/`\\s` work correctly)
        when this git supports it; otherwise `-E`, but only for a pattern that does not
        need PCRE escapes (`grep()` routes those to the plain walk instead, since `git
        grep -E` on macOS silently matches nothing for them rather than erroring)."""
        try:
            rel = root.resolve().relative_to(self.repo_root.resolve())
        except ValueError:
            rel = Path(".")
        pathspec = str(rel) if str(rel) != "." else "."
        regex_flag = "-P" if self._git_grep_perl_supported() else "-E"
        try:
            proc = subprocess.run(  # noqa: S603 — args are list, no shell
                ["git", "-C", str(self.repo_root), "grep", "-n", "-H", regex_flag,
                 "--untracked", "--exclude-standard", "-e", pattern,
                 "--", pathspec, *_git_exclude_pathspecs()],
                capture_output=True, text=True, timeout=30, check=False, env=project_env(),
            )
        except (OSError, subprocess.TimeoutExpired):
            return self._plain_grep_lines(pattern, root, glob)
        if proc.returncode not in (0, 1):  # >=2: git grep itself errored — fall back
            return self._plain_grep_lines(pattern, root, glob)
        lines = [
            ln for ln in proc.stdout.splitlines()
            if not self._is_excluded(self.repo_root / _grep_line_path(ln))
        ]
        if glob:
            lines = [ln for ln in lines if fnmatch.fnmatch(Path(_grep_line_path(ln)).name, glob)]
        return lines

    def _plain_grep_lines(self, pattern: str, root: Path, glob: str | None) -> list[str]:
        if root.is_file():
            files = [root] if not (glob and not fnmatch.fnmatch(root.name, glob)) else []
        else:
            files = self._walk_included_files(root, glob)
        if not files:
            return []
        lines: list[str] = []
        batch_size = 500  # keeps argv short on a large tree; also lets an early cap exit
        for i in range(0, len(files), batch_size):
            if len(lines) >= 200:
                break
            batch = files[i : i + batch_size]
            proc = subprocess.run(  # noqa: S603 — args are list, no shell
                ["grep", "-n", "-H", "-E", "-e", pattern, "--", *(str(f) for f in batch)],
                capture_output=True, text=True, cwd=self.repo_root, timeout=30, check=False,
                env=project_env(),
            )
            lines.extend(proc.stdout.splitlines())
        return lines

    def grep(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        root = self._resolve(path)
        if self._is_excluded(root):
            return EXCLUDED_PATH_MESSAGE
        # Prefer a `.gitignore`-aware search when one is available and the pattern is
        # one it can answer correctly; otherwise walk the filesystem ourselves, pruning
        # the same excluded directories during traversal.
        use_git = self._in_git_repo() and (
            self._git_grep_perl_supported() or not _needs_perl_regex(pattern)
        )
        if use_git:
            lines = self._git_grep_lines(pattern, root, glob)
        else:
            lines = self._plain_grep_lines(pattern, root, glob)
        out = [_truncate_grep_line(ln) for ln in lines[:200]]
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
        # The engine's owned child (DKOSPLAT-102): the command leads its own session, and a
        # timeout, a stop or this process dying takes its whole group down. `subprocess.run`
        # killed only the shell, so a timed-out `pytest -n auto` kept every worker running
        # beside the agent's next command. Raises `TimeoutExpired` as before.
        from dkify.runtime import agent_process

        stdout, stderr, returncode, _stopped = agent_process.run(
            ["/bin/sh", "-c", cmd],  # shell needed for the model's command, as shell=True ran it
            cwd=str(self.repo_root),
            timeout=timeout,
            # The project's own toolchain (pytest, mypy, …): never the engine's import paths,
            # and never a global install (`agent_tool_env`).
            env=agent_tool_env(self.repo_root, gate_root=self.gate_root),
        )
        combined = (stdout + stderr)[-8192:]
        return f"EXIT {returncode}\n{combined}"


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
