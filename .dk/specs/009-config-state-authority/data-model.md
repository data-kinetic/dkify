# Data Model — Config and State Authority

## Part A — the config registry

One declaration per `.dk` config file. Nothing is inferred.

```python
@dataclass(frozen=True)
class ConfigFile:
    rel: str                  # ".dk/pipelines/auto.yaml"
    owner: str                # "dkify.pipeline.auto" — the module that reads it
    scope: Scope              # "project" (.dk/…) | "machine" (~/.dk/…)
    schema: Schema | None     # additionalProperties: false (D104).
                              # None = registered, not yet typed; the loader
                              # migration that owns it types it (Phase 2)
    seeded: bool              # scaffold writes it; user may edit
    generated: bool           # dkify owns it; user edits are overwritten
    path_env: str | None      # DK_NAMESPACE etc. — relocates the whole file
    version_key: str | None   # versioned files degrade in one direction only
    version: int | None
    migrations: tuple[Migration, ...]
    record: str | None        # append-only record type; D-A decides its
                              # authority in Phase 5, not here
```

### Field types (FR-002)

| Type | Resolves against | Failure mode |
|---|---|---|
| `command-id` | installed command catalog | error; suggests closest match |
| `agent-id` | `dkify.agents.INTEGRATIONS` | error |
| `model-alias` | `.dk/models.yaml` `models:` | error |
| `path` | project root | error if absent and `must_exist` |
| `duration` | integer seconds or `30s`/`5m` | error |
| `enum` | declared members | error; lists members |
| `bool`, `int`, `str` | — | type error |

`command-id` is the type this spec exists for. Its resolver:

```
value -> normalize_command(value)
      -> if input was dotted: warn(file, line, old, new)
      -> if result not in catalog: error(file, line, closest_match)
```

### Provenance

Every resolved value carries where it came from, so `explain` is a lookup
rather than a re-derivation.

```python
@dataclass(frozen=True)
class Resolved:
    value: Any
    layer: Literal["default", "file", "env", "flag"]
    source: str | None        # absolute path, for layer == "file"
    line: int | None
```

### Precedence (D103)

```
packaged default  <  ~/.dk/<file>  <  .dk/<file>  <  DK_<PATH>  <  --flag
```

Project scope beats machine scope where a key is declared in both, and
`explain` names the scope as well as the file. Nothing overlaps today.

`DK_` env names are derived from the dotted key path, uppercased, `.` -> `_`
(`distributor.gates_path` -> `DK_DISTRIBUTOR_GATES_PATH`). Declared, not
guessed.

---

## Part B — state authority

### The split (D106)

| Fact about a task | Authority | Store | Committed? |
|---|---|---|---|
| id, description, dependencies | `tasks.md` | markdown | yes |
| `[model:alias]` marker | `tasks.md` | markdown | yes |
| stage membership | `stage-status.md` | markdown | yes |
| **tick / done** | **`work_items`** | SQLite | no |
| outcome, error | `work_items` | SQLite | no |
| run_id, agent, model | `runs` | SQLite | no |
| who decided, and how | `work_items.actor` / `.source` | SQLite | no |

The checkbox in `tasks.md` is a **rendered projection** of `work_items.tick`
(D107). It remains in the committed file because a human reading a diff needs
it; it is not read as truth.

### `work_items` — added columns

Existing columns (`feature`, `task_id`, `stage`, `tick`, `outcome`, `run_id`,
`error`, `updated_at`) gain:

```sql
ALTER TABLE work_items ADD COLUMN actor  TEXT;   -- who caused the transition
ALTER TABLE work_items ADD COLUMN source TEXT
    CHECK (source IN ('run','manual','reconcile'));
ALTER TABLE work_items ADD COLUMN line_sha TEXT; -- sha256 of the rendered line
```

And one new table, one row per feature:

```sql
CREATE TABLE IF NOT EXISTS task_files (
    feature    TEXT PRIMARY KEY,
    rel        TEXT NOT NULL,        -- ".dk/specs/<feature>/tasks.md"
    tasks_sha  TEXT NOT NULL,        -- sha256 of the file as last rendered
    rendered_at TEXT NOT NULL
);
```

### Transitions

```
implement/swarm completes T014
  -> one operation:
       UPDATE work_items SET tick=1, outcome='done', run_id=?,
              actor=<agent>, source='run', line_sha=?
       re-render the T014 line in tasks.md (mark only)
       UPDATE task_files SET tasks_sha=?, rendered_at=?
```

```
human ticks T014 by hand
  -> next load: file sha != task_files.tasks_sha
  -> diff located to the T014 line by line_sha
  -> recorded: tick=1, outcome='done', actor=<git user or $USER>,
               source='manual'
  -> status reports T014 done (manual)
```

```
tasks.md says done, ledger has no successful run, no manual verdict
  -> `dkify store status` reports both sides, exits non-zero (D109)
  -> nothing is overwritten
```

### What does not change

- `runs`, `gates`, `events`, `model_*`, `mesh_*` tables.
- The `dk.run.sync.v1` projection to Carbon (D110).
- `_TASK_LINE` and its capture groups — reused verbatim for re-render (FR-017).
- `.gitignore`: SQLite stays out of git. The committed artefact remains the
  rendered markdown, which is what a human reviews.
