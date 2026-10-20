# Contract: CLI changes in 674-memory-hygiene

Every command keeps the global `--json` (NDJSON: event lines, then one `result`). Exit codes are unchanged:
0 ok, 1 finding or failure, 2 usage or precondition, 3 nothing to check.

## `dkify tag check --root DIR`

```
dkify tag check [--changed | --root DIR] [--severity …] [--tag ID]… [--format text|github]
```

- `--root DIR`: run **this project's** tags (config from the project found from the working directory) over DIR's
  files instead of the project's. `DIR` is relative to the working directory or absolute; scope globs, rule scopes,
  `paths_exist`'s first-segment test and `command` working directories are relative to DIR. Files are listed as in a
  whole-tree run (`git ls-files --cached --others --exclude-standard` run in DIR, else a walk).
- `--root` and `--changed` are mutually exclusive (argparse group; using both is exit 2).
- `DIR` missing or not a directory: exit 2, `error` event naming it; nothing runs.
- Help text: `check DIR's files with this project's tags (a tag's planted and control fixtures; scopes are relative
  to DIR)`.
- Output, `--format github`, `--json` payload (`exit`, `counts`, `results`, `violations`): unchanged in shape;
  violation paths are relative to DIR.

Example (dk-os T037's sibling step, and SC-001 here):

```
dkify tag check --tag MEMHY --root tests/fixtures/memory-hygiene/violation   # exit 1, each planted file:line named
dkify tag check --tag MEMHY --root tests/fixtures/memory-hygiene/control     # exit 0
```

## `dkify tag add <ID>` for a shipped id

```
dkify tag add ID [--title T] [--severity S] [--fix F] [--include G]… [--exclude G]…
                 [--grep R | --command C | --file-exists P] [--must …] [--must-exit N] [--message M]
```

- `--title` is no longer `required=True` in argparse; it stays required for a hand-described tag (checked in code,
  exit 2 `a tag needs --title`). `--severity` loses its argparse default (`None`, meaning error) so that an explicit
  value can be told from none.
- Shipped-id behaviour, refusals and messages: `contracts/memhy-tag.md`.

## `dkify tag list`

- Unchanged rows for configured tags, then `[<ID>] available  <title>  (`dkify tag add <ID>`)` for each shipped tag
  not configured. JSON result: `{"tags": […], "problems": […], "available": [{"id", "title"}]}`.
- Makes the rendered AGENTS block's existing sentence "`dkify tag list` shows what can be added" true; the block's
  text does not change.
