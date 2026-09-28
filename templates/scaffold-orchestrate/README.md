# dkplane — Plane REST client + sync engine

The Python I/O layer for the dk-orchestrate Plane scaffold — the **canonical durable
writer** for Plane. An official Plane MCP server now exists, but `dkplane` stays the
deterministic write path (idempotency, dry-run, link table, rate limits, write gate);
MCP is an optional, deferred read/exploration surface. The `/dk-plane`, `/dk-business`,
and `/dk-bind` skills orchestrate; this client does the Plane I/O (auth, pagination,
rate-limiting, retries, `fields`/`expand`, idempotent sync) and emits `--json`. It works
against **Plane Cloud and self-hosted** instances (see Profiles).

## Install (first run)

```bash
bash .dk/scripts/bash/plane-bootstrap.sh          # creates .dk/plane/.venv, installs -e
```

## Use

```bash
.dk/plane/plane-cli doctor --json                  # venv + config + auth reachability
.dk/plane/plane-cli pull   --feature <slug> --dry-run --json
.dk/plane/plane-cli schema --feature <slug> --json
.dk/plane/plane-cli sync   --feature <slug> --dry-run --json
.dk/plane/plane-cli hydrate --entity data-kinetic --domain product --json
.dk/plane/plane-cli populate --profile plane-moon-knight --manifest <path> --dry-run --json
```

Equivalently `python -m plane <verb> ...` inside the venv. (`plane-cli` is the
launcher shim; the importable package is `plane`.)

## Profiles & populate (Cloud + self-hosted)

- `--profile plane-<name>` resolves `base_url`/`workspace_slug`/`api_key_env` from a
  `.dk/plane-bindings.yaml` entity (per-entity `base_url` overrides the Cloud default;
  explicit flags still win). Lets one contract target Cloud (`dkc`/`blai`) or a
  self-hosted instance (e.g. **moon-knight**, Community v1.3.1, a sandbox).
- `populate` applies a generic manifest (`projects[] → labels / cycles / modules /
  work_items`, each `key`ed) idempotently by `external_id` (`external_source=dkplane`).
  Community-safe (no Milestones/Epics — group via cycles/modules). `--dry-run` plans;
  `--allow-delete` removes only dkplane work items absent from the manifest. Example:
  `.dk/integrations/plane/moon-knight-populate.yaml`.
- `scaffold --repo <path> [--out file.yaml]` generates a starter `populate` manifest from
  a repo (auto-detects `.dk/specs` / `.dk-*` harnesses + `outputs/` / generic). Read-only,
  never touches Plane, copies titles/structure only (not file contents). Review/curate the
  output before `populate`.
- `link <stage:<feature>/<n> | specs/<feature>/> <PROJECT>-<seq>` adopts a hand-seeded
  work item for a stage or for the feature's epic: it is fetched by its reference
  (Plane's get-by-identifier) after the bound project's identifier is checked, and the
  next `push` updates it instead of creating another. Several stages may share one item;
  `push` plans it once, never renames it, and moves it to Verifying only when every stage
  on it is closed. Any other sharing exits 7. `ref <work-item-id | local-ref>
  [--subject s]` prints `<PROJECT>-<seq>` from the API, and `[<ref>] s` as the PR title.
  `reconcile --merged <item>` (repeatable) moves a merged item to Verifying (or labels it
  `dk:verifying`) and drops `dk:in-flight` — never Done.
- `push`/`pull`/`reconcile` read `plane.stage_items` (`create|link-only`) and
  `plane.task_items` (`create|none`) from `--config` (default `.dk/config.yaml`, relative
  to the project root); `--stage-items` / `--task-items` override it, and the default is
  `create`. `link-only` creates no stage item and no epic; each unlinked ref is in
  `report.unmapped`, with the `plane-cli link` to run in `report.unmapped_remedy`, and
  `push` refuses (exit 7, nothing written, dry run included; the hints on stderr) until
  they are linked. With `none`, no task gets a work item and each stage item carries its
  tasks' progress. An item already in a completed-group state is the validator's: no
  state or label write is planned for it, and the report's `done_left_alone` (or the
  `reconcile --merged` entry's `skipped`) says "already Done (validator-owned); state
  left alone". A cancelled-group item is left alone the same way
  (`cancelled_left_alone`, "already Cancelled; state left alone").

## Contract

- **Secrets from env only** — `PLANE_API_KEY` (or OAuth client id/secret). Never on disk.
- **`--dry-run` is a hard read-only mode** — the HTTP layer refuses any non-GET.
- **Idempotent** — every write is keyed by the link table `.dk/integrations/plane/map.yaml`.
- **Fail closed** — missing binding/auth/schema/state terminates before any write.
- **Exit codes:** 0 ok · 1 unknown work-item reference · 2 bad args · 3 config/binding · 4 auth · 5 rate-limited ·
  6 remote error · 7 conflict-needs-human (incl. a `link-only` push with unlinked refs).

`hydrate` is the scheduled, repo-first project refresh path. It writes a local bundle
under `_discovery/hydration/<entity>/<domain>/` and returns exact dry-run/apply
commands; it does not mutate Plane.

See `.dk/memory/plane-api-capabilities.md` and `.dk/memory/plane-schema-mapping.md`.

## Status

Read-only paths (`doctor`, `pull`, `status`, `schema`) are trusted. Write paths
(`push`, `sync` create/patch) are **gated** until the Plane Epic/work-item endpoint
specifics are confirmed at `bind` time — see the gating questions in
`.dk/memory/plane-schema-mapping.md`. Endpoint paths live in `plane/endpoints.py` so
they can be corrected in one place once confirmed.
