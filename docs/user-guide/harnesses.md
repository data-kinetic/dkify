# App harnesses

An app harness is tooling your app repository owns and dkify renders. You write each
command once, as a `SKILL.md` under `harness/<name>/`. `dkify init` and `dkify upgrade`
then render it into every configured agent (claude, codex and goose), record each render
in `.dk/manifest.json`, and list the commands in the generated context block.
`dkify harness verify` proves in CI that the harness and its renders agree.

Harnesses replace packs for app tooling. Packs are deprecated and will be removed in
dkify 4.0, and `dkify pack add` now says so on stderr.

dkify only reads `harness/`. No command creates, modifies or deletes a path under it
(FR-014, tag `[NOHRN]`).

## Layout

```
harness/
  dataset/
    harness.yaml
    RULES.md                   # optional, linked from the context block
    skills/
      onboard/SKILL.md
      status/SKILL.md
```

A harness is a direct child of `harness/` at the repository root that contains a
`harness.yaml` file. A directory without one is not a harness. For example, an empty
directory left by a submodule that was not checked out does not count. If that directory
used to hold a harness, dkify treats the harness as removed (see [Removing a harness](#removing-a-harness-or-a-skill)).

## `harness.yaml`

```yaml
name: dataset
version: 0.1.0
requires:
  dkify: ">=3.1.0rc1,<4"
cli:
  command: ["uv", "run", "dataset"]
  contract: dk.app-harness-cli.v1
skills:
  - verb: onboard
    source: skills/onboard/SKILL.md
  - verb: status
    source: skills/status/SKILL.md
rules: RULES.md
```

The schema is `schemas/dk.app-harness.v1.json`. dkify rejects any key the table below
does not list, at any level.

| Key | Required | Rule |
|---|---|---|
| `$schema` | no | Ignored. It lets an editor validate the file. |
| `name` | yes | Must match `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` and equal the directory name. Some names are reserved (see below). |
| `version` | yes | Semver, for example `0.1.0`. |
| `requires.dkify` | yes | A PEP 440 range that the running dkify must satisfy. See [Pinning dkify](#pinning-dkify). |
| `requires.plugins` | no | A list of strings. It is validated for shape but not resolved in 3.1. |
| `cli.command` | if `cli` | A non-empty argv. Only `harness verify` runs it, and only as a subprocess. |
| `cli.contract` | if `cli` | Must be `dk.app-harness-cli.v1`. |
| `skills` | yes | At least one entry. Each entry has `verb`, which uses the `name` grammar and must be unique in the harness, and `source`. |
| `skills[].source` | yes | A relative path to an existing file inside the harness directory. |
| `skills[].lane` | no | **Reserved** (#431). Accepted and ignored. |
| `rules` | no | A relative path to an existing file inside the harness directory. |
| `gates` | no | A list of strings. Accepted but not run in 3.1. |
| `worktree_setup` | no | **Reserved** (#424). Accepted and ignored. |

The `source` and `rules` paths must be relative, must contain no `..`, and must resolve
inside the harness directory. A symlink that points outside the directory makes the
harness invalid.

### Skill files

Each `SKILL.md` starts with YAML frontmatter containing a non-empty `description`:

```markdown
---
description: Onboard a dataset into the catalog.
---
Run `uv run dataset onboard <name>`, then check the catalog entry.
```

dkify keeps only the `description` from the frontmatter and renders only the body after
it. It never renders files that sit next to `SKILL.md`. In the goose recipe it escapes
every `{` and `}` in the body, so text that looks like a template (`{{ table }}`) reaches
the agent unchanged. `$ARGUMENTS` maps to the recipe's argument, as it does for core
commands.

App commands have no override layer. If a file such as
`.dk/overrides/commands/dataset-onboard.md` exists, dkify ignores it, and `init`,
`upgrade` and `upgrade --check` each print a warning that names it.

## Command IDs

A command's ID is one dashed string, `<name>-<verb>`, for example `dataset-onboard`. The
same string is stored in the manifest and the run ledger, shown in the context block and
in verify output, and typed to invoke the command:

| Agent | Render | Invocation |
|---|---|---|
| claude | `.claude/skills/dataset-onboard/SKILL.md` | `/dataset-onboard` |
| codex | `.codex/skills/dataset-onboard/SKILL.md` | `$dataset-onboard` |
| goose | `.goose/recipes/dataset-onboard.yaml` | `/dataset-onboard` |

No command ID contains a dot. Pack commands follow the same rule: `cap.setup` is now
`cap-setup`, and `dkify upgrade` migrates the old renders.

An ID can be at most 64 characters. `init` and `upgrade` refuse a harness before writing
anything when its name:

- is `dk` or starts with `dk-`;
- equals the verb of a core command (`plan`, `specify`, `tasks`, …), so that `plan`
  still means `dk-plan`;
- is reserved for a plugin: `plane`, `hubspot`, `google`, `slack` or `plaid`;
- overlaps another owner's namespace on a dash prefix. For example, harness `ci-tools`
  is refused while pack `ci` is installed, and harnesses `data` and `data-set` cannot
  both exist. Names that share only a string prefix, such as `data` and `dataset`, do
  not overlap.

`init` and `upgrade` also refuse a harness when a command ID or render path is already
owned by core, an installed pack or another harness. The refusal names both owners.

## What `init` and `upgrade` do

`init`, `upgrade` and `upgrade --check` always include every harness, whatever
`--packs` says. Rendering is deterministic, so running `upgrade` twice in a row changes
nothing the second time.

- **Invalid input blocks the run.** If any harness is invalid, or its `requires.dkify`
  excludes the running dkify, the command exits 1 and lists every error. It writes and
  prunes nothing, for any owner.
- **Stale renders.** When you edit a `SKILL.md`, `upgrade --check` exits 1 and names
  that skill's renders, and `upgrade` rewrites them.
- **Edited renders are kept.** dkify reports a render you edited by hand as `locally
  modified` and does not overwrite it. `harness verify` still fails it.
- **Hand-made files are never adopted.** Suppose a file dkify did not write sits at a
  render path, for example a hand-made `.claude/skills/dataset-onboard/SKILL.md`. It is
  kept and reported, and `upgrade --check` counts it as drift. `init` exits 0.
  `upgrade` exits 1 ("Upgrade incomplete; version pin retained"). `upgrade --adopt` never
  records the file. To resolve it, move the file aside and rerun, or run `upgrade
  --force`, which backs the file up under `.dk/.upgrade-backup/` before replacing it.

## Removing a harness or a skill

- **Remove a skill**: delete its entry from `skills`. `upgrade` removes the skill's
  unedited renders and their manifest rows. It keeps and reports renders you edited, and
  they keep their rows.
- **Remove a harness**: delete its `harness.yaml`. The same rule then applies to every
  render of the harness. An empty `harness/<name>/` directory counts as removed.
- **An empty `skills` list does not remove anything** (amendment A004). A harness with
  no skills is invalid, so the run is blocked and every existing render is kept
  byte-for-byte. To remove a harness, delete its `harness.yaml`.

`harness verify` also covers a removed harness: with no argument, or with the removed
name, it fails every render the next `upgrade` would prune or keep.

## Context

The generated context block (`AGENTS.md`, and `.goosehints` for goose) gets an
`## App commands` section. It lists each command with its ID and description, sorted by
harness and then by verb. For each harness that declares `rules`, it adds a line such
as `Rules: harness/dataset/RULES.md`. The section links the rules file and never copies
its content. dkify writes no per-agent rules file. While any harness blocks `upgrade`
(it is invalid, its `requires.dkify` excludes the running dkify, or its namespace is
refused), the section is empty, because `upgrade` then renders no app command at all;
`upgrade` and `harness verify` report the error. A project with no harness gets the same
block as before. A description may not contain a `dk:generated` marker, and `<!--` or
`-->` in a description or rules path is written as an HTML entity, so app text can never
split the generated block.

## The harness CLI: `dk.app-harness-cli.v1`

The optional `cli` block names your app's own command-line tool. Only `dkify harness
verify` calls it. Rendering never runs it and never imports app code.

Verify runs `<cli.command...> --describe --json` as a subprocess:

- The working directory is the repository root.
- Stdin is `/dev/null`.
- The timeout is fixed at 60 seconds. A process that runs longer is killed.
- The environment is yours, minus the project's `.dk/.venv`: `VIRTUAL_ENV` is dropped
  when it points there, and its `bin` is removed from `PATH`.

The CLI prints a document like this on stdout. Its schema is
`schemas/dk.app-harness-cli.v1.json`.

```json
{
  "contract": "dk.app-harness-cli.v1",
  "commands": [
    {"name": "onboard", "description": "Onboard a dataset"},
    {"name": "catalog lint"}
  ]
}
```

- `commands` is required and may be empty.
- Each `name` is one or more space-separated words, each matching `[a-z][a-z0-9-]*`.
- `description` is optional.
- Any other key, at either level, is ignored.

The CLI's exit codes:

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | the operation failed |
| 2 | usage error |
| 3 | an unmet precondition or an environment problem |

Check (d) fails when the CLI cannot start, times out, exits non-zero, prints something
that is not JSON, or prints a document that does not match the contract. The report
includes the exit code and the start of stderr, with secrets redacted.

A skill names a CLI command when its body contains the `cli.command` argv as
consecutive tokens, followed by one or more lowercase words. The named command is the
longest described `name` that is a prefix of those words. So `` `uv run dataset catalog
lint ds1` `` names `catalog lint`. An invocation followed directly by a flag, such as
`uv run dataset --help`, names nothing.

## `dkify harness verify`

```
dkify harness verify [NAME] [--json]
```

With no `NAME`, verify checks every harness, plus every removed harness that still has
rows in the manifest. It reports every failing check, not just the first. It writes
nothing, and apart from the CLI's `--describe` call it starts no process and makes no
network call.

| Check | What passes |
|---|---|
| a schema | The declaration, paths, descriptions, names and collisions are valid. Render paths are checked against core and against every installed pack's planned paths, which is stricter than a bare `upgrade`: that only checks packs with `--packs`. |
| b requires | `requires.dkify` admits the running dkify. |
| c renders | Every render is up to date: the file on disk, the recorded hash and a fresh render all agree. A hand-edited, missing, untracked or orphaned render fails. |
| d cli | Every CLI command a skill names appears in `--describe --json`. This check is n/a without a `cli` block. |
| e ci-skip | No render contains a CI-skip marker: `[skip ci]`, `[ci skip]`, `[no ci]`, `[skip actions]`, `[actions skip]`, `***NO_CI***`, or a `skip-checks: true` line. |

Exit codes:

| Code | Meaning |
|---|---|
| 0 | Every check passes or is n/a. |
| 1 | At least one check fails. |
| 2 | Verify cannot run. Either `NAME` is unknown, there is no `.dk/`, the manifest is corrupt or from a newer dkify, or `.dk/config.yaml` names no supported agent. |
| 3 | The version-pin guard refused before verify ran, because the installed dkify is not the version `.dk/config.yaml` pins. This is not verify's own exit code. |

`--json` prints one `dk.harness-verify.v1` document,
`{"schema", "harnesses": [{"harness", "vanished", "checks": [...]}]}`. This is a local
report, not a wire contract.

### In CI

Run the dkify version your project pins, so that the pin guard never exits 3:

```yaml
- name: Verify the app harness
  run: uvx dkify@3.1.0rc1 harness verify
```

Use the version in `.dk/config.yaml: version`. Upgrade the project and this line
together.

## Pinning dkify

Pin `requires.dkify: ">=3.1.0rc1,<4"` while 3.1 is in pre-release. The check uses
`packaging`'s default pre-release handling, so do not rely on a range that names no
pre-release to admit one:

- `>=3.1` rejects `3.1.0rc1`, because `3.1.0rc1` sorts before `3.1`.
- `>=3.0,<4` rejects `3.1.0rc1` with `packaging` 24 and 25, and admits it with
  `packaging` 26. Which one you get depends on the environment dkify is installed in.
- `>=3.1.0rc1,<4` admits `3.1.0rc1` with every supported `packaging`.

You can relax the range to `>=3.1,<4` once 3.1.0 is released.

## Runs stay local

When an agent runs an app command through dkify's invocation path, the run is recorded
in the local ledger under its ID. `dkify runs list` shows stored IDs exactly as they
were stored:

```
dkify runs list --command dataset-onboard
dkify runs list --json
```

`--command` also matches the legacy aliases the registry knows, so `cap.setup` and
`cap-setup` both find a run recorded before the pack migration. Historical rows are
never rewritten.

App runs never leave the machine. dkify withholds them from run sync and telemetry
export under the named refusal `app-command-local-only`, and sync reports how many runs
it withheld. `dkify runs submit` refuses an app command before making any network call.
A DK-OS handoff for app runs is deferred until after spec 016.

## See also

- [Release notes for 3.1](../releases-3.1.md)
- `schemas/dk.app-harness.v1.json` and `schemas/dk.app-harness-cli.v1.json`
- [commands.md](commands.md): core commands and profiles
