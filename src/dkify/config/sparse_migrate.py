"""Conservative, explicit migration of project configuration. [NOLOG]

Only independently shipped bytes may delegate values to lower layers. Edited
files retain their choices, including omissions, using replacement semantics.
"""

from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path

import yaml

from dkify.config import layered
from dkify.config.yaml_write import render_yaml

NAMES = ("models", "prices", "gates")


def safe_path(root: Path, path: Path) -> bool:
    """No component may redirect a migration outside the project-owned tree."""
    try:
        relative = path.absolute().relative_to(root.absolute())
    except ValueError:
        return False
    if ".." in relative.parts:
        return False
    here = root
    for part in relative.parts:
        here /= part
        if here.is_symlink():
            return False
    return path.is_file()


def seed(name: str) -> str:
    return render_yaml(
        {"_dk": dict(layered.shared().MARKER)},
        f"# Overrides on dkify's packaged {name}; see docs.\n",
    )


def convert(name: str, path: Path, original: str, *, pristine: bool) -> str:
    raw = yaml.safe_load(original)
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("document is not a mapping")  # noqa: TRY004 - migration refusal
    if "_dk" in raw:
        layered.shared().mode(raw)  # Refuse unsupported metadata, never restamp it.
        return original
    marker = dict(layered.shared().MARKER)
    replacement = {**raw, "_dk": dict(marker, inherit="none")}
    candidate = replacement
    try:
        lower, _ = layered.inputs(name, path, {"_dk": marker}, dict(os.environ))
    except layered.ConfigError:
        # A replacement does not consume lower layers. Do not make previously
        # irrelevant invalid machine state a prerequisite to preserving a file.
        lower = None
    if pristine and lower is not None:
        delta = (
            layered.shared().gate_difference(raw, lower)
            if name == "gates"
            else layered.shared().difference(raw, lower)
        )
        proposed = {"_dk": marker, **delta}
        if layered.inputs(name, path, proposed, dict(os.environ))[0] == raw:
            candidate = proposed
    elif (
        lower is not None
        and name == "gates"
        and isinstance(raw.get("gates"), list)
        and raw["gates"]
    ):
        # Keep every explicit field; tombstones express known deletions. Only use
        # this form for actual deletions, otherwise preserve future omission intent.
        present = {row["name"] for row in raw["gates"]}
        deleted = [
            {"name": row["name"], "enabled": False}
            for row in lower.get("gates", [])
            if row["name"] not in present
        ]
        if deleted:
            proposed = {**raw, "_dk": marker, "gates": [*raw["gates"], *deleted]}
            if "reviewer" not in raw:
                proposed["reviewer"] = None
            merged, _ = layered.inputs(name, path, proposed, dict(os.environ))
            expected = dict(raw)
            if "reviewer" not in raw and merged.get("reviewer") is None:
                merged.pop("reviewer", None)
            if merged == expected:
                candidate = proposed
    # Replacement is a lossless payload: new readers strip only metadata.
    with contextlib.redirect_stderr(io.StringIO()) as warnings:
        rendered = render_yaml(candidate, original)
    if warnings.getvalue():
        raise ValueError("comment-preserving YAML rendering refused; original retained")
    if yaml.safe_load(rendered) != candidate:
        raise ValueError("rendered migration differs from projected configuration")
    return rendered


def removed_comments(before: str, after: str) -> int:
    """Count actual removed YAML comment lines, not '#' in scalar values."""
    from collections import Counter

    from ruamel.yaml import YAML
    from ruamel.yaml.tokens import CommentToken

    def comments(text):
        found = Counter()

        def visit(value):
            if isinstance(value, CommentToken):
                found.update(
                    line.strip() for line in value.value.splitlines() if line.strip()
                )
            elif isinstance(value, (list, tuple)):
                for item in value:
                    visit(item)

        for token in YAML().scan(text):
            visit(getattr(token, "comment", None))
        return found

    return sum((comments(before) - comments(after)).values())


def publish(path: Path, text: str) -> None:
    """Publish validated YAML as one replacement, retaining the owner's file mode."""
    import stat
    import tempfile

    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".dk-migrate-",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            os.fchmod(stream.fileno(), stat.S_IMODE(path.stat().st_mode))
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def counts(before: str, after: str) -> tuple[int, int, str]:
    """Describe projected YAML, without treating metadata as an override."""
    original = yaml.safe_load(before) or {}
    converted = yaml.safe_load(after)
    payload = {k: v for k, v in converted.items() if k != "_dk"}

    def keys(value):
        return sum(1 for _ in layered.shared().fields(value)) if value else 0

    return keys(original), keys(payload), converted["_dk"]["inherit"]
