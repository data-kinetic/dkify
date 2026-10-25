# Contract: CLI, configuration, JSON and events

Every string here is what the code prints; tests assert these texts. New flags carry `--help` text (AGENTS.md).
Every command keeps working with the global `--json` (NDJSON).

## `dkify tag add <ID> [--param NAME=VALUE]…` (changed)

- For a catalog id with no explicit check flag: writes `[tags.<ID>] use = "dk/<ID>@<major>"`, `params` from every
  `--param` (repeatable; `NAME=VALUE`, a value containing `,`-separated items is a string, never split; a list
  parameter takes the flag once per item: `--param tests=a.test.ts --param tests=b.test.ts`), and any of
  `--severity`, `--fix`, `--include`, `--exclude` given. Help: `"a catalog entry's parameter, NAME=VALUE (repeatable; a
  list parameter takes one flag per item)"`.
- A parameterised entry with a missing param: exit 2, nothing written,
  `[TYPED] dk/TYPED@1 needs params: typecheck, no_any (pass --param typecheck=… --param no_any=…)`.
- With `--grep`, `--command` or `--file-exists` the tag is local, as in 3.10; for a catalog id it then collides and
  `tag list` warns (N1).
- `--param` on a non-catalog id or with a check flag: exit 2, `--param applies only to a catalog entry`.

## `dkify constitution apply <C-NN> [--param NAME=VALUE]…` (changed)

Writes a reference for each tag the principle binds (as `tag add`), then runs those entries' selftests. A bound
entry with parameters and no `--param` for them: exit 2, the same message as `tag add`. Help for `--param` as above.

## `dkify tag list` (changed output)

Per configured tag one line, then warnings, then available entries:

```
[TYPED] error active    command,command  dk/TYPED@1  The strict typecheck passes …
[SECRT] error active    grep             overrides dk/SECRT@1: manifests: Doppler only, no kind: Secret
[NOLOG] error active    grep             local  No secrets in logs
warning: [NOLOG] reuses catalog id dk/NOLOG@1 without `use` or `override`: write use = "dk/NOLOG@1" (and `also` for extra rules), or override = "<why it differs>"
[ACTPIN] available  dk/ACTPIN@1  Third-party actions are pinned by a 40-hex commit  (`dkify tag add ACTPIN`)
```

JSON `result`: `tags[]` gains `ref` (`"dk/TYPED@1"` or null), `overrides` (`{"ref", "reason"}` or null),
`collision` (bool); `available[]` gains `ref` and `params`; a new `collisions[]` lists the ids. Exit 1 if any tag is
refused (unchanged); collisions alone do not change the exit code in 3.11.

## `dkify tag check [--changed [--base SHA]] [--self-test] …` (changed)

- `--base SHA` (only with `--changed`): diff against `SHA` instead of the merge-base with the default branch.
  Help: `"with --changed: the commit to diff against (default: the merge-base with the default branch)"`.
- Before real checks, the selftests of the catalog entries this project uses run; a failure prints
  `FAIL [<ID>] self-test: planted fixture no longer caught (control <c>, violation <v>)` and exits 1 without
  running the real checks.
- Collision warnings print once, before results.

## `dkify check [--changed] [--base SHA]` (new flags)

Help: `--changed`: `"on a pull request, narrow the tags leg to changed files when check.pr_mode allows it; full
otherwise (dkify decides)"`; `--base`: `"the pull request's base commit (CI passes github.event.pull_request.base.sha)"`.

Mode decision (`check.mode`), first match wins:

| # | Condition | Mode | `reason` |
|---|---|---|---|
| 1 | `--changed` not given | full | `--changed not given` |
| 2 | `check.pr_mode = "full"` | full | `check.pr_mode = "full": --changed has no effect` |
| 3 | `GITHUB_EVENT_NAME` is not exactly `pull_request` (push, unset, anything else) | full | `event <name or unset>: full on every non-pull-request run` |
| 4 | no `--base`, or `git rev-parse --verify <base>^{commit}` fails, or no merge-base | full | `base <sha or none> cannot be resolved` |
| 5 | a changed path matches the force-full list | full | `<path> forces a full run` |
| 6 | a changed path was deleted or renamed (`git diff --name-status` D or R) | full | `<path> was deleted or renamed` |
| 7 | `pr_mode = "docs"` and a changed path is outside `check.docs_paths` | full | `<path> is not a docs path` |
| 8 | `pr_mode = "docs"`, every changed path a docs path | docs | `every changed path is a docs path` |
| 9 | `pr_mode = "affected"` | affected | `affected: narrowed to <n> changed path(s)` |
| — | any exception while deciding | full | `error <Type>: <message>` |

Force-full globs: `.dk/config.toml`, `.dk/config.local.toml`, `.dk/plugins/**`, `.dk/overrides/**`, `.github/**`,
`pyproject.toml`, `package.json`, `uv.lock`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lockb`,
`bun.lock`, `go.sum`, `Cargo.lock`, `poetry.lock`.

Changed paths: `git diff --name-status -z <merge-base(base, HEAD)> HEAD` (committed changes only; CI checkouts are
clean). Only the tags leg narrows; config, sync, graph, harness and model run as today.

Tags leg in a narrowed run with no changed file in any active tag's scope:
`PASS  tags     affected: 0 of <N> changed files in any tag's scope; full run on the merge`.
The template's guard `^PASS +tags( |$)` matches it.

## Configuration (`share/config.defaults.toml`, `[check]`)

```toml
# On a pull request with `dkify check --changed`: full (the default: every tag over the whole tree), docs (narrow
# only when every changed path matches check.docs_paths) or affected (narrow the tags leg to changed files). A push
# to the default branch, an unresolvable base, a force-full path, a deleted or renamed path, or any error is always full.
pr_mode = "full"
# Paths `check.pr_mode = "docs"` treats as documentation.
docs_paths = ["docs/**", "**/*.md", ".dk/specs/**", ".dk/intents/**", ".dk/plans/**"]
```

`config.CHOICES["check.pr_mode"] = ("full", "docs", "affected")`. An invalid value fails the config leg.

## `dkify proof run --junit PATH -- COMMAND…` (new command)

Help: `proof`: `"same-job CI test proof that proven_by rules may reuse"`; `run`: `"run a test command and, in CI,
record a dk.proof.v1 envelope binding its JUnit report to this tree, job and attempt (exit: the command's)"`;
`--junit`: `"the JUnit XML report the command writes (repository-relative)"`. Behaviour: `proof-envelope.md`.

## JSON results

`dkify --json check` result: `{"ok", "mode", "reason", "changed": [...], "seconds", "legs": [{"leg", "status",
"detail", "seconds", …}]}`; the tags leg adds `tags: [{"id", "seconds", "proven": bool}]` and `selftest: [{"id",
"control", "violation"}]`. Field names are added, never renamed.

`dkify --json tag check` result: each `results[]` row gains `seconds`; rows proven by a report carry
`"proven": {"report", "tests", "run", "attempt"}`.

## Events (`.dk/runs/events.jsonl`)

| Kind | When | Data |
|---|---|---|
| `tag.collision` | `tag list`, `tag check` or `dkify check` printed a collision warning (never the per-edit hook, which neither prints nor records it) | `tag`, `ref` |
| `tag.proof` | a `proven_by` rule was decided | `tag`, `index`, `outcome` (`proven` \| `fallback` \| `missing`), `reason` |
| `proof.recorded` | `proof run` wrote an envelope | `junit`, `tests`, `run`, `attempt` |
| `proof.refused` | `proof run` recorded nothing in CI | `reason` |
| `check.mode` | `dkify check` decided its mode | `mode`, `reason`, `changed` (count) |
