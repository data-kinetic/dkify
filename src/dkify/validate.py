"""The formats of harnesses, plugins and marketplaces, and the one validator for each.

Hand-written (no jsonschema dependency); `schemas/*.json` at the repo root are the
published projections of the same rules. Every validator collects EVERY problem; none
stops at the first.

    harness.yaml      dk.app-harness.v1   (harness/<name>/, or harnesses/<name>/ in a marketplace)
    plugin.yaml       dk.plugin.v1        (plugins/<name>/ in a marketplace)
    marketplace.yaml  dk.marketplace.v1   (a marketplace repo's root)

One skill layout for both kinds (dkify 3.5): `skills/<verb>/SKILL.md`, Agent Skills
format, description in the frontmatter. A harness still lists its skills in
`harness.yaml` (verbatim v1); a plugin's skills ARE its `skills/` directory, and its old
`commands[].body` is refused by name.

A value that could be a credential is never interpolated into a message: unknown keys and
refused names are shown by position, secret hits name the key only. [NOLOG]
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from dkify import paths

_END = r"$(?!\n)"  # `$` alone lets "x\n" through re.match
NAME = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*" + _END)
#: Strict semver, one grammar for every format (3.x's harness schema also admitted +build).
SEMVER = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?" + _END)
SCOPE = re.compile(r"^customer:[a-z][a-z0-9]*(-[a-z0-9]+)*" + _END)
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*" + _END)
MCP_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*" + _END)
RUNTIME_ENTRY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*" + _END)
GIT_SHA = re.compile(r"^[0-9a-f]{40}" + _END)
SHA = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?" + _END)
CONTENT_HASH = re.compile(r"^sha256:[0-9a-f]{64}" + _END)
CLI_COMMAND_NAME = re.compile(r"^[a-z][a-z0-9-]*( [a-z][a-z0-9-]*)*" + _END)
_SHOWN_KEY = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$.-]{0,63}" + _END)

MAX_COMMAND_ID = 64
CLI_CONTRACT = "dk.app-harness-cli.v1"
HARNESS_FILE, PLUGIN_FILE, INDEX_FILE = "harness.yaml", "plugin.yaml", "marketplace.yaml"
PLUGIN_SCHEMA, INDEX_SCHEMA = "dk.plugin.v1", "dk.marketplace.v1"
#: Harness names kept free for the plugins that will carry them.
RESERVED_PLUGIN_NAMES = frozenset({"plane", "hubspot", "google", "slack", "plaid"})
#: A description is copied into the AGENTS.md generated block; a marker would split it.
CONTEXT_MARKER = re.compile(r"dk:generated", re.IGNORECASE)
CI_SKIP_TOKENS = ("[skip ci]", "[ci skip]", "[no ci]", "[skip actions]", "[actions skip]", "***no_ci***")
CI_SKIP_LINE = re.compile(r"^\s*skip-checks:\s*true\s*$", re.MULTILINE | re.IGNORECASE)


@dataclass(frozen=True)
class Problem:
    file: str
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.file}: {self.where}: {self.message}" if self.where else f"{self.file}: {self.message}"


class Invalid(ValueError):
    def __init__(self, problems: list[Problem]):
        self.problems = list(problems)
        super().__init__("; ".join(map(str, self.problems)))


# ----------------------------------------------------------------------------- secrets [NOLOG]

SECRET_PATTERNS = tuple(re.compile(p) for p in paths.data("secret-patterns")["patterns"])  # the one list gates reads


def is_secret(value: object) -> bool:
    return isinstance(value, str) and any(p.search(value) for p in SECRET_PATTERNS)


def redact(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("***", text)
    return text


def _label(key: object, i: int) -> str:
    return key if isinstance(key, str) and _SHOWN_KEY.match(key) and not is_secret(key) else f"<key #{i}>"


def secret_findings(doc: object, file: str, at: str = "") -> list[Problem]:
    """A problem per string (key or value) shaped like a credential; names the key path only."""
    found: list[Problem] = []

    def walk(node: object, where: str) -> None:
        if isinstance(node, dict):
            for i, (k, v) in enumerate(node.items()):
                child = f"{where}.{_label(k, i)}" if where else _label(k, i)
                if is_secret(k):
                    found.append(Problem(file, child, "is a key shaped like a secret"))
                walk(v, child)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{where}[{i}]")
        elif is_secret(node):
            found.append(Problem(file, where or "(document)",
                                 "holds a value shaped like a secret; declare its NAME in requires.env instead"))

    walk(doc, at)
    return found


# ----------------------------------------------------------------------------- small checks


def runtime_dependency_problems(runtime: Path) -> list[tuple[str, str]]:
    """`plugin exec` runs a COPY of the runtime on its own (dkify#556), so each dependency must
    resolve from that copy: a git one pinned to a 40-hex commit (a branch or tag can move), and no
    uv workspace member or path outside the runtime. dk-core comes from dk-os this way."""
    import tomllib

    try:
        doc = tomllib.loads((runtime / "pyproject.toml").read_text())
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return [("runtime.path", f"pyproject.toml does not parse: {exc}")]
    out, pin = [], "pin a 40-hex commit (`…@<sha>`); a branch or tag can move"
    deps = (doc.get("project") or {}).get("dependencies") or []
    for i, dep in enumerate(deps if isinstance(deps, list) else []):
        if isinstance(dep, str) and "git+" in dep:
            url = re.split(r"[#;\s]", dep.split("git+", 1)[1], maxsplit=1)[0].split("://", 1)[-1]
            if not GIT_SHA.match(url.rsplit("@", 1)[1] if "@" in url else ""):
                out.append((f"runtime: dependencies[{i}]", f"a git dependency must {pin}"))
    sources = ((doc.get("tool") or {}).get("uv") or {}).get("sources") or {}
    for dep, specs in (sources.items() if isinstance(sources, dict) else ()):
        for spec in specs if isinstance(specs, list) else [specs]:
            where = f"runtime: tool.uv.sources.{dep}"
            if not isinstance(spec, dict):
                continue
            if spec.get("workspace"):
                out.append((where, "a workspace member is not in the copied runtime; depend on it by git at a commit"))
            elif "git" in spec and (spec.get("branch") or spec.get("tag") or not GIT_SHA.match(str(spec.get("rev", "")))):
                out.append((where, f"`rev` must {pin}"))
            elif "path" in spec and (why := relative_path_problem(spec["path"])):
                out.append((where, f"path {why} (it must stay inside the runtime)"))
    return out


def name_problem(name: object) -> str | None:
    if not isinstance(name, str) or not NAME.match(name) or is_secret(name):
        return "must be a lowercase slug: letters, digits and single dashes, starting with a letter"
    if name == "dk":
        return "is reserved for core"
    return None  # `dk-*` is policy, not shape: reserved_reason decides it with the project's context (#554)


def relative_path_problem(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return "must be a non-empty relative path"
    if "\\" in value or "\x00" in value:
        return "must use '/' separators"
    path = PurePosixPath(value)
    if path.is_absolute():
        return "must be relative, not absolute"
    if ".." in path.parts:
        return "must not contain '..'"
    if all(part in ("", ".") for part in value.split("/")):
        return "must name a directory or file, not the root"
    return None


def unknown_keys(doc: dict, allowed: frozenset[str], at: str, file: str) -> list[Problem]:
    out = []
    for i, key in enumerate(doc):
        if key not in allowed:
            label = _label(key, i)
            out.append(Problem(file, f"{at}{label}", "unknown key"))
    return out


def _missing(doc: dict, required: frozenset[str], at: str, file: str) -> list[Problem]:
    return [Problem(file, f"{at}{key}", "is required") for key in sorted(required - set(doc))]


def _string_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def escape_markers(text: str) -> str:
    """`<!--`/`-->` as entities, so app text can never open or close an HTML comment."""
    return text.replace("<!--", "&lt;!--").replace("-->", "--&gt;")


# ----------------------------------------------------------------------------- PEP 440 subset

_VERSION = re.compile(
    r"^v?(?P<release>[0-9]+(?:\.[0-9]+)*)"
    r"(?:[-_.]?(?P<pre>a|alpha|b|beta|c|rc|pre|preview)[-_.]?(?P<pre_n>[0-9]*))?"
    r"(?:[-_.]?(?P<post>post|rev|r)[-_.]?(?P<post_n>[0-9]*))?"
    r"(?:[-_.]?(?P<dev>dev)[-_.]?(?P<dev_n>[0-9]*))?" + _END,
    re.IGNORECASE,
)
_PHASE = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "c": 2, "rc": 2, "pre": 2, "preview": 2}
_SPEC = re.compile(r"^(~=|===|==|!=|<=|>=|<|>)\s*(\S+)" + _END)


@dataclass(frozen=True, order=False)
class Version:
    release: tuple[int, ...]
    pre: tuple[int, int] | None = None
    post: int | None = None
    dev: int | None = None

    @classmethod
    def parse(cls, text: str) -> Version:
        m = _VERSION.match(text.strip()) if isinstance(text, str) else None
        if not m:
            raise ValueError("not a PEP 440 version")
        pre = (_PHASE[m["pre"].lower()], int(m["pre_n"] or 0)) if m["pre"] else None
        post = int(m["post_n"] or 0) if m["post"] else None
        dev = int(m["dev_n"] or 0) if m["dev"] else None
        return cls(tuple(int(p) for p in m["release"].split(".")), pre, post, dev)

    @property
    def is_prerelease(self) -> bool:
        return self.pre is not None or self.dev is not None

    def _trimmed(self) -> tuple[int, ...]:
        rel = list(self.release)
        while len(rel) > 1 and rel[-1] == 0:
            rel.pop()
        return tuple(rel)

    def key(self) -> tuple:
        if self.pre is None and self.post is None and self.dev is not None:
            pre = (-1, 0)  # 1.0.dev1 sorts before 1.0a1
        else:
            pre = self.pre if self.pre is not None else (3, 0)
        return (self._trimmed(), pre, -1 if self.post is None else self.post,
                float("inf") if self.dev is None else self.dev)


def _cmp(a: Version, b: Version) -> int:
    ka, kb = a.key(), b.key()
    return (ka > kb) - (ka < kb)


def parse_specifiers(text: object) -> list[tuple[str, str]]:
    """`>=3.1.0rc1,<4` -> [(">=", "3.1.0rc1"), ("<", "4")], or ValueError."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty range")
    specs = []
    for part in text.split(","):
        m = _SPEC.match(part.strip())
        if not m:
            raise ValueError("not a specifier")
        op, ver = m.groups()
        if op == "===":
            pass
        elif op in ("==", "!=") and ver.endswith(".*"):
            Version.parse(ver[:-2])
        else:
            v = Version.parse(ver)
            if op == "~=" and len(v.release) < 2:
                raise ValueError("~= needs at least two release numbers")
        specs.append((op, ver))
    return specs


def _names_prerelease(specs: list[tuple[str, str]]) -> bool:
    """A specifier whose version does not parse (`===foo`, `==3.*`) names no pre-release."""
    for op, ver in specs:
        if op == "===" or ver.endswith(".*"):
            continue
        if Version.parse(ver).is_prerelease:
            return True
    return False


def _padded(rel: tuple[int, ...], n: int) -> tuple[int, ...]:
    return rel + (0,) * (n - len(rel))


def _match(op: str, spec: str, v: Version, raw: str) -> bool:
    if op == "===":
        return raw == spec
    if spec.endswith(".*"):
        prefix = Version.parse(spec[:-2]).release
        hit = _padded(v.release, len(prefix))[: len(prefix)] == prefix
        return hit if op == "==" else not hit
    s = Version.parse(spec)
    c = _cmp(v, s)
    if op == "==":
        return c == 0
    if op == "!=":
        return c != 0
    if op == ">=":
        return c >= 0
    if op == "<=":
        return c <= 0
    if op == ">":
        return c > 0 and not (v.post is not None and s.post is None and v._trimmed() == s._trimmed())
    if op == "<":
        # `<4` never admits 4.0.0rc1 unless the bound itself is a pre-release (PEP 440).
        same_base = _padded(v.release, 3)[:3] == _padded(s.release, 3)[:3]
        return c < 0 and not (v.is_prerelease and not s.is_prerelease and same_base)
    if op == "~=":
        prefix = s.release[:-1]
        return c >= 0 and _padded(v.release, len(prefix))[: len(prefix)] == prefix
    raise ValueError(op)


def admits(range_text: str, version: str) -> bool:
    """Whether `version` satisfies `range_text`. A pre-release is admitted only when some
    specifier in the range names a pre-release: `3.1.0rc1` fails `>=3.1` and `>=3.0,<4`,
    and passes `>=3.1.0rc1,<4`."""
    specs = parse_specifiers(range_text)
    v = Version.parse(version)
    if v.is_prerelease and not _names_prerelease(specs):
        return False
    return all(_match(op, spec, v, version) for op, spec in specs)


def specifier_problem(value: object) -> str | None:
    try:
        parse_specifiers(value)
    except ValueError:
        return "is not a valid version range (PEP 440 specifier set, e.g. '>=3.5,<4')"
    return None


def plugins_problems(requires: dict, file: str) -> list["Problem"]:
    """`requires.plugins`, for a harness or a plugin: a list of names, or {name: range} (#557)."""
    needs, out = requires.get("plugins"), []
    if isinstance(needs, dict):  # a version range per plugin ("" = any)
        for p, rng in needs.items():
            if name_problem(p) is not None or not isinstance(rng, str) or (rng and specifier_problem(rng)):
                out.append(Problem(file, f"requires.plugins.{p}", "must map a plugin name to a version range such "
                                   "as '>=0.1,<1' (or '' for any)"))
    elif "plugins" in requires and not (_string_list(needs) and all(name_problem(p) is None for p in needs)):
        out.append(Problem(file, "requires.plugins", "must be a list of plugin names, or {name: range}"))
    return out


def _plugin_needs(requires: dict) -> dict:
    needs = requires.get("plugins") or ()
    return {"requires_plugins": tuple(needs),
            "plugin_ranges": tuple((p, r) for p, r in needs.items() if r) if isinstance(needs, dict) else ()}


def plugin_requirement_problems(entry: "Entry", installed: dict[str, str]) -> list[str]:
    """`requires.plugins` against the lock (plugin -> locked version): missing, or out of range."""
    ranges, out = dict(entry.plugin_ranges), []
    for p in entry.requires_plugins:
        if p not in installed:
            out.append(f"requires plugin {p}, which is not installed; run `dkify plugin add {p}`")
        elif p in ranges and not admits(ranges[p], installed[p]):
            out.append(f"requires plugin {p} {ranges[p]}, but {installed[p]} is installed; "
                       f"run `dkify plugin update {p}`")
    return out


def requires_problem(range_text: str, version: str | None = None) -> str | None:
    if version is None:
        from dkify import __version__ as version
    if specifier_problem(range_text):
        return f"{range_text!r} is not a version range"
    if admits(range_text, version):
        return None
    return f"requires dkify {range_text}, but this is dkify {version}"


# ----------------------------------------------------------------------------- entries


@dataclass(frozen=True)
class Skill:
    verb: str
    source: str        # relative to the entry directory
    description: str
    body: str
    command_id: str


@dataclass(frozen=True)
class Entry:
    """A validated harness or plugin directory."""

    kind: str          # "harness" | "plugin"
    name: str
    version: str
    root: Path
    skills: tuple[Skill, ...]
    requires_dkify: str
    requires_plugins: tuple[str, ...] = ()
    plugin_ranges: tuple[tuple[str, str], ...] = ()  # (plugin, version range) for {name: range} requires (#557)
    role: str | None = None  # plugin `role:` ("connector" wraps one outside system; #545)
    requires_env: tuple[str, ...] = ()
    requires_mcp_servers: tuple[str, ...] = ()
    description: str = ""
    cli: tuple[str, ...] | None = None
    rules: str | None = None
    gates: tuple[str, ...] = ()
    config: tuple[str, ...] = ()
    runtime: dict | None = None
    steps: tuple = ()  # plugin step kinds (stepkind.Kind), in declaration order
    extra: dict = field(default_factory=dict)

    @property
    def command_ids(self) -> set[str]:
        return {s.command_id for s in self.skills}


def read_yaml(path: Path, file: str) -> tuple[object, list[Problem]]:
    import yaml  # lazy

    try:
        return yaml.safe_load(path.read_bytes().decode("utf-8")), []
    except FileNotFoundError:
        return None, [Problem(file, "", "is missing")]
    except (OSError, UnicodeDecodeError):
        return None, [Problem(file, "", "cannot be read as UTF-8")]
    except yaml.YAMLError:
        return None, [Problem(file, "", "is not valid YAML")]


def _inside(root: Path, rel: str, file: str, where: str) -> tuple[Path | None, list[Problem]]:
    if why := relative_path_problem(rel):
        return None, [Problem(file, where, why)]
    path = root / rel
    if path.is_symlink() or any(p.is_symlink() for p in path.parents if root in p.parents):
        return None, [Problem(file, where, "must not be a symlink")]
    if not path.resolve().is_relative_to(root.resolve()):
        return None, [Problem(file, where, "escapes the entry directory")]
    if not path.is_file():
        return None, [Problem(file, where, f"{rel!r} does not name an existing file")]
    return path, []


def read_skill(path: Path, file: str, where: str) -> tuple[str, str] | list[Problem]:
    """(description, body) of a SKILL.md, or its problems."""
    from dkify.render import split_frontmatter

    try:
        meta, body = split_frontmatter(path.read_bytes().decode("utf-8"))
    except Exception:  # noqa: BLE001 - YAML or decoding; the message is what matters
        return [Problem(file, where, "SKILL.md frontmatter does not parse")]
    desc = meta.get("description")
    if not isinstance(desc, str) or not desc.strip():
        return [Problem(file, where, "SKILL.md needs a non-empty frontmatter description")]
    if CONTEXT_MARKER.search(desc):
        return [Problem(file, where, "the description contains a dk:generated marker, which would "
                                      "break the generated context block; remove it")]
    return " ".join(desc.split()), body


def _command_id_problems(name: str, verb: str, file: str, where: str, core_names: frozenset[str]) -> list[Problem]:
    cid = f"{name}-{verb}"
    out = []
    if len(cid) > MAX_COMMAND_ID:
        out.append(Problem(file, where, f"command ID {cid!r} exceeds {MAX_COMMAND_ID} characters"))
    if cid in core_names:
        out.append(Problem(file, where, f"command ID {cid!r} is a core command"))
    return out


#: The core catalog (plan §4.4), reserved even before its bodies ship, so a harness name
#: or command ID that is valid today cannot collide with a core command tomorrow.
CORE_COMMANDS = frozenset({
    "dk-analyze", "dk-auto", "dk-checklist", "dk-clarify", "dk-constitution", "dk-debug", "dk-graph",
    "dk-harness", "dk-implement", "dk-model", "dk-nudge", "dk-plan", "dk-specify", "dk-stage", "dk-swarm", "dk-tag",
    "dk-tasks", "dk-taskstoissues", "lessons-learned",
})


class CoreNames(frozenset):
    """Core command names, and whether `dk-<category>` entry names are allowed here (#554)."""
    allow_dk = False


def dk_names_allowed(project: Path | None) -> bool:
    """[marketplace] dk_names: true/false, or auto (default): a data-kinetic marketplace source, or a
    data-kinetic repo. DK's own harnesses are named dk-<category>; everyone else keeps off dk-*."""
    from dkify import config, emit

    if project is None:
        return False
    cfg = config.load(project)[0]
    setting = config.get(cfg, "marketplace.dk_names", "auto")
    if why := config.wrong("marketplace.dk_names", setting):
        emit.warn(f"{config.refusal(cfg, 'marketplace.dk_names', why)}. dk-* names are refused until it is one")
        return False
    if setting in (True, False):
        return setting
    sources = config.get(cfg, "marketplace.sources", [])
    if why := config.wrong("marketplace.sources", sources):  # a string here was read letter by letter
        emit.warn(f"{config.refusal(cfg, 'marketplace.sources', why)}. dk-* names are refused until it is one")
        return False
    origin = paths.git_file(project, "config") or ""  # remote URLs, read from disk: no git process
    return any(s.startswith("data-kinetic/") or "github.com/data-kinetic/" in s for s in [*sources, origin])


def core_names(project: Path | None) -> CoreNames:
    """Every core command name (`dk-specify`, `lessons-learned`, …) as resolved for
    `project`, plus the planned catalog."""
    from dkify.render import load_sources

    names = CoreNames(CORE_COMMANDS | frozenset(s.name for s in load_sources("commands", project)))
    names.allow_dk = dk_names_allowed(project)
    return names


def reserved_reason(name: str, core: frozenset[str], *, harness: bool) -> str | None:
    if why := name_problem(name):
        return why
    if name in core:
        return "is a core command"
    if name.startswith("dk-") and not getattr(core, "allow_dk", False):
        return "is reserved for core and DK's own harnesses (dk-*); see `dkify config explain marketplace.dk_names`"
    if name in {n[3:] for n in core if n.startswith("dk-")} and not getattr(core, "allow_dk", False):
        # #951: the bare alias is the same reservation as the dk-* name it stands for, so the same declared escape
        # applies — a marker repo that ships `dk-mega` ships `mega` with it.
        return (f"is a core verb (the bare alias of dk-{name}); a project that owns both declares "
                "`[marketplace] dk_names = true`")
    if harness and name in RESERVED_PLUGIN_NAMES:
        return "is reserved for a plugin"
    return None


HARNESS_KEYS = frozenset({"$schema", "name", "version", "requires", "cli", "skills", "rules", "gates",
                          "worktree_setup", "extensions"})
_NAMESPACE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")


def extension_problems(doc: dict, file: str) -> list[Problem]:
    """`extensions:` carries an owner's own keys (e.g. `extensions.dk`: verbs, schedules,
    dashboards). dkify checks only its shape and that no secret is in it; the owner's tool
    validates the contents against its own schema."""
    ext = doc.get("extensions")
    if ext is None:
        return []
    if not isinstance(ext, dict):
        return [Problem(file, "extensions", "must be a mapping of namespace -> mapping")]
    out: list[Problem] = []
    for i, (ns, body) in enumerate(ext.items()):
        if not isinstance(ns, str) or not _NAMESPACE.match(ns):
            out.append(Problem(file, f"extensions.<key #{i}>", "namespace must be kebab-case, e.g. dk"))
        elif not isinstance(body, dict):
            out.append(Problem(file, f"extensions.{ns}", "must be a mapping"))
    return out + secret_findings(ext, file, "extensions")


def load_harness(root: Path, *, core: frozenset[str] = frozenset(), name: str | None = None,
                 file_prefix: str | None = None) -> tuple[Entry | None, list[Problem]]:
    """Validate `root/harness.yaml` and its skills. `name` is what it must be called (the
    directory or index entry name; default the directory name)."""
    root = Path(root)
    name = name or root.name
    family = root.parent.name if root.parent.name in ("harness", "harnesses") else "harness"
    file = f"{file_prefix or f'{family}/{root.name}'}/{HARNESS_FILE}"
    doc, problems = read_yaml(root / HARNESS_FILE, file)
    if problems:
        return None, problems
    if not isinstance(doc, dict):
        return None, [Problem(file, "", "must be a mapping")]
    out = unknown_keys(doc, HARNESS_KEYS, "", file) + _missing(doc, frozenset({"name", "version", "requires", "skills"}), "", file)
    out += extension_problems(doc, file)
    if "$schema" in doc and not isinstance(doc["$schema"], str):
        out.append(Problem(file, "$schema", "must be a string"))
    declared = doc.get("name")
    if "name" in doc:
        if not (isinstance(declared, str) and NAME.match(declared)):
            out.append(Problem(file, "name", "must be a lowercase slug"))
        elif declared != name:
            out.append(Problem(file, "name", f"{declared!r} must equal {name!r}"))
    if why := reserved_reason(name, core, harness=True):
        out.append(Problem(file, "name", f"{name!r} {why}" if NAME.match(name) and not is_secret(name) else why))
    if "version" in doc and not (isinstance(doc["version"], str) and SEMVER.match(doc["version"])):
        out.append(Problem(file, "version", "must be semver MAJOR.MINOR.PATCH[-pre]"))

    requires = doc.get("requires")
    if "requires" in doc:
        if not isinstance(requires, dict):
            out.append(Problem(file, "requires", "must be a mapping with dkify"))
            requires = {}
        else:
            out += unknown_keys(requires, frozenset({"dkify", "plugins"}), "requires.", file)
            out += _missing(requires, frozenset({"dkify"}), "requires.", file)
            if "dkify" in requires and (why := specifier_problem(requires["dkify"])):
                out.append(Problem(file, "requires.dkify", why))
            out += plugins_problems(requires, file)
    requires = requires if isinstance(requires, dict) else {}

    cli = doc.get("cli")
    if "cli" in doc:
        if not isinstance(cli, dict):
            out.append(Problem(file, "cli", "must be a mapping"))
        else:
            out += unknown_keys(cli, frozenset({"command", "contract"}), "cli.", file)
            out += _missing(cli, frozenset({"command", "contract"}), "cli.", file)
            cmd = cli.get("command")
            if "command" in cli and not (_string_list(cmd) and cmd and all(cmd)):
                out.append(Problem(file, "cli.command", "must be a non-empty argv list of non-empty strings"))
            if "contract" in cli and cli["contract"] != CLI_CONTRACT:
                out.append(Problem(file, "cli.contract", f"must be {CLI_CONTRACT!r}"))

    rules = doc.get("rules")
    if "rules" in doc:
        if not (isinstance(rules, str) and rules):
            out.append(Problem(file, "rules", "must be a non-empty path"))
        else:
            out += _inside(root, rules, file, "rules")[1]
    for key in ("gates", "worktree_setup"):
        if key in doc and not _string_list(doc[key]):
            out.append(Problem(file, key, "must be a list of strings"))

    skills: list[Skill] = []
    entries = doc.get("skills")
    if "skills" in doc and (not isinstance(entries, list) or not entries):
        out.append(Problem(file, "skills", "must be a non-empty list (a harness with no skills is invalid)"))
        entries = []
    seen: dict[str, int] = {}
    for i, item in enumerate(entries or []):
        where = f"skills[{i}]"
        if not isinstance(item, dict):
            out.append(Problem(file, where, "must be a mapping"))
            continue
        out += unknown_keys(item, frozenset({"verb", "source", "lane"}), f"{where}.", file)
        out += _missing(item, frozenset({"verb", "source"}), f"{where}.", file)
        verb, source = item.get("verb"), item.get("source")
        verb_ok = isinstance(verb, str) and bool(NAME.match(verb))
        if "verb" in item and not verb_ok:
            out.append(Problem(file, f"{where}.verb", "must be a lowercase slug"))
        if verb_ok:
            if verb in seen:
                out.append(Problem(file, f"{where}.verb", f"{verb!r} repeats skills[{seen[verb]}]"))
            seen.setdefault(verb, i)
            out += _command_id_problems(name, verb, file, f"{where}.verb", core)
        if not isinstance(source, str):
            if "source" in item:
                out.append(Problem(file, f"{where}.source", "must be a path"))
            continue
        path, found = _inside(root, source, file, f"{where}.source")
        out += found
        if path is None:
            continue
        parsed = read_skill(path, file, f"{where}.source")
        if isinstance(parsed, list):
            out += parsed
        elif verb_ok:
            skills.append(Skill(verb, source, parsed[0], parsed[1], f"{name}-{verb}"))
    if out:
        return None, out
    return Entry(
        kind="harness", name=name, version=doc["version"], root=root, skills=tuple(skills),
        requires_dkify=requires["dkify"], **_plugin_needs(requires),
        cli=tuple(cli["command"]) if isinstance(cli, dict) else None, rules=rules,
        gates=tuple(doc.get("gates") or ()),
    ), []


PLUGIN_KEYS = frozenset({"schema", "name", "version", "description", "requires", "commands", "config", "runtime",
                         "extensions", "role", "steps"})
#: `role: connector`: the plugin wraps one outside system (transport, credentials). No role = skills only (#545).
PLUGIN_ROLES = ("connector",)


def discover_skills(root: Path, name: str, file: str, core: frozenset[str]) -> tuple[list[Skill], list[Problem]]:
    """Every `skills/<verb>/SKILL.md` under `root` (the plugin layout)."""
    base = root / "skills"
    out: list[Problem] = []
    skills: list[Skill] = []
    if not base.is_dir() or base.is_symlink():
        return [], [Problem(file, "skills/", "needs at least one skills/<verb>/SKILL.md")]
    for child in sorted(base.iterdir()):
        if not child.is_dir():
            continue
        rel = f"skills/{child.name}/SKILL.md"
        if not NAME.match(child.name):
            out.append(Problem(file, f"skills/<dir #{len(skills)}>", "a skill directory must be a lowercase slug"))
            continue
        path, found = _inside(root, rel, file, rel)
        if path is None:
            out += found
            continue
        out += _command_id_problems(name, child.name, file, rel, core)
        parsed = read_skill(path, file, rel)
        if isinstance(parsed, list):
            out += parsed
        else:
            skills.append(Skill(child.name, rel, parsed[0], parsed[1], f"{name}-{child.name}"))
    if not skills and not out:
        out.append(Problem(file, "skills/", "needs at least one skills/<verb>/SKILL.md"))
    return skills, out


def load_plugin(root: Path, *, core: frozenset[str] = frozenset(), name: str | None = None,
                file_prefix: str | None = None) -> tuple[Entry | None, list[Problem]]:
    root = Path(root)
    name = name or root.name
    file = f"{file_prefix or f'plugins/{root.name}'}/{PLUGIN_FILE}"
    doc, problems = read_yaml(root / PLUGIN_FILE, file)
    if problems:
        return None, problems
    if not isinstance(doc, dict):
        return None, [Problem(file, "", "must be a mapping")]
    out = unknown_keys(doc, PLUGIN_KEYS, "", file)
    out += _missing(doc, frozenset({"schema", "name", "version", "description", "requires"}), "", file)
    out += extension_problems(doc, file)
    if "schema" in doc and doc["schema"] != PLUGIN_SCHEMA:
        out.append(Problem(file, "schema", f"must be {PLUGIN_SCHEMA}"))
    if "commands" in doc:
        out.append(Problem(file, "commands", "commands[] is replaced by skills/<verb>/SKILL.md in dkify 3.5; "
                                             "move each body there with its description in the frontmatter"))
    if "name" in doc:
        if why := name_problem(doc["name"]):
            out.append(Problem(file, "name", why))
        elif doc["name"] != name:
            out.append(Problem(file, "name", f"{doc['name']!r} must equal {name!r}"))
    if reason := reserved_reason(name, core, harness=False):
        out.append(Problem(file, "name", reason))
    if "version" in doc and not (isinstance(doc["version"], str) and SEMVER.match(doc["version"])):
        out.append(Problem(file, "version", "must be semver MAJOR.MINOR.PATCH[-pre]"))
    if "description" in doc and not (isinstance(doc["description"], str) and doc["description"].strip()):
        out.append(Problem(file, "description", "must be a non-empty string"))
    elif isinstance(doc.get("description"), str) and CONTEXT_MARKER.search(doc["description"]):
        out.append(Problem(file, "description", "contains a dk:generated marker; remove it"))
    requires = doc.get("requires")
    if "requires" in doc:
        if not isinstance(requires, dict):
            out.append(Problem(file, "requires", "must be a mapping with dkify"))
        else:
            out += unknown_keys(requires, frozenset({"dkify", "env", "mcp_servers", "plugins"}), "requires.", file)
            out += plugins_problems(requires, file)  # a connector may need another plugin, as a harness does
            out += _missing(requires, frozenset({"dkify"}), "requires.", file)
            if "dkify" in requires and (why := specifier_problem(requires["dkify"])):
                out.append(Problem(file, "requires.dkify", why))
            if "env" in requires and not (_string_list(requires["env"]) and all(ENV_NAME.match(e) for e in requires["env"])):
                out.append(Problem(file, "requires.env", "must be a list of environment variable NAMES"))
            if "mcp_servers" in requires and not (_string_list(requires["mcp_servers"])
                                                  and all(MCP_NAME.match(m) for m in requires["mcp_servers"])):
                out.append(Problem(file, "requires.mcp_servers", "must be a list of MCP server names"))
    requires = requires if isinstance(requires, dict) else {}
    config = doc.get("config") or []
    if "config" in doc:
        if not _string_list(config):
            out.append(Problem(file, "config", "must be a list of *.example.yaml paths"))
            config = []
        for i, rel in enumerate(config):
            path, found = _inside(root, rel, file, f"config[{i}]")
            out += found
            if path is not None and not rel.endswith(".example.yaml"):
                out.append(Problem(file, f"config[{i}]", "must end in .example.yaml"))
            elif path is not None:
                example, found = read_yaml(path, f"{file.rsplit('/', 1)[0]}/{rel}")
                out += found or secret_findings(example, f"{file.rsplit('/', 1)[0]}/{rel}")
    if "role" in doc and doc["role"] not in PLUGIN_ROLES:
        out.append(Problem(file, "role", f"must be one of: {', '.join(PLUGIN_ROLES)} (or absent for a skills-only plugin)"))
    runtime = doc.get("runtime")
    if "runtime" in doc:
        if not isinstance(runtime, dict):
            out.append(Problem(file, "runtime", "must be a mapping with path and entry"))
        else:
            out += unknown_keys(runtime, frozenset({"path", "entry"}), "runtime.", file)
            out += _missing(runtime, frozenset({"path", "entry"}), "runtime.", file)
            if "path" in runtime:
                if why := relative_path_problem(runtime["path"]):
                    out.append(Problem(file, "runtime.path", why))
                elif not (root / runtime["path"] / "pyproject.toml").is_file():
                    out.append(Problem(file, "runtime.path", "must be a directory holding pyproject.toml"))
                else:
                    out += [Problem(file, w, m) for w, m in runtime_dependency_problems(root / runtime["path"])]
            if "entry" in runtime and not (isinstance(runtime["entry"], str) and RUNTIME_ENTRY.match(runtime["entry"])):
                out.append(Problem(file, "runtime.entry", "must be a console script name"))
    steps: tuple = ()
    if "steps" in doc:
        from dkify import stepkind  # lazy: stepkind reads its schemas through this module

        loaded, step_problems = stepkind.load_kinds(root, name)
        out += [Problem(file, "", problem) for problem in step_problems]
        steps = tuple(loaded.values())
    out += secret_findings(doc, file)
    skills, found = discover_skills(root, name, file, core)
    out += found
    if out:
        return None, out
    return Entry(
        kind="plugin", name=name, version=doc["version"], root=root, skills=tuple(skills), role=doc.get("role"),
        requires_dkify=requires["dkify"], requires_env=tuple(requires.get("env") or ()), **_plugin_needs(requires),
        requires_mcp_servers=tuple(requires.get("mcp_servers") or ()), description=doc["description"].strip(),
        config=tuple(config), runtime=runtime if isinstance(runtime, dict) else None, steps=steps,
    ), []


def load_entry(kind: str, root: Path, **kw) -> tuple[Entry | None, list[Problem]]:
    return (load_harness if kind == "harness" else load_plugin)(root, **kw)


# ----------------------------------------------------------------------------- marketplace.yaml

INDEX_KEYS = frozenset({"schema", "name", "visibility", "scope", "description", "entries"})
ENTRY_KEYS = frozenset({"name", "kind", "path", "version", "requires", "description"})


def check_index(doc: object, file: str = INDEX_FILE) -> list[Problem]:
    """Every problem with a parsed marketplace.yaml. Codes are assigned by the caller:
    an entry-level visibility/scope is reported with where ending in `.visibility`/`.scope`."""
    if not isinstance(doc, dict):
        return [Problem(file, "", "must be a mapping")]
    out = unknown_keys(doc, INDEX_KEYS, "", file)
    out += _missing(doc, frozenset({"schema", "name", "visibility", "entries"}), "", file)
    if "schema" in doc and doc["schema"] != INDEX_SCHEMA:
        out.append(Problem(file, "schema", f"must be {INDEX_SCHEMA}"))
    if "name" in doc and not (isinstance(doc["name"], str) and NAME.match(doc["name"])):
        out.append(Problem(file, "name", "must be a lowercase slug"))
    if "visibility" in doc and doc["visibility"] not in ("private", "public"):
        out.append(Problem(file, "visibility", "must be private or public"))
    if doc.get("scope") is not None:
        if not (isinstance(doc["scope"], str) and SCOPE.match(doc["scope"])):
            out.append(Problem(file, "scope", "must be customer:<slug>"))
        elif doc.get("visibility") != "private":
            out.append(Problem(file, "scope", "is allowed only on a private source"))
    if "description" in doc and not isinstance(doc["description"], str):
        out.append(Problem(file, "description", "must be a string"))
    entries = doc.get("entries")
    if "entries" in doc and not isinstance(entries, list):
        out.append(Problem(file, "entries", "must be a list (it may be empty)"))
        entries = []
    seen: set[str] = set()
    for i, raw in enumerate(entries or []):
        at = f"entries[{i}]"
        if not isinstance(raw, dict):
            out.append(Problem(file, at, "must be a mapping"))
            continue
        for key in ("visibility", "scope"):
            if key in raw:
                out.append(Problem(file, f"{at}.{key}", f"{key} belongs to the source, never the entry"))
        out += unknown_keys(raw, ENTRY_KEYS | {"visibility", "scope"}, f"{at}.", file)
        out += _missing(raw, ENTRY_KEYS, f"{at}.", file)
        if "name" in raw:
            if why := name_problem(raw["name"]):
                out.append(Problem(file, f"{at}.name", why))
            elif raw["name"] in seen:
                out.append(Problem(file, f"{at}.name", f"duplicate entry name {raw['name']}"))
            else:
                seen.add(raw["name"])
        if "kind" in raw and raw["kind"] not in ("harness", "plugin"):
            out.append(Problem(file, f"{at}.kind", "must be harness or plugin"))
        if "path" in raw and (why := relative_path_problem(raw["path"])):
            out.append(Problem(file, f"{at}.path", why))
        if "version" in raw and not (isinstance(raw["version"], str) and SEMVER.match(raw["version"])):
            out.append(Problem(file, f"{at}.version", "must be semver MAJOR.MINOR.PATCH[-pre]"))
        if "description" in raw and not (isinstance(raw["description"], str) and raw["description"].strip()
                                         and "\n" not in raw["description"].strip()):
            out.append(Problem(file, f"{at}.description", "must be one non-blank line"))
        if "requires" in raw:
            req = raw["requires"]
            if not isinstance(req, dict):
                out.append(Problem(file, f"{at}.requires", "must be a mapping with dkify"))
            else:
                out += unknown_keys(req, frozenset({"dkify"}), f"{at}.requires.", file)
                if "dkify" not in req:
                    out.append(Problem(file, f"{at}.requires.dkify", "is required"))
                elif why := specifier_problem(req["dkify"]):
                    out.append(Problem(file, f"{at}.requires.dkify", why))
    return out


def parse_index(text: str, file: str = INDEX_FILE) -> dict:
    """A validated marketplace index (the parsed mapping), or Invalid."""
    import yaml

    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        raise Invalid([Problem(file, "", "is not valid YAML")]) from None
    if problems := check_index(doc, file):
        raise Invalid(problems)
    assert isinstance(doc, dict)
    doc.setdefault("scope", None)
    return doc


def index_entry(index: dict, name: str) -> dict | None:
    return next((e for e in index.get("entries") or [] if e.get("name") == name), None)


# ----------------------------------------------------------------------------- namespaces


def namespace_problems(owners: dict[str, tuple[str, set[str]]], core: frozenset[str]) -> list[str]:
    """Owners' namespaces must be disjoint on a dash prefix, independent of order: `ci`
    and `ci-tools` cannot coexist (their IDs could spell the same string); `data` and
    `dataset` can. `owners` maps owner -> (namespace, command IDs)."""
    problems = []
    items = sorted(owners.items())
    for i, (a, (na, ids_a)) in enumerate(items):
        for cid in sorted(ids_a & core):
            problems.append(f"{a}: command ID {cid!r} is a core command")
        for b, (nb, _ids_b) in items[i + 1:]:
            if na == nb:
                problems.append(f"{a} and {b} both claim the namespace {na!r}")
            elif nb.startswith(na + "-") or na.startswith(nb + "-"):
                short, long_ = (na, nb) if len(na) < len(nb) else (nb, na)
                problems.append(f"{a} and {b} overlap: {short!r} is a dash prefix of {long_!r}, "
                                "so their command IDs could collide")
    return problems
