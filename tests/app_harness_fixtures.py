"""Build app harness inputs for the 015 tests. [NOHRN]

Every 015 test builds its `harness/<name>/` tree through `make_harness`, so a change to
the declaration shape lands in one place. The helper writes only under `root/harness/`
(and, for a symlink escape, the target the test names), which is exactly the tree dkify
itself must never write.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import yaml

CLI_CONTRACT = "dk.app-harness-cli.v1"
#: A range the running dkify satisfies, pre-release included (a specifier that names a
#: pre-release admits pre-releases, so `3.0.0rc2` passes).
DEFAULT_REQUIRES = ">=3.0.0rc1,<4"
#: Pass as a value in `extra` (or in a skill's `entry`/`frontmatter`) to delete that key.
DELETE = object()


def _merge(base: dict, extra: dict | None) -> dict:
    out = dict(base)
    for key, value in (extra or {}).items():
        if value is DELETE:
            out.pop(key, None)
        else:
            out[key] = value
    return out


def skill_md(description: str | None, body: str, frontmatter: dict | None = None) -> str:
    """A SKILL.md: frontmatter (with `description` unless None) then the body."""
    front = {} if description is None else {"description": description}
    front = _merge(front, frontmatter)
    if not front:
        return body
    return "---\n" + yaml.safe_dump(front, sort_keys=False) + "---\n" + body


def make_harness(
    root: Path,
    name: str,
    skills: dict[str, Any] | None = None,
    cli: list[str] | dict | None = None,
    rules: str | None = None,
    extra: dict | None = None,
) -> Path:
    """Write `root/harness/<name>/harness.yaml` and its skills; return the harness dir.

    `skills` maps verb -> body text, or verb -> a dict with any of:

    - `body` (str): the text after the frontmatter;
    - `description` (str | None): the frontmatter description; None omits the key;
    - `frontmatter` (dict): extra frontmatter keys;
    - `siblings` (dict[str, str]): files written next to SKILL.md;
    - `source` (str): the `source` written into harness.yaml (the file is still written
      at `skills/<verb>/SKILL.md` unless `write` is False);
    - `write` (bool): write the SKILL.md at all (default True);
    - `symlink_to` (Path): make SKILL.md a symlink to this path (a symlink escape when
      it lies outside the harness);
    - `entry` (dict): extra keys on the harness.yaml skill entry (e.g. `lane`).

    `cli` is an argv list (wrapped with the v1 contract) or a full `cli` mapping.
    `rules` is the content of `RULES.md`, declared as `rules: RULES.md`.
    `extra` is merged into the top level last; a `DELETE` value removes a key.
    """
    hdir = Path(root) / "harness" / name
    hdir.mkdir(parents=True, exist_ok=True)
    if skills is None:
        skills = {"onboard": "Onboard a dataset.\n"}

    entries = []
    for verb, spec in skills.items():
        spec = {"body": spec} if isinstance(spec, str) else dict(spec)
        source = spec.get("source", f"skills/{verb}/SKILL.md")
        entries.append(_merge({"verb": verb, "source": source}, spec.get("entry")))
        if not spec.get("write", True):
            continue
        path = hdir / "skills" / verb / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        if "symlink_to" in spec:
            path.symlink_to(spec["symlink_to"])
        else:
            description = spec.get("description", f"The {verb} command.")
            path.write_text(skill_md(description, spec.get("body", f"Run {verb}.\n"),
                                     spec.get("frontmatter")))
        for sibling, content in (spec.get("siblings") or {}).items():
            (path.parent / sibling).write_text(content)

    doc: dict[str, Any] = {
        "name": name,
        "version": "0.1.0",
        "requires": {"dkify": DEFAULT_REQUIRES},
        "skills": entries,
    }
    if cli is not None:
        doc["cli"] = cli if isinstance(cli, dict) else {"command": list(cli), "contract": CLI_CONTRACT}
    if rules is not None:
        (hdir / "RULES.md").write_text(rules)
        doc["rules"] = "RULES.md"
    doc = _merge(doc, extra)
    (hdir / "harness.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
    return hdir


def fake_cli(
    directory: Path,
    *,
    commands: list[dict] | None = None,
    contract: str = CLI_CONTRACT,
    stdout: str | None = None,
    stderr: str = "",
    exit_code: int = 0,
    sleep: float = 0,
    name: str = "fake_cli.py",
) -> list[str]:
    """Write a fake harness CLI and return the argv that runs it with `sys.executable`.

    On `--describe --json` it prints `{"contract", "commands"}` (or `stdout` verbatim),
    writes `stderr`, optionally sleeps, and exits with `exit_code`.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    document = stdout if stdout is not None else json.dumps(
        {"contract": contract, "commands": commands if commands is not None else []})
    script = directory / name
    script.write_text(
        "import sys, time\n"
        f"time.sleep({sleep!r})\n"
        f"sys.stdout.write({document!r})\n"
        f"sys.stderr.write({stderr!r})\n"
        f"sys.exit({exit_code!r})\n"
    )
    return [sys.executable, str(script)]
