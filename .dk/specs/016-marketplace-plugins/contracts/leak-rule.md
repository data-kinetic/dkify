# Contract: the leak rule (FR-027, FR-029, SC-003)

> Normative. It defines which outbound paths the rule covers, how a record's provenance is
> decided, and what a refusal looks like. The inventory is taken from the code at `ddc1d5d`.
> A path added later must be classified here, and the test `test_every_network_module_is_inventoried`
> fails until it is.

## Purpose

Content from a private source (any scope) never goes to an outbound destination other than
that same source. A record that would carry it is withheld, with a named refusal. It is never
dropped silently and never redacted.

## Provenance: when a record carries private content

Decided **at send time**, from the current `.dk/manifest.json` and `.dk/dkify.lock`, by one
function:

```python
# dkify/marketplace/leak.py
@dataclass(frozen=True)
class RecordView:
    destination: str            # inventory ID below
    record_id: str
    command: str | None         # the record's command ID, as stored locally
    files: tuple[str, ...]      # repo-relative paths the LOCAL record names

@dataclass(frozen=True)
class Refusal:
    destination: str
    record_id: str
    plugin: str
    source_kind: Literal["private", "customer", "unknown"]
    reason: Literal["private source", "customer-scoped source", "source unknown"]

class Provenance:
    @classmethod
    def load(cls, project_root: Path) -> "Provenance": ...   # reads manifest + lock once, offline
    def classify(self, view: RecordView) -> Refusal | None: ...
```

`classify` returns a `Refusal` when any of the following holds:

1. The owner registry (DEP-3) resolves `view.command` to `plugin:<name>`, and that plugin's lock
   row's source has `visibility: private`. `source_kind` is `customer` when the source also
   has a `scope`.
2. `view.command` is not core (`dk-*`, or a legacy `dk.*` ID the frozen contracts still admit) and the owner registry does not resolve it to an
   installed owner (core, pack, harness or plugin); for example, a plugin since removed
   (fail closed, FR-027). `source_kind = unknown`.
3. Any path in `view.files` is a manifest row whose owner is `plugin:<name>`, or lies under
   `.dk/plugins/<name>/`, for a plugin that matches rule 1.

**Where visibility comes from offline.** The lock row records the source location only, and
visibility belongs to the fetched index (FR-010). So `plugin add`/`update` also write the
source's `visibility` and `scope` into the manifest's per-owner `sources` record (data-model
§7), next to the SHA they came from. That is still read from the index, never from config.
`Provenance.load` then needs no network. A missing record for an installed owner counts as
`unknown` (fail closed).

`view.files` comes from the **local** record (`Run.files_touched` for runs; task rows' file
lists for task sync), never from the wire projection, which carries only
`files_touched_count` (`run_sync.py:208`).

## What a refusal does

- **Withheld, not sent.** The record is skipped at the point where the sender has chosen it
  and before it serialises it.
- **Counted as handled.** The sender's own progress marker moves past it, exactly as it does
  for a sent record (table below). It is never retried and never sent later.
- **Reported once**, in the run of the sender that withheld it. Human output is one line:
  `withheld <record_id> from <destination>: plugin <plugin> (<reason>)`. `--json` output adds
  `"refused": [Refusal, …]` to the command's existing JSON object.
- **Never carries content.** No config value, body text, file content or secret goes into a
  refusal. The plugin name and the source kind are the only facts about the plugin that it
  holds.

## Inventory — paths that can carry a plugin record (IN)

| ID | Path | Where the check runs | Record ID | `files` from | Handled marker on refusal | CLI surface that reports |
|---|---|---|---|---|---|---|
| `run_sync` | Operational run sync (`operational_sync.py`) | `sync()` (`:75`), per pending row, before `_request` | run ID | local `Run` loaded by run ID (`ledger`) | row `state='withheld'`, `receipt` = the refusal JSON | `dkify runs sync [--json]` |
| `run_sync.enqueue` | Same queue, write side (`enqueue()`, `:21`) | before `project_sync_run`, **only** when the command is not `dk-*` (the frozen `^dk-` pattern would otherwise raise) | run ID | local `Run` | row inserted directly as `withheld` with the refusal | reported by the next `dkify runs sync` |
| `feature_sync` | The v2 `feature` section (`feature_sync.feature_section`) | inside `enqueue()` when building the section | run ID + `#feature` | `files` of every task node in the graph | the **whole envelope** is withheld (sending the run without its section would look complete, which FR-027 forbids) | as `run_sync` |
| `task_sync` | Feature publication (`task_sync.sync`, `:219`) | before the `features/sync` POST | feature publication ID | every task row's declared files, and the artifact paths | publication `state='withheld'` | `dkify feature publish/sync [--json]` |
| `telemetry` | Telemetry events + OTLP sinks (`telemetry/flush.py`) | per outbox item, before `post_to_sink` (`:198`) | delivery ID (run ID inside) | local `Run` by run ID | item moved to `outbox/withheld/`; one `withheld` line appended to `sent.jsonl` (`[IMMUT]`, append-only) | `dkify telemetry flush [--json]`, `dkify telemetry status` |
| `worker` | Local worker events and results (`local_worker.py`) | before `…/events` (`:203`) and `…/result` (`:217`) | lease ID | local `Run` of the attempt | the lease is abandoned with reason `leak-rule refusal` (existing `abandon` verb, no contract change) | `dkify worker start` log line |
| `execution_ingest` | DK-OS ingest (`execution/poster.py:274`) | before `_post` of the result | run ID | local `Run` | the result is not posted; a `dk.execution.event` is not invented. The worker exits with the refusal on stderr | `python -m dkify.execution` stderr |
| `runs_dispatch` | `dkify runs submit` (`runs_cli.py:21`) | before `runs/dispatch` POST | the requested command | — | the dispatch is refused (exit 1) with the refusal line | `dkify runs submit [--json]` |

The telemetry path is the "telemetry journal" of FR-027. `verify-live` (`telemetry/verify_live.py`)
goes through the same outbox and is covered by the `telemetry` row.

## Inventory — paths that cannot carry a plugin record (N/A)

Each is listed so that the inventory test can assert the classification is total.

| Path | Why it is outside the rule |
|---|---|
| Control-plane client (`control_plane.py`, `project_cli.py`) | Sends project, provision and execution-profile fields typed by the CLI. It has no command ID and no file paths. FR-027 names it, so a test pins that its request bodies are built only from those fields. |
| Mesh HTTP and git backends (`mesh/backends/*`) | `dk.mesh.v1` records are user-authored status, handoff and decision text. The schema has no command or file-path field. |
| Enrollment, fleet sessions (`enrollment.py`, `fleet_session.py`) | Send identity (remote, agents, installed version). They do not send records. |
| Execution branch push (`execution/worker.py:~196`) | Pushes to the project's own `origin`. That is the consuming repo, which is out of scope under D-016-09. |
| Auth, OAuth, credential broker, connect (`auth_cli.py`, `oauth.py`, `credential_broker.py`, `connect_cli.py`) | Carry credentials and identity, no project content. |
| Model catalogs, release baseline, updater (`config/refresh.py`, `release_baseline.py`, `updater.py`) | Inbound reads. |
| `gh issue list` (`fleet.py:615`) | Inbound read. |
| LLM providers (distributor `dkd`) and agent CLIs | Processors the user runs on their own work, the same class as the agent that reads the files in the first place. They are not publication destinations (D036). |
| `/dk-taskstoissues`, `/dk-debug` `gh issue create` | Run by the agent against the project's own repo (D-016-09). |
| `store serve --tailscale` | Serves the user's own ledger to their own tailnet, on request. It is not a push to a third party (D036). |
| `secrets.py` doppler | Inbound secret read. |

## Frozen wire contracts and `<name>-<verb>` (D035)

`dk.run.sync.v1`, `dk.run.sync.v2` and `dk.run.v2` constrain `run.command` to `^dk\.` and
`^dk-`. They are frozen (SC-010). So a run record whose command is `<plugin>-<verb>` **cannot be
projected onto any existing wire contract**, whatever its source's visibility. In 3.2:

- A **private or unknown**-source plugin command record is withheld by the leak rule, as above.
- A **public**-source plugin command record is withheld too, under
  `plugin-command-local-only`: `PLUGIN_COMMAND_LOCAL_ONLY` registered as `LOCAL_ONLY["plugin"]`
  in `command_registry.py`, mirroring 015's `APP_COMMAND_LOCAL_ONLY` / `LOCAL_ONLY["app"]` (D-016-20). It uses the same withhold and refuse edges
  015 uses for app runs: run sync, telemetry export, hosted dispatch and
  `execution/contract._admit`. It is not a leak-rule refusal, and the output says so. The leak
  rules are checked first, so a private plugin's record reports the more specific reason.
- A **core** command record that touched a public plugin's files is sent as usual. This is the
  "public-source record passes" case that FR-029 and US7 test in 3.2.

When the DK-OS handoff (deferred until after 016) adds a wire version that admits
`<name>-<verb>`, the second bullet becomes "sent as usual" with no change to this contract's predicate. 016 does
not add that wire version itself, because doing so is a contract change 016's non-goals
exclude. Plugin registration is not sent anywhere in 3.2; DK-OS v3 supersedes Carbon as its
target, and that handoff is deferred until after 016 (spec, D-016-19).

## Tests (FR-029)

`tests/test_leak_rule.py`, parametrised over the IN table:

- `test_private_record_is_withheld[<id>]`: a private fixture plugin installed, a record from
  `hubspot-setup` (or a core record touching `.claude/skills/hubspot-setup/SKILL.md`). The
  fake transport records **zero** sends of it, one refusal with the plugin and reason, and the
  handled marker moved.
- `test_public_record_is_sent[<id>]`: the same with the public fixture, using a core command
  that touched the public plugin's file. The fake transport records exactly one send.
- `test_rest_of_batch_is_sent[<id>]`: a batch of one private and one core record. One is sent
  and one is refused.
- `test_orphan_plugin_command_fails_closed`: `ghost-setup` with no `ghost` owner registered is refused
  with `source unknown`.
- `test_withheld_is_reported_once`: a second sync reports nothing and sends nothing.
- `test_refusal_holds_no_content` `[NOLOG]`: refusal JSON keys are exactly the `Refusal`
  fields, and no config value or env value from the fixture appears in the output.
- `test_every_network_module_is_inventoried`: every module under `src/dkify` that imports
  `urllib.request`, calls `task_sync._request`, `enrollment.call`, `control_plane.Client`, or
  spawns `git push` is either in `leak.INVENTORY_IN` or `leak.INVENTORY_NA`.
