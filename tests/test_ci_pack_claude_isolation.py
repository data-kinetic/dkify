"""The ci pack's `claude -p` calls are workers, not the developer's Claude session (DKOSPLAT-88).

A bare `claude -p` loads the user scope: `~/.claude` settings with their plugins, hooks and
`permissions.allow` rules, the user's MCP servers and the account's claude.ai connectors,
`~/.claude/CLAUDE.md`, and auto-memory. On the machine this was found on (Claude Code
2.1.289) that is 9 plugins and up to 24 MCP servers, google-docs `delete-doc` among them. The
pack ran every agentic step that way, from `cowork.run` and from five modules with their own
inline `subprocess.run([CLAUDE, "-p"])`.

Every pack call is text in, JSON out: its data is in the prompt, and the pack documents cowork
as memory-only (`templates/gaps-registry.md`). So each call gets no settings file, no MCP
server and no tool. These tests run each call path against a stub `claude` and assert on what
the child process actually received. [NOLOG]
"""

import ast
import importlib
import json
import os
import sys
from pathlib import Path

import pytest

from dkify.agents import claude as core
from dkify.agents.runtime import UnsupportedInvocation

REPO = Path(__file__).resolve().parents[1]
RUNTIME = REPO / "templates" / "packs" / "ci" / "runtime"
PACKAGE = RUNTIME / "ci"
RUNTIME_BASE = REPO / "templates" / "scaffold-runtime-base"

#: What an ambient `doppler run` can inject. Not key-shaped on purpose: the secret scan greps.
_METERED = {"ANTHROPIC_API_KEY": "ambient-metered-value",
            "ANTHROPIC_AUTH_TOKEN": "ambient-metered-value",
            "ANTHROPIC_BASE_URL": "https://metered.invalid"}
_WATCHED = (*_METERED, "CLAUDE_CODE_DISABLE_AUTO_MEMORY")

_STUB = """#!{python}
import json, os, sys
def record(kind, **extra):
    rec = {{"kind": kind, "argv": sys.argv[1:], "cwd": os.getcwd(),
           "env": {{k: os.environ.get(k) for k in {watched!r}}}, **extra}}
    with open(os.environ["CI_STUB_LOG"], "a") as fh:
        fh.write(json.dumps(rec) + "\\n")
if sys.argv[1:] == ["--version"]:
    record("version")
    print(os.environ.get("CI_STUB_VERSION", "2.1.289 (Claude Code)"))
    sys.exit(int(os.environ.get("CI_STUB_VERSION_RC", "0")))
record("prompt", stdin=sys.stdin.read())
print(os.environ.get("CI_STUB_REPLY", "{{}}"))
"""


class Stub:
    def __init__(self, path: Path, log: Path, monkeypatch):
        self.path, self._log, self._mp = path, log, monkeypatch

    def version(self, text: str, rc: int = 0) -> None:
        self._mp.setenv("CI_STUB_VERSION", text)
        self._mp.setenv("CI_STUB_VERSION_RC", str(rc))

    def calls(self, kind: str | None = None) -> list[dict]:
        if not self._log.exists():
            return []
        rows = [json.loads(line) for line in self._log.read_text().splitlines()]
        return [r for r in rows if kind is None or r["kind"] == kind]


@pytest.fixture
def stub(tmp_path, monkeypatch):
    """A `claude` that records every invocation. It is first on PATH as well as CLAUDE_BIN, so a
    module that hardcodes "claude" also reaches it, never the real CLI."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    path = bindir / "claude"
    path.write_text(_STUB.format(python=sys.executable, watched=_WATCHED))
    path.chmod(0o755)
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("CI_STUB_LOG", str(log))
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("CLAUDE_BIN", str(path))
    for var, value in _METERED.items():
        monkeypatch.setenv(var, value)
    # An inherited opt-out of the opt-out must not win.
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "0")
    return Stub(path, log, monkeypatch)


def _purge() -> None:
    for name in list(sys.modules):
        if name in ("ci", "dk_runtime") or name.startswith(("ci.", "dk_runtime.")):
            del sys.modules[name]


@pytest.fixture
def ci(stub, tmp_path, monkeypatch):
    """The pack runtime, imported fresh from templates/ AFTER the stub is in place: the modules
    read CLAUDE_BIN at import time, and the version probe is cached per process."""
    monkeypatch.setenv("CI_PACK_ROOT", str(tmp_path / "pack"))
    monkeypatch.syspath_prepend(str(RUNTIME_BASE))
    monkeypatch.syspath_prepend(str(RUNTIME))
    _purge()
    mods = {name: importlib.import_module(f"ci.{name}") for name in (
        "cowork", "acquire_kols", "jpdrugrev", "discover", "report_analyze", "agentic_deck",
        "selftest", "db")}
    mods["main"] = importlib.import_module("ci.__main__")
    assert Path(mods["cowork"].__file__).resolve().parent == PACKAGE, "imported another `ci`"
    yield type("CI", (), mods)
    _purge()


def _flag(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv else None


# ---------- every call path, asserted on what the child received ----------


def _cowork(ci, mp):
    return ci.cowork.run("classifier", {"molecules": ["apixaban"]}, retries=0)


def _acquire_kols(ci, mp):
    return ci.acquire_kols._resolve_conditions([("bmy_apixaban", "apixaban", "Eliquis", None)])


def _jpdrugrev(ci, mp):
    mp.setattr(ci.jpdrugrev, "_corpus", lambda ticker, brands: ("Entyvio revenue text", "EDINET"))
    return ci.jpdrugrev.extract("TAK", "Takeda", [("Entyvio", "vedolizumab")])


def _discover(ci, mp):
    mp.setattr(ci.discover, "_sec_tickers", lambda: {})
    return ci.discover.map_companies_agentic(["Acme Pharma Inc"])


def _report_analyze(ci, mp):
    return ci.report_analyze.claude_extract("Acme", "10-K", "consolidated statements of income")


def _agentic_deck(ci, mp):
    return ci.agentic_deck._claude("synthesize the deck", retries=0)


CALL_PATHS = [_cowork, _acquire_kols, _jpdrugrev, _discover, _report_analyze, _agentic_deck]


@pytest.mark.parametrize("call", CALL_PATHS, ids=lambda f: f.__name__.lstrip("_"))
def test_every_pack_claude_call_loads_nothing_of_the_developers(ci, stub, monkeypatch, call):
    call(ci, monkeypatch)
    calls = stub.calls("prompt")
    assert calls, "the call path never reached claude"
    for c in calls:
        argv, env = c["argv"], c["env"]
        assert argv[0] == "-p"
        # No settings file: not user scope, and not project/local either. The calls run in /tmp,
        # whose `.claude/settings.json` hooks and CLAUDE.md any local process can plant.
        assert _flag(argv, "--setting-sources") == ""
        # Strict, with no config of its own: no MCP server, connectors included.
        assert "--strict-mcp-config" in argv and "--mcp-config" not in argv
        # Text in, JSON out: no built-in tool. `--tools` is variadic, so an option follows it.
        assert _flag(argv, "--tools") == ""
        following = argv[argv.index("--tools") + 2:]
        assert not following or following[0].startswith("--"), following[:1]
        assert "--no-session-persistence" in argv
        assert _flag(argv, "--output-format") == "text"
        for granted in ("--dangerously-skip-permissions", "--allowedTools", "--allowed-tools",
                        "--permission-mode", "--settings", "--add-dir"):
            assert granted not in argv, granted
        # Auto-memory is not a setting source; the metered auth must not hijack the Max login.
        assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
        assert {k: env[k] for k in _METERED} == dict.fromkeys(_METERED)
        assert c["stdin"].strip(), "the prompt goes on stdin"


def test_no_pack_module_starts_claude_itself():
    """`cowork.claude_p` is the one place the package starts claude. A module that builds its own
    argv bypasses the isolation, the env scrub and the version floor at once."""
    offenders = []
    for path in sorted(PACKAGE.glob("*.py")):
        if path.name == "cowork.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "CLAUDE" for t in node.targets):
                offenders.append(f"{path.name}:{node.lineno} defines its own CLAUDE")
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in {"run", "Popen", "call", "check_call", "check_output"}
                    and node.args and isinstance(node.args[0], (ast.List, ast.Tuple))
                    and node.args[0].elts):
                first = node.args[0].elts[0]
                if ((isinstance(first, ast.Name) and first.id == "CLAUDE")
                        or (isinstance(first, ast.Constant) and first.value == "claude")):
                    offenders.append(f"{path.name}:{node.lineno} starts claude itself")
    assert offenders == []


def test_the_packs_own_cwork_selftest_holds(ci):
    ok, offenders = ci.selftest.cwork_guard()
    assert ok, offenders


# ---------- the version floor: refuse, never run with weaker isolation ----------


@pytest.mark.parametrize("version,rc", [
    ("2.1.100 (Claude Code)", 0),   # cleanup ignores cleanupPeriodDays without `user` scope
    ("2.1.220 (Claude Code)", 0),
    ("not a version", 0),
    ("", 1),                        # a CLI that did not run printed nothing; nothing is not a version
], ids=["2.1.100", "2.1.220", "unparseable", "probe-failed"])
def test_a_claude_below_the_floor_is_refused_and_said_once(ci, stub, monkeypatch, capsys,
                                                           version, rc):
    stub.version(version, rc)
    assert ci.cowork.run("classifier", {"molecules": ["apixaban"]}) is None
    assert ci.report_analyze.claude_extract("Acme", "10-K", "statement") is None
    assert _agentic_deck(ci, monkeypatch) == {}

    assert stub.calls("prompt") == [], "a refused CLI must never be started with a prompt"
    err = capsys.readouterr().err
    assert "2.1.221" in err and "claude update" in err
    assert err.count("cowork:") == 1, err


def test_the_floor_itself_runs(ci, stub, monkeypatch):
    stub.version("2.1.221 (Claude Code)")
    _cowork(ci, monkeypatch)
    assert len(stub.calls("prompt")) == 1


def test_the_version_is_asked_once_per_process(ci, stub, monkeypatch):
    for call in CALL_PATHS:
        call(ci, monkeypatch)
    assert len(stub.calls("version")) == 1
    assert len(stub.calls("prompt")) >= len(CALL_PATHS)


def test_a_missing_claude_is_still_a_gap_not_a_crash(ci, stub, monkeypatch, tmp_path):
    monkeypatch.setattr(ci.cowork, "CLAUDE", str(tmp_path / "no-such-claude"))
    assert ci.cowork.run("classifier", {"molecules": ["apixaban"]}, retries=0) is None
    assert ci.report_analyze.claude_extract("Acme", "10-K", "statement") is None


# ---------- the pack's copy of the floor cannot drift from core's ----------
#
# Why a copy exists at all: the pack runtime is vendored into user projects and runs from the
# project's `.dk/.venv`, which installs dk_runtime and the pack runtimes but not dkify, so
# `cowork.py` cannot import `dkify.agents.claude`. dkify's own suite always can. So these tests
# hold the copy to the original: the floor, the hazards it was derived from, and the parse.

#: The `fixed` versions of core's `_HEADLESS_HAZARDS` that `cowork.MIN_HEADLESS_VERSION` was
#: reviewed against. A new hazard can raise the floor or not; either way it needs a look.
_REVIEWED_HAZARD_FIXES = ((2, 1, 101), (2, 1, 221))

_UPDATE = ("Update cowork.MIN_HEADLESS_VERSION in templates/packs/ci/runtime/ci/cowork.py to "
           "core's floor, check the new hazard against the pack's flags (cowork._ISOLATION), "
           "then update _REVIEWED_HAZARD_FIXES in this test.")


def test_the_pack_floor_is_the_core_adapters(ci):
    fixes = tuple(fixed for fixed, _why in core._HEADLESS_HAZARDS)
    assert fixes == _REVIEWED_HAZARD_FIXES, (
        f"core's _HEADLESS_HAZARDS changed: the fixes are now {fixes}, so core's floor is "
        f"{core.MIN_HEADLESS_VERSION}. {_UPDATE}")
    assert ci.cowork.MIN_HEADLESS_VERSION == core.MIN_HEADLESS_VERSION, (
        f"cowork.MIN_HEADLESS_VERSION is {ci.cowork.MIN_HEADLESS_VERSION}, but core's floor "
        f"(derived from dkify.agents.claude._HEADLESS_HAZARDS) is {core.MIN_HEADLESS_VERSION}. "
        f"{_UPDATE}")


#: What `claude --version` printed, its exit code, and whether a headless call may run.
_VERSIONS = [
    ("2.1.289 (Claude Code)", 0, True),     # newer
    ("3.0.0 (Claude Code)", 0, True),       # a newer major
    ("2.1.221 (Claude Code)", 0, True),     # the floor itself
    ("2.1.221-rc.1 (Claude Code)", 0, True),
    ("  2.1.300\n", 0, True),               # leading whitespace
    ("2.1.220 (Claude Code)", 0, False),    # just below
    ("2.1.100 (Claude Code)", 0, False),    # the cleanup hazard
    ("1.0.60 (Claude Code)", 0, False),
    ("2.1 (Claude Code)", 0, False),        # unparseable: two components
    ("Claude Code 2.1.289", 0, False),      # unparseable: not at the start
    ("not a version", 0, False),
    ("", 0, False),                         # printed nothing
    ("2.1.289 (Claude Code)", 1, False),    # the probe did not run
    ("", 127, False),
]


@pytest.mark.parametrize("printed,rc,runs", _VERSIONS,
                         ids=[f"{p.strip() or 'empty'}-rc{rc}" for p, rc, _ in _VERSIONS])
def test_the_pack_reads_a_claude_version_exactly_as_core_does(ci, stub, real_claude_version_probe,
                                                             printed, rc, runs):
    """Both sides' own checks, against the same `--version` output. Core's real probe, not the
    suite's autouse at-the-floor stand-in (conftest `real_claude_version_probe`)."""
    stub.version(printed, rc)
    try:
        core.require_headless_version(str(stub.path))
        core_runs = True
    except UnsupportedInvocation:
        core_runs = False
    try:
        ci.cowork.require_headless_version()
        pack_runs = True
    except ci.cowork.UnsupportedClaude:
        pack_runs = False
    assert pack_runs == core_runs, f"pack {'runs' if pack_runs else 'refuses'}, core does not"
    assert core_runs == runs


# ---------- `ci setup` reports what the agentic stages will do ----------


@pytest.fixture
def setup_offline(ci, monkeypatch):
    monkeypatch.setattr(ci.db, "apply_schema", lambda: 0)
    monkeypatch.setattr(ci.db, "dsn", lambda *a, **k: None)
    return ci


def test_ci_setup_refuses_a_claude_below_the_floor(setup_offline, stub, capsys):
    stub.version("2.1.100 (Claude Code)")
    setup_offline.main._cmd_setup([])
    out = capsys.readouterr().out
    assert str(stub.path) in out
    assert "2.1.221" in out and "claude update" in out


def test_ci_setup_names_the_claude_it_will_run(setup_offline, stub, capsys):
    setup_offline.main._cmd_setup([])
    out = capsys.readouterr().out
    assert f"claude CLI: {stub.path}" in out and "2.1.289" in out
    assert stub.calls("prompt") == []
