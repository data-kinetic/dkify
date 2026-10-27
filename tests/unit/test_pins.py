"""#901, feature 849 T001: a project's dkify pin, read in one place (FR-001, FR-002)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dkify import pins

SHA_A, SHA_B, SHA_C = "a" * 40, "b" * 40, "c" * 40


def repo(tmp_path: Path, *, config: str = "", pin_file: str | None = None, tools: object = None) -> Path:
    (tmp_path / ".dk").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".dk/config.toml").write_text('agents = ["claude"]\n' + config)
    if pin_file is not None or tools is not None:
        (tmp_path / ".github").mkdir(exist_ok=True)
    if pin_file is not None:
        (tmp_path / ".github/dkify.pin").write_text(pin_file)
    if tools is not None:
        (tmp_path / ".github/dkify-tools.json").write_text(json.dumps(tools))
    return tmp_path


def test_no_pin_follows_the_machine_install(tmp_path):
    assert pins.resolve(repo(tmp_path)) is None
    assert pins.resolve(repo(tmp_path, config='[dkify]\npin = ""\n')) is None  # the packaged default


@pytest.mark.parametrize("value", [SHA_A, "v3.10.0"])
def test_the_config_key_pins_a_commit_or_a_tag(tmp_path, value):
    pin = pins.resolve(repo(tmp_path, config=f'[dkify]\npin = "{value}"\n'))
    assert pin == pins.Pin(value, ".dk/config.toml")
    assert pin.commit == (value if value == SHA_A else None)


@pytest.mark.parametrize("text", [SHA_B + "\n", f"data-kinetic/dkify {SHA_B}\n", f"# the CI pin\n{SHA_B}  # 3.10.0\n"])
def test_the_ci_pin_file_forms_seen_in_registered_repos(tmp_path, text):
    """midnight writes a bare commit; doctor's own test the `data-kinetic/dkify <sha>` form."""
    assert pins.resolve(repo(tmp_path, pin_file=text)) == pins.Pin(SHA_B, ".github/dkify.pin")


def test_dkify_tools_json_as_dk_os_writes_it(tmp_path):
    tools = {"$comment": ["dev tooling"], "dkify": {"repo": "data-kinetic/dkify", "sha": SHA_C, "version": "3.10.0"}}
    assert pins.resolve(repo(tmp_path, tools=tools)) == pins.Pin(SHA_C, ".github/dkify-tools.json")
    assert pins.resolve(repo(tmp_path / "other", tools={"node": {"repo": "acme/tool", "sha": SHA_C}})) is None


def test_the_sources_are_read_in_order(tmp_path):
    tools = {"dkify": {"repo": "data-kinetic/dkify", "sha": SHA_C}}
    root = repo(tmp_path, config=f'[dkify]\npin = "{SHA_A}"\n', pin_file=SHA_B, tools=tools)
    assert pins.resolve(root).source == ".dk/config.toml"
    assert [p.source for p in pins.declared(root)] == [".dk/config.toml", ".github/dkify.pin", ".github/dkify-tools.json"]
    (root / ".dk/config.toml").write_text('agents = ["claude"]\n')
    assert pins.resolve(root) == pins.Pin(SHA_B, ".github/dkify.pin")
    (root / ".github/dkify.pin").unlink()
    assert pins.resolve(root) == pins.Pin(SHA_C, ".github/dkify-tools.json")


@pytest.mark.parametrize("value", ["main", "release/3.0", "a" * 12, "v3.10", "3.10.0"])
def test_a_branch_or_a_short_value_is_refused_naming_its_file(tmp_path, value):
    with pytest.raises(pins.PinError, match=r"\.dk/config\.toml: dkify pin .* (a branch is refused)"):
        pins.resolve(repo(tmp_path, config=f'[dkify]\npin = "{value}"\n'))
    with pytest.raises(pins.PinError, match=r"\.github/dkify\.pin"):
        pins.resolve(repo(tmp_path / "f", pin_file=value))


def test_a_non_string_pin_is_refused(tmp_path):
    with pytest.raises(pins.PinError):
        pins.resolve(repo(tmp_path, config="[dkify]\npin = 3\n"))


def test_an_unreadable_config_pins_nothing_and_an_empty_pin_file_neither(tmp_path):
    root = repo(tmp_path, pin_file="")
    (root / ".dk/config.toml").write_text("[dkify\npin = ")
    assert pins.resolve(root) is None


def test_declared_skips_an_unusable_source(tmp_path):
    root = repo(tmp_path, config='[dkify]\npin = "main"\n', pin_file=SHA_B)
    assert pins.declared(root) == [pins.Pin(SHA_B, ".github/dkify.pin")]


def test_a_worktree_resolves_from_its_own_checkout(tmp_path):
    """A swarm lane or isolated worktree carries the committed .dk/config.toml and .github/: its own files decide."""
    main = repo(tmp_path / "main", config=f'[dkify]\npin = "{SHA_A}"\n')
    lane = repo(main / ".dk/runs/r1/worktrees/T001", config=f'[dkify]\npin = "{SHA_A}"\n')
    assert pins.resolve(lane) == pins.resolve(main) == pins.Pin(SHA_A, ".dk/config.toml")
