# D-2026-10-20-rename-rewrites-structural-refs — feature rename rewrites only structural references and lists the rest (2026-10-20)

**Decision**: feature 739 (#705). `dkify feature rename <old> [<new>]` moves `.dk/specs/<old>/` with `git mv` and rewrites only these:
- in the moved folder, a first line starting with `#`, and the value after `**Feature**:` (never `**Branch**:` on the same line);
- in dkify's JSON in the folder, a string value equal to `<old>` or starting with `.dk/specs/<old>/`;
- in any tracked file, and any file in the folder, the path `.dk/specs/<old>`, unless it is quoted.

Quoted means one of these:
- between `"` or `'` on the line (a `'` between two letters is an apostrophe);
- between backticks outside Markdown;
- in a Markdown fenced code block.

Files under `fixtures/`, `fixture/`, `testdata/`, `__fixtures__/`, `__snapshots__/` or `golden/`, and `.snap` files, are never rewritten. Every other line holding `<old>` or `feature <NNN>` (any case) is listed as `path:line: text` under `fixtures`, `tests`, `docs` or `code`, chosen by path. A quoted path into the folder is marked. The branch is never touched; the commands for a new one are printed.

**Why**: in rocksteady (`20f3da6`), a find-and-replace of the name and of `feature 003` changed a captured fixture, a quickstart command and the changelog's branch record, and each had to be reverted. Under this rule all three stay as they are and are listed (739 research R3, R4). The `**Branch**:` value is still true after the rename, because the branch is left alone and a PR's head ref cannot be renamed. Inline backticks in Markdown are code spans: task rows declare files that way, and those paths must follow the folder.

**Consequences**: a path into the folder that sits in a string, or in a fenced quickstart command, will no longer resolve. It is listed and marked `quoted` for a person. A fixture in a directory with another name is protected only by the quote rule, and every match in it is listed. There is no config key for more fixture directories.
