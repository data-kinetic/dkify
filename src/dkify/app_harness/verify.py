"""`dkify harness verify`: prove a harness and its renders are coherent (spec 015 US-3).

Five checks per harness (FR-024), every failing one reported:

- (a) schema, FR-003-FR-008 and collisions: `app_harness.assess`, the assessment the
  pre-write step of `init` and `upgrade` refuses on, so the two cannot disagree;
- (b) `requires.dkify` against the running dkify (FR-021);
- (c) every expected render and every `app:<name>` row is `UPTODATE` under
  `refresh.classify`: disk == recorded hash == a FRESH render of the current SKILL.md.
  The row's `source_sha256` is never taken as proof of freshness (clarification Q1);
- (d) every CLI command a skill names is in the CLI's `--describe --json` (Q4);
- (e) no render on disk carries a CI-skip token (FR-025).

Read-only: it creates, modifies and deletes nothing, opens no store and makes no network
call. The only process it starts is the harness CLI's `--describe --json` (FR-027).
[NOHRN] [NOLOG]
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from dkify.app_harness.discover import APP_PREFIX
from dkify.app_harness.model import AppHarness, HarnessCli
from dkify.app_harness.validate import (
    CI_SKIP_LINE,
    CI_SKIP_TOKENS,
    CLI_COMMAND_NAME,
    CLI_CONTRACT,
    CLI_DESCRIBE_REQUIRED,
    MANIFEST,
    requires_error,
)

REPORT_SCHEMA = "dk.harness-verify.v1"
#: Fixed in 3.1 (clarification Q5). Tests monkeypatch it.
DESCRIBE_TIMEOUT = 60
STDERR_LINES = 20
STDERR_CHARS = 2000
#: The check IDs, in report order, with the label each line prints.
CHECKS = (("a", "schema"), ("b", "requires"), ("c", "renders"), ("d", "cli"), ("e", "ci-skip"))
#: The characters stripped from each end of a body token before matching (Q4).
_QUOTES = "`\"'"
_WORD = re.compile(r"^[a-z][a-z0-9-]*$")

Status = Literal["pass", "fail", "n/a"]


class VerifyUsageError(Exception):
    """Verify cannot run (exit 2): no `.dk/`, an unknown name, or an unusable manifest."""


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    status: Status
    failures: tuple[str, ...] = ()
    #: Why a check is `n/a`.
    note: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "status": self.status,
                "failures": list(self.failures), "note": self.note}


@dataclass(frozen=True)
class VerifyReport:
    harness: str
    checks: tuple[Check, ...]
    #: True for an `app:` owner in the manifest whose `harness.yaml` is gone.
    vanished: bool = False

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if c.status == "fail"]

    def to_dict(self) -> dict:
        return {"harness": self.harness, "vanished": self.vanished,
                "checks": [c.to_dict() for c in self.checks]}


def _check(cid: str, failures: list[str] | None = None, *, na: str = "") -> Check:
    label = dict(CHECKS)[cid]
    if na:
        return Check(cid, label, "n/a", note=na)
    return Check(cid, label, "fail" if failures else "pass", tuple(failures or ()))


# ---------- (c) renders ----------

_STATUS_TEXT = {
    "add": "missing: {rel}",
    "update": "stale: {rel} differs from a fresh render of its source",
    "local": "locally modified: {rel}",
    "converged": "not recorded: {rel} equals a fresh render, but its row is not re-recorded",
    "conflict": "conflict: {rel} is edited and its source moved",
    "untracked": "untracked: {rel} exists with no manifest row",
    "blocked": "blocked: {rel} is behind a symlink",
}


def _render_failures(project_root: Path, owner: str, plan: list, manifest) -> list[str]:
    """Every expected render and every row of `owner` that is not up to date."""
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.refresh import Status, classify

    failures: list[str] = []
    planned = set()
    for art in plan:
        if art.owner != owner:
            continue
        planned.add(art.rel)
        status, _ = classify(art, manifest, project_root)
        entry = manifest.entries.get(art.rel)
        if status is Status.UPTODATE:
            if entry is not None and entry.owner != owner:
                failures.append(f"not recorded: {art.rel} is recorded under {entry.owner}")
            continue
        failures.append(_STATUS_TEXT.get(status.value, "{rel}: " + status.value)
                        .format(rel=art.rel))
    for rel, entry in sorted(manifest.entries.items()):
        if entry.owner != owner or rel in planned:
            continue
        path = project_root / rel
        if not path.exists():
            failures.append(f"would drop row: {rel} is recorded but gone")
        elif entry.sha256 is not None and mf.sha256_file(path) == entry.sha256:
            failures.append(f"would prune: {rel} is no longer rendered")
        else:
            failures.append(f"kept orphan: {rel} is edited and no longer rendered")
    return failures


# ---------- (d) cli ----------


def _tokens(body: str) -> list[str]:
    return [t.strip(_QUOTES) for t in body.split()]


def named_commands(body: str, invocation: tuple[str, ...]) -> list[list[str]]:
    """The word run after every occurrence of `invocation` in `body` (clarification Q4).

    Tokens split on whitespace, with backticks and quotes stripped from each end. An
    empty word run (`... --help`) names nothing and is not returned.
    """
    tokens = _tokens(body)
    n = len(invocation)
    runs: list[list[str]] = []
    for i in range(len(tokens) - n + 1):
        if tuple(tokens[i:i + n]) != invocation:
            continue
        run: list[str] = []
        for tok in tokens[i + n:]:
            if not _WORD.match(tok):
                break
            run.append(tok)
        if run:
            runs.append(run)
    return runs


def _matches(run: list[str], described: list[list[str]]) -> list[str] | None:
    """The longest described command whose words prefix `run`, or None."""
    best = None
    for words in described:
        if run[:len(words)] == words and (best is None or len(words) > len(best)):
            best = words
    return best


def _clean_env(project_root: Path) -> dict[str, str]:
    """The caller's environment minus dkify's project venv (FR-027, research R9)."""
    env = dict(os.environ)
    venv = (Path(project_root) / ".dk" / ".venv").resolve()
    if env.get("VIRTUAL_ENV") and Path(env["VIRTUAL_ENV"]).resolve() == venv:
        env.pop("VIRTUAL_ENV")
    bin_dir = venv / "bin"
    if "PATH" in env:
        env["PATH"] = os.pathsep.join(
            p for p in env["PATH"].split(os.pathsep) if not p or Path(p).resolve() != bin_dir)
    return env


def clip(text: str) -> str:
    """Redact, THEN cut to the first 20 lines and 2,000 characters [NOLOG].

    Cutting first could leave a token too short for the redactor to recognise, and the
    rest of the secret would print in clear.
    """
    from dkify.ledger.store import redact_text

    return "\n".join(redact_text(text).splitlines()[:STDERR_LINES])[:STDERR_CHARS]


#: How long to wait for the killed CLI to be reaped. Its output goes to files, so a
#: grandchild that escaped the process group and still holds them cannot block this.
_REAP_TIMEOUT = 5


def _describe(project_root: Path, cli: HarnessCli) -> tuple[list[list[str]] | None, str]:
    """The described command names as word lists, or None and why the call failed.

    Output goes to anonymous temporary files, not pipes: verify waits for the CLI's own
    process only, so a background child left holding stdout (a daemon, or a grandchild in
    a session of its own) can neither stretch the timeout nor turn a success into one.
    """
    import tempfile

    argv = [*cli.command, "--describe", "--json"]
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.Popen(argv, cwd=project_root, stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=err, env=_clean_env(project_root),
                                    start_new_session=True)
        except OSError as exc:
            return None, f"could not start {cli.command[0]!r}: {exc.strerror or exc}"
        try:
            proc.wait(timeout=DESCRIBE_TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
            try:
                proc.wait(timeout=_REAP_TIMEOUT)
            except subprocess.TimeoutExpired:
                pass
            return None, f"--describe --json timed out after {DESCRIBE_TIMEOUT}s and was killed"
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()

    def failed(why: str) -> tuple[None, str]:
        head = clip(stderr.decode("utf-8", "replace"))
        return None, f"{why} (exit {proc.returncode})" + (f"; stderr: {head}" if head else "")

    # The exit code first: a CLI that did not run is not one that describes nothing.
    if proc.returncode != 0:
        return failed("--describe --json failed")
    try:
        doc = json.loads(stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return failed("--describe --json printed output that is not JSON")
    problems = _contract_problems(doc)
    if problems:
        return failed("--describe --json does not match "
                      f"{CLI_CONTRACT}: {'; '.join(problems)}")
    return [c["name"].split(" ") for c in doc["commands"]], ""


def _contract_problems(doc) -> list[str]:
    if not isinstance(doc, dict):
        return ["the document must be an object"]
    problems = [f"{k!r} is required" for k in sorted(CLI_DESCRIBE_REQUIRED - set(doc))]
    if "contract" in doc and doc["contract"] != CLI_CONTRACT:
        # The value is the CLI's output: redacted and cut like its stderr [NOLOG].
        problems.append(f"contract is {clip(repr(doc['contract']))}, not {CLI_CONTRACT!r}")
    commands = doc.get("commands")
    if "commands" in doc and not isinstance(commands, list):
        problems.append("commands must be a list")
    elif isinstance(commands, list):
        for i, entry in enumerate(commands):
            if not (isinstance(entry, dict) and isinstance(entry.get("name"), str)
                    and CLI_COMMAND_NAME.fullmatch(entry["name"])):
                problems.append(f"commands[{i}].name must be space-separated lowercase words")
            elif "description" in entry and not isinstance(entry["description"], str):
                problems.append(f"commands[{i}].description must be a string")
    return problems


def _cli_check(project_root: Path, cli: HarnessCli | None,
               skills: list[tuple[str, str]]) -> Check:
    """(d) for `cli` and `skills` as (verb, body) pairs."""
    if cli is None:
        return _check("d", na="no cli block")
    described, why = _describe(project_root, cli)
    if described is None:
        return _check("d", [why])
    failures = []
    for verb, body in skills:
        for run in named_commands(body, cli.command):
            if _matches(run, described) is None:
                failures.append(f"skill {verb}: {' '.join(run)!r} is not in --describe")
    return _check("d", failures)


def _skill_bodies(harness: AppHarness) -> list[tuple[str, str]]:
    from dkify.commands import strip_frontmatter

    out = []
    for skill in sorted(harness.skills, key=lambda s: s.verb):
        text = (harness.root / skill.source).read_bytes().decode("utf-8")
        out.append((skill.verb, strip_frontmatter(text)[1]))
    return out


def _raw(harness_dir: Path) -> dict:
    """The parsed harness.yaml of an invalid harness, or {} (for checks b and d)."""
    try:
        doc = yaml.safe_load((harness_dir / MANIFEST).read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _raw_cli_and_skills(harness_dir: Path, doc: dict) -> tuple[HarnessCli | None, list, str]:
    """Best effort for an invalid harness: the declared cli, and every skill it can read.

    (a) already reports what is wrong; (d) still runs on whatever is well-formed, so one
    failure never hides another.
    """
    from dkify.app_harness.validate import _inside
    from dkify.commands import CatalogError, strip_frontmatter

    cli = doc.get("cli")
    if cli is None:
        return None, [], "no cli block"
    command = cli.get("command") if isinstance(cli, dict) else None
    if not (isinstance(command, list) and command
            and all(isinstance(c, str) and c for c in command)):
        return None, [], "cli.command is malformed (see a)"
    skills = []
    for i, entry in enumerate(doc.get("skills") or []):
        if not isinstance(entry, dict):
            continue
        verb, source = entry.get("verb"), entry.get("source")
        if not (isinstance(verb, str) and isinstance(source, str) and source):
            continue
        path = _inside(harness_dir, source, f"skills[{i}].source", harness_dir.name, [])
        if path is None:
            continue
        try:
            skills.append((verb, strip_frontmatter(path.read_bytes().decode("utf-8"))[1]))
        except (OSError, UnicodeDecodeError, CatalogError):
            continue
    return HarnessCli(tuple(command), CLI_CONTRACT), skills, ""


# ---------- (e) ci-skip ----------


def ci_skip_tokens(text: str) -> list[str]:
    """Every CI-skip marker in `text`, case-insensitively (FR-025)."""
    lowered = text.lower()
    found = [tok for tok in CI_SKIP_TOKENS if tok.lower() in lowered]
    found += [m.group(0).strip() for m in CI_SKIP_LINE.finditer(text)]
    return found


def _strings(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for value in node.values() for s in _strings(value)]
    if isinstance(node, list):
        return [s for value in node for s in _strings(value)]
    return []


def _skip_failures(project_root: Path, owner: str, plan: list, manifest) -> list[str]:
    """(e) over every render on disk of `owner`, recorded or planned.

    A goose recipe carries the body as a YAML string, where a `skip-checks: true` line is
    an escaped `\\n` away from a line start; its decoded strings are scanned too.
    """
    rels = {rel for rel, e in manifest.entries.items() if e.owner == owner}
    rels |= {a.rel for a in plan if a.owner == owner}
    failures = []
    for rel in sorted(rels):
        path = project_root / rel
        if path.is_symlink() or not path.is_file():
            continue
        try:
            text = path.read_bytes().decode("utf-8", "replace")
        except OSError:
            continue
        texts = [text]
        if rel.endswith((".yaml", ".yml")):
            try:
                texts += _strings(yaml.safe_load(text))
            except yaml.YAMLError:
                pass
        found = dict.fromkeys(tok for t in texts for tok in ci_skip_tokens(t))
        failures += [f"{rel} contains {token!r}" for token in found]
    return failures


# ---------- the command ----------


def _agents(project_root: Path) -> list[str]:
    from dkify.agents import INTEGRATIONS
    from dkify.config import read_config

    agents = read_config(project_root).get("ai", ["claude"])
    if isinstance(agents, str):
        agents = [agents]
    if not isinstance(agents, list):
        return []
    return list(dict.fromkeys(a for a in agents if isinstance(a, str) and a in INTEGRATIONS))


def _pack_paths(project_root: Path, templates_dir: Path, agents: list[str]) -> dict[str, str]:
    """rel -> owner for every installed pack's planned files (FR-024(a))."""
    from dkify.config import read_config
    from dkify.packs import available_packs
    from dkify.scaffold.artifacts import build_pack_plan

    shipped = available_packs(templates_dir)
    paths: dict[str, str] = {}
    for slug in read_config(project_root).get("packs") or []:
        entry = shipped.get(slug) if isinstance(slug, str) else None
        if entry is None:
            continue
        try:
            plan = build_pack_plan(project_root, slug, entry, templates_dir, agents=agents)
        except (OSError, RuntimeError, ValueError):
            continue
        paths.update({a.rel: a.owner for a in plan})
    return paths


def _concerns(error, name: str) -> bool:
    """Whether a finding is `name`'s: its own, or a collision that names `app:<name>`.

    A collision names both owners, so it fails (a) for both, whichever of them the
    registry happened to refuse.
    """
    owner = re.compile(rf"\bapp:{re.escape(name)}(?![a-z0-9-])")
    return error.harness == name or bool(owner.search(error.message))


def verify(project_root: Path, name: str | None = None) -> list[VerifyReport]:
    """One report per harness (and per vanished `app:` owner), or `VerifyUsageError`."""
    from dkify.app_harness.plan import assess
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.init import _find_templates_dir

    root = Path(project_root)
    if not (root / ".dk").is_dir():
        raise VerifyUsageError("no .dk/ directory here: not a dkify project")
    manifest = mf.load(root)
    if manifest.state == "corrupt":
        raise VerifyUsageError(".dk/manifest.json is unreadable; `dkify upgrade --adopt` rebuilds it")
    if manifest.state in mf.REFUSED_STATES:
        # `future`, or `invalid` (an untrusted `sources` row): reading either as a manifest
        # with no `app:` owner would report a clean project that is not one.
        raise VerifyUsageError(mf.refusal(manifest))

    base = root / "harness"
    declared = sorted(p.name for p in base.iterdir()
                      if p.is_dir() and (p / MANIFEST).is_file()) if base.is_dir() else []
    vanished = sorted(o[len(APP_PREFIX):] for o in
                      {e.owner for e in manifest.entries.values()
                       if e.owner.startswith(APP_PREFIX)}
                      if not (base / o[len(APP_PREFIX):] / MANIFEST).is_file())
    if name is not None and name not in declared and name not in vanished:
        raise VerifyUsageError(
            f"{name!r} is not a harness (no harness/{name}/{MANIFEST}) "
            "and not a removed app: owner in the manifest")
    if not declared and not vanished:
        return []

    templates_dir = _find_templates_dir()
    agents = _agents(root)
    if not agents:
        # As upgrade refuses: with no agent there is no render to check, and passing
        # vacuously would let CI go green on nothing.
        raise VerifyUsageError(
            ".dk/config.yaml:ai names no supported agent (claude, codex or goose), so there "
            "are no renders to verify; select one with `dkify config set ai '[claude]'`")
    found = assess(root, templates_dir, agents, manifest,
                   other_paths=_pack_paths(root, templates_dir, agents))
    valid = {h.name: h for h in found.harnesses}

    reports = []
    for harness_name in declared:
        if name is not None and harness_name != name:
            continue
        owner = f"{APP_PREFIX}{harness_name}"
        errors = [str(e) for e in found.invalid + found.leftovers + found.collisions
                  if _concerns(e, harness_name)]
        harness = valid.get(harness_name)
        schema = _check("a", errors)

        if harness is not None:
            error = requires_error(harness.name, harness.requires_dkify)
            requires = _check("b", [str(error)] if error else [])
        else:
            dkify_range = (_raw(base / harness_name).get("requires") or {})
            dkify_range = dkify_range.get("dkify") if isinstance(dkify_range, dict) else None
            error = (requires_error(harness_name, dkify_range)
                     if isinstance(dkify_range, str) else None)
            if not isinstance(dkify_range, str) or (error and error.message.endswith(
                    "is not a version range")):
                requires = _check("b", na="requires.dkify did not parse (see a)")
            else:
                requires = _check("b", [str(error)] if error else [])

        if errors:
            renders = _check("c", na="the harness failed (a)")
        else:
            renders = _check("c", _render_failures(root, owner, found.plan, manifest))

        if harness is not None:
            cli = _cli_check(root, harness.cli, _skill_bodies(harness))
        else:
            raw_cli, skills, why = _raw_cli_and_skills(base / harness_name,
                                                       _raw(base / harness_name))
            cli = _cli_check(root, raw_cli, skills) if raw_cli else _check("d", na=why)

        skip = _check("e", _skip_failures(root, owner, found.plan, manifest))
        reports.append(VerifyReport(harness_name, (schema, requires, renders, cli, skip)))

    for harness_name in vanished:
        if name is not None and harness_name != name:
            continue
        owner = f"{APP_PREFIX}{harness_name}"
        gone = "the harness is removed (harness.yaml is gone)"
        reports.append(VerifyReport(harness_name, (
            _check("a", na=gone), _check("b", na=gone),
            _check("c", _render_failures(root, owner, [], manifest)),
            _check("d", na=gone), _check("e", na=gone),
        ), vanished=True))
    return reports
