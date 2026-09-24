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

0. Split off a leading prefix — a license header, a `%YAML` directive, any of
   that above a `---` line — and carry it through unchanged; only the rest is
   handed to ruamel, which parses documents, not what sits above one.
1. Parse the current text with PyYAML (`old`), the same reading every consumer
   gets, and with ruamel round-trip (`doc`), which keeps comments and layout.
2. Copy into `doc` only the keys whose value differs between `old` and the new
   dict. Untouched keys keep their original scalar, quoting and comments; a new
   string that PyYAML's YAML 1.1 would read back as bool/int/timestamp (`yes`,
   `on`, `12:30`) is quoted, because ruamel's YAML 1.2 would otherwise leave it
   bare.
3. Dump `doc` with the indentation that best reproduces the original file, then
   splice: every line ruamel did not change comes from the ORIGINAL text, byte
   for byte, so alignment ruamel cannot reproduce (`docs:    {max_tier: cheap}`)
   survives too.
4. Refuse any candidate text that PyYAML does not read back as exactly the new
   dict. If none qualifies, or anything above raises, fall back to today's plain
   dump — correct values, no comments — rather than write a file that means
   something else; if the original had comments to lose, say so on stderr.
"""

from __future__ import annotations

import difflib
import io
import json
import sys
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


def _represent_str(representer, value):
    # ruamel follows YAML 1.2: `yes`, `on`, `12:30` dump unquoted. Every dkify
    # reader is PyYAML (YAML 1.1), which would read those back as bool/int, not
    # str — so a NEW string value (one with no already-quoted style to inherit;
    # `CommentedMap.__setitem__` preserves that automatically) is quoted here
    # whenever PyYAML's own resolver would tag it as anything but a string.
    tag = yaml.resolver.Resolver().resolve(yaml.ScalarNode, value, (True, False))
    if tag != "tag:yaml.org,2002:str":
        return representer.represent_scalar("tag:yaml.org,2002:str", value, style="'")
    return representer.represent_str(value)


def _round_tripper(layout: tuple[int, int, int]) -> YAML:
    # Imported here, not at module top: every dkify command imports `dkify.config`,
    # and only a write needs ruamel.
    from ruamel.yaml import YAML

    mapping, sequence, offset = layout
    rt = YAML()  # round-trip mode: comments, key order and quoting are kept
    rt.preserve_quotes = True
    rt.width = 4096  # never re-fold a long line the author wrote on one line
    rt.allow_duplicate_keys = True  # PyYAML accepts them (last wins); so must we
    rt.indent(mapping=mapping, sequence=sequence, offset=offset)
    rt.representer.add_representer(type(None), _represent_none)
    rt.representer.add_representer(str, _represent_str)
    return rt


def _dump(rt: YAML, doc: Any) -> str:
    buffer = io.StringIO()
    rt.dump(doc, buffer)
    return buffer.getvalue()


def _closest_layout(original: str) -> tuple[YAML, str]:
    """The round-tripper whose unedited dump is nearest the original, and that dump.

    `original` here is always the BODY handed back by `_leading_prefix` — any
    `---` line (and whatever comments/directives precede it) is carried as
    literal text by the caller, never written by ruamel, so no round-tripper
    needs `explicit_start`.
    """
    best: tuple[float, YAML, str] | None = None
    for layout in _LAYOUTS:
        rt = _round_tripper(layout)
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
    elif (
        isinstance(value, list)
        and isinstance(old, list)
        and isinstance(here, list)
        and len(old) == len(here)
    ):
        _edit_sequence(here, old, value)
    else:
        target[key] = value


def _identity(item: Any) -> str:
    """A hashable, type-strict stand-in for one list item, for diffing two lists."""
    return json.dumps(item, sort_keys=True, default=repr)


def _trailing(item: Any) -> Any:
    """The standalone comment lines hanging off `item`'s last key, detached, or None.

    In a list of mappings, ruamel hangs the comment lines that follow an item on that
    item's LAST key, so deleting the item would delete them too.
    """
    if not (hasattr(item, "ca") and isinstance(item, dict) and item):
        return None
    comment = item.ca.items.get(list(item)[-1])
    if comment is None or len(comment) < 3 or comment[2] is None:
        return None
    standalone = _standalone_comment(comment[2].value)
    if standalone is None:
        return None
    token = comment[2]
    token.value = standalone
    return token


def _attach(item: Any, token: Any) -> None:
    """Hang `token`'s comment lines after `item`'s last key."""
    if not (hasattr(item, "ca") and isinstance(item, dict) and item):
        return
    last = list(item)[-1]
    if isinstance(item[last], (dict, list)):
        return  # the comment would belong deeper than this; dropping it is the safe side
    slot = item.ca.items.setdefault(last, [None, None, None, None])
    if slot[2] is None:
        slot[2] = token
    else:
        slot[2].value = slot[2].value.rstrip("\n") + "\n" + token.value.lstrip("\n")


def _delete_run(seq: Any, start: int, stop: int) -> None:
    """Delete `seq[start:stop]`, keeping only the comment lines that follow the whole run.

    Lines trailing an item INSIDE the run sit between two deleted items, so they are about
    the deleted items (`gates.yaml`'s "Unscoped on purpose" note about pytest, hanging off
    mypy) and go with them. Lines trailing the LAST deleted item sit ahead of whatever
    survives, so they move onto the item before the run, which is where they would be
    attached had the run never existed. Same rule as `_drop` for a mapping key.
    """
    token = _trailing(seq[stop - 1])
    for index in range(stop - 1, start - 1, -1):
        del seq[index]
    if start == 0 and hasattr(seq, "ca"):
        # ruamel emits a list's first item without the comment lines stored ahead of it
        # (`ca.items[0]`); they go in the list's own leading comment instead. Deleting the
        # first item moves the next one into that slot, so its lines are moved with it —
        # this is how `gates.yaml`'s commented stubs survive the Python gates going away.
        slot = seq.ca.items.get(0)
        if slot and isinstance(slot[0], list) and slot[0]:
            ahead = slot[0]
            slot[0] = None
            if not any(slot):
                seq.ca.items.pop(0)
            if seq.ca.comment is None:
                seq.ca.comment = [None, ahead]
            elif seq.ca.comment[1] is None:
                seq.ca.comment[1] = ahead
            else:
                seq.ca.comment[1].extend(ahead)
    if token is not None and start > 0:
        _attach(seq[start - 1], token)


def _edit_sequence(here: Any, old: list, new: list) -> None:
    """Make ruamel list `here` (which reads as `old`) hold `new`, editing in place.

    A list whose length changes used to be replaced wholesale, which took every comment
    between its items with it. Diffing the items instead keeps each unchanged item — and
    what is attached to it — exactly as written, rewrites paired items key by key, and
    only inserts or deletes the rest.
    """
    matcher = difflib.SequenceMatcher(
        None, [_identity(x) for x in old], [_identity(x) for x in new], autojunk=False
    )
    # Back to front, so the indices of every opcode not yet applied stay valid.
    for tag, i1, i2, j1, j2 in reversed(matcher.get_opcodes()):
        if tag == "equal":
            continue
        paired = min(i2 - i1, j2 - j1)
        for offset in range(j2 - j1 - 1, paired - 1, -1):
            here.insert(i1 + paired, new[j1 + offset])
        if i2 > i1 + paired:
            _delete_run(here, i1 + paired, i2)
        for offset in range(paired):
            _assign(here, i1 + offset, old[i1 + offset], new[j1 + offset])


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


def _leading_prefix(original: str) -> tuple[str, str]:
    """Split `original` into (prefix, body) at a leading `---` document-start
    line, provided every line before it is blank, a comment, or a `%` directive.

    ruamel parses and can re-emit the `---` itself, but not whatever sits above
    it — a license header or a `%YAML` directive isn't part of the document at
    all, so it has to be carried through as literal text, never regenerated.
    Files with no such `---` (the common case) are untouched: `body is original`.
    """
    lines = original.splitlines(keepends=True)
    end = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped == "" or stripped.startswith("#") or stripped.startswith("%"):
            continue
        if stripped == "---":
            end = index
        break
    if end is None:
        return "", original
    return "".join(lines[: end + 1]), "".join(lines[end + 1 :])


def _has_comments(text: str) -> bool:
    return any(line.lstrip().startswith("#") for line in text.splitlines())


def _fallback(data: dict, original: str, reason: str) -> str:
    """`_plain_dump(data)`, warning on stderr first if `original` had comments to
    lose — the fallback is silent only when there was nothing to be silent about.
    """
    if _has_comments(original):
        sys.stderr.write(
            f"dkify: could not preserve comments while writing YAML ({reason}); "
            "wrote a plain rewrite instead\n"
        )
    return _plain_dump(data)


def render_yaml(data: dict, original: str | None) -> str:
    """The text to write for `data`, keeping `original`'s comments and layout."""
    if original is None or not original.strip():
        return _plain_dump(data)
    prefix, body = _leading_prefix(original)
    try:
        old = yaml.safe_load(body)
    except yaml.YAMLError:
        return _fallback(data, original, "the current text does not parse as YAML")
    if old is None:
        # Only comments (or a bare `---`): keep them, and add the data underneath.
        rest = body.rstrip("\n") + "\n" if body.strip() else ""
        text = prefix + rest + _plain_dump(data)
        if _same(yaml.safe_load(text), data):
            return text
        return _fallback(data, original, "the rendered text did not read back as the new data")
    if not isinstance(old, dict):
        return _fallback(data, original, "the file's top level is not a mapping")

    try:
        rt, echo = _closest_layout(body)
        doc = rt.load(body)
        if not isinstance(doc, dict):
            return _fallback(
                data, original, "ruamel's reading of the file's top level is not a mapping"
            )
        _apply(doc, old, data)
        edited = _dump(rt, doc)
    except Exception as exc:  # comment surgery rejected something PyYAML accepted
        return _fallback(data, original, f"{type(exc).__name__}: {exc}")
    for candidate in (_splice(body, echo, edited), edited):
        try:
            if _same(yaml.safe_load(prefix + candidate), data):
                return prefix + candidate
        except yaml.YAMLError:
            continue
    return _fallback(data, original, "no candidate rendering read back as the new data")


def write_yaml(path: Path, data: dict, *, original: str | None) -> Path:
    """Write `data` to `path` as YAML; `original` is the file's text before the edit."""
    path.write_text(render_yaml(data, original), encoding="utf-8")
    return path
