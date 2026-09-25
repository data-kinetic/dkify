"""The project's stack, read off disk at `init` — and the gates and CI that fit it (#269).

WHY. `init` used to ship three ACTIVE Python gates (ruff, mypy, pytest) and a `make test`
workflow into every repository. In a Next.js repo every gate exited 127 — "command not
found" — which is the exact failure `gates.yaml`'s own header documents: a gate that cannot
go green is a gate that gets waived. The scaffold shipped the defect it warns about.

So `init` looks first. The evidence is deliberately narrow, and only files a toolchain
itself writes count:

    pyproject.toml or setup.cfg                  → python
    package.json + pnpm-lock.yaml / package-lock.json / yarn.lock  → ts (JS/TS, that manager)
    go.mod                                       → go
    anything else                                → unknown

Checked in that order, so a Python service with a frontend beside it gets the Python gates.
Deliberately NOT evidence, so they fall to "unknown": a bun lockfile (`bun.lockb`/`bun.lock`)
with no pnpm/npm/yarn one, a `package.json` with no lockfile, and a root `go.work` with no
`go.mod` beside it. Their gates are one `dkify config set gates.preset ts|go` away.
An UNKNOWN stack ships no active language gate at all — every stub commented, and a note
saying why — because a gate that cannot run is worse than no gate: it looks like one.

ONLY AT INIT. `.dk/gates.yaml` is the project's file (SEEDED). `upgrade` never re-targets it;
when the detected stack and the file's gates disagree it prints the `config set gates.preset`
line that would, and leaves the choice with the project (`preset_hint`).

The Python render is the shipped template byte for byte, so a Python project's gates.yaml
still matches `REFRESH_UNTOUCHED_SEEDS` and keeps receiving template improvements. The other
renders are the project's from the moment they are written.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

#: Lockfile → package manager. The lockfile, not `package.json`, names the manager.
_LOCKFILES = (
    ("pnpm-lock.yaml", "pnpm"),
    ("package-lock.json", "npm"),
    ("yarn.lock", "yarn"),
)

#: `npm init`'s placeholder test script. It exits 1, so it is not a test suite.
_NPM_PLACEHOLDER_TEST = "no test specified"


@dataclass(frozen=True)
class Stack:
    #: "python" | "ts" | "go" | "unknown" — the first three are gate preset names.
    name: str
    #: What on disk said so, for the gates.yaml note and the upgrade hint.
    evidence: str = ""
    #: JS/TS only: pnpm | npm | yarn.
    package_manager: str | None = None
    #: JS/TS only: `package.json` scripts, name → command.
    scripts: dict[str, str] = field(default_factory=dict)
    #: JS/TS only: a tsconfig.json at the root.
    typescript: bool = False
    #: yarn only: Yarn 2+ ("berry": `.yarnrc.yml`, or `packageManager: yarn@2+`), whose
    #: frozen install is `--immutable` rather than classic's `--frozen-lockfile`.
    yarn_berry: bool = False

    @property
    def label(self) -> str:
        return {"python": "Python", "ts": "TypeScript / Node", "go": "Go"}.get(self.name, "unknown")


def _yarn_major(package_manager: str) -> int:
    """`yarn@4.1.0` → 4; anything else → 0."""
    if not package_manager.startswith("yarn@"):
        return 0
    head = package_manager[5:].split(".", 1)[0]
    return int(head) if head.isdigit() else 0


def detect_stack(project_root: Path) -> Stack:
    root = Path(project_root)
    for marker in ("pyproject.toml", "setup.cfg"):
        if (root / marker).is_file():
            return Stack("python", marker)
    if (root / "package.json").is_file():
        for lockfile, manager in _LOCKFILES:
            if (root / lockfile).is_file():
                scripts: dict[str, str] = {}
                declared = ""
                try:
                    data = json.loads((root / "package.json").read_text())
                    raw = data.get("scripts") if isinstance(data, dict) else None
                    if isinstance(raw, dict):
                        scripts = {str(k): str(v) for k, v in raw.items()}
                    if isinstance(data, dict):
                        declared = str(data.get("packageManager") or "")
                except (OSError, ValueError):
                    pass
                berry = manager == "yarn" and (
                    (root / ".yarnrc.yml").is_file() or _yarn_major(declared) >= 2
                )
                return Stack(
                    "ts",
                    f"package.json + {lockfile}",
                    package_manager=manager,
                    scripts=scripts,
                    typescript=(root / "tsconfig.json").is_file(),
                    yarn_berry=berry,
                )
    if (root / "go.mod").is_file():
        return Stack("go", "go.mod")
    return Stack("unknown")


# ---------- gates.yaml ----------

def _run_script(manager: str, script: str) -> str:
    return f"npm run {script}" if manager == "npm" else f"{manager} {script}"


def ts_gate_rows(stack: Stack) -> list[tuple[dict | None, str, str]]:
    """The TypeScript rows for this project: `(row, name, why)` — `row` is None when the
    project has nothing for that gate to run, and `why` says what is missing.

    Named `eslint`/`tsc`/`vitest` like the `ts` preset, so `config get gates.preset` reads a
    full set as `ts`; the commands follow the project's package manager and scripts. A gate
    whose script does not exist would fail every task on "missing script", so it is written
    commented out instead, with the reason.
    """
    pm = stack.package_manager or "pnpm"
    scripts = stack.scripts
    rows: list[tuple[dict | None, str, str]] = []

    if "lint" in scripts:
        rows.append(({"name": "eslint", "command": _run_script(pm, "lint"), "timeout_s": 60},
                     "eslint", ""))
    else:
        rows.append((None, "eslint", "package.json has no `lint` script"))

    if "typecheck" in scripts:
        rows.append(({"name": "tsc", "command": _run_script(pm, "typecheck"), "timeout_s": 120},
                     "tsc", ""))
    elif stack.typescript:
        tsc = "npx tsc --noEmit" if pm == "npm" else f"{pm} tsc --noEmit"
        rows.append(({"name": "tsc", "command": tsc, "timeout_s": 120}, "tsc", ""))
    else:
        rows.append((None, "tsc", "no tsconfig.json and no `typecheck` script"))

    test = scripts.get("test", "")
    if test and _NPM_PLACEHOLDER_TEST not in test:
        # `--run` stops vitest's watch mode; any other runner gets the script as written.
        if "vitest" in test:
            command = "npm test -- --run" if pm == "npm" else f"{pm} test --run"
        else:
            command = "npm test" if pm == "npm" else f"{pm} test"
        rows.append(({"name": "vitest", "command": command, "timeout_s": 180}, "vitest", ""))
    else:
        rows.append((None, "vitest", "package.json has no `test` script (or only npm's placeholder)"))
    return rows


def active_gate_commands(stack: Stack) -> list[tuple[str, str]]:
    """`(name, command)` for each language gate this stack's render activates."""
    if stack.name == "ts":
        return [(row["name"], row["command"]) for row, _, _ in ts_gate_rows(stack) if row]
    if stack.name == "go":
        return [("vet", "go vet ./..."), ("gotest", "go test ./...")]
    return []


def _comment(line: str) -> str:
    """`  - name: ruff` → `  # - name: ruff`; `    command: x` → `  #   command: x`."""
    if not line.strip() or line.lstrip().startswith("#"):
        return line
    return "  # " + line[2:]


def _uncomment(line: str) -> str:
    """The inverse, for the stub rows the template ships commented."""
    if line.startswith("  # - ") or line.startswith("  #   "):
        return "  " + line[4:]
    return line


def _blocks(lines: list[str]) -> tuple[int, int, dict[str, tuple[int, int]]]:
    """Locate the `gates:` list and its `# --- <Lang>` blocks: `(start, end, {key: span})`."""
    start = lines.index("gates:") + 1
    end = next(i for i in range(start, len(lines)) if lines[i] and not lines[i].startswith(" "))
    heads = [i for i in range(start, end) if lines[i].startswith("  # --- ")]
    spans: dict[str, tuple[int, int]] = {}
    for n, head in enumerate(heads):
        stop = heads[n + 1] if n + 1 < len(heads) else end
        text = lines[head]
        key = ("python" if "Python" in text else "ts" if "TypeScript" in text
               else "go" if "Go" in text else "jev" if "Jev" in text else text)
        spans[key] = (head, stop)
    return start, end, spans


_DEFAULTS_SENTENCE = (
    "# language. The defaults assume a Python project with ruff/mypy/pytest, but\n"
    "# stubs for other ecosystems are provided below.\n"
)


def render_gates_yaml(template: str, stack: Stack) -> str:
    """`templates/scaffold/gates.yaml`, retargeted at `stack`. Python is the template as is."""
    if stack.name == "python":
        return template

    lines = template.split("\n")
    _, _, spans = _blocks(lines)
    out = list(lines)

    # Every Python row goes quiet: its tools live in .dk/.venv, and this is not a Python repo.
    p0, p1 = spans["python"]
    out[p0] = "  # --- Python (not detected; uncomment if applicable) ---"
    for i in range(p0 + 1, p1):
        out[i] = _comment(out[i])

    if stack.name == "go":
        g0, g1 = spans["go"]
        out[g0] = f"  # --- Go (detected at `dkify init`: {stack.evidence}) ---"
        for i in range(g0 + 1, g1):
            out[i] = _uncomment(out[i])
    elif stack.name == "ts":
        t0, t1 = spans["ts"]
        body = [f"  # --- TypeScript / Node (detected at `dkify init`: {stack.evidence}) ---"]
        for row, name, why in ts_gate_rows(stack):
            if row is None:
                body += [f"  # {name}: not active — {why}.",
                         f"  # - name: {name}", "  #   command: \"…\"", "  #   must_exit: 0"]
                continue
            body += [f"  - name: {row['name']}", f"    command: \"{row['command']}\"",
                     "    must_exit: 0", f"    timeout_s: {row['timeout_s']}"]
        body.append("")
        out[t0:t1] = body

    text = "\n".join(out)
    if stack.name == "unknown":
        note = (
            "# language. `dkify init` found no stack it recognises (no pyproject.toml or\n"
            "# setup.cfg, no package.json with a pnpm/npm/yarn lockfile, no go.mod), so NO\n"
            "# language gate is active: a gate whose tool is not installed exits 127 on every\n"
            "# task, and that is worse than no gate. Uncomment the block for this project's\n"
            "# stack below, or run `dkify config set gates.preset python|ts|go`.\n"
        )
    else:
        note = (
            f"# language. `dkify init` detected {stack.label} ({stack.evidence}) and activated\n"
            "# its gates; stubs for other ecosystems are provided below. Swap the set with\n"
            "# `dkify config set gates.preset python|ts|go|none`.\n"
        )
    return text.replace(_DEFAULTS_SENTENCE, note)


def preset_for(stack: Stack) -> str:
    return stack.name if stack.name in ("python", "ts", "go") else "none"


def preset_hint(project_root: Path) -> str | None:
    """One line for `upgrade` when `.dk/gates.yaml` runs another stack's gates, else None.

    Never a rewrite: the file is the project's. Only the mismatch that fails every task is
    reported — Python gates in a repo that is detectably something else.
    """
    from dkify.config.resolve import _parse
    from dkify.pipeline.gate_presets import current_preset

    stack = detect_stack(project_root)
    if stack.name not in ("ts", "go"):
        return None
    path = Path(project_root) / ".dk" / "gates.yaml"
    try:
        rows = _parse(path).get("gates")
    except Exception:  # noqa: BLE001 — a hint is never worth failing over
        return None
    if not isinstance(rows, list) or current_preset(rows) != "python":
        return None
    return (
        f".dk/gates.yaml runs the Python gates (ruff, mypy, pytest), but this looks like a "
        f"{stack.label} project ({stack.evidence}). It is your file, so upgrade leaves it; "
        f"`dkify config set gates.preset {stack.name} --force` swaps the set."
    )


# ---------- .github/workflows/ci.yml ----------

#: The dkify Makefile's own three includes, for a repo whose root Makefile is not dkify's.
_DK_ENTRY_MK = (
    "SHELL := /bin/bash",
    ".SHELLFLAGS := -eu -o pipefail -c",
    "include .dk/make/common.mk",
    "include $(filter-out .dk/make/common.mk .dk/make/suites.mk,$(wildcard .dk/make/*.mk))",
    "include .dk/make/suites.mk",
)

_TEST_LINE = "        run: make test\n"
_GUARD_LINE = "          out=$(make lint-suites 2>&1)\n"
_RUNTIME_STEP = "        run: bash .dk/scripts/bash/setup-runtime.sh\n"


def foreign_makefile(project_root: Path) -> bool:
    """A root Makefile dkify did not write and that does not include `.dk/make/`."""
    from dkify.scaffold.makefiles import MAKEFILE_MARKER

    path = Path(project_root) / "Makefile"
    try:
        return path.is_file() and MAKEFILE_MARKER not in path.read_text()
    except OSError:
        return True


def _project_job(stack: Stack) -> str:
    gates = active_gate_commands(stack)
    if not gates:
        return ""
    lines = [
        "",
        "  # The project's own checks — the language gates `dkify init` activated in",
        "  # .dk/gates.yaml, run the same way here. Keep the two in step when you change one.",
        "  project:",
        f"    name: project checks ({stack.label}; {stack.evidence})",
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - uses: actions/checkout@v4",
    ]
    if stack.name == "ts":
        pm = stack.package_manager or "pnpm"
        lines += [
            "      - uses: actions/setup-node@v4",
            "        with:",
            "          node-version: lts/*",
        ]
        if pm in ("pnpm", "yarn"):
            lines += [
                "      - name: Enable the package manager (corepack)",
                "        run: corepack enable",
                "        env:",
                "          COREPACK_ENABLE_DOWNLOAD_PROMPT: \"0\"",
            ]
        # Frozen everywhere: CI installs what the lockfile says or fails, never re-resolves.
        yarn = "yarn install --immutable" if stack.yarn_berry else "yarn install --frozen-lockfile"
        install = {"pnpm": "pnpm install --frozen-lockfile", "npm": "npm ci", "yarn": yarn}[pm]
        lines += ["      - name: Install dependencies", f"        run: {install}"]
    elif stack.name == "go":
        lines += [
            "      - uses: actions/setup-go@v5",
            "        with:",
            "          go-version-file: go.mod",
        ]
    for name, command in gates:
        lines += [f"      - name: {name}", f"        run: {command}"]
    return "\n".join(lines) + "\n"


def render_ci(template: str, project_root: Path, stack: Stack | None = None) -> str:
    """The shipped workflow for THIS project: its stack's checks, and dkify's make targets
    reached without the repo's own Makefile when that is not dkify's (#417)."""
    stack = stack or detect_stack(project_root)
    text = template
    if foreign_makefile(project_root):
        # The repo's `make test` is its own target (in one real repo, a test against a live
        # model server), and `make lint-suites` is no target at all: make exits 2 and a guard
        # that only checks for non-zero passes. dkify's targets are reached through the same
        # three includes its own Makefile carries, written to a file outside the tree.
        assert _TEST_LINE in text and _GUARD_LINE in text and _RUNTIME_STEP in text
        entry = "\n".join(f"            echo '{line}'" for line in _DK_ENTRY_MK)
        wire = (
            _RUNTIME_STEP
            + "\n"
            + "      # This repository's own Makefile is not dkify's, so `make test` here would run\n"
            + "      # ITS target. dkify's targets are reached through an entry file of their own.\n"
            + "      - name: Wire dkify's make targets (the root Makefile is the project's)\n"
            + "        run: |\n"
            + "          {\n"
            + entry + "\n"
            + '          } > "$RUNNER_TEMP/dk.mk"\n'
        )
        text = text.replace(_RUNTIME_STEP, wire, 1)
        text = text.replace(_TEST_LINE, '        run: make -f "$RUNNER_TEMP/dk.mk" test\n', 1)
        text = text.replace(_GUARD_LINE, '          out=$(make -f "$RUNNER_TEMP/dk.mk" lint-suites 2>&1)\n', 1)
    return text.rstrip("\n") + "\n" + _project_job(stack)
