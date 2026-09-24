# Configuration

One registry declares every `.dk` config file, what it may contain, and which
layer wins. Before it there were sixteen configuration files, one reader module,
and thirty-one callers each carrying its own idea of what a missing or malformed
key meant — which is how `.dk/pipelines/auto.yaml` could name a command that did
not exist while `dkify doctor` reported `0 to fix`.

## The registry

`src/dkify/config/registry.py` holds one `ConfigFile` per file: its path, the
module that owns it, its schema, its scope, and — for append-only record stores —
which store actually holds the record.

| file | owner | typed | note |
|---|---|---|---|
| `.dk/config.yaml` | `dkify.config` | yes | seeded |
| `.dk/pipelines/auto.yaml` | `dkify.pipeline.auto` | yes | seeded |
| `.dk/gates.yaml` | `dkify.pipeline.gates` | yes | seeded |
| `.dk/models.yaml` | `dkify.agents.models` | yes | seeded |
| `.dk/tags.yaml` | `dkify.tags.model` | yes | seeded |
| `.dk/secrets.yaml` | `dkify.secrets` | yes | never rendered |
| `.dk/routing.yaml` | `dkify.routing` | no | |
| `.dk/prices.yaml` | `dkify.distributor` | no | seeded |
| `.dk/distributor.yaml` | `dkify.distributor` | no | seeded |
| `.dk/plane-bindings.yaml` | `dkify.packs.plane` | no | seeded |
| `.dk/integrations/plane/map.yaml` | `dkify.packs.plane` | no | |
| `.dk/debug-e2e-config.json` | `dkify.check` | no | seeded |
| `.dk/debug-sweep-config.json` | `dkify.check` | no | seeded |
| `.dk/manifest.json` | `dkify.scaffold.manifest` | no | generated; fails closed on its own |
| `.dk/runs` | `dkify.ledger.store` | no | record `dk.run.v1` |
| `.dk/telemetry/sent.jsonl` | `dkify.telemetry.journal` | no | record `dk.telemetry.sent.v1` |
| `~/.dk/namespace.yaml` | `dkify.namespace` | yes | machine scope |
| `~/.dk/sessions.jsonl` | `dkify.sessions` | no | machine scope, record `dk.session.v1` |
| `~/.dk/credentials.json` | `dkify.auth` | no | machine scope, never rendered |

**Untyped is declared debt, not an oversight.** `tests/test_config_registry.py`
pins the exact set, so a file cannot quietly join it.

## Precedence

Fixed, declared, and the same for every module:

```
packaged default  <  ~/.dk/<file>  <  .dk/<file>  <  DK_<PATH>  <  --flag
```

Environment names are derived, never invented: the dotted key uppercased, `.` to
`_`, prefixed `DK_`. So `distributor.venv_path` is `DK_DISTRIBUTOR_VENV_PATH`.
`dkify config explain` prints the variable that *would* win whether or not it is
set, because half of answering "why is this value that" is saying how to change it.

## Field types

Declared once, in `src/dkify/config/types.py`, and checked on every read.

| type | accepts | notes |
|---|---|---|
| `str`, `int`, `bool` | the obvious | `int` takes optional bounds |
| `enum` | one of a closed set | the members are named in the error |
| `duration` | `30`, `30s`, `5m`, `2h`, `1d` | resolves to seconds |
| `path` | a path, project-relative | |
| `command-id` | a dk command | the reason this feature exists |
| `agent-id` | a configured agent | |
| `model-alias` | a key of `models.yaml` | |
| `opaque` | anything | for a shape a per-field schema cannot state |

`command-id` is the one that pays for the rest. It accepts `dk.specify`,
normalizes it to `dk-specify` and reports a deprecation; it refuses `dk-speciffy`
and names the closest real command. An undeclared key is an error, never ignored.

## Two reading modes

```python
load(rel, root)                 # fail-fast: the first bad value raises
load(rel, root, collect=True)   # collecting: every problem, best-effort value
```

They are different contracts, not different amounts of rigour. `auto.yaml` with
one bad command should stop rather than run five phases of six, so it is read
fail-fast. `tags.yaml` drops a malformed tag and honours the rest — "a broken tag
should not make the CLI unusable" — and `models.yaml` must not discard a project's
whole alias map over one typo, so both are read collecting.

In collecting mode a bad optional field falls back to its declared default and
reports; a row whose **identity** field is unreadable is dropped, because nothing
downstream can key on it; an unknown key reports without discarding the entry.

## Commands

```bash
dkify config get <key>            # one value, for $(...)
dkify config explain <key>        # value, layer, scope, file, line, env var
dkify config validate [file]      # every problem in every typed file
dkify config set <key> <value>    # project scope only, schema-checked
```

`get` and `explain` refuse a file declared secret outright rather than printing a
redaction — a command that sometimes prints `***` is one flag away from printing
the value. `validate` still works on those files: whether a file is *correct* is a
different question from what it holds.

`set` rewrites only the lines it has to. Comments, key order, quoting and every
other unrelated line are kept, so the commented gate examples `init` writes into
`.dk/gates.yaml` survive `dkify config set -f .dk/gates.yaml reviewer.enabled
true`. A key the file does not have yet is added at the end of its block. A list
is edited item by item: unchanged items keep their comments, changed items are
rewritten key by key, and only added or removed items are inserted or deleted (a
removed item's own inline comments go with it). If the file can't be edited safely this way — an
edit ruamel and PyYAML would end up disagreeing about, say — dkify falls back to
a plain rewrite (correct values, no comments) and says so on stderr rather than
failing silently. Reads still go through PyYAML; `ruamel.yaml` is used only to
write.

### File-qualified keys: `gates.yaml` and `distributor.yaml`

Without `--file`, a key's prefix picks the file:

| key | file | key inside it |
|---|---|---|
| `gates.<key>` | `.dk/gates.yaml` | `<key>` |
| `distributor.routing.*`, `distributor.policy.*`, `distributor.routes.*`, `distributor.escalation_chain.*` | the distributor.yaml that config.yaml's `distributor.config_path` names | the part after `distributor.` |
| anything else, including `distributor.mode` and the rest of config.yaml's `distributor:` block | `.dk/config.yaml` | unchanged |

config.yaml's `distributor:` keys (`mode`, `config_path`, `venv_path`, ...) and
distributor.yaml's sections (`routing`, `policy`, `routes`, `escalation_chain`) are
disjoint, and a test keeps them that way, so `distributor.mode` always means
config.yaml's switch. `explain` prints the file each key resolved to.

`set` supports these keys:

- `gates.reviewer.enabled`, `gates.reviewer.agent` (and the rest of `reviewer:`),
  checked against the registry's `GATES_SCHEMA`
- `gates.preset`: `python | ts | go | none` (see below)
- `distributor.routing.mode`, `distributor.policy.budget_usd_per_run`,
  `distributor.policy.max_parallel`
- `distributor.routes.by_task_kind.<kind>`: `<kind>` is a dkd task kind, and the
  value is an alias from the file's `models:` roster
- `distributor.escalation_chain.<kind>`: `<kind>` is an implementer kind, and the
  value is a list of roster aliases (`[sonnet, opus]`)

A distributor.yaml edit is checked key by key, and then the whole edited file goes
through dkd's own loader (`DistributorConfig.from_dict`). A value dkd would refuse
at run time, such as a reviewer alias on an implementer chain, is refused here too.
`config validate` checks distributor.yaml through the same loader.

**`gates.preset`** is read from the `gates:` list and is not stored in the file. It
is `python`, `ts` or `go` when the file holds exactly that preset's gates, `none`
when it holds none of them, and `custom` otherwise. Setting it replaces the
preset-owned gates (`ruff`, `mypy`, `pytest`, `eslint`, `tsc`, `vitest`, `vet`,
`gotest`) with the chosen preset's rows. These rows are the scaffold's own stubs, and
a test pins them to the template. The new rows go where the first old preset row
was, or just ahead of `jev` when there was none. The `jev` gate and the project's
own gates keep their places and comments, and comments that belong to the removed
rows go with them. Setting the preset the file already holds writes nothing. A
change that would remove or rewrite a gate needs `--force`; without it, `set`
names the gates it would replace and writes nothing.

Every one of these writes counts as a user edit, like a hand edit, so `dkify
upgrade` keeps the file and reports `kept your …`.

## What the build enforces

- **One reader per file** — `tests/test_no_adhoc_config_reads.py`. A registered
  path parsed outside `dkify.config` fails the build.
- **No key without a reader** — `tests/test_no_orphan_config_keys.py`. Dead config
  is a defect (D111), not clutter.
- **Every typed file resolves** — `doctor`'s DK006, generated from the registry,
  so a file typed later is checked the day its schema lands.

## Migration

`dkify upgrade` rewrites retired command spellings in project-owned config and
names each one. It edits the line rather than rewriting the file, so comments,
quoting and key order survive — a migration that reformats a hand-written file
while fixing one word in it is a bigger diff than the fix. A value that does not
resolve to a real command is left alone and reported by `dkify config validate`
instead, because rewriting a typo to the nearest match is a guess at intent.
