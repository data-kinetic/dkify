"""Write a YAML config file back without deleting what a person wrote in it (#242).

PyYAML's data model has no comments, so `yaml.dump(yaml.safe_load(text))` drops
every one of them. `dkify init` writes 53 comment lines into `.dk/gates.yaml`,
including the TypeScript and Go gate examples, and `dkify config set` used to
delete all of them to change one boolean.

WRITES ONLY. Every reader stays on PyYAML (`resolve._parse`, `read_config`);
`ruamel.yaml` is used here and nowhere else, so the two libraries never disagree
about what a file *means* — only about how it is laid out.

HOW A WRITE WORKS. The caller hands over the new document as a plain dict and the
file's current text:

1. Parse the current text with PyYAML (`old`), the same reading every consumer
   gets, and with ruamel round-trip (`doc`), which keeps comments and layout.
2. Copy into `doc` only the keys whose value differs between `old` and the new
   dict. Untouched keys keep their original scalar, quoting and comments.
3. Dump `doc` with the indentation that best reproduces the original file, then
   splice: every line ruamel did not change comes from the ORIGINAL text, byte
   for byte, so alignment ruamel cannot reproduce (`docs:    {max_tier: cheap}`)
   survives too.
4. Refuse any candidate text that PyYAML does not read back as exactly the new
   dict. If none qualifies, fall back to today's plain dump — correct values,
   no comments — rather than write a file that means something else.
"""

from __future__ import annotations

import difflib
import io
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from ruamel.yaml import YAML

#: (mapping, sequence, offset) layouts tried against the original file. The first
#: two cover everything dkify writes: PyYAML's own `key:\n- item` (config.yaml,
#: models.yaml) and the scaffold templates' `key:\n  - item` (gates.yaml, auto.yaml).
_LAYOUTS: tuple[tuple[int, int, int], ...] = (
    (2, 2, 0),
    (2, 4, 2),
    (4, 4, 2),
    (4, 4, 0),
    (2, 4, 0),
    (4, 6, 4),
)


def _plain_dump(data: dict) -> str:
    """Exactly what `write_raw` and `write_config` wrote before #242."""
    return yaml.dump(data, default_flow_style=False, sort_keys=False)


def _represent_none(representer, _value):
    # ruamel writes None as an empty value (`key:`); PyYAML writes `key: null`.
    # Keep PyYAML's spelling so a new null looks like the ones already there.
    return representer.represent_scalar("tag:yaml.org,2002:null", "null")


def _round_tripper(layout: tuple[int, int, int], explicit_start: bool) -> YAML:
    # Imported here, not at module top: every dkify command imports `dkify.config`,
    # and only a write needs ruamel.
    from ruamel.yaml import YAML

    mapping, sequence, offset = layout
    rt = YAML()  # round-trip mode: comments, key order and quoting are kept
    rt.preserve_quotes = True
    rt.width = 4096  # never re-fold a long line the author wrote on one line
    rt.allow_duplicate_keys = True  # PyYAML accepts them (last wins); so must we
    rt.explicit_start = explicit_start
    rt.indent(mapping=mapping, sequence=sequence, offset=offset)
    rt.representer.add_representer(type(None), _represent_none)
    return rt


def _dump(rt: YAML, doc: Any) -> str:
    buffer = io.StringIO()
    rt.dump(doc, buffer)
    return buffer.getvalue()


def _closest_layout(original: str) -> tuple[YAML, str]:
    """The round-tripper whose unedited dump is nearest the original, and that dump."""
    explicit_start = original.startswith("---")
    best: tuple[float, YAML, str] | None = None
    for layout in _LAYOUTS:
        rt = _round_tripper(layout, explicit_start)
        echo = _dump(rt, rt.load(original))
        if echo == original:
            return rt, echo
        score = difflib.SequenceMatcher(
            None, original.splitlines(), echo.splitlines(), autojunk=False
        ).ratio()
        if best is None or score > best[0]:
            best = (score, rt, echo)
    assert best is not None
    return best[1], best[2]


def _same(a: Any, b: Any) -> bool:
    """Type-strict, recursive equality.

    Plain `==` says `True == 1` and `{"x": 1} == {"x": True}`; in a config file
    those are different values, and a change buried in a nested mapping or list
    must not be mistaken for "nothing changed here" just because Python's `==`
    looks through the container.
    """
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return type(a) is type(b) and a == b
    return a == b


def _standalone_comment(value: str) -> str | None:
    """The part of a trailing comment that lives on its own line, not on the same
    line as the key it is attached to (ruamel folds both into one token's value,
    inline part first). `None` if nothing standalone remains.
    """
    if value.startswith("\n"):
        return value  # nothing inline; the whole thing is standalone
    _, sep, rest = value.partition("\n")
    return "\n" + rest if sep and rest else None


def _drop(target: Any, key: Any, order: list) -> None:
    """Pop `key` from mapping `target`, keeping any standalone comment that
    followed it by moving it onto the key that now immediately precedes its old
    position — the same key ruamel would attach that comment to if the file had
    never had `key` in it at all.
    """
    comment = target.ca.items.pop(key, None)
    target.pop(key, None)
    if comment is None or len(comment) < 3 or comment[2] is None:
        return
    standalone = _standalone_comment(comment[2].value)
    if standalone is None:
        return
    position = order.index(key)
    predecessor = next((k for k in reversed(order[:position]) if k in target), None)
    token = comment[2]
    token.value = standalone
    if predecessor is not None:
        slot = target.ca.items.setdefault(predecessor, [None, None, None, None])
        if slot[2] is None:
            slot[2] = token
        else:
            slot[2].value += standalone
        return
    # `key` was the first in the mapping: the comment becomes a leading comment
    # of the mapping itself, ahead of whatever key is now first.
    if target.ca.comment is None:
        target.ca.comment = [None, [token]]
    elif target.ca.comment[1] is None:
        target.ca.comment[1] = [token]
    else:
        target.ca.comment[1].append(token)


def _apply(target: Any, old: dict, new: dict) -> None:
    """Make mapping `target` hold `new`, touching only keys that differ from `old`."""
    order = list(target)
    for key in list(old):
        if key not in new:
            _drop(target, key, order)
    for key, value in new.items():
        if key in old and _same(old[key], value):
            continue
        _assign(target, key, old.get(key), value)


def _assign(target: Any, key: Any, old: Any, value: Any) -> None:
    here = target.get(key) if isinstance(target, dict) else target[key]
    if isinstance(value, dict) and isinstance(old, dict) and isinstance(here, dict):
        _apply(here, old, value)
    elif (
        isinstance(value, list)
        and isinstance(old, list)
        and isinstance(here, list)
        and len(value) == len(old) == len(here)
    ):
        # Same length: edit in place so comments between items survive.
        for index, item in enumerate(value):
            if not _same(old[index], item):
                _assign(here, index, old[index], item)
    else:
        target[key] = value


def _splice(original: str, echo: str, edited: str) -> str:
    """`edited`, with every line ruamel left alone taken from `original` instead."""
    source = original.splitlines(keepends=True)
    before = echo.splitlines(keepends=True)
    after = edited.splitlines(keepends=True)
    if len(source) != len(before):
        return edited  # no line-for-line mapping back to the original
    out: list[str] = []
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        out.extend(source[i1:i2] if tag == "equal" else after[j1:j2])
    return "".join(out)


def render_yaml(data: dict, original: str | None) -> str:
    """The text to write for `data`, keeping `original`'s comments and layout."""
    if original is None or not original.strip():
        return _plain_dump(data)
    try:
        old = yaml.safe_load(original)
    except yaml.YAMLError:
        return _plain_dump(data)
    if old is None:
        # Only comments (or `---`): keep them, and add the data underneath.
        text = original.rstrip("\n") + "\n" + _plain_dump(data)
        return text if _same(yaml.safe_load(text), data) else _plain_dump(data)
    if not isinstance(old, dict):
        return _plain_dump(data)
    from ruamel.yaml.error import YAMLError as RuamelError

    try:
        rt, echo = _closest_layout(original)
        doc = rt.load(original)
        if not isinstance(doc, dict):
            return _plain_dump(data)
        _apply(doc, old, data)
        edited = _dump(rt, doc)
    except RuamelError:  # ruamel rejects something PyYAML accepted
        return _plain_dump(data)
    for candidate in (_splice(original, echo, edited), edited):
        try:
            if _same(yaml.safe_load(candidate), data):
                return candidate
        except yaml.YAMLError:
            continue
    return _plain_dump(data)


def write_yaml(path: Path, data: dict, *, original: str | None) -> Path:
    """Write `data` to `path` as YAML; `original` is the file's text before the edit."""
    path.write_text(render_yaml(data, original), encoding="utf-8")
    return path
