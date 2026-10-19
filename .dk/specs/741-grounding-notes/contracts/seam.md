# Contract: the staleness seam (`src/dkify/ground.py`)

Feature 742 (#711, product model) reuses this unchanged: its nodes cite their code with the same source lines, and "a PR that changes a node's cited code without updating the node" is a node whose source line is not `fresh`. Anything 742 needs beyond this contract is a change to this contract, made in 741's module, not a second staleness function.

Every function imports only the standard library and `dkify.paths` / `dkify.emit` at module level. None is on a hook path.

## Patterns

```python
FACT = re.compile(r"^## (?P<id>[a-z0-9][a-z0-9-]*): (?P<claim>\S.*)$")
CITE = re.compile(r"^(?P<label>Sources|Proof): (?P<paths>`[^`]+`(?:, `[^`]+`)*) @ (?P<commit>[0-9a-f]{7,40})"
                  r"(?: \(digest (?P<digest>[0-9a-f]{12})\))?(?: — .*)?$")
```

`CITE` is the whole grammar of a source line (`contracts/note-format.md`). 742's node headings are its own; its source lines are these.

## `cite(line: str) -> dict | str | None`

One line in, one of:
- `None` — the line is not a source line (it does not start with `Sources:` or `Proof:`);
- `str` — the line starts with one of them but is malformed: the reason, `not "<label>: `path`, … @ <commit>"`, or `<path> is not a relative path inside the repository`;
- `dict` — a source line:

```python
{"label": "Sources" | "Proof",
 "paths": ["src/a.py", "src/sched/"],      # symbols stripped, in line order
 "symbols": ["update", None],              # parallel to paths
 "commit": "4230778",
 "digest": "1a2b3c4d5e6f" | None}
```

The caller adds `"line": <n>` and anything else it needs; `check` and `pin` ignore unknown keys.

## `check(project: Path, cites: list[dict]) -> list[dict]`

Judges each cite, returning one dict per cite, in the same order:

```python
{"state": "fresh" | "stale" | "unknown" | "invalid", "reasons": [str, ...]}   # reasons empty when fresh
```

- The rule and the reason texts are the table in `contracts/note-format.md` (States).
- Git calls: none when `cites` is empty or no cite has a path. Otherwise exactly one `git cat-file --batch-check` (stdin: every distinct `<commit>`, `<commit>:<path>` and `HEAD:<path>`), then one `git --no-optional-locks status --porcelain -z --untracked-files=all -- <every distinct path>`, both through `paths.git`.
- `paths.git` returning None (no git, timeout) makes every cite `unknown` with `git could not be read here`. The status call failing alone makes every line that the commit comparison found fresh `unknown`, with `uncommitted changes could not be read`: it fails closed.
- Pure: it writes nothing and emits nothing.

## `pin(project: Path, files: list[Path]) -> dict`

For each file, for each line that `cite()` parses to a dict with no digest, whose commit is in the clone and whose paths all exist at it: appends ` (digest <d>)` right after the commit (before ` — <note>` if any).

- `<d>`: `hashlib.sha1("".join(f"{p} {id}\n" for p, id in sorted(zip(paths, ids))).encode()).hexdigest()[:12]`, with `ids` the object ids at the commit. `check` computes the same from HEAD's ids when the commit is missing.
- Two git calls in all (one batch for every file), none when there is nothing to pin.
- Each changed file is written temp-then-`os.replace`; an unchanged file is not rewritten.
- Returns `{"pinned": <lines>, "files": [<rel paths changed>], "left": <lines not pinned>}`.

## What 742 is expected to do with it

- Parse its node files, collect each node's source lines with `cite()`, keep `{"node": …, "line": …}` alongside.
- Call `check(project, cites)` once for all nodes, and fail its own `dkify check` leg for any node whose lines are not all `fresh`.
- Call `pin(project, node_files)` after a node is updated, as `/dk-specify` does for notes.
- Not call `status()` or `cmd_ground()`; those are 741's command and its output.
