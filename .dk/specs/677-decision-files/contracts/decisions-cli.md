# Contract: `dkify decisions new | list | show`

> **Ruling of 2026-10-18 (DKOSPLAT-122, D022): this contract is implemented by the packaged script, research R3's fallback.**
> Read `dkify decisions new|list|show` below as `sh "$(dkify path --packaged scripts/decisions.sh)" new|list|show`, run with the
> project as the working directory, with these differences. The record grammar, ids, resolution order, refusals and listing
> problems are as written.
> - **No `--json`, no `emit` events, no `--help` parser.** Output is plain text; `new` prints `<id>: <path>`; a usage error prints
>   the usage line to stderr. Exit codes are as in the tables (0 ok, 1 finding, 2 usage or precondition).
> - **Project**: found by walking up from the current directory to `.dk/config.toml`; none exits 2 with `not a dkify project (no .dk/config.toml)`.
> - **Template**: the project's `.dk/overrides/templates/decision.md`, else `dkify path templates/decision.md` when dkify is on PATH, else the
>   template beside the script. Writes are a temp file, then `mv`.
> - **Slug**: lower-cased, runs of non-`[a-z0-9]` become one `-`, trimmed, cut to 48 characters (`features.slugify` is not available to sh).
> - **Codex (FR-014) is not met**: a script path cannot be a stable `prefix_rule`, so Codex prompts for it as it does for `stage-evidence.sh`.
>   The section "Codex" below does not apply.

Module `src/dkify/decisions.py`, registered through `cli.COMMAND_MODULES`. It works with the global `--json` (NDJSON: one `result` line, plus a `warn` line per problem). Top-level imports are stdlib and dkify modules only (startup budget). It needs a dkify project (`paths.require_project()`): outside one, it exits 2 with the shared "not a dkify project" message.

```
dkify decisions new "<title>" [--slug SLUG] [--date YYYY-MM-DD]
dkify decisions list
dkify decisions show <id>
```

`--help` on the parser and on each argument is mandatory (AGENTS.md conventions).

## The record

**A decision file** is `.dk/memory/decisions/<yyyy-mm-dd>-<slug>.md`:
- `<slug>` matches `[a-z0-9][a-z0-9-]*` and is `features.slugify(title)` unless `--slug` is given (at most 48 characters, with no leading or trailing `-`);
- its id is `D-<yyyy-mm-dd>-<slug>`.

It is written from `templates/decision.md`, resolved through `paths.resolve` so that `.dk/overrides/templates/decision.md` wins. `<id>`, `<title>` and `<date>` are replaced as plain text:

```markdown
# <id> — <title> (<date>)

**Decision**: …
**Why**: …
**Consequences**: …
```

**A numbered entry** is a line of `.dk/memory/decisions.md` matching `^## (D\d{3,}) — (.+?)(?: \((\d{4}-\d{2}-\d{2})\))?\s*$`. Its text runs from that line to the line before the next `## ` heading, or to the end of the file. The file is read only: no command writes it.

## `new`

| Case | Exit | Output |
|---|---|---|
| The file is written (temp file, then `os.replace`; the directory is created if missing) | 0 | event `decision.new`: `D-2026-10-18-decision-files: .dk/memory/decisions/2026-10-18-decision-files.md (fill in Decision, Why and Consequences)`; result `{"id", "path"}` |
| The file already exists | 2 | `.dk/memory/decisions/<date>-<slug>.md already exists; give this decision another --slug`; nothing written |
| No title | 2 | `new needs a title`; nothing written |
| The slug comes out empty (title and `--slug` give no `[a-z0-9]`), or `--date` is not `\d{4}-\d{2}-\d{2}` | 2 | `need a date as yyyy-mm-dd and a title or --slug with letters or digits`; nothing written |

`new` reads nothing but the template, and checks only for the target file. It reads no ref, no remote, no counter, no numbered file and no index (FR-003).

## `list`

Result `{"decisions": [{"id", "title", "date", "path", "line"}], "problems": ["…"]}`:
- numbered entries come first, in file order (`line` is the heading's line);
- then files, sorted by name (`line` is 1, `date` is from the name);
- `title` is the heading text without the id and without a trailing ` (<date>)`.

In human mode it prints one row per decision, `<id padded to 36> <date padded to 10> <title>`, or `no decisions yet`.

| Case | Exit |
|---|---|
| No problems, including no decisions at all | 0 |
| Any problem; each is also an `emit.warn` | 1 |

The problems, in this wording:
- `<name>: not named <yyyy-mm-dd>-<slug>.md, so it has no id`: a `*.md` in `.dk/memory/decisions/` that does not match. Other extensions and subdirectories are ignored.
- `<name>: its heading does not start with its id <id>`: the first `# ` line does not start with the id, or there is no `# ` line.
- `<id> is used twice: <path>:<line> and <path>:<line>`: an id heads two numbered entries. Two files cannot share an id, because the id is the filename.

`list` writes nothing: no file, no event log line beyond the global emit behaviour.

## `show`

Ids are resolved in this order:
1. `D\d+` or `d\d+`, compared after zero-padding to three digits (`D14` → `D014`): numbered entries.
2. `D-<date>-<slug>`, or `<date>-<slug>`: the file with that id.
3. `<slug>`: the files whose slug equals it, on any date.

| Case | Exit | Output |
|---|---|---|
| Exactly one match | 0 | result `{id, title, date, path, line, text}`; human: `<path>:<line>`, then the record's text |
| No match | 1 | `<id>: no decision has this id` |
| More than one match | 1 | `<id>: ambiguous: <path>:<line>, <path>:<line>`; for a bare slug, also `name it by its full id (D-<date>-<slug>)` |
| No id given | 2 | `show needs an id (D014, D-2026-10-18-<slug> or <slug>)` |

## What the skill bodies say (FR-004)

- `/dk-plan` step 1 and `/dk-constitution` step 1: "`dkify decisions list` (and `dkify decisions show <id>` for each that bears on the work)", in place of reading `.dk/memory/decisions.md`.
- `/dk-plan` step 7, `/dk-constitution` step 7 and `/dk-stage` close: "record each significant decision with `dkify decisions new "<title>"`, fill in the file it prints (Decision, Why, Consequences), and cite it by the id it prints". `/dk-stage` commits `.dk/memory/decisions/` with the close. `/dk-build` step 7: "record any new decision with `dkify decisions new`".
- Their summaries: `Decisions: <ids>`, and `Decisions recorded: <ids>`.
- No body says "next D-number" or tells an agent to append to `.dk/memory/decisions.md` (a lint holds this: `tests/unit/test_skill_lint.py`).

## Codex (FR-014)

`share/hooks/codex-dkify.rules` gains `prefix_rule(pattern = ["dkify", "decisions", "list"], …)` and `prefix_rule(pattern = ["dkify", "decisions", "show"], …)`, both `decision = "allow"` and justified as read-only. `decisions new` gets no rule.
