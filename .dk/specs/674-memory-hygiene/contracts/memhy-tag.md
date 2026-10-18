# Contract: the shipped `MEMHY` tag (`src/dkify/share/data/tags.toml`)

Read from the **packaged copy only** (`paths.PACKAGE_SHARE / "data" / "tags.toml"`, `config.read_toml`), never from
an override or the central share: what `tag add` copies is what this dkify version tested. The file holds a
`[tags.<ID>]` table per shipped tag, in exactly the shape a project writes in `.dk/config.toml`; every shipped tag
must pass `tags.validate` (a unit test holds it). This feature ships one.

```toml
# Tags dkify ships ready to add: `dkify tag add <ID>` copies one into .dk/config.toml, where it is the
# project's to tune (budgets, scope, messages). `dkify tag list` names those not added yet.

[tags.MEMHY]
title = "Memory and context files tell the truth: within budget, no resolved blocker, no repeated heading, no dangling path"
severity = "error"
scope = { include = [".dk/memory/*.md", ".dk/specs/*/memory/*.md", "AGENTS.md", "NOTES.md"] }
fix = "Move what is no longer live verbatim to memory/archive/ (a resolved blocker to memory/archive/blockers-resolved.md) and leave one pointer line; merge a repeated heading; point a dangling path at what replaced it, or drop it."
enforce = [
  { max_lines = 150, scope = { include = [".dk/specs/*/memory/context.md"] }, message = "feature context is over its budget" },
  { max_lines = 200, scope = { include = [".dk/specs/*/memory/blockers.md", ".dk/memory/lessons.md"] }, message = "over its budget" },
  { grep = '(?i)^\*\*Status\*\*:\s*(resolved|closed|fixed|done|superseded)\b|^\s*-\s.*\((resolved|closed|fixed|done|superseded)\b[^)]*\)\s*$', scope = { include = ["**/blockers.md"] }, message = "a resolved blocker is still in blockers.md: move the entry verbatim to memory/archive/blockers-resolved.md and leave one pointer line" },
  { unique = '^(#{1,2}\s+.+?)\s*$', message = "a heading repeats: merge the two sections" },
  { paths_exist = '`([^`\s]+)`', scope = { exclude = [".dk/memory/decisions.md", ".dk/memory/lessons.md", ".dk/specs/**"] }, message = "a path named here does not exist" },
]
```

Rule by rule (index = `enforce[<n>]`, the order `dkify tag check` prints):

| # | Kind | Catches | Spec |
|---|---|---|---|
| 0 | `max_lines` 150 | a feature `memory/context.md` over budget | FR-002 |
| 1 | `max_lines` 200 | a feature `memory/blockers.md` or `.dk/memory/lessons.md` over budget (the lessons cap) | FR-002 |
| 2 | `grep` absent | a `**Status**:` line or a bullet's trailing parenthesis saying Resolved, Closed, Fixed, Done or Superseded, in any `blockers.md` in scope | FR-003 |
| 3 | `unique` | a level-1 or level-2 heading line (level and exact text) repeated in one file | FR-004 |
| 4 | `paths_exist` | a backticked repository path that does not exist, in project memory other than `decisions.md`/`lessons.md`, `AGENTS.md`, `NOTES.md` | FR-005 |

Scope notes: `.dk/specs/*/memory/*.md` does not reach `memory/archive/` (`*` never crosses `/`), so archives are
outside the tag. Fixture trees under `tests/` are outside it too: every glob is anchored at the root.

## `tag add` / `tag list` with the catalog

- `dkify tag add MEMHY` — no check flag given and the id is shipped: the table above is written to
  `.dk/config.toml` key by key through `config.set_value` (`tags.MEMHY.title`, `.severity`, `.scope`, `.fix`,
  `.enforce`). `--title`, `--severity`, `--fix`, and `--include`/`--exclude` (together they replace `scope`) given
  explicitly replace those fields. Event `tag.add` as today. Exit 0.
- An id the project already has: exit 2, `[<ID>] already exists in <path>; edit it there` (today's text).
- A check flag (`--grep`, `--command`, `--file-exists`): today's hand-described path, `--title` required as today
  (refused with exit 2 when missing), whatever the catalog holds.
- No check flag and an id that is not shipped: exit 2, today's "a tag needs a check" message.
- `dkify tag list` — after the configured rows, one human line per shipped tag not configured:
  `[MEMHY] available  <title>  (`dkify tag add MEMHY`)`; the JSON result gains
  `"available": [{"id": "MEMHY", "title": "…"}]`. The exit code still reflects only refused configured tags.
