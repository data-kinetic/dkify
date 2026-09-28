"""Tests for the goose agent integration."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

import yaml
from typer.testing import CliRunner

from dkify.cli import app
from tests.catalog import ALL_COMMANDS as COMMANDS
from tests.conftest import make_fake_venv
from dkify.agents import INTEGRATIONS
from dkify.agents.goose import GooseIntegration, _escaped_parameter

runner = CliRunner()


def _git_init(path):
    subprocess.run(["git", "init", str(path)], capture_output=True)


def _init_with_goose(tmp_path, monkeypatch, *extra):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    result = runner.invoke(
        app,
        [
            "init", "demo", "--profile", "full",
            "--ai", "goose", "--profile", "full",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
            *extra,
        ],
    )
    assert result.exit_code == 0, result.output
    return result


# ---------- registration ----------


def test_goose_registered():
    assert "goose" in INTEGRATIONS
    assert INTEGRATIONS["goose"] is GooseIntegration


def test_goose_basics():
    g = GooseIntegration()
    assert g.key == "goose"
    assert g.args_placeholder == "{{ arguments }}"


# ---------- init scaffold ----------


def test_init_creates_recipe_files(tmp_path, monkeypatch):
    _init_with_goose(tmp_path, monkeypatch)
    recipes_dir = tmp_path / ".goose" / "recipes"
    assert recipes_dir.is_dir()
    for cmd_name, _ in COMMANDS:
        path = recipes_dir / f"{cmd_name}.yaml"
        assert path.is_file(), f"missing {path}"


def test_init_renders_the_conductor_recipe(tmp_path, monkeypatch):
    """FR-013. PR #49 shipped the dk-conductor template but the recipe was never rendered
    on disk — `dkify check` flagged `.goose/recipes/dk-conductor.yaml` missing until the
    scaffold pass caught up. `init --profile dev --ai goose` must ship it."""
    _init_with_goose(tmp_path, monkeypatch)
    recipe = tmp_path / ".goose" / "recipes" / "dk-conductor.yaml"
    assert recipe.is_file(), "dk-conductor recipe missing from a fresh goose init"
    recipe_yaml = yaml.safe_load(recipe.read_text())
    assert recipe_yaml["title"] == "dk-conductor"
    assert recipe_yaml["prompt"].startswith("{% for c in arguments %}")


def test_init_recipes_are_valid_recipe_yaml(tmp_path, monkeypatch):
    _init_with_goose(tmp_path, monkeypatch)
    recipe = yaml.safe_load(
        (tmp_path / ".goose" / "recipes" / "dk-specify.yaml").read_text()
    )
    assert isinstance(recipe, dict)
    # Required goose recipe fields.
    assert recipe["title"] == "dk-specify"
    assert recipe["description"]
    # At least one of instructions/prompt — we provide both.
    assert recipe["instructions"]
    assert recipe["prompt"].startswith("{% for c in arguments %}")
    # No leftover dk placeholder.
    assert "$ARGUMENTS" not in recipe["instructions"]


def test_a_recipe_instructs_the_agent_to_report_a_result(tmp_path, monkeypatch):
    """Regression: goose was the one adapter whose headless runs never wrote dk.result.v1.

    `headless_invoke` passes the result path as `--params dk_result_path=…`, but the
    rendered recipe said nothing about writing to it, so `read_result` recorded
    `channel: "none"` and `dkify auto` could not derive the feature for the next phase
    (empty arguments → "no text provided for prompt in headless mode"). Five of six
    adapters append `result_instruction(spec)`; the recipe must carry the equivalent.
    """
    _init_with_goose(tmp_path, monkeypatch)
    recipe = yaml.safe_load(
        (tmp_path / ".goose" / "recipes" / "dk-plan.yaml").read_text()
    )
    keys = [p["key"] for p in recipe["parameters"]]
    assert "dk_result_path" in keys, f"recipe must declare the result-path parameter: {keys}"
    assert "Reporting back (required)" in recipe["instructions"]
    assert "{% for c in dk_result_path %}" in recipe["instructions"]
    # The conditional guard means interactive runs (no dk_result_path) render nothing,
    # while headless runs get the full block on the substituted path.
    assert "{% if dk_result_path %}" in recipe["instructions"]


def test_init_writes_goosehints(tmp_path, monkeypatch):
    _init_with_goose(tmp_path, monkeypatch)
    hints = tmp_path / ".goosehints"
    assert hints.is_file()
    body = hints.read_text()
    assert "demo" in body  # project name interpolated
    assert "goose" in body  # listed AI agent


def test_init_writes_slash_commands_snippet(tmp_path, monkeypatch):
    _init_with_goose(tmp_path, monkeypatch)
    snippet = tmp_path / ".goose" / "slash-commands.yaml"
    assert snippet.is_file()
    text = snippet.read_text()
    # Strip the leading comment header before parsing.
    data = yaml.safe_load(text)
    commands = {c["command"] for c in data["slash_commands"]}
    assert "dk-specify" in commands
    # Each entry points at a real recipe file.
    for entry in data["slash_commands"]:
        assert entry["recipe_path"].endswith(".yaml")


# ---------- multi-agent coexistence ----------


def test_init_multi_agent_claude_and_goose(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    result = runner.invoke(
        app,
        [
            "init", "multi", "--profile", "full",
            "--ai", "claude,goose",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
        ],
    )
    assert result.exit_code == 0, result.output
    # Both layouts exist independently; distinct context files (no clobber).
    assert (tmp_path / ".claude" / "skills" / "dk-specify" / "SKILL.md").is_file()
    assert (tmp_path / ".goose" / "recipes" / "dk-specify.yaml").is_file()
    assert (tmp_path / "AGENTS.md").is_file()
    assert (tmp_path / ".goosehints").is_file()


# ---------- check + upgrade ----------


def test_check_passes_on_goose_project(tmp_path, monkeypatch):
    _init_with_goose(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    # DK-OS-v3: `check` FAILs a venv-bound gate whose tool isn't an executable in
    # `.dk/.venv` (this suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP);
    # stand one in so this stays a test of the goose wiring, not of the unrelated venv
    # finding.
    make_fake_venv(tmp_path)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0, result.output


def test_upgrade_installs_missing_goose_recipes(tmp_path, monkeypatch):
    _init_with_goose(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".goose" / "recipes" / "dk-specify.yaml").unlink()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".goose" / "recipes" / "dk-specify.yaml").is_file()


def test_upgrade_writes_goose_extras_when_agent_added_post_init(tmp_path, monkeypatch):
    """Adding goose to an existing claude-only project and running upgrade must
    scaffold the slash-commands snippet (via scaffold_extras), not just recipes."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    init_result = runner.invoke(
        app,
        [
            "init", "demo", "--profile", "full",
            "--ai", "claude", "--profile", "full",
            "--no-git",
            "--no-interactive",
            "--distributor", "off",
        ],
    )
    assert init_result.exit_code == 0, init_result.output
    assert not (tmp_path / ".goose").exists()

    config_path = tmp_path / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["ai"] = ["claude", "goose"]
    config_path.write_text(yaml.dump(config, sort_keys=False))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".goose" / "recipes" / "dk-specify.yaml").is_file()
    assert (tmp_path / ".goose" / "slash-commands.yaml").is_file()


# ---------- distributor commands available to goose ----------


def test_goose_picks_up_distributor_commands_when_enabled(tmp_path, monkeypatch):
    _init_with_goose(tmp_path, monkeypatch, "--distributor", "on")
    recipes_dir = tmp_path / ".goose" / "recipes"
    assert (recipes_dir / "dk-distribute.yaml").is_file()
    assert (recipes_dir / "dk-allocate.yaml").is_file()


def test_command_templates_use_standard_arguments_placeholder():
    """Regression guard: command templates must use the `$ARGUMENTS` placeholder,
    never raw `{{...}}` Jinja tokens. goose renders recipes whose `instructions`
    are Jinja-templated — an undefined `{{ FOO }}` makes `goose recipe validate`
    fail with "Missing definitions for parameters" (caught dk-allocate/dk-distribute
    shipping `{{ARGS}}`). The only `{{ }}` goose should see is the one we inject
    for the `arguments` parameter during render."""
    from pathlib import Path

    templates = Path(__file__).resolve().parent.parent / "templates" / "commands"
    offenders = [
        p.name for p in sorted(templates.glob("*.md")) if "{{" in p.read_text()
    ]
    assert not offenders, f"templates with raw Jinja tokens (use $ARGUMENTS): {offenders}"


@pytest.mark.skipif(shutil.which("goose") is None, reason="goose CLI is not installed")
def test_generated_auto_recipe_validates_and_renders_with_real_goose(tmp_path, monkeypatch):
    """Keep generated MiniJinja filters aligned with the installed Goose parser."""
    _init_with_goose(tmp_path, monkeypatch)
    recipe = tmp_path / ".goose" / "recipes" / "dk-auto.yaml"

    validated = subprocess.run(
        ["goose", "recipe", "validate", str(recipe)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert validated.returncode == 0, validated.stderr or validated.stdout

    rendered = subprocess.run(
        [
            "goose",
            "run",
            "--recipe",
            str(recipe),
            "--params",
            'arguments=quote " and colon: remain data',
            "--render-recipe",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert rendered.returncode == 0, rendered.stderr or rendered.stdout
    assert "quote" in rendered.stdout


def test_a_recipe_declares_the_developer_extension(tmp_path, monkeypatch):
    """WITHOUT THIS THE RECIPE HAS NO TOOLS.

    A goose recipe only gets the extensions it declares. Every dk command tells the agent to
    read `.dk/memory/principles.md`, write into `.dk/specs/`, run a script — all of which are
    the builtin `developer` extension's shell and file-editing tools. Emitted without it, the
    recipe loads, the model reads a page of instructions describing filesystem work, and has
    no way to do any of it. goose does not report that; it just produces prose.
    """
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "demo", "--profile", "full", "--ai", "goose", "--profile", "full", "--no-git"])

    recipe = yaml.safe_load((tmp_path / ".goose" / "recipes" / "dk-specify.yaml").read_text())
    names = [e.get("name") for e in recipe.get("extensions") or []]
    assert "developer" in names, f"recipe declares no developer extension: {recipe.get('extensions')}"


def test_every_recipe_declares_the_developer_extension(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "demo", "--profile", "full", "--ai", "goose", "--profile", "full", "--no-git"])

    without = []
    for path in sorted((tmp_path / ".goose" / "recipes").glob("*.yaml")):
        recipe = yaml.safe_load(path.read_text())
        if "developer" not in [e.get("name") for e in recipe.get("extensions") or []]:
            without.append(path.name)
    assert not without, f"recipes with no tools: {without}"


def test_a_recipe_carries_activity_hints(tmp_path, monkeypatch):
    """goose surfaces these when a recipe loads, so someone who did not write it can see
    what it does and what arguments it takes."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "demo", "--profile", "full", "--ai", "goose", "--profile", "full", "--no-git"])

    recipe = yaml.safe_load((tmp_path / ".goose" / "recipes" / "dk-specify.yaml").read_text())
    activities = recipe.get("activities") or []
    assert any(a.startswith("message:") for a in activities)
    assert not any(a.startswith("/dk.") for a in activities)


def test_activities_are_quoted_strings_not_bare_scalars(tmp_path, monkeypatch):
    """Regression: activities[1] was emitted as a bare scalar `- /dk-specify {{ arguments }}`
    (space + Jinja), which goose 1.47's recipe validator parses as an inline map and rejects
    with `activities[1]: invalid type: map, expected a string` — failing every `dkify auto`
    goose phase at load, before the model runs. The recipe must carry ACTIVITY hints as quoted
    strings that round-trip exactly, and goose must accept the recipe."""
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)
    runner.invoke(app, ["init", "demo", "--profile", "full", "--ai", "goose", "--profile", "full", "--no-git"])

    recipe_path = tmp_path / ".goose" / "recipes" / "dk-specify.yaml"
    raw = recipe_path.read_text()
    recipe = yaml.safe_load(raw)
    activities = recipe.get("activities") or []
    assert len(activities) == 2, activities

    # The scalar must be present as a real string, not a dict/map (goose's parse failure).
    for a in activities:
        assert isinstance(a, str), f"activity is not a string: {a!r}"

    # It must round-trip exactly — no quoting was lost.
    escaped_arguments = _escaped_parameter("arguments")
    assert activities[1].startswith("Execute the supplied instructions with arguments: {% for c in arguments %}"), activities
    assert "message:" in activities[0], activities

    # And the rendered file must quote the second activity, so it is not a bare scalar.
    # (An unquoted `- /dk-specify {{ arguments }}` is what the validator mis-reads.)
    assert '- "Execute the supplied instructions with arguments: ' + escaped_arguments + '"' in raw, raw


@pytest.mark.parametrize('arguments', [
    'line one\nline two',
    'quoted "double" and \'single\'; slash \\ end',
    'title: value\n- sequence\n  nested: yes\n',
    '{{ dangerous_template }} {% if unknown %}literal{% endif %}',
    'tabs\tand\rcarriage\r\nreturns\n\n',
    '\u0085unicode\u2028line\u2029paragraph',
    '',
])
def test_actual_goose_render_preserves_arguments(tmp_path, arguments):
    """Use Goose's own render boundary; a YAML-only test cannot expose #108. [NOLOG]"""
    binary = os.environ.get('DKIFY_GOOSE_RENDER_BINARY')
    if not binary:
        if os.environ.get('DKIFY_REQUIRE_GOOSE_RENDER') == '1':
            pytest.fail('Required Goose render binary is missing')
        pytest.skip('Set DKIFY_GOOSE_RENDER_BINARY to Goose >=1.50.0')
    recipe = tmp_path / 'recipe.yaml'
    recipe.write_text(GooseIntegration().render_command('dk-specify', 'Rendering test', '$ARGUMENTS\n'))
    result = subprocess.run([binary, 'run', '--recipe', str(recipe), '--params', 'arguments=' + arguments,
                             '--render-recipe'], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    rendered = yaml.safe_load(result.stdout)
    assert rendered['prompt'] == arguments
    assert rendered['activities'][1] == 'Execute the supplied instructions with arguments: ' + arguments
    assert rendered['instructions'].startswith(arguments + '\n')


def test_dynamic_review_body_builds_per_run_recipe_without_static_command(tmp_path):
    from dkify.runtime.invoke import build as build_invocation
    context = 'Review T001\nDiff: {{ literal }}\nKeep "$ARGUMENTS" literal\n'
    schema = {'type': 'object', 'required': ['approved'], 'properties': {'approved': {'type': 'boolean'}}}
    spec, argv, _ = build_invocation('goose', 'dk.review', project_root=tmp_path,
                                     body=context, result_schema=schema)
    assert spec.body_override
    recipe = Path(argv.argv[argv.argv.index('--recipe') + 1])
    assert recipe.parent == spec.result_path.parent.resolve()
    assert not recipe.exists()  # build/dry-run never writes an invocation artifact
    assert str(recipe) in argv.prewrite
    assert not (tmp_path / '.goose/recipes/dk.review.yaml').exists()
    loaded = yaml.safe_load(argv.prewrite[str(recipe)])
    assert loaded['extensions'][0]['name'] == 'developer'
    assert context in loaded['instructions']
    assert 'approved' in loaded['instructions']
    assert str(spec.result_path) in loaded['instructions']


@pytest.mark.parametrize("arguments", ["", 'context:\n"quoted" {{ literal }}'])
def test_actual_goose_dynamic_review_render_preserves_context_and_schema(tmp_path, arguments):
    from dkify.runtime.invoke import build as build_invocation
    binary = os.environ.get('DKIFY_GOOSE_RENDER_BINARY')
    if not binary:
        if os.environ.get('DKIFY_REQUIRE_GOOSE_RENDER') == '1':
            pytest.fail('Required Goose render binary is missing')
        pytest.skip('Set DKIFY_GOOSE_RENDER_BINARY to Goose >=1.50.0')
    body = '---\nTask: T001\n"quotes"\ttab\r\n{{ unknown }} {% invalid %}\n$ARGUMENTS\n'
    schema = {'type': 'object', 'required': ['approved']}
    spec, argv, _ = build_invocation('goose', 'dk.review', project_root=tmp_path,
                                     body=body, result_schema=schema, arguments=arguments)
    for name, content in argv.prewrite.items():
        path = Path(name); path.parent.mkdir(parents=True, exist_ok=True); path.write_text(content)
    result = subprocess.run([binary, *argv.argv[1:], '--render-recipe'], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    rendered = yaml.safe_load(result.stdout)
    expected_body = body.replace("$ARGUMENTS", arguments) if arguments else body
    assert rendered['instructions'].startswith(expected_body)
    if not arguments:
        assert "$ARGUMENTS" in rendered['instructions']
    assert 'approved' in rendered['instructions']
    assert str(spec.result_path) in rendered['instructions']
    assert rendered['prompt'] == (spec.arguments or 'Execute the supplied instructions and write the required result file.')
    assert rendered['extensions'][0]['name'] == 'developer'


def test_canonical_goose_invocation_uses_selected_body_over_stale_recipe(tmp_path):
    from dkify.runtime.invoke import build as build_invocation
    canonical = tmp_path / '.dk/commands/dk-plan.md'
    canonical.parent.mkdir(parents=True)
    canonical.write_text('Canonical body')
    recipe = tmp_path / '.goose/recipes/dk-plan.yaml'
    recipe.parent.mkdir(parents=True)
    recipe.write_text('custom recipe extension configuration')
    spec, argv, _ = build_invocation('goose', 'dk-plan', project_root=tmp_path)
    assert spec.body_override
    selected_recipe = argv.argv[argv.argv.index('--recipe') + 1]
    assert selected_recipe != str(recipe)
    assert 'Canonical body' in argv.prewrite[selected_recipe]
    assert recipe.read_text() == 'custom recipe extension configuration'


@pytest.mark.parametrize("canonical", [False, True])
def test_actual_goose_dynamic_empty_arguments_reach_headless_provider(tmp_path, canonical, monkeypatch):
    """Rendering alone accepts empty prompts; exercise real headless startup. [NOLOG]"""
    import json
    import signal
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from dkify.runtime.invoke import build as build_invocation
    binary = os.environ.get('DKIFY_GOOSE_RENDER_BINARY')
    if not binary:
        if os.environ.get('DKIFY_REQUIRE_GOOSE_RENDER') == '1':
            pytest.fail('Required Goose render binary is missing')
        pytest.skip('Set DKIFY_GOOSE_RENDER_BINARY to Goose >=1.50.0')
    monkeypatch.setenv("GOOSE_PROVIDER", "openai")
    monkeypatch.setenv("GOOSE_MODEL", "synthetic-startup-model")
    seen = threading.Event()
    bodies = []
    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_POST(self):
            bodies.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            seen.set()
            self.send_response(400); self.send_header('Content-Type', 'application/json'); self.end_headers()
            self.wfile.write(b'{"error":{"message":"Controlled startup receiver","type":"invalid_request_error"}}')
    server = ThreadingHTTPServer(('127.0.0.1', 0), Provider)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    if canonical:
        command = tmp_path / '.dk/commands/dk-specify.md'
        command.parent.mkdir(parents=True)
        command.write_text('Specify unique-task-context.')
        recipe = tmp_path / '.goose/recipes/dk-specify.yaml'
        recipe.parent.mkdir(parents=True)
        recipe.write_text(GooseIntegration().render_command(
            'dk-specify', 'Specify', 'Specify unique-task-context.'))
        spec, argv, _ = build_invocation('goose', 'dk-specify', project_root=tmp_path)
    else:
        spec, argv, _ = build_invocation('goose', 'dk.review', project_root=tmp_path,
                                       body='Review unique-task-context and report a verdict.', arguments='')
    for name, content in argv.prewrite.items():
        path = Path(name); path.parent.mkdir(parents=True, exist_ok=True); path.write_text(content)
    home = tmp_path / 'home'; home.mkdir()
    env = {'HOME': str(home), 'PATH': '/usr/bin:/bin', 'GOOSE_PROVIDER': 'openai',
           'GOOSE_MODEL': 'synthetic-startup-model', 'OPENAI_API_KEY': 'synthetic-local-only',
           'OPENAI_HOST': f'http://127.0.0.1:{server.server_port}', 'GOOSE_MODE': 'auto',
           'HTTP_PROXY': 'http://127.0.0.1:1', 'HTTPS_PROXY': 'http://127.0.0.1:1',
           'NO_PROXY': '127.0.0.1', 'DISABLE_AUTOUPDATER': '1'}
    process = subprocess.Popen([binary, *argv.argv[1:]], cwd=tmp_path, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        reached = seen.wait(timeout=20)
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
        stdout, stderr = process.communicate(timeout=10)
        assert reached, stdout + stderr
        assert 'unique-task-context' in json.dumps(bodies)
        assert str(spec.result_path) in json.dumps(bodies)
        if not canonical:
            assert spec.run_id in json.dumps(bodies)
        assert 'no text provided for prompt' not in stderr
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL); process.wait(timeout=5)
        server.shutdown(); server.server_close(); thread.join(timeout=5)


# ---------- escape_body_braces: app bodies reach the agent byte-exact (spec 015 FR-011) ----------


def _instructions(rendered: str) -> str:
    return yaml.safe_load(rendered)["instructions"]


def test_default_path_renders_of_every_core_command_are_unchanged():
    """The keyword is opt-in: every core recipe still hashes to its init golden."""
    import hashlib
    import json

    from dkify.commands import load_catalog, strip_frontmatter
    from dkify.scaffold.init import _find_templates_dir

    templates = _find_templates_dir()
    golden = json.loads((Path(__file__).parent / "golden/init/full-three-off.json").read_text())
    specs = load_catalog(templates)
    assert specs
    g = GooseIntegration()
    for spec in specs:
        body = strip_frontmatter((templates / "commands" / f"{spec.name}.md").read_text())[1]
        default = g.render_installed_command(spec.name, spec.summary, body)
        assert g.render_command(spec.name, spec.summary, body, escape_body_braces=False) == \
            g.render_command(spec.name, spec.summary, body)
        assert hashlib.sha256(default.encode()).hexdigest() == \
            golden["entries"][f".goose/recipes/{spec.name}.yaml"], spec.name


def test_escape_body_braces_keeps_the_body_byte_exact_and_arguments_live():
    g = GooseIntegration()
    body = ("Load {{ table }} then {% if body_flag %}maybe{% endif %} and {% raw %}r{% endraw %}."
            "\nArgs: $ARGUMENTS\n")
    rendered = g.render_command("dataset-onboard", "Onboard", body, escape_body_braces=True)
    # Nothing of the body's own is left for goose's template pass to evaluate.
    for live in ("{{ table }}", "{% if body_flag", "{% raw", "{% endraw"):
        assert live not in rendered
    # Reference decodings of the two things dkify adds: the parameter and the report block.
    ref = _instructions(g.render_command("c", "d", "A$ARGUMENTSB"))
    report = _instructions(g.render_command("c", "d", "A"))[1:]
    parameter = ref[1:ref.index("B" + report)]
    assert "arguments" in parameter
    expected = body.rstrip().replace("$ARGUMENTS", parameter) + report
    assert _instructions(rendered) == expected
    recipe = yaml.safe_load(rendered)
    assert [p["key"] for p in recipe["parameters"]] == ["arguments", "dk_result_path"]


def test_the_default_path_leaves_body_braces_live():
    """What the keyword protects against: without it the body's Jinja stays live."""
    rendered = GooseIntegration().render_command("x", "d", "Load {{ x }}.")
    assert "{{ x }}" in rendered
