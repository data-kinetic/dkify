# CLI Contract: `dkify feature evidence | verify | context` (Stages 2 and 3)

All three are verbs on the existing `feature_app` (`src/dkify/feature_cli.py`). `F` defaults
to the feature `mcp.tools.feature_context` resolves. When that resolution is `latest` or
`none`, the command exits 2 and asks for `F`, because it never judges a guessed feature.

## `dkify feature evidence F --stage N (--pr N | --sha S) [--ci-url U --ci-conclusion C] [--workflow W]` — Stage 2

Records one `**Closed by**:` line under stage N of `.dk/specs/F/stage-status.md`.

| Inputs | Source recorded | Needs |
|---|---|---|
| `--pr N` | `gh` | `gh` authenticated; the PR merged |
| `--sha S` inside Actions (`GITHUB_RUN_ID` set), `--ci-conclusion C` | `actions` | `GITHUB_SERVER_URL`, `GITHUB_REPOSITORY`, `GITHUB_RUN_ID` |
| `--sha S --ci-url U --ci-conclusion C` | `manual` | nothing |
| `--sha S` alone, outside Actions | `gh` (`gh run list --commit S`) | `gh` |

`S` may be `HEAD` or a short SHA. It is resolved with `git rev-parse --verify S^{commit}` to 40
hex before writing.

| Exit | Meaning | Writes |
|---|---|---|
| 0 | line recorded, or the same evidence was already there — SHA, CI URL, conclusion and source equal; only the recording time may differ (prints `unchanged`) | at most one line |
| 0 | different evidence replaced the line; stderr prints `replaced: <old line>` | one line |
| 1 | stage N not in the file | nothing |
| 2 | no evidence source (`gh` missing or unauthenticated with no `--ci-*`), PR not merged, no CI run for the SHA, CI still running, SHA unresolvable. The message names the remedy. | nothing |

Only the target stage's section changes. The test compares the rest of the file byte for byte.

## `dkify feature verify [F] [--strict] [--json] [--branch REF]` — Stage 2

| Mode | Output | Exit |
|---|---|---|
| default | one line per stage: `Stage N — <title>: <closure> [<reason>]`; `claimed` in yellow (warn), `contradicted` and `unverifiable` in red (error) | 0 unless `stage-status.md` is missing or unparseable (2) |
| `--strict` | same | 1 when any stage is `claimed`, `unverifiable` or `contradicted`; every failing stage is named with its reason |
| `--json` | `dk.stage-status.v2` on stdout, nothing else on stdout | as above (combinable with `--strict`) |

`unverifiable` prints the remedy `git fetch origin <evidence-branch>` (none outside a git
repository, where fetching cannot help). `contradicted` exits 1 only under `--strict`.

**Evidence branch**, first match wins: `--branch REF`, then `stage_evidence.branch` in
`.dk/config.yaml`, then `origin/HEAD`, then `main`. A named ref with no local branch but an
`origin/<name>` (CI, fresh clones) is judged as `origin/<name>`; when both exist, a SHA on
either counts, so a local branch left behind its upstream cannot contradict a stage after
`git fetch`. The resolved ref is
`default_branch` in the v2 document. A named branch that does not resolve makes every evidenced ✅ stage
`unverifiable` naming it, never judged against another ref. This repo sets
`stage_evidence.branch: release/3.0`: 3.x stages merge there once `main` is the 3.5 rebuild,
and against `origin/HEAD` they would read `contradicted`. (Added in review of #507.)

## `dkify feature context [F] --json [--task T]` — Stage 3

```json
{"feature": "015-app-harness", "source": "requested|branch|only|latest|unknown|none",
 "branch": "feature/…", "feature_dir": ".dk/specs/015-app-harness",
 "task": "T009", "declared_paths": ["src/dkify/x.py", "tests/test_x.py"]}
```

- It is `mcp.tools.feature_context(root, F)` plus `task` and `declared_paths` when `--task` is
  given. `declared_paths` comes from `graph.build.declared_paths` on that task's `tasks.md`
  line, and is `[]` when the task declares none.
- Exit 0 on success. Exit 2 when `--task T` is not in `tasks.md`.
- The plan hook calls it only when `DK_TASK_ID` is set, so interactive edits pay no Python
  start-up.
