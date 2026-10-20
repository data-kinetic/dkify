# Contract: what 742 adds to `dkify model show` and to the `model` leg of `dkify check`

Re-scoped on 2026-10-20 against v3.9.0. Everything not listed here is v3.9's and does not change: `dkify model init|render|show`, `render --check`, the leg's SKIP without `.dk/model/`, the `INDEX.md` finding, the drift finding and the overlap warning's words (`src/dkify/ground.py:88-161`, `check.py:146-158`). No command, option, config key or exit code is added.

## Findings (the `model` leg fails on any)

One new finding, per `**Tests**:` entry of a node that does not resolve:

```text
<area>/<name>: **Tests** names <entry>, which is not there
```

- `<entry>` is the entry as written, `path` or `path::name`.
- It resolves when `path` (relative to the project root) is a file and, if `::name` is given, the file's text contains `name`. `name` is everything after the first `::`.
- An empty `**Tests**:` line gives no finding.

v3.9's two findings are unchanged:

```text
.dk/model/INDEX.md is stale or hand-edited: run `dkify model render`
<area>/<name>: its cited code changed (<path>, …) but .dk/model/<area>/<name>.md did not
```

## Warnings (never fail the leg)

v3.9's words are unchanged:

```text
[model: <area>/<name>] is cited by <mine> on <branch or HEAD> and by <feature> on <ref>
```

Two things change in how they are found:
- **Citations.** A citation is `[model: <id>]` where `<id>` matches `[\w.-]+/[\w./-]+`. It must contain a slash, so `[model:mid]`, a tasks.md lane marker quoted in a spec, is not one.
- **Whose specs.** `<mine>` is now each of: the active feature (`features.active`), and every feature `F` such that a changed file (`tags.changed_files`) starts with `.dk/specs/F/`. A ref whose feature is one of them is skipped. On a detached checkout `<branch or HEAD>` reads `HEAD`.

## `dkify model show [<area>]`

Each node gains `spec`: the feature folder that the node's last commit touched. The commit is the one v3.9 already finds (`git log -1 -- <node>`). The same call adds `--name-only --full-diff`, and `spec` is the first path of that commit matching `.dk/specs/(NNN-…)/`.

Human line (v3.9's plus the `spec:` part after the commit):

```text
<area>/<name>  [<short sha> <subject>]  spec: <feature>  cites: <a>, <b>  tests: <t>
<area>/<name>  [uncommitted]  spec: not recorded  cites: -  tests: -
<n> node(s)
```

JSON result, per node (v3.9's keys plus `spec`):

```json
{"id": "jobs/job-b", "path": ".dk/model/jobs/job-b.md", "cites": ["src/job_b.py"],
 "tests": ["tests/jobs.sh::JOBS-3"], "last": "6fbfb04 T003: update jobs/job-b", "spec": "002-job-b-quiet-days"}
```

`spec` is null when the commit touched no spec folder, or the node is uncommitted. When the commit touched several, it is the first in git's output order.

## Codex

`dkify model show` and `dkify --json model show` read only. Two `prefix_rule` lines allow them without a prompt (`share/hooks/codex-dkify.rules`). `dkify model render` and `dkify model init` write, so they keep Codex's prompt.
