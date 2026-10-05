"""goose integration — generates recipe YAML files under .goose/recipes/ + .goosehints.

goose (https://block.github.io/goose) is Block's open-source on-machine AI agent.
Its reusable, shareable unit of work is a **recipe** — a YAML file bundling
`instructions`/`prompt`, `parameters`, and required `extensions` (MCP servers).
A recipe becomes a **custom slash command** by mapping a command name to the
recipe's path under `slash_commands:` in `~/.config/goose/config.yaml`.

How dk maps onto goose:
- Each canonical dk command renders to a recipe at `.goose/recipes/<name>.yaml`
  (`.yaml` is the CLI-supported extension — `.yml` is not).
- `$ARGUMENTS` → goose's Jinja `{{ arguments }}` substitution, backed by a single
  optional `arguments` parameter (goose slash commands accept one parameter).
- Project context lives in `.goosehints` — goose's native hints file (it also reads
  `AGENTS.md`; `.goosehints` keeps dk's context distinct from Codex/opencode's
  AGENTS.md when several agents are selected at once).
- `scaffold_extras` emits `.goose/slash-commands.yaml` — a ready-to-merge
  `slash_commands:` block so the recipes light up as `/dk-*` commands.
- `scaffold_mcp` emits `.goose/extensions.yaml` — `streamable_http` extension
  blocks for any pack MCP servers, paste-able into a recipe or the global config.
"""

from __future__ import annotations

from pathlib import Path

import yaml
import json
import os
import sys

from dkify.agents.runtime import ArgvSpec, Capabilities, Envelope, InvocationSpec, UnsupportedInvocation, Tier
from dkify.agents.models import GooseProvider
from typing import ClassVar

from dkify.agents.base import command_body, AgentIntegration

# goose recipes accept one parameter after a slash command; we back $ARGUMENTS
# with a single optional `arguments` parameter (Jinja `{{ arguments }}`).
ARGUMENTS_PARAM = "arguments"
RESULT_PATH_PARAM = "dk_result_path"
RECIPE_VERSION = "1.0.0"
DEFAULT_TIMEOUT = 300

# The reporting block every goose recipe carries. Without it, goose is the one adapter
# whose headless runs NEVER write dk.result.v1: `headless_invoke` passes the result path
# as `--params dk_result_path=…`, but the rendered recipe never tells the agent what to
# do with that parameter — so `read_result` finds no file, records `channel: "none"`,
# and anything downstream that derives state from the result (dkify auto's `_feature_from`
# → the arguments passed to the next phase) gets nothing. Five of six adapters append
# `result_instruction(spec)`; this is goose's equivalent, templated because a recipe is
# rendered at scaffold time while the result path only exists per run.
#
# Also why the JSON shape example is boilerplate-safe: `run_id`/`command` are NOT
# validated by the ledger (see `_coerce`), so a run can fill them from the session and
# still land. The `artifacts` line is load-bearing — the auto pipeline derives the
# feature directory and the next phase's `arguments` from those paths.
REPORTING_BLOCK = """
{% if dk_result_path %}
---

## Reporting back (required)

When you have finished — whether you succeeded, were blocked, or stopped early — write a
JSON file to exactly this path:

    {{ dk_result_path }}

Shape:

```json
{
  "schema": "dk.result.v1",
  "run_id": "<the run id in your session name, if visible>",
  "command": "<the command you ran, e.g. dk-plan>",
  "ok": true,
  "outcome": "done",
  "summary": "one sentence on what changed",
  "artifacts": [{"path": "relative/path.md", "action": "created"}],
  "blockers": [],
  "next_command": null,
  "payload": {}
}
```

`outcome` is one of: done, blocked, gate_failed, timeout, agent_error, no_result.
Use `blocked` with a populated `blockers` array if you could not finish — that is a
report, not a failure, and it is more useful than a partial `done`.
List EVERY file you created or modified in `artifacts`, as paths relative to the project
root — the pipeline derives the feature directory and the next phase's arguments from
them. Write this file last, and write it even if the work did not go well: a run that
reports nothing is indistinguishable from a run that crashed.
{% endif %}
"""


class _LiteralStr(str):
    """Marker so multi-line strings dump as a YAML `|` literal block."""


class _PlainStr(str):
    """Marker so short strings dump as quoted scalars, never bare.

    A bare scalar like `- /dk-specify {{ arguments }}` (space + `{{ }}`) is parsed by
    goose's recipe validator as an inline map, not a string: `activities[1]: invalid
    type: map, expected a string`. Marking the activity strings forces a quoted scalar,
    which is valid YAML and round-trips as the exact string.
    """


def _literal_representer(dumper: yaml.Dumper, data: _LiteralStr):
    return dumper.represent_scalar("tag:yaml.org,2002:str", str(data), style="|")


def _plain_representer(dumper: yaml.Dumper, data: _PlainStr):
    return dumper.represent_scalar("tag:yaml.org,2002:str", str(data), style="'")


class _TemplateScalar(str):
    """A template emitting escaped YAML double-quoted scalar contents. [NOLOG]"""


def _escaped_parameter(name: str) -> str:
    # Goose exposes a deliberately small MiniJinja filter set: neither `replace`
    # nor `tojson` is available, while `escape` is HTML escaping and therefore
    # corrupts quotes, backslashes, and line breaks. Emit YAML double-quoted
    # escapes one character at a time using only the control-flow syntax shared
    # by Goose 1.45 and 1.50. The rendered YAML then decodes back to the exact
    # parameter bytes. NEL/LS/PS need explicit escapes because YAML treats them
    # as line separators even though JSON permits them unescaped.
    return (
        f"{{% for c in {name} %}}"
        r"""{% if c == '\"' %}\""""
        r"""{% elif c == '\\' %}\\"""
        r"""{% elif c == '\n' %}\n"""
        r"""{% elif c == '\r' %}\r"""
        r"""{% elif c == '\t' %}\t"""
        r"""{% elif c == '\u0085' %}\u0085"""
        r"""{% elif c == '\u2028' %}\u2028"""
        r"""{% elif c == '\u2029' %}\u2029"""
        r"""{% else %}{{ c }}{% endif %}{% endfor %}"""
    )


def _yaml_dump(data: dict) -> str:
    """Dump a recipe dict with block-literal bodies and stable key order."""

    class _Dumper(yaml.SafeDumper):
        pass

    _Dumper.add_representer(_LiteralStr, _literal_representer)
    _Dumper.add_representer(_PlainStr, _plain_representer)
    templates = []
    def template_scalar(dumper, value):
        marker = f"__dkify_template_scalar_{len(templates)}__"
        templates.append((marker, str(value)))
        return dumper.represent_scalar("tag:yaml.org,2002:str", marker, style='"')
    _Dumper.add_representer(_TemplateScalar, template_scalar)
    rendered = yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True)
    for marker, expression in templates:
        rendered = rendered.replace('"' + marker + '"', '"' + expression + '"')
    return rendered


# The mesh + distributor session brief, as a goose-reachable command.
#
# WHAT IT IS FOR. `mesh.session_start_hook` and `distributor.session_start_hook` inject
# `.dk/scripts/bash/{mesh,distributor}-status-brief.sh` into `.claude/settings.json`. That is the
# ONLY delivery mechanism dk had, so on a `--ai goose,codex` project the flags were set, `dkify
# check` reported the briefs configured, and not one agent ever received a line of either.
#
# goose is the one non-Claude agent with a real surface for it: a recipe is a command, and the
# `developer` extension gives it a shell. The other four are told in their generated context
# block to run these commands themselves (see `dkify.scaffold.context`), which is weaker but honest.
#
# It wraps the SAME scripts the Claude hook runs rather than reimplementing the digest — the two
# briefs then cannot disagree about what "status" means, and a fix to the script reaches both.
STATUS_RECIPE_NAME = "dk-status"
STATUS_RECIPE_DESCRIPTION = (
    "Mesh + distributor status brief — peer status, open handoffs, budget and recent "
    "distributor runs. The same digest Claude receives at session start."
)
STATUS_RECIPE_BODY = """\
Print the dk coordination brief for this project, then summarise it in two lines.

Run the installed status scripts from the project root. An absent script means its feature
is off; a silent run means there is nothing to report:

```bash
if [ -f .dk/scripts/bash/mesh-status-brief.sh ]; then bash .dk/scripts/bash/mesh-status-brief.sh; fi
if [ -f .dk/scripts/bash/distributor-status-brief.sh ]; then bash .dk/scripts/bash/distributor-status-brief.sh; fi
```

Then state, in at most two sentences: any stale peer status or open handoff addressed to this
project, and the remaining distributor budget. If both were silent, say the mesh and distributor
are off or have nothing outstanding — do not invent a digest.
"""


def goose_config_path() -> Path:
    """Where goose keeps its global config on this platform.

    Extracted so tests can write a fixture to the location the code will actually
    read. It was inline, and `test_active_goose_config_inherited_and_attributed`
    hard-coded the Linux/XDG path — so on macOS the fixture was written somewhere
    the resolver never looks, the selection came back unresolved, and the test
    failed for a reason that had nothing to do with the behaviour under test.
    """
    candidates = _goose_config_candidates()
    return next((path for path in candidates if path.exists()), candidates[0])


def _goose_config_candidates() -> list[Path]:
    """Every place goose may keep its config, most authoritative first.

    goose 1.x writes `~/.config/goose/config.yaml` on macOS as well as Linux. Reading only
    `~/Library/Application Support/Block/goose` on macOS left every headless goose run
    "provider/model could not be resolved" while `goose run` worked on the same machine
    (#248). The Library path stays as a fallback for installs that still use it.
    """
    path_root = Path(os.environ.get("GOOSE_PATH_ROOT", "."))
    if path_root.is_absolute():
        return [path_root / "config" / "config.yaml"]
    if sys.platform == "win32":
        return [Path(os.environ.get("APPDATA", str(Path.home()))) / "Block/goose/config/config.yaml"]
    xdg = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "goose/config.yaml"
    if sys.platform == "darwin":
        return [xdg, Path.home() / "Library/Application Support/Block/goose/config.yaml"]
    return [xdg]


def resolve_goose_selection(alias, project_root):
    """Resolve only explicit choices; never rewrite machine config or guess a model. [NOLOG]"""
    from dkify.agents.models import resolve
    if alias:
        chosen = resolve(alias, "goose", project_root)
        if isinstance(chosen, GooseProvider):
            if not chosen.provider.strip() or not chosen.model.strip():
                raise UnsupportedInvocation("Goose aliases require nonempty provider and model")
            return chosen, "alias"
        # A string alias supplies a model, retaining the configured provider below.
    else:
        chosen = None
        if project_root:
            # T027: strict, because this caller hand-rolled its own parse
            # precisely to keep "cannot read it" distinct from "it says nothing".
            from dkify.config import ConfigError, read_config

            try:
                data = read_config(Path(project_root), strict=True)
            except (OSError, ConfigError) as exc:
                raise UnsupportedInvocation("Cannot read .dk/config.yaml Goose settings") from exc
            defaults = data.get("goose", {})
            if defaults and not isinstance(defaults, dict):
                raise UnsupportedInvocation("goose settings must be a mapping")
            if isinstance(defaults, dict) and (defaults.get("model") or defaults.get("provider")):
                if any(not isinstance(defaults.get(key), str) or not defaults[key].strip() for key in ("provider", "model")):
                    raise UnsupportedInvocation("goose.model requires goose.provider in .dk/config.yaml")
                return GooseProvider(str(defaults["provider"]), str(defaults["model"])), "project"
    path = goose_config_path()
    try:
        config = yaml.safe_load(path.read_text()) if path.exists() else {}
    except (OSError, yaml.YAMLError):
        raise UnsupportedInvocation("Cannot read Goose config; specify a configured model alias")
    config = config if isinstance(config, dict) else {}
    provider = os.environ.get("GOOSE_PROVIDER") or config.get("active_provider") or config.get("GOOSE_PROVIDER")
    providers = config.get("providers", {})
    entry = providers.get(provider, {}) if isinstance(providers, dict) else {}
    configured_provider = config.get("active_provider") or config.get("GOOSE_PROVIDER")
    legacy_model = config.get("GOOSE_MODEL") if provider == configured_provider else None
    model = chosen or os.environ.get("GOOSE_MODEL") or (entry.get("model") if isinstance(entry, dict) else None) or legacy_model
    if provider and model:
        return GooseProvider(str(provider), str(model)), "environment" if os.environ.get("GOOSE_PROVIDER") or os.environ.get("GOOSE_MODEL") else "goose-config"
    if chosen:
        raise UnsupportedInvocation("A Goose string alias needs an active provider; use a provider/model mapping")
    return None, "goose-unresolved"


def turn_caps(project_root: Path) -> tuple[int, int]:
    """`(max_turns, max_tool_repetitions)` for one headless `goose run`, from
    `execution.goose` in `.dk/config.yaml` (#453).

    Lenient, like `dkify.config.agent_timeouts`: a missing block or key gets the default,
    and so does a value that is not a positive integer. `dkify config validate` and doctor's
    DK006 are what REPORT a bad value; this never hands goose one it would reject.

    A pre-3.0 scaffold wrote `goose.max_turns` (untyped, never read until now). A positive
    int there is honoured when `execution.goose.max_turns` is not set, with a deprecation
    line on stderr; `dkify upgrade` moves it.
    """
    from dkify.config import read_config
    from dkify.config.registry import (
        DEFAULT_GOOSE_MAX_TOOL_REPETITIONS,
        DEFAULT_GOOSE_MAX_TURNS,
    )

    config = read_config(project_root)
    execution = config.get("execution")
    block = execution.get("goose") if isinstance(execution, dict) else None
    block = block if isinstance(block, dict) else {}

    def positive(raw) -> bool:
        return type(raw) is int and raw >= 1

    max_turns = block.get("max_turns")
    if not positive(max_turns):
        legacy = config.get("goose")
        legacy = legacy.get("max_turns") if isinstance(legacy, dict) else None
        if positive(legacy):
            print("dkify: goose.max_turns is deprecated; set execution.goose.max_turns "
                  "(`dkify upgrade` moves it)", file=sys.stderr)
            max_turns = legacy
        else:
            max_turns = DEFAULT_GOOSE_MAX_TURNS
    max_reps = block.get("max_tool_repetitions")
    return max_turns, max_reps if positive(max_reps) else DEFAULT_GOOSE_MAX_TOOL_REPETITIONS


class GooseIntegration(AgentIntegration):
    @property
    def key(self) -> str:
        return "goose"

    @property
    def args_placeholder(self) -> str:
        return "{{ arguments }}"

    def command_dir(self, project_root: Path) -> Path:
        return project_root / ".goose" / "recipes"

    def command_path(self, project_root: Path, command_name: str) -> Path:
        return self.command_dir(project_root) / f"{command_name}.yaml"

    def context_file_path(self, project_root: Path) -> Path:
        return project_root / ".goosehints"


    capabilities: ClassVar[Capabilities] = Capabilities(
        tier=Tier.A,
        headless=True,
        structured_stdout=True,     # Goose >=1.50 JSON usage; result FILE stays authoritative
        session_resume=True,        # -r/--resume, --session-id
        turn_cap=True,              # --max-turns, --max-tool-repetitions (execution.goose)
        mcp=True,
    )

    def headless_invoke(self, spec: InvocationSpec) -> ArgvSpec:
        self.supports(spec)
        # Managed runtime calls and internal reviews carry their selected body in
        # a per-run recipe, written by the normal prewrite boundary. [NOLOG]
        recipe = (spec.cwd or Path(".")) / ".goose" / "recipes" / f"{spec.command}.yaml"
        prewrite = {}
        if spec.body_override:
            recipe = spec.result_path.resolve().parent / "goose-invocation.yaml"
            body = spec.body.replace("$ARGUMENTS", spec.arguments) if spec.arguments else spec.body
            body += "\n" + self.result_instruction(spec)
            prewrite[str(recipe)] = self.render_command(
                spec.command, "Dynamic " + spec.command, body, literal_body=True)
        argv = [
            self.cli_binary, "run",
            "--recipe", str(recipe),
            "--params", "arguments=" + (spec.arguments if spec.arguments.strip() else
                "Execute the supplied instructions and write the required result file."),
            *([] if spec.body_override else ["--params", f"dk_result_path={spec.result_path}"]),
            "--name", spec.run_id,
        ]
        # Session-name isolation across concurrent pipelines (P1-5). Run ids are unique, so
        # two concurrent pipelines never collide on a session name — but they DO share one
        # goose sessions.db per HOME, and an operator reading that DB can't tell which repo
        # a session belongs to. Prefix the name with the repo basename so cross-repo
        # interleavings are visibly distinct.
        cwd = spec.cwd or Path(".")
        repo_tag = f"{cwd.name}:{spec.run_id}"
        argv[argv.index("--name") + 1] = repo_tag
        selection, source = resolve_goose_selection(spec.model, spec.cwd)
        env = {}
        if selection:
            argv += ["--provider", selection.provider, "--model", selection.model]
            if selection.base_url:
                host_key = {"openai": "OPENAI_HOST", "anthropic": "ANTHROPIC_HOST",
                            "openrouter": "OPENROUTER_HOST"}.get(selection.provider)
                if not host_key:
                    raise UnsupportedInvocation("Custom base_url is unsupported for this Goose provider")
                env[host_key] = selection.base_url
        argv += ["--output-format", "json"]
        # goose's in-process runaway guard (#453). It was declared in `capabilities` and
        # never passed, so a looping run had only the harness wall clock to stop it.
        if self.capabilities.turn_cap:
            max_turns, max_reps = turn_caps(cwd)
            argv += ["--max-turns", str(max_turns), "--max-tool-repetitions", str(max_reps)]
        if spec.resume_token:
            argv += ["--session-id", spec.resume_token, "-r"]
        return ArgvSpec(argv=argv, cwd=spec.cwd, prewrite=prewrite, env=env,
                        metadata={"provider": selection.provider if selection else None,
                                  "model": selection.model if selection else None,
                                  "source": source, "session_name": repo_tag,
                                  "session_storage": "native-goose", "transcript_policy": "native-pointer-only"})

    def parse_envelope(self, stdout, stderr, returncode):
        from dkify.agents.runtime import Envelope
        import math
        try:
            # Recipe parameter banners may precede the final JSON document.
            data = None
            decoder = json.JSONDecoder()
            for index, char in enumerate(stdout):
                if char != "{":
                    continue
                try:
                    candidate, end = decoder.raw_decode(stdout, index)
                except ValueError:
                    continue
                if isinstance(candidate, dict) and isinstance(candidate.get("metadata"), dict) and isinstance(candidate.get("messages"), list):
                    data = candidate
                    break
            if data is None:
                raise ValueError("No Goose JSON envelope")
            metadata = data["metadata"]
            messages = data.get("messages", [])
            def count(name):
                value = metadata.get(name)
                return value if type(value) is int and value >= 0 else None
            cost = metadata.get("cost_usd")
            return Envelope(ok=returncode == 0, exit_code=returncode,
                            prompt_tokens=count("input_tokens"), completion_tokens=count("output_tokens"),
                            total_cost_usd=cost if type(cost) in (int, float) and math.isfinite(cost) and cost >= 0 else None,
                            turns=sum(1 for m in messages if isinstance(m, dict) and m.get("role") == "assistant"))
        except (ValueError, KeyError, TypeError, AttributeError):
            return Envelope(ok=returncode == 0, exit_code=returncode, note="Goose usage unavailable")

    def tool_calls(self, record: dict, project_root: Path):
        """Unmeasured for now (DKOSPLAT-87). goose does name its reads
        (`developer__text_editor` `view` with a `path`), but they live in goose's own
        session database, keyed by a session id the run does not record, and the
        `--output-format json` envelope that carries them is not kept."""
        from dkify.agents.runtime import Unmeasured

        raise Unmeasured("goose keeps its tool calls in its own session database, which "
                         "dkify does not read")

    def render_command(self, command_name: str, description: str, body: str, *,
                       literal_body: bool = False, escape_body_braces: bool = False) -> str:
        """Render a recipe. `escape_body_braces` is for bodies dkify did not write (app
        skills, spec 015 FR-011, D032): the body's own `{`/`}` reach the agent byte-exact
        instead of being evaluated by goose's MiniJinja pass, while `$ARGUMENTS` still maps
        to the `arguments` parameter and the reporting block is still appended."""
        if not literal_body:
            body = command_body(body)
        if command_name == "dk-auto":
            body = ("Operator boundary: your first tool call must invoke `dkify auto run` "
                    "with the supplied brief (or `dkify auto resume` only for an explicitly "
                    "identified existing run). Do not delegate /dk-auto or run repository "
                    "exploration, pytest, tree, or phase work before invoking the CLI. "
                    "Keep the current provider/model; never invent a fallback model.\n\n" + body)
        # goose substitutes parameters with Jinja `{{ name }}`; map dk's $ARGUMENTS
        # onto the single `arguments` parameter.
        instructions = json.dumps(body, ensure_ascii=True)[1:-1]
        if literal_body or escape_body_braces:
            # Context/diffs may contain Jinja-looking text. Escape braces in the
            # YAML source before Goose's template pass; YAML restores exact bytes.
            # Done before `$ARGUMENTS` is substituted: that substitution is ours.
            instructions = instructions.replace("{", r"\u007b").replace("}", r"\u007d")
        if not literal_body:
            instructions = instructions.replace("$ARGUMENTS", _escaped_parameter(ARGUMENTS_PARAM))
            instructions += json.dumps(REPORTING_BLOCK, ensure_ascii=True)[1:-1].replace("{{ dk_result_path }}", _escaped_parameter(RESULT_PATH_PARAM))
        recipe = {
            "version": RECIPE_VERSION,
            "title": command_name,
            "description": description or command_name,
            "parameters": [
                {
                    "key": ARGUMENTS_PARAM,
                    "input_type": "string",
                    "requirement": "optional",
                    "default": "",
                    "description": "Free-form arguments passed after the slash command.",
                },
                {
                    "key": RESULT_PATH_PARAM,
                    "input_type": "string",
                    "requirement": "optional",
                    "default": "",
                    "description": "Absolute path of the dk.result.v1 JSON file this run must write.",
                },
            ],
            # WITHOUT THIS BLOCK THE RECIPE HAS NO TOOLS.
            #
            # A goose recipe only gets the extensions it declares. Every dk command's
            # instructions tell the agent to read `.dk/memory/principles.md`, write a spec into
            # `.dk/specs/`, run a script under `.dk/scripts/bash/` — all of which are the
            # builtin `developer` extension's shell and file-editing tools. Emitted without it,
            # the recipe loaded, the model read a page of instructions describing filesystem
            # work, and had no way to do any of it. That failure is quiet: goose does not say
            # "you gave me no tools", it just produces prose.
            #
            # Found by diffing the generator against a deployment where the block had been
            # added by hand to all 21 recipes.
            "extensions": [
                {"type": "builtin", "name": "developer", "timeout": DEFAULT_TIMEOUT, "bundled": True}
            ],
            "instructions": _TemplateScalar(instructions),
            # Required in headless mode; carries the user's args into the turn.
            "prompt": _TemplateScalar(_escaped_parameter(ARGUMENTS_PARAM)),
            # Suggested actions goose surfaces when the recipe loads. The first is the
            # description as a message; the second is the invocation itself, so someone who
            # opened the recipe without knowing its arguments can see the shape.
            "activities": [
                _PlainStr(f"message: {description or command_name}"),
                _TemplateScalar("Execute the supplied instructions with arguments: " + _escaped_parameter(ARGUMENTS_PARAM)),
            ],
        }
        if literal_body:
            # The exact result path/schema is already embedded by result_instruction.
            recipe["parameters"] = [p for p in recipe["parameters"] if p["key"] != RESULT_PATH_PARAM]
        return _yaml_dump(recipe)

    def extras_inputs(self) -> tuple[str, ...]:
        # The recipes it globs, and the three files it writes, all live under `.goose/`.
        return (".goose",)

    def volatile_extras(self) -> frozenset[str]:
        """Only the slash-command block. Goose requires ABSOLUTE recipe paths there,
        so its bytes differ on every machine.

        `.goose/env.sh` is deliberately NOT here: it derives its directory from
        `BASH_SOURCE` at source time rather than baking one in at generate time,
        precisely so it survives being cloned elsewhere. Same problem, solved in the
        file instead of in the manifest — and the difference is worth keeping visible.
        """
        return frozenset({".goose/slash-commands.yaml"})

    def scaffold_extras(self, project_root: Path) -> list[str]:
        """Emit a ready-to-merge `slash_commands:` block for the global goose config.

        Recipes alone are runnable (`goose run --recipe <path>`); registering them
        as slash commands requires a `slash_commands:` mapping in
        `~/.config/goose/config.yaml`. We generate that block (one entry per recipe,
        with absolute paths so it works verbatim when pasted) so `/dk-*` commands
        work out of the box.
        """
        recipes_dir = self.command_dir(project_root)
        written: list[str] = []

        # `/dk-status` — written FIRST, so the slash-command block below picks it up in the same
        # pass. Built through `render_command` rather than hand-rolled: that is what guarantees
        # it carries the `extensions: [developer]` block, without which the recipe loads, reads
        # instructions telling it to run two shell scripts, and has no shell to run them in.
        status_path = self.command_path(project_root, STATUS_RECIPE_NAME)
        status_path.parent.mkdir(parents=True, exist_ok=True)
        status_path.write_text(
            self.render_command(
                STATUS_RECIPE_NAME, STATUS_RECIPE_DESCRIPTION, STATUS_RECIPE_BODY
            )
        )
        written.append(str(status_path.relative_to(project_root)))

        recipes = sorted(recipes_dir.glob("*.yaml")) if recipes_dir.is_dir() else []
        if not recipes:
            return written

        slash_commands = [
            {"command": r.stem, "recipe_path": str(r.resolve())} for r in recipes
        ]
        header = (
            "# dk slash commands for goose.\n"
            "# Merge this `slash_commands:` block into ~/.config/goose/config.yaml\n"
            "# to invoke the dk recipes as /dk-* commands in any goose session.\n"
            "# (Paths are absolute for this project; regenerate after `dkify upgrade`.)\n"
        )
        out_path = project_root / ".goose" / "slash-commands.yaml"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(header + _yaml_dump({"slash_commands": slash_commands}))
        written.append(str(out_path.relative_to(project_root)))

        # `.goose/env.sh` — the other way to reach the recipes, and the one that survives a
        # move. Sourcing it puts this project's recipes on GOOSE_RECIPE_PATH so they resolve
        # by bare name (`goose run --recipe dk-plan`), without touching the machine-global
        # config at all.
        #
        # It derives the directory from ITS OWN LOCATION rather than a path baked in at
        # generate time. The version this replaces (hand-written in a real deployment) had the
        # absolute path in it, so it broke silently on the second machine that cloned the repo:
        # goose says "recipe not found", which reads as a missing recipe rather than a wrong
        # root. `${BASH_SOURCE[0]:-$0}` covers zsh, where BASH_SOURCE is unset and `$0` is the
        # sourced file — and zsh is the default shell on macOS, where this is mostly used.
        env_path = project_root / ".goose" / "env.sh"
        env_path.write_text(
            "#!/usr/bin/env bash\n"
            "# Source this to make dk's goose recipes discoverable by bare name:\n"
            "#   source .goose/env.sh\n"
            "#   goose run --recipe dk-plan --params arguments='<brief>'\n"
            "#\n"
            "# The directory is derived from this file's own location, not baked in at generate\n"
            "# time: the repo is cloned to a different path on every machine that uses it, and a\n"
            "# baked path fails there silently.\n"
            '_dk_src="${BASH_SOURCE[0]:-$0}"   # zsh leaves BASH_SOURCE unset; $0 is the sourced file\n'
            '_dk_goose="$(cd "$(dirname "$_dk_src")" && pwd)"\n'
            'export GOOSE_RECIPE_PATH="${_dk_goose}/recipes${GOOSE_RECIPE_PATH:+:$GOOSE_RECIPE_PATH}"\n'
            "unset _dk_src _dk_goose\n"
        )
        written.append(str(env_path.relative_to(project_root)))
        return written

    def mcp_config_path(self, project_root: Path) -> Path | None:
        return project_root / ".goose" / "extensions.yaml"

    def scaffold_mcp(self, project_root: Path, servers: dict) -> list[str]:
        """Merge remote MCP servers into `.goose/extensions.yaml` as
        `streamable_http` extensions (merge-aware; never clobbers existing keys).

        goose has no project-local config file for extensions, so this is a
        paste-able reference (into a recipe's `extensions:` list or the global
        `~/.config/goose/config.yaml`) rather than a live config.
        """
        path = project_root / ".goose" / "extensions.yaml"
        data: dict = {}
        if path.exists():
            try:
                data = yaml.safe_load(path.read_text()) or {}
            except yaml.YAMLError:
                data = {}
        extensions = data.setdefault("extensions", {})
        changed = False
        for name, spec in servers.items():
            if name in extensions:
                continue
            if spec.get("transport") == "stdio":
                # goose resolves `cmd` against ITS OWN working directory, which is wherever the
                # session was started — not the project root. So a command that IS a path has
                # to be absolute, and `rehome` knows to repair it when the repo moves (see
                # rehome._LOCATORS).
                #
                # A BARE BINARY NAME IS NOT A PATH. `dkify`, `python`, `npx` are resolved on
                # PATH by the shell, and joining one to the project root produced
                # `/…/project/dkify` — a file that does not exist, in a config that looks
                # perfectly well-formed. Only a specifier with a separator gets absolutised.
                command = spec["command"]
                if "/" not in command:
                    pass                      # on PATH; leave it for the shell to resolve
                elif not command.startswith("/"):
                    command = str((project_root / command).resolve())
                entry = {
                    "type": "stdio",
                    "name": name,
                    "cmd": command,
                    "description": spec.get("description") or f"{name} MCP server",
                    "timeout": DEFAULT_TIMEOUT,
                    "enabled": True,
                }
                if spec.get("args"):
                    entry["args"] = spec["args"]
                if spec.get("env"):
                    entry["envs"] = spec["env"]
                extensions[name] = entry
                changed = True
                continue
        for name, spec in servers.items():
            if name in extensions:
                continue
            extensions[name] = {
                "type": "streamable_http",
                "name": name,
                "uri": spec["url"],
                "description": f"{name} MCP server",
                "timeout": DEFAULT_TIMEOUT,
                "enabled": True,
            }
            changed = True
        if not changed:
            return []
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_yaml_dump(data))
        return [str(path.relative_to(project_root))]
