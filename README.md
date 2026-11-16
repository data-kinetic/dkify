# dkify

Spec-driven development for **Claude Code, Codex, OMP and Google Antigravity**. The agent does the work, natively, in its own session. `dkify` **reports and verifies**: what is true about your tasks, which can run in parallel, whether the gates pass, and what happened.

**Current beta: 3.21.3.** Start with [the getting-started guide](GETTING_STARTED.md) for access, installation, agent setup and your first verified feature. Install from `main`; `dkify --version` identifies the version and commit. Versions are git tags (`vX.Y.Z`); see [CHANGELOG.md](CHANGELOG.md). There are no published wheels or GitHub Releases. Container instructions are in [containers/dkify/README.md](containers/dkify/README.md).

## Install, update, pin

The repository is currently an internal, restricted beta: your Git credentials must have repository access. Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) are required; `gh` is an optional way to authenticate and fetch the installer. Install your chosen agent separately to use its skills.

With an authorized GitHub account, you can use:

```bash
gh auth status
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
```

Git works without `gh` when your credentials already permit access. Once the repository is public, the same clone needs no GitHub account or authentication; anonymous access is not available merely because these instructions exist. This route needs neither `curl` nor `gh`:

```bash
git clone https://github.com/data-kinetic/dkify.git
cd dkify
bash install.sh
export PATH="$(uv tool dir --bin):$PATH"
dkify --version
cd /path/to/your-repo
dkify init --agents codex             # choose claude, codex, agy (Antigravity), omp, or a comma-separated list
dkify doctor
```

- **Move to another build:** `dkify upgrade --check` reports the difference and prints the exact command; `dkify upgrade --ref <tag>` (or `--path <tree>`) reinstalls from that source and republishes the share. There is no plan to review — an installation is reproducible from its source, so a reinstall is the recovery. See [moving the installation](UPGRADING.md#moving-the-installation). A local `DKIFY_SOURCE` stamp is not trusted upstream provenance.
- **Use local source:** `DKIFY_SOURCE="$PWD" bash install.sh` from a local Git checkout. This deliberately records local provenance; it is not trusted upstream provenance.
- **Choose a branch or tag:** run `DKIFY_REF='<approved-tag>' bash install.sh` from the downloaded checkout. The installer does not accept arbitrary commit SHAs; CI pins have their own contract.
- **Runtime:** uv supplies Python 3.14; dkify requires Python 3.12 or newer.
- **Check it:** `dkify --version` prints the version and commit, and `dkify doctor` checks the install. Ordinary setup/init/sync needs no DK-OS or private integration.
- **Container option:** image visibility is separate from repository visibility. Use the digest and proof from a successful release-image workflow, when available; retain its `release-image-record` artifact with your pin. Availability and owner steps: [containers/dkify/README.md](containers/dkify/README.md).

The installer writes machine-wide shared files and syncs registered projects. Existing users should review [its effects](UPGRADING.md#install-or-update) before re-running it.

On dkify 3.x (`.dk/config.yaml`)? `dkify adopt` is retired in 3.9: migrate with 3.8.x's `adopt`, then upgrade. See [UPGRADING.md](UPGRADING.md).

## Workflow

For a first feature in Codex, run `$dk-auto <brief>`, review the generated spec, assumptions, plan and tasks, then run `$dk-build`. `dk-auto` plans; `dk-build` implements, verifies and reviews the work, checkpointing progress so it can resume. For larger features, `$dk-stage init` groups tasks into stages sized for PRs; `status`, `next` and `resume` report progress and the next action. Build initializes stages when needed.

Run these in your agent. In **Codex** and **Antigravity**, replace `/dk-` with `$dk-` (for example `$dk-auto`); Claude uses the slash syntax below. In OMP, invoke the loaded skills through its skill interface.

1. `/dk-constitution`, once per project.
2. `/dk-specify <brief>` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze`.
3. `/dk-implement` or `/dk-swarm`.

Shortcuts and helpers:

- `/dk-auto <brief>` runs all of the planning steps, and `/dk-build` builds every stage to completion.
- `/dk-stage` shows where a feature stands.
- `/dk-debug` works a failure through.
- `/dk-harness` authors a harness.
- `/dk-upgrade` moves this machine's dkify to the build the pin names and proves what is running; `/dk-memory-audit` recommends repairs to memories and principles without rewriting their sources.

## Workflow steps and plugin kinds

A `workflow.yaml` declares ordered steps against `dk.app-workflow.v1`. `dkify workflow plan <dir>` resolves each
step's lane to one configured agent and its pinned model, and every `kind` to the plugin that declares it.
`dkify workflow run <dir>` executes the steps and writes `.dk/runs/<run_id>/workflow.json`: one row per step with
its lane, model, duration, exit and gate result, plus the `executor` build that ran it. `--dry-run` performs the
same validation, prints the plan and writes nothing; `--stub` runs only the gates.

A step names a lane, never a model. A step whose work is business logic names a **step kind** a plugin declares:

```yaml
steps:
  - id: reconcile
    agent: mid
    kind: qbo.reconcile          # <plugin>.<kind>
    task: Reconcile the ledger for the period.
    inputs: ["account=1234", "period=2026-11"]
    gate: "test -f out/reconciled.json"
    on_failure: stop
    budget: {minutes: 10}
```

The plugin declares it in its own `plugin.yaml`:

```yaml
steps:
  - kind: reconcile
    description: Reconcile the ledger for one account and period.
    inputs: schemas/reconcile.input.json     # JSON Schema, inside the plugin root
    outputs: schemas/reconcile.output.json
    entry: dk-plugin-qbo-reconcile           # optional; runtime.entry when absent
```

The entry runs in the plugin's own `uv` environment as `<entry> <kind>`, receives the step's input mapping as one
JSON object on stdin, and prints its result object as the last stdout line. `dkify plugin exec qbo reconcile
--input account=1234 --input period=2026-11` runs the same path by hand; `-- <args…>` still passes raw arguments
to the runtime entry. Exit 0 with a result its `outputs` schema accepts passes; any other exit, a missing result
or a schema mismatch fails the step. Only the validation result enters the run record, never the payload.

The schema subset is closed — `type`, `required`, `properties`, `additionalProperties`, `items`, `enum`,
`pattern` — and any other keyword is refused when the plugin loads, so a plugin is never half-validated. dkify core
ships no step kind of its own: every kind names a plugin.

## What you get

- **Installed once, overridable per repo.** Commands, templates and agent definitions live in `~/.dk/share`. Put your own version at the same path under `.dk/overrides/` and it wins.
- **One config file.** `.dk/config.toml` is layered over `~/.dk/config.toml`. `dkify config` shows every value and where it came from, and `dkify config explain <key>` says what it does.
  - A value with the wrong type, a misspelled choice, or a file that won't parse is refused. The refusal names the file and the fix.
- **Gates and tags.** `dkify gates run` runs your application checks; `dkify task verify` runs gates, then commits or rolls back. Principle tags (`dkify tag check`) and the agent hooks enforce configured constraints. `dkify check` validates configuration, sync, tags and configured contracts in CI; application tests/builds still need their own gates. `dkify tag add MEMHY` adds the shipped memory/context hygiene tag. Configure the project's quality bar before building; see [getting started](GETTING_STARTED.md#4-set-the-projects-quality-bar).
- **A gate run says what it checked.** `dkify ci checkset` prints the hash of a gate run's inputs — the `[gates]` block,
  both toolchain locks, the pinned interpreter and node, and dkify's own tree — the value a verdict carries as `checkset`.
  `dkify gates run` reports a gate whose `changed_only` scope matched no changed file as **skipped**: green, never
  executed, still in the run's list and counted in its summary. CI publishes the list it ran as `checkset-<sha>`, and
  `dkify report review --ci` compares it with the local attempt's (exit 3 when nothing is comparable).
- **The publish job writes a verdict; an app declares itself.** `.github/workflows/publish.yml` is notified by the
  completed `ci` **push** run for protected `main`, and its subject is that run's head commit. The merge queue's proof of
  the same landing is verified from the queue run's `proof-receipt-<queue head>` artifact — exact tree and `checkset`
  equality, plus authenticated linkage when the merge method rewrote the SHA — so a verdict cannot claim a proof that
  never ran. `verdict-<landed sha>` holds `verdict.json`, exactly the pinned reader's `dkav3.verdict.v1` field set
  (there is no `stage`), and `proof.json` with the queue and stage linkage.
  `node tools/scripts/publish-subject.mjs` resolves the subject and refuses what does not hold;
  `node tools/scripts/verdict.mjs --write|--verify` composes the document and resolves every image digest.
  `dkify app pin` installs a released dkav3 snapshot as `.dk/platform/` and writes `.dk/app.toml`'s `[platform]` pin
  from those bytes; `dkify app check` validates an app's `.dk/app.toml` against `dkav3.app.v1` **v1.1.0**
  (`role_identifiers` included), which dkify vendors and pins by sha256 — a pin that is not a published release, or
  whose sha256 is not in that release's `SHA256SUMS`, is refused; a file pinned to `platform-v1.0.0` is judged by that
  release's 1.0.0 schema, so an older pin keeps its older meaning. The pinned reader itself runs in
  `tests/conformance/test_alchemy_reader.py` against its vendored copy
  (`tests/conformance/vendor/dkav3-ci-verdict-0570932.py`, sha256-pinned), so the lane runs offline
  (`pytest tests/conformance/test_alchemy_reader.py`); with `DK_ALCHEMY_REF` set it fetches the same
  file at that ref and refuses any byte that is not the vendored digest.
- **A wave reaches the remote once.** `dkify swarm push` sends a merged wave's head in one push and refuses a dirty tree;
  `dkify swarm pr` opens the wave's PR as a draft, and `--ready` (or `dkify stage close --ready-pr`) marks it ready. Without
  `gh` the PR step is skipped, never fatal — the push stands.
- **Intents before plans.** `dkify intent create [--kind feature|bugfix|refactor|ops|spike|improve]` writes `.dk/intents/NNN-slug.md` from the template; `dkify intent check` is its shape gate and names the first violation (appetite, a workstream field, an open question without a default, a fact with no citation) with the fix; `dkify intent split` proposes child intents when one is too big; `dkify intent submit` runs the check, sets `status: ready` and commits the intent.
  - The gate binds: `/dk-auto` and `/dk-specify` both call `dkify feature new <short-name> --brief .dk/intents/NNN-slug.md` where they create the feature — `/dk-auto` at its first step, `/dk-specify` at step 3, once it has read the brief. The call runs `intent check` and exits 1 before a directory exists, so a brief that would be reworked is refused instead of planned.
- **Emits, never hides.** Every command prints what it did (`--json` for NDJSON), and every change is logged in `.dk/runs/events.jsonl`.
  - `dkify report review`, `dkify dashboard --serve` and `dkify watch` read that log.
  - A stop-hook nudge keeps stalled work moving.
- **Plugins, connectors and harnesses.**
  - **Plugins:** external integrations, installed from a marketplace with `dkify plugin add <name>`. A connector is a plugin with `role: connector`. Jev and Plane are connectors.
  - **Harnesses:** app tooling. A harness is either repo-local in `harness/<name>/` or pinned from a marketplace with `dkify harness add`.
  - **Pins** live in `.dk/dkify.lock`.
  - A marketplace repo is written by hand: `marketplace.yaml` (schema `dk.marketplace.v1`) plus `plugins/<name>/` and `harnesses/<name>/`, tagged `<name>--v<version>`. `dkify plugin add` and `dkify harness add` install from it; the `dkify marketplace` verbs left in 3.20.
- **Offline by default.** Connecting to DK-OS (`dkify connect`) is opt-in.

For the source layout, maintainer setup and checks, see [the development guide](docs/development.md). Standalone work briefs follow the [numbered intent convention](docs/intents.md); implementation plans live with their feature specs.

The [planning draft disposition](docs/planning-drafts.md) records retired design inputs; current implementation, tests and supported contracts define behavior.

## License and contributions

Copyright 2026 Data Kinetic Corp. dkify-owned code and documentation use [Apache-2.0](LICENSE); the exact reusable scaffold assets listed in [REUSE.toml](REUSE.toml) use [MIT-0](LICENSES/MIT-0.txt). See [licensing and generated-file scope](LICENSING.md), [third-party notices](THIRD_PARTY_NOTICES.md) and [contribution guidance](CONTRIBUTING.md). Your independently authored application code is yours to license.

The repository remains a private beta. [Outstanding publication and rights checks](docs/licensing-review.md) remain separate from adopting these licenses.
