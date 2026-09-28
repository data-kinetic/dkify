"""User feedback: selection, safe observability and previews. [NOLOG]"""
import json
from pathlib import Path
import pytest
import yaml
from typer.testing import CliRunner
from dkify.cli import app
from dkify.agents.goose import GooseIntegration, goose_config_path
from dkify.runtime.invoke import build

@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for key in ("GOOSE_PROVIDER", "GOOSE_MODEL", "GOOSE_CONFIG_DIR", "XDG_CONFIG_HOME", "GOOSE_PATH_ROOT"):
        monkeypatch.delenv(key, raising=False)
    path = tmp_path / ".dk/commands/dk-clarify.md"
    path.parent.mkdir(parents=True)
    path.write_text("Clarify.")
    return tmp_path

def test_active_goose_config_inherited_and_attributed(project):
    # Ask the source where it will look, so the fixture lands where the resolver reads
    # on every platform. Which location wins on macOS is pinned by the #248 tests below.
    path = goose_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    config = "active_provider: openrouter\nproviders:\n  openrouter:\n    model: openai/gpt-5.6-luna\n    api_key: private-marker\n"
    path.write_text(config)
    _, argv, run = build("goose", "dk-clarify", project_root=project)
    assert argv.argv[argv.argv.index("--provider") + 1] == "openrouter"
    assert argv.argv[argv.argv.index("--model") + 1] == "openai/gpt-5.6-luna"
    assert run.model_id == "openai/gpt-5.6-luna"
    assert "private-marker" not in repr(argv)
    assert path.read_text() == config
    assert not (project / ".dk/runs").exists()

def test_environment_overrides_global_and_project_overrides_environment(project, monkeypatch):
    monkeypatch.setenv("GOOSE_PROVIDER", "openrouter")
    monkeypatch.setenv("GOOSE_MODEL", "openai/gpt-5.6-luna")
    _, argv, _ = build("goose", "dk-clarify", project_root=project)
    assert argv.metadata["source"] == "environment"
    (project / ".dk/config.yaml").write_text("goose:\n  provider: openai\n  model: explicit-project-model\n")
    _, argv, _ = build("goose", "dk-clarify", project_root=project)
    assert argv.metadata["model"] == "explicit-project-model"
    assert argv.metadata["source"] == "project"

def test_explicit_alias_preserved_no_credential_copy(project, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-anthropic")
    (project / ".dk/models.yaml").write_text("models:\n  selected:\n    goose:\n      provider: openrouter\n      model: openai/gpt-5.6-luna\n")
    _, argv, run = build("goose", "dk-clarify", project_root=project, model="selected")
    assert run.model_id == "openai/gpt-5.6-luna"
    assert len(argv.prewrite) == 1
    assert "Clarify." in next(iter(argv.prewrite.values()))
    assert "secret-anthropic" not in repr(argv)

def test_plan_never_allocates_run_or_store(project, monkeypatch):
    monkeypatch.chdir(project)
    before = sorted(str(p.relative_to(project)) for p in project.rglob("*"))
    output = CliRunner().invoke(app, ["agents", "plan", "goose", "dk-clarify"])
    assert output.exit_code == 0, output.output
    assert "Preview only" in output.output
    assert sorted(str(p.relative_to(project)) for p in project.rglob("*")) == before

def test_recipe_activities_cannot_reinvoke_slash():
    recipe = yaml.safe_load(GooseIntegration().render_command("dk-auto", "Auto", "Run pipeline."))
    assert not any(a.startswith("/dk.") for a in recipe["activities"])
    assert "first tool call must invoke" in recipe["instructions"]

def test_json_usage_no_raw_content_retained():
    envelope = GooseIntegration().parse_envelope("arguments: {not-json}\n" + json.dumps({"messages": [{"role": "assistant", "content": "secret"}], "metadata": {"input_tokens": 12, "output_tokens": 7, "cost_usd": 0.01}}), "", 0)
    assert envelope.turns == 1
    assert envelope.prompt_tokens == 12
    assert envelope.completion_tokens == 7
    assert "secret" not in repr(envelope)

def test_unconfigured_execution_refuses_without_creating_run(project):
    from dkify.runtime.invoke import run_headless
    from dkify.agents.runtime import UnsupportedInvocation
    with pytest.raises(UnsupportedInvocation, match="provider/model could not be resolved"):
        run_headless("goose", "dk-clarify", project_root=project)
    assert not (project / ".dk/runs").exists()

def test_structured_config_wins_legacy_and_path_root(project, monkeypatch):
    root = project / "isolated"
    path = root / "config/config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("GOOSE_PROVIDER: obsolete\nGOOSE_MODEL: gpt-4o\nactive_provider: openrouter\nproviders:\n  openrouter:\n    model: openai/gpt-5.6-luna\n")
    monkeypatch.setenv("GOOSE_PATH_ROOT", str(root))
    _, argv, _ = build("goose", "dk-clarify", project_root=project)
    assert argv.metadata["provider"] == "openrouter"
    assert argv.metadata["model"] == "openai/gpt-5.6-luna"

def test_provider_override_cannot_borrow_legacy_other_model(project, monkeypatch):
    path = project / "home/.config/goose/config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("GOOSE_PROVIDER: anthropic\nGOOSE_MODEL: claude-selected\n")
    monkeypatch.setenv("GOOSE_PROVIDER", "openrouter")
    _, argv, _ = build("goose", "dk-clarify", project_root=project)
    assert argv.metadata["source"] == "goose-unresolved"

@pytest.mark.parametrize("text", ["[bad]", "goose: [bad]", "goose: {model: only-model}", "goose: ["])
def test_invalid_project_selection_actionable(project, text):
    from dkify.agents.runtime import UnsupportedInvocation
    (project / ".dk/config.yaml").write_text(text)
    with pytest.raises((UnsupportedInvocation, ValueError)):
        build("goose", "dk-clarify", project_root=project)

def test_real_goose_json_usage_and_native_name(project, monkeypatch):
    """Pinned binary + controlled completion proves envelope handling. [NOLOG]"""
    import os
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    binary = os.environ.get("DKIFY_GOOSE_RENDER_BINARY")
    if not binary:
        if os.environ.get("DKIFY_REQUIRE_GOOSE_RENDER") == "1":
            pytest.fail("Required Goose render binary is missing")
        pytest.skip("Pinned Goose binary not configured")
    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            response = {"id": "synthetic", "object": "chat.completion", "created": 0,
                        "model": "synthetic-model", "choices": [{"index": 0, "message": {"role": "assistant", "content": "Controlled completion."}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}}
            self.send_response(200)
            if data.get("stream"):
                self.send_header("Content-Type", "text/event-stream"); self.end_headers()
                response["object"] = "chat.completion.chunk"
                response["choices"][0]["delta"] = response["choices"][0].pop("message")
                self.wfile.write(("data: " + json.dumps(response) + "\n\ndata: [DONE]\n\n").encode())
            else:
                self.send_header("Content-Type", "application/json"); self.end_headers()
                self.wfile.write(json.dumps(response).encode())
    server = ThreadingHTTPServer(('127.0.0.1', 0), Provider)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    monkeypatch.setenv("GOOSE_PROVIDER", "openai")
    monkeypatch.setenv("GOOSE_MODEL", "synthetic-model")
    _, argv, run = build("goose", "dk-clarify", project_root=project)
    # The binary is run directly here, so do what the launcher does first: write the
    # per-run recipe that carries the wheel-resolved body (runtime/invoke.py).
    for path, content in argv.prewrite.items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(content)
    # A stale project recipe must not be what runs.
    recipe = project / '.goose/recipes/dk-clarify.yaml'
    recipe.parent.mkdir(parents=True)
    recipe.write_text('version: 1.0.0\ntitle: controlled\ndescription: controlled\nparameters:\n- key: arguments\n  input_type: string\n  description: input\n  requirement: optional\n  default: ""\n- key: dk_result_path\n  input_type: string\n  description: input\n  requirement: optional\n  default: ""\ninstructions: "Say controlled completion. {{ dk_result_path }}"\nprompt: "Say controlled completion. {{ arguments }}"\nextensions: []\n')
    env = {"HOME": str(project / "home"), "GOOSE_PATH_ROOT": str(project / "goose-native"), "PATH": "/usr/bin:/bin", "OPENAI_API_KEY": "synthetic",
           "OPENAI_HOST": f"http://127.0.0.1:{server.server_port}", "GOOSE_MODE": "auto",
           "HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1", "NO_PROXY": "127.0.0.1", "DISABLE_AUTOUPDATER": "1"}
    try:
        proc = subprocess.run([binary, *argv.argv[1:]], cwd=project, env=env, capture_output=True, text=True, timeout=30)
        assert proc.returncode == 0, proc.stderr
        envelope = GooseIntegration().parse_envelope(proc.stdout, proc.stderr, proc.returncode)
        assert envelope.turns >= 1, proc.stdout
        assert envelope.prompt_tokens == 10
        assert envelope.completion_tokens == 4
        assert run.result['agent_runtime']['session_name'] in argv.argv
        import sqlite3
        db = project / 'goose-native/data/sessions/sessions.db'
        with sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True) as connection:
            rows = connection.execute('SELECT id, name FROM sessions WHERE name = ?', (run.result['agent_runtime']['session_name'],)).fetchall()
        assert len(rows) == 1 and rows[0][0], 'Native pointer does not identify exactly one session' 
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)


GOOSE_CONFIG = "active_provider: openrouter\nproviders:\n  openrouter:\n    model: openai/gpt-5.6-luna\n"


def _write(path, text=GOOSE_CONFIG):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_macos_reads_the_xdg_config_goose_actually_writes(project, monkeypatch):
    """#248. goose 1.x on macOS keeps its config at ~/.config/goose/config.yaml. dkify
    looked only in ~/Library/Application Support/Block/goose, found nothing, and every
    headless goose run failed "provider/model could not be resolved" while `goose run`
    worked on the same machine."""
    monkeypatch.setattr("sys.platform", "darwin")
    xdg = _write(project / "home/.config/goose/config.yaml")

    assert goose_config_path() == xdg
    _, argv, _ = build("goose", "dk-clarify", project_root=project)
    assert argv.metadata["source"] == "goose-config"
    assert argv.metadata["model"] == "openai/gpt-5.6-luna"


def test_macos_still_reads_the_library_config_when_it_is_the_only_one(project, monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    legacy = _write(project / "home/Library/Application Support/Block/goose/config.yaml")

    assert goose_config_path() == legacy
    _, argv, _ = build("goose", "dk-clarify", project_root=project)
    assert argv.metadata["model"] == "openai/gpt-5.6-luna"


def test_macos_prefers_xdg_when_both_configs_exist(project, monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    xdg = _write(project / "home/.config/goose/config.yaml")
    _write(project / "home/Library/Application Support/Block/goose/config.yaml",
           GOOSE_CONFIG.replace("gpt-5.6-luna", "stale-model"))

    assert goose_config_path() == xdg


def test_xdg_config_home_is_honoured_on_macos(project, monkeypatch):
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(project / "xdg"))
    custom = _write(project / "xdg/goose/config.yaml")

    assert goose_config_path() == custom
