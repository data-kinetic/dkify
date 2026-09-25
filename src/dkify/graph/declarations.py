"""Are a feature's task rows declaring every file their tasks will touch? (issue #398)

A row's backtick paths are what `dkify graph` schedules on, what `/dk-implement` checks a
task against and what the Jev scope gate treats as "listed". Rows written from the plan's
headline files leave out the rest: DK-OS-v3's feature 002 had three tasks that each
changed 22-25 files their rows did not name — package manifests, tsconfigs, barrels,
wiring and tests. Two lanes can then collide on an undeclared `package.json`.

Four checks, decided from the rows (and, for "new", the disk), never judged:

  TASK-NO-TEST              a row declares code but no test file, and no row in the
                            feature declares a test for that code (by file stem).
  TASK-NEW-PKG-NO-MANIFEST  code lands in a new monorepo member whose manifest no row
                            declares. Members come from the `package.json` `workspaces` /
                            `pnpm-workspace.yaml` globs, else `packages/x`, `apps/x`,
                            `services/x`, `libs/x`; an npm scope (`@acme/x`) is one member.
  TASK-NEW-PKG-NO-TSCONFIG  a row declares a new member's `package.json`, the feature
                            puts `.ts` code in it, and no row declares its tsconfig.
  TASK-NEW-PKG-NO-INIT      Python code lands in a new directory under `src/` whose
                            `__init__.py` no row declares.

All are WARNINGS. Two rows in one wave writing the same declared manifest are already a
`conflicts-with` edge in the graph, so that collision is not re-reported here.

LANGUAGE-AWARE, AND SILENT WHEN UNSURE. Python, TS/JS and Go are recognised; any other
extension is not "code" to these checks, so an unknown stack produces no findings. Go
has no manifest check: a new Go package is a directory, and `go.mod` is per module.
"""

from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

import yaml

from dkify.graph.build import declared_paths, task_intent
from dkify.graph.fingerprint import parse_rows, row_needs

PY = "python"
JS = "js"
GO = "go"

_LANG_BY_SUFFIX = {
    ".py": PY,
    ".go": GO,
    **{s: JS for s in (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")},
}

#: A test file, by the conventions of the three languages. `conftest.py` is test support.
_TEST_RE = re.compile(
    r"(?:^|/)(?:tests?|__tests__|e2e)/"
    r"|(?:^|/)test_[^/]+\.py$|_test\.(?:py|go)$|(?:^|/)conftest\.py$"
    r"|\.(?:test|spec)\.[cm]?[jt]sx?$",
    re.IGNORECASE,
)

#: Code that is not worth a test of its own: barrels, type declarations, tool config,
#: generated output and migrations.
_EXEMPT_RE = re.compile(
    r"(?:^|/)__init__\.py$|(?:^|/)index\.[cm]?[jt]sx?$|\.d\.[cm]?ts$"
    r"|\.(?:config|workspace)\.[cm]?[jt]s$|(?:^|/)setup\.py$|(?:^|/)doc\.go$"
    r"|\.gen\.[^/]+$|(?:^|/)(?:generated|migrations)/",
    re.IGNORECASE,
)

#: Top-level directories whose children are separate packages in a monorepo.
_CONTAINERS = frozenset({"packages", "apps", "services", "libs"})
#: Directories inside a package that are layout, not the package itself.
_LAYOUT = frozenset({"src", "lib", "test", "tests", "__tests__", "app"})
_MANIFESTS = {
    PY: ("pyproject.toml", "setup.py", "setup.cfg"),
    JS: ("package.json",),
}
_ALL_MANIFESTS = frozenset(m for names in _MANIFESTS.values() for m in names)

#: `[docs]` or `[kind:docs]`, outside backtick spans.
_DOCS_MARKER_RE = re.compile(r"\[(?:docs|kind:docs)\]")
#: `[kind:test]`, outside backtick spans.
_TEST_MARKER_RE = re.compile(r"\[kind:test\]")
_SPAN_RE = re.compile(r"`[^`\n]*`")


@dataclass(frozen=True)
class Finding:
    code: str
    feature: str
    task: str
    message: str
    paths: list[str] = field(default_factory=list)
    level: str = "warn"

    def to_dict(self) -> dict:
        return asdict(self)


def language(path: str) -> str | None:
    return _LANG_BY_SUFFIX.get(PurePosixPath(path).suffix.lower())


def is_test(path: str) -> bool:
    return language(path) is not None and bool(_TEST_RE.search(path))


def is_code(path: str) -> bool:
    """Source a test should cover: a known language, not a test, not a barrel/config."""
    return language(path) is not None and not is_test(path) and not _EXEMPT_RE.search(path)


def _stem(path: str) -> str:
    """The unit a file is about: `auth.guard.spec.ts` and `auth.guard.ts` -> `auth.guard`."""
    name = PurePosixPath(path).name
    name = re.sub(r"\.(?:test|spec)(?=\.[^.]+$)", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\.[^.]+$", "", name)
    name = re.sub(r"^test_|_test$", "", name)
    return name.lower()


def workspace_globs(root: Path | None) -> list[str]:
    """Member globs from `package.json` `workspaces` and `pnpm-workspace.yaml` `packages`.

    Empty when the project declares none (or `root` is None); the conventional
    containers are used then. Negated globs (`!…`) are ignored.
    """
    if root is None:
        return []
    found: list = []
    try:
        ws = json.loads((root / "package.json").read_text(encoding="utf-8")).get("workspaces")
        found += ws.get("packages", []) if isinstance(ws, dict) else (ws or [])
    except (OSError, ValueError, AttributeError):
        pass
    try:
        pnpm = yaml.safe_load((root / "pnpm-workspace.yaml").read_text(encoding="utf-8"))
        found += (pnpm or {}).get("packages", []) or []
    except (OSError, yaml.YAMLError, AttributeError):
        pass
    out = []
    for g in found:
        if isinstance(g, str) and g.strip() and not g.startswith("!"):
            g = g.strip().removeprefix("./").rstrip("/")
            if g not in out:
                out.append(g)
    return out


def _member(parts: tuple[str, ...], depth: int) -> str | None:
    """The member at `depth` segments, one deeper for an npm scope (`@acme/auth`).
    None unless a file sits below it."""
    if depth and parts[depth - 1].startswith("@"):
        depth += 1
    return "/".join(parts[:depth]) if len(parts) > depth else None


def _package_top(path: str, globs: list[str] | None = None) -> str | None:
    """The monorepo member a file belongs to: `packages/auth` for `packages/auth/src/x.ts`,
    `packages/@acme/auth` for a scoped one. Read from the workspace globs when the project
    declares them, else from the conventional containers; None outside any member."""
    parts = PurePosixPath(path).parts
    if not globs:
        return _member(parts, 2) if len(parts) > 1 and parts[0] in _CONTAINERS else None
    best = None
    for glob in globs:
        g = PurePosixPath(glob).parts
        if "**" in g:  # `packages/**`: a member is the next segment under the prefix
            prefix = g[:g.index("**")]
            ok = len(parts) > len(prefix) and all(
                fnmatch.fnmatchcase(a, b) for a, b in zip(parts, prefix))
            top = _member(parts, len(prefix) + 1) if ok else None
        else:
            ok = len(parts) > len(g) and all(
                fnmatch.fnmatchcase(a, b) for a, b in zip(parts, g))
            top = _member(parts, len(g)) if ok else None
        if top and (best is None or len(top) > len(best)):
            best = top
    return best


def _package_root(path: str, top: str) -> str:
    """The member directory itself: the prefix before the first layout directory."""
    parts = PurePosixPath(path).parts
    for i in range(len(PurePosixPath(top).parts), len(parts) - 1):
        if parts[i] in _LAYOUT:
            return "/".join(parts[:i])
    return top


def _ancestors(path: str, top: str) -> list[str]:
    """Directories from `top` down to the file's own directory."""
    parent = PurePosixPath(path).parent
    out = []
    while True:
        out.append(parent.as_posix())
        if parent.as_posix() == top or parent == parent.parent:
            break
        parent = parent.parent
    return out


def _exists(root: Path | None, rel: str) -> bool:
    return root is not None and (root / rel).exists()


def check_declarations(text: str, *, feature: str, root: Path | None = None) -> list[Finding]:
    """Warnings for one tasks.md. `root` is the project root; a directory that exists
    there is not new. With `root=None` every directory is treated as new — the state
    before `/dk-implement`, which is when `/dk-analyze` runs."""
    rows = []
    for row in parse_rows(text):
        prose = _SPAN_RE.sub("", row.rest)
        skip = task_intent(row.rest) == "verify" or bool(_DOCS_MARKER_RE.search(prose))
        paths = declared_paths(row.rest)
        is_test_row = bool(_TEST_MARKER_RE.search(prose)) or not any(is_code(p) for p in paths)
        rows.append((row.task_id, paths, skip, is_test_row, row_needs(row.rest)))

    everything = [p for _, paths, _, _, _ in rows for p in paths]
    declared = set(everything)
    tested_stems = {_stem(p) for p in everything if is_test(p)}
    # A code row is also covered when a `[kind:test]` row (or a row that declares only
    # test files) directly `needs:` it and declares a test file of its own — an e2e/
    # integration suite whose file name does not share the code's stem (issue #409:
    # DK-OS-v3's T089 -> T090/T091, T131-T139 -> the T141 suite that needs all nine).
    # A test row that does not `needs:` the code row grants no coverage.
    covered_by_dependent_test: set[str] = set()
    for _, paths, _, is_test_row, needs in rows:
        if is_test_row and any(is_test(p) for p in paths):
            covered_by_dependent_test.update(needs)
    findings: list[Finding] = []
    globs = workspace_globs(root)

    # TASK-NO-TEST — per row.
    for task_id, paths, skip, _, _ in rows:
        if skip or any(is_test(p) for p in paths) or task_id in covered_by_dependent_test:
            continue
        untested = [p for p in paths if is_code(p) and _stem(p) not in tested_stems]
        if untested:
            findings.append(Finding(
                "TASK-NO-TEST", feature, task_id,
                f"{task_id} declares code but no test file: "
                + ", ".join(f"`{p}`" for p in untested)
                + " — add the test path(s) the task writes to its row",
                untested,
            ))

    # New packages — per package, attributed to the first row that puts code there.
    # Rows marked `[docs]`/`[kind:docs]`/`[intent:verify]` are skipped here too.
    reported: set[str] = set()
    for task_id, paths, skip, _, _ in rows:
        if skip:
            continue
        for path in paths:
            lang = language(path)
            if lang is None:
                continue
            top = _package_top(path, globs)
            if lang in _MANIFESTS and top is not None and top not in reported \
                    and not _exists(root, top):
                has_manifest = any(
                    f"{d}/{m}" in declared or _exists(root, f"{d}/{m}")
                    for d in _ancestors(path, top) for m in _ALL_MANIFESTS
                )
                if not has_manifest:
                    reported.add(top)
                    pkg = _package_root(path, top)
                    wanted = " or ".join(f"`{pkg}/{m}`" for m in _MANIFESTS[lang][:2])
                    findings.append(Finding(
                        "TASK-NEW-PKG-NO-MANIFEST", feature, task_id,
                        f"{task_id} creates the new package `{pkg}/` but no row declares "
                        f"its manifest ({wanted})",
                        [path],
                    ))
            if lang == PY and not is_test(path):
                parent = PurePosixPath(path).parent
                if "src" in parent.parts[:-1]:  # below src/, not src/ itself
                    init = f"{parent.as_posix()}/__init__.py"
                    if (init not in declared and init not in reported
                            and not _exists(root, parent.as_posix())):
                        reported.add(init)
                        findings.append(Finding(
                            "TASK-NEW-PKG-NO-INIT", feature, task_id,
                            f"{task_id} creates the new Python package `{parent.as_posix()}/` "
                            f"but no row declares `{init}`",
                            [path],
                        ))

    # A new TypeScript package: some row declares its `package.json`, the feature puts
    # `.ts` code in it, and no row declares a `tsconfig*.json` for it.
    for task_id, paths, skip, _, _ in rows:
        if skip:
            continue
        for manifest in paths:
            if PurePosixPath(manifest).name != "package.json":
                continue
            pkg = PurePosixPath(manifest).parent.as_posix()
            if _package_top(manifest, globs) is None or pkg in reported or _exists(root, pkg):
                continue
            inside = [p for p in declared if p.startswith(pkg + "/")]
            has_ts = any(PurePosixPath(p).suffix in (".ts", ".tsx", ".mts", ".cts")
                         for p in inside)
            has_tsconfig = any(re.match(r"tsconfig[\w.-]*\.json$", PurePosixPath(p).name)
                               for p in inside)
            if has_ts and not has_tsconfig:
                reported.add(pkg)
                findings.append(Finding(
                    "TASK-NEW-PKG-NO-TSCONFIG", feature, task_id,
                    f"{task_id} creates the new TypeScript package `{pkg}/` but no row "
                    f"declares `{pkg}/tsconfig.json`",
                    [manifest],
                ))
    return findings


def check_project(root: Path, *, feature: str | None = None) -> list[Finding]:
    """Every `.dk/specs/*/tasks.md` under `root` (or one feature)."""
    out: list[Finding] = []
    for tasks in sorted((Path(root) / ".dk" / "specs").glob("*/tasks.md")):
        if feature and tasks.parent.name != feature:
            continue
        out.extend(check_declarations(tasks.read_text(encoding="utf-8"),
                                      feature=tasks.parent.name, root=Path(root)))
    return out
