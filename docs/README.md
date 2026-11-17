# dkify documentation

dkify is a local CLI and a set of agent skills. It plans work from a brief, groups it into reviewable stages, makes
each task's completion depend on the project's own gates, and records what happened. The agent writes the code; dkify
answers "what is true?" and "is it done?".

Start with [QUICKSTART.md](../QUICKSTART.md) for one feature end to end, or [GETTING_STARTED.md](../GETTING_STARTED.md)
for the beta walkthrough. This page is the product map: what each capability guarantees and where the detail lives.

## The model

```text
intent  ->  feature  ->  stage  ->  task  ->  gate run  ->  attempt / commit  ->  report
(.dk/intents)  (spec, plan, tasks)  (one PR)  (declared files)  (project checks)  (events.jsonl)
```

- An **intent** is the brief: outcome, appetite and limits. It is planned, never edited as progress.
- A **feature** is the planning output under `.dk/specs/<feature>/`: `spec.md`, `plan.md`, `tasks.md`, `analysis.json`
  and feature memory.
- A **stage** is one PR, with entry and exit gates, tracked in `stage-status.md`.
- A **task** declares the files it may touch and the checks that prove it. `dkify task verify` owns its commit and
  its tick.
- An **attempt** is one verification of a task, with the gates' logs and a result; a green attempt commits, a red one
  is preserved under `refs/dkify/attempts/…` and rolled back.
- The **record** is `.dk/runs/events.jsonl`, read by `dkify report`, `dkify dashboard` and `dkify watch`.

## Capabilities

| Capability | Enter with | The guarantee |
|---|---|---|
| Brief and shape gate | `dkify intent create`, `dkify intent check` | The next numbered brief is written from the template; the check names the first violation (appetite, a person-only decision without an owner, an unchecked fact) with its fix, and planning refuses an unchecked brief before creating a feature. |
| Planning | `/dk-auto`, `/dk-specify`, `/dk-clarify`, `/dk-plan`, `/dk-tasks`, `/dk-analyze` | `spec.md`, `plan.md`, `tasks.md` and `analysis.json` exist; clarifications are recorded as assumptions; the dependency graph passes; no critical or high analysis finding remains. `/dk-auto` checkpoints each phase. |
| Staging | `/dk-stage` | `stage-status.md` groups tasks into 4–7 PR-sized stages with entry/exit gates and one non-empty Next action; close requires evidence, and deferrals name a tagged reason and a return point. |
| Implementation | `/dk-implement`, `/dk-build`, `/dk-swarm` | One task at a time, exactly its declared files; `task begin` snapshots, `task verify` runs the gates, commits on green, saves and rolls back on red. A wave runs independent tasks in separate worktrees and merges once. |
| Gates | `dkify gates run`, `dkify task verify` | The project's own checks (auto-detected or configured in `[gates]`) decide done. A skipped `changed_only` gate is reported as skipped, not passed. |
| Repo check | `dkify check` | Configuration, sync, tags and configured contracts are validated together and fail closed; it does not replace the application's tests or builds. |
| Principle tags | `dkify tag list/add/check` | Configured rules (for example memory/context hygiene) are enforced by tags and hooks, with a named failure and a repair. |
| Checkset | `dkify ci checkset` | One hash of a gate run's inputs — the `[gates]` block, the lockfiles, the pinned interpreter and Node, dkify's own tree — so a green run can be traced to its inputs. |
| Verdicts | publish workflow, `dkify app check` | A verdict names the `ci` push run for protected `main` and the merge queue's proof receipt, with tree/checkset equality; `dkav3.app.v1` validation is pinned to the released schema. |
| Reporting | `dkify tasks`, `graph waves`, `stage status`, `report log`, `dashboard`, `watch` | One state model, human output plus `--json` NDJSON, every change in the event log, and a loopback dashboard. |
| Extensions | plugins, connectors, harnesses, `.dk/overrides/`, layered config | External integrations install from a marketplace and pin in `.dk/dkify.lock`; repo-local harnesses and overrides take precedence without editing the shared install. |
| Operations | `setup`, `init`, `sync`, `doctor`, `upgrade`, installer | Install and sync are offline and repeatable; doctor names the failing prerequisite; upgrade re-installs from a recorded source and proves the build identity. |
| Privacy | — | Install, init, sync, verify and check make no outbound call by default. DK-OS, OpenRouter, marketplaces and `feedback send` are explicit actions. |

## Planning

- **Intents** — [intents.md](intents.md) covers numbering, frontmatter, the sections planning derives from, the
  `kind` appendices and the writing order. `dkify path templates/intent.md` prints the template.
- **`/dk-auto`** runs specify, clarify, plan, tasks, graph and analyze in one session, records every reversible
  decision as an assumption, and stops for anything irreversible.
- **`/dk-stage`** turns `tasks.md` into PR-sized stages. `init`, `status`, `next`, `defer`, `close`, `replan` and
  `resume` are the modes; `dkify stage status` reads the same file the skill writes.

## Execution

- **`/dk-implement`** is the task loop: read the row, change only its declared files, run `task verify`, fix a red
  gate, stop after the retry limit. `--spawn` hands one task to a worker in its own worktree.
- **`/dk-build`** is the feature loop: optimise the execution plan, then drive each stage through implement or
  swarm, review, and close. It checkpoints in `memory/build.json`.
- **`/dk-swarm`** is the parallel wave: one worker per independent task, one merge per wave, conflicts are never
  auto-resolved. `dkify swarm push` sends the merged head once; `dkify swarm pr` opens a draft and `--ready` marks it
  ready.

## Verification

- **Gates** come from the detected stack or `[gates]` in `.dk/config.toml`. `dkify gates list` shows them,
  `dkify config explain gates.preset|extra` explains the choice, and `dkify gates run` runs them.
- **`task verify`** runs the gates for one task, commits only the task's files on green, and on red preserves the
  attempt and rolls back what the task created. It never loosens a gate to get green.
- **`dkify check`** validates config, sync, tags and contracts; it is the repo-level backstop for what hooks cannot
  see, not a test runner.
- **`dkify ci checkset`** hashes the inputs of a gate run; CI publishes the list it ran as `checkset-<sha>`, and
  `dkify report review --ci` compares a commit's published list with the local attempt (exit 3 when nothing is
  comparable).
- **Contracts** — `dk.log.v1` (one JSON event per line), `dk.metrics.v1` (the allowed `dk_*` names and labels),
  `dk.telemetry.v1` (the resource attributes and where each signal lands) and `dkav3.app.v1` (an app's own
  declaration). `dkify check` validates the vendored copies; the app declaration is validated by `dkify app check`.

### Publish verdicts

The publish workflow is notified by the completed `ci` **push** run for protected `main`; its subject is that run's
head commit. The merge queue's proof of the same landing is verified from the queue run's
`proof-receipt-<queue head>` artifact: exact tree and `checkset` equality, plus authenticated linkage when the merge
method rewrote the SHA. A verdict cannot claim a proof that never ran.

`verdict-<landed sha>` holds `verdict.json` — exactly the pinned reader's `dkav3.verdict.v1` field set (there is no
`stage` field) — and `proof.json` with the queue and stage linkage. The app repository's publish workflow resolves the
subject, refuses what does not hold, composes the document and resolves every image digest; dkify supplies the
declaration validation and the pinned reader.

`dkify app pin` installs a released dkav3 snapshot as `.dk/platform/` and writes `.dk/app.toml`'s `[platform]` pin
from those bytes. `dkify app check` validates the app against the vendored `dkav3.app.v1` **v1.1.0**
(`role_identifiers` included), which dkify pins by sha256; a pin that is not a published release, or whose sha256 is
not in that release's `SHA256SUMS`, is refused. A file pinned to `platform-v1.0.0` is judged by that release's 1.0.0
schema, so an older pin keeps its older meaning. The pinned reader runs in
`tests/conformance/test_alchemy_reader.py` against its vendored copy
(`tests/conformance/vendor/dkav3-ci-verdict-0570932.py`, sha256-pinned), so the lane runs offline; with
`DK_ALCHEMY_REF` set it fetches the same file at that ref and refuses any byte that is not the vendored digest.

## Reporting and observability

- `dkify report review|log|issue|prune` reads the event log; `report review --ci` adds the checkset comparison.
- `dkify dashboard --serve --open` serves a loopback dashboard; `dkify watch` follows the log.
- `dkify health` is a report-only scorecard: six sections, one JSON shape, no gate and no exit-code change. See
  [health.md](health.md).
- `dkify feedback add` records a local incident; `dkify feedback show` reads one; `dkify feedback send` drafts an
  upstream report and sends only with `--yes`.

## Extending

- **Plugins** are external integrations installed from a marketplace (`dkify plugin add <name>`). A **connector** is
  a plugin with `role: connector`; Jev and Plane are connectors.
- **Harnesses** are app tooling: repo-local under `harness/<name>/`, or pinned from a marketplace with
  `dkify harness add`. `/dk-harness` authors one.
- **Overrides** live at the same path under `.dk/overrides/` and win over the shared install.
- **Config** is layered: `.dk/config.toml` over `~/.dk/config.toml`; `dkify config` shows every value and origin.
- **Marketplaces** are hand-written repos: `marketplace.yaml` (`dk.marketplace.v1`) plus `plugins/<name>/` and
  `harnesses/<name>/`, tagged `<name>--v<version>`. `dkify plugin add` and `dkify harness add` install from one;
  installs pin in `.dk/dkify.lock`.

## Running and maintaining it

- `dkify init` makes a repository a dkify project: config, memory, agent surfaces, hooks and instruction blocks.
- `dkify sync` re-resolves the shared files and re-renders the agent surfaces; `sync --check` reports drift and
  writes nothing.
- `dkify doctor` checks the install, the agent surfaces, hooks and project wiring; it names the failing prerequisite.
- `dkify upgrade --check` reports the difference; `dkify upgrade --ref <tag>` reinstalls and republishes the share.
  See [UPGRADING.md](../UPGRADING.md).
- The installer and the optional container are documented in [containers/dkify/README.md](../containers/dkify/README.md)
  and [development.md](development.md).

## Topic guides

| Guide | Covers |
|---|---|
| [QUICKSTART.md](../QUICKSTART.md) | install → intent → plan → stage → implement → verify |
| [GETTING_STARTED.md](../GETTING_STARTED.md) | the beta walkthrough, access, setup, first feature |
| [intents.md](intents.md) | intent numbering, frontmatter, sections, kinds |
| [health.md](health.md) | the report-only `dkify health` scorecard |
| [upgrading](../UPGRADING.md) | moving an installation, tags, CI pins, legacy routes |
| [development.md](development.md) | source layout, local checks, architecture boundaries, distribution |
| [agent-onboarding.md](agent-onboarding.md) | maintainer onboarding: where the work is and how to run it |
| [dkify-updater-app.md](dkify-updater-app.md) | the optional GitHub App that keeps a dkav3 platform pin current |
| [planning-drafts.md](planning-drafts.md) | disposition of retired design drafts |
| [licensing-review.md](licensing-review.md) | the publication evidence and remaining checks |
| [PUBLISHING.md](../PUBLISHING.md) | how the standalone `data-kinetic/dkify` tree is generated |
| [CONTRIBUTING.md](../CONTRIBUTING.md) | contribution rights, licensing and review expectations |
| [SECURITY.md](../SECURITY.md) | reporting a vulnerability |
| [LICENSING.md](../LICENSING.md) | Apache-2.0 / MIT-0 file scope and redistribution |
| [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) | dependencies, imported material and their terms |
| [CHANGELOG.md](../CHANGELOG.md) | one section per version tag |

## What dkify is not

- Not an agent and not a hosted service. It runs locally; the agent client is installed and authenticated separately.
- Not a test framework. It runs the project's own gates and records the result.
- Not a replacement for review. It makes the evidence available; a person still decides to merge.
