# Contract: the check kinds and per-rule scope added to `[tags.<ID>].enforce`

Additive. The four kinds of today (`grep`, `command`, `file_exists`, `manual`) behave exactly as before, except
that any rule may now carry its own `scope`. A rule still has **exactly one** check key; a tag with any problem is
refused at load (`TagError`), as today.

## Per-rule `scope` (every kind)

```toml
{ <kind> = …, scope = { include = ["<glob>", …], exclude = ["<glob>", …] } }
```

- Same shape and glob rules as the tag's `scope` (`**/` spans directories, `*` never crosses `/`).
- Applied **after** the tag's scope: a file is checked by the rule only when it is in both.
- Validation: `scope` must be a table whose `include`/`exclude` are lists; otherwise
  `[<ID>] enforce[<n>] scope is { include = [globs], exclude = [globs] }`.

## `max_lines`

```toml
{ max_lines = 150, scope = { include = [".dk/specs/*/memory/context.md"] }, message = "…" }
```

- Value: an `int` ≥ 1 (`bool` refused). Otherwise `[<ID>] enforce[<n>] max_lines must be a positive integer`.
- Each in-scope file with more lines than the value is one violation: `path`, `line = None`, message
  `<n> lines, over max_lines = <value>` (then `: <message>` when the rule has one). Every line counts, blank ones too
  (`str.splitlines()`).

## `unique`

```toml
{ unique = '^(#{1,2}\s+.+?)\s*$', message = "…" }
```

- Value: a regex (compiled at load). Read line by line.
- The token is the match's first group, or the whole match when the pattern has no group. Within one file, a token
  seen before is a violation at the repeat: `path`, `line`, message `` `<token>` repeats line <first> ``.
- Different files never repeat each other.

## `paths_exist`

```toml
{ paths_exist = '`([^`\s]+)`', message = "…" }
```

- Value: a regex (compiled at load). Read line by line; the token is the first group, or the whole match.
- A token is normalised, then checked, by this predicate:
  1. drop a trailing `::<anything>` (pytest node), `:<n>` or `:<n>-<m>` (line), `#<anchor>`, then trailing `.` `,`;
  2. **not a path** (skipped) when it has no `/`; contains any of `< > * ? { } $ |` or `…` or `NNN`; contains `://`;
     starts with `~`, `/` or `..`; still contains `:` (a `repo:path` reference to another repository); or ends with `/`
     (a place to put things, not a claim that something is there);
  3. **not a path** when its first segment does not exist at the root (prose such as `origin/main`);
  4. **dangling** when `root/<token>` does not exist and git does not ignore it.
- Every dangling token is a violation: `path`, `line`, message `` `<token>` does not exist ``.
- Ignore check: one `git check-ignore -- <tokens…>` per rule run, only when something is missing (`paths.git`,
  exit 0 or 1 accepted). Git missing or failing ⇒ nothing counts as ignored (the paths are reported).

## Shared reading rules (`max_lines`, `unique`, `paths_exist`)

- Files over `MAX_FILE_BYTES`, unreadable or binary are skipped, as `grep` skips them.
- `unique` and `paths_exist` do not read lines inside a fenced code block (a line whose stripped text starts with
  ```` ``` ```` or `~~~` toggles the fence; the fence lines themselves are skipped) or a line carrying
  `dk:allow <ID> <reason>` (the same exemption `grep` honours).
- **SKIP, never PASS, when the rule has no in-scope file** — on an edit (the narrowed run) and on a whole-tree run
  alike: `detail = "no in-scope files"`. `grep`'s existing vacuous PASS is unchanged.
- The result rows and violation dicts have today's shape (`tag`, `index`, `kind`, `status`, `severity`, `detail`,
  `violations[]` of `{tag, path, line, message, severity, fix}`), so `--format github`, `--json`, the tag gate and
  `dkify check` need no change.
- Per edit (`per_edit=True`) they run in the dkify process on the edited in-scope files only; none starts a child
  process except the one `git check-ignore` when a path is missing.

## Load-time refusals (exact substrings tests assert)

| Rule | Problem text |
|---|---|
| two or no check keys | `needs exactly one of grep, command, file_exists, manual, max_lines, unique, paths_exist` |
| `max_lines = "150"`, `0`, `-1`, `true` | `max_lines must be a positive integer` |
| `unique = "("` | `bad pattern:` |
| `scope = "x"` or `scope = { include = "x" }` | `scope is { include = [globs], exclude = [globs] }` |
