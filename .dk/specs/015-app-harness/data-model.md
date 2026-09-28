# Data Model: 015-app-harness

Python dataclasses are the source of truth. The exported JSON Schemas are built from the validator's constants (research R8). Every entity below is read-only input to dkify except the manifest row, the ledger run and the verify report.

## Entities

### AppHarness (`app_harness/model.py`)

Parsed from `harness/<name>/harness.yaml`. The file is validated against `dk.app-harness.v1` (see `contracts/dk.app-harness.v1.md`).

| Field | Type | Rule |
|---|---|---|
| `name` | str | Matches `NAME` (see grammar below) and equals the directory name (FR-003). Must not be reserved (FR-007). |
| `version` | str | Valid semver, parsed with `packaging.version.Version`. It is not compared against anything in 3.1. |
| `requires_dkify` | str | Parses as a `SpecifierSet` and is evaluated against `dkify.__version__` (FR-021). |
| `requires_plugins` | tuple[str, ...] | Schema-validated as a list of strings and not resolved (FR-001). |
| `cli` | `HarnessCli \| None` | Optional. When present, `command` is a non-empty argv list of non-empty strings, and `contract == "dk.app-harness-cli.v1"`. |
| `skills` | tuple[Skill, ...] | At least one skill. No verb may repeat (FR-006). |
| `rules` | str \| None | A path inside the harness that must exist (FR-004). |
| `gates` | tuple[str, ...] | Schema-validated and not executed in 3.1. |
| `root` | Path | `harness/<name>`. This is the absolute path used for resolution. It is never written. |
| `manifest_path` | str | The repo-relative `harness/<name>/harness.yaml`. |

The keys `lane` (per skill) and `worktree_setup` are accepted and ignored, and are not stored. Any other key is an error.

### Skill

| Field | Type | Rule |
|---|---|---|
| `verb` | str | Matches `NAME`. |
| `source` | str | The path relative to the harness directory, which must resolve inside it (FR-004). |
| `source_rel` | str | The repo-relative path, for example `harness/dataset/skills/onboard/SKILL.md`. It is recorded in the manifest's `source` field. |
| `description` | str | Taken from the SKILL.md frontmatter `description` and stripped. It must not be empty (FR-005). |
| `command_id` | str | `f"{harness.name}-{verb}"`, at most 64 characters (FR-006, amendment A001). It is also the invocation and the render path component. |

### Grammar and reserved names (`app_harness/validate.py`)

```
NAME          = [a-z][a-z0-9]*(-[a-z0-9]+)*      # A001: no trailing '-', no '--'
COMMAND_ID    = NAME "-" NAME, len <= 64          # ownership comes from the registry, not this shape
RESERVED      = {"dk"} ∪ names starting "dk-" ∪ core verbs {v | "dk-" v ∈ catalog}
                ∪ {"plane","hubspot","google","slack","plaid"}
NO_ALIAS      = no COMMAND_ID may equal a core verb (the bare alias of a dk-<verb>)
CI_SKIP_TOKENS = "[skip ci]", "[ci skip]", "[no ci]", "[skip actions]", "[actions skip]", "***NO_CI***"
CI_SKIP_LINE   = ^\s*skip-checks:\s*true\s*$     (multiline)
```

- All CI-skip matching is case-insensitive (FR-025).
- A name containing a dot cannot occur, because `NAME` has no dot.
- `COMMAND_ID` has the same shape as a hyphenated core bare alias (none exists today; a future `dk-release-notes` would have the alias `release-notes`) and as another harness's ID (`data` + `set-onboard` against `data-set` + `onboard`). That is why ownership is decided by the registry and why both cases are collisions (FR-008, FR-032).

### HarnessError

`HarnessError(harness: str, where: str, message: str)`, for example `("dataset", "skills[2].source", "path escapes harness/dataset via symlink")`. Validation returns `list[HarnessError]` and never raises on the first error.

### App render artifact (a `refresh.Artifact`)

| Field | Value |
|---|---|
| `rel` | `integration.command_path(root, skill.command_id)` relative to the root: `.claude/skills/<id>/SKILL.md`, `.codex/skills/<id>/SKILL.md` or `.goose/recipes/<id>.yaml` |
| `kind` | `"generated"` |
| `render` | `INTEGRATIONS[agent]().render_command(skill.command_id, skill.description, body)`, the call `build_pack_plan` already makes; for goose also `escape_body_braces=True` (research R13) |
| `source` | `skill.source_rel` |
| `source_sha256` | **new field**, `Resolved.sha256`, the hash of the whole SKILL.md |
| `owner` | `f"app:{harness.name}"` |
| `agent` | the agent name |

`refresh.Artifact` gains `source_sha256: str | None = None`, and `refresh._record` copies it into `Entry.source_sha256`. Core and pack artifacts leave it `None`, so their manifest bytes are unchanged (SC-006).

### Manifest row (`scaffold/manifest.Entry`, existing)

An `app:` row is an ordinary `generated` row:

```json
".claude/skills/dataset-onboard/SKILL.md": {
  "sha256": "<rendered bytes>",
  "class": "generated",
  "source": "harness/dataset/skills/onboard/SKILL.md",
  "source_sha256": "<SKILL.md bytes>",
  "owner": "app:dataset",
  "agent": "claude",
  "version": "3.1.0"
}
```

There is no schema bump, because every field already exists in `Entry`.

### Ledger run (`ledger/schema.Run`, existing)

`Run.command` holds the resolved command ID. At every read and write site it passes through `command_names.command_id(value, registry)`, never directly through `normalize_command` (research R5, R11). Historical rows keep the ID they were stored with, including a pre-3.1 dotted pack ID. `dk.run.v1.command` is a free string, so the schema is unchanged.

### Command registry (`command_registry.py`, new)

| Field | Type | Rule |
|---|---|---|
| `Owner.kind` | str | Open set. 3.1: `core`, `pack`, `app`. Spec 016 adds `plugin`; 3.4 adds `harness`. |
| `Owner.name` | str | The namespace: `dk` for core, the pack slug, or the harness name. |
| `ids` | frozenset[str] | The owner's dashed command IDs. |
| `aliases` | dict[str, str] | Legacy spelling → ID. Only packs have aliases (`cap.setup` → `cap-setup`). Core keeps its aliases inside `normalize_command`. |

`Registry.register(owner, ids, aliases)` refuses a namespace or ID another owner holds. `Registry.resolve(value)` returns `Resolution(id, owner | None, via)`, where `via` is one of `core`, `exact`, `alias`, `unknown` (FR-031).

### Verify report (`app_harness/verify.py`)

```
VerifyReport(harness: str, checks: list[Check])
Check(id: "a"|"b"|"c"|"d"|"e", status: "pass"|"fail"|"n/a", failures: list[str])
```

The command's exit code is 0 when every check in every report is `pass` or `n/a`, 1 when any check fails, and 2 when verify cannot run (an unknown harness name, no `.dk/`, or a corrupt or future manifest), which produces no report.

## State transitions: one app render across upgrades

| Before | Trigger | `refresh.classify` result | Upgrade does | `upgrade --check` | verify (c) |
|---|---|---|---|---|---|
| absent, no row | first upgrade | ADD | write and record | drift | fail (missing) |
| file == row == render | none | UPTODATE | nothing | clean | pass |
| file == row, render moved (SKILL.md edited) | upgrade | UPDATE | rewrite and re-record | drift, stale | fail |
| file ≠ row, render unchanged | a hand edit | LOCAL | keep and report | clean | **fail** (Q1) |
| file ≠ row, file == render | converged | CONVERGED | re-record | clean | fail |
| file ≠ row ≠ render | edit and source move | CONFLICT | keep (`--force` backs up and overwrites) | drift | fail |
| file present, no row | a hand-made file | UNTRACKED | keep (`--force` backs up and overwrites) | drift | fail |
| row present, skill removed or harness deleted, file == row | upgrade | orphan: removed | unlink and drop the row | drift, prune | fail |
| same, file ≠ row | upgrade | orphan: kept | keep the file and row, and report | reported | fail |
| harness invalid or `requires` unmet | any | none | **block**: exit 1 and write nothing | exit 1 | fail (a) or (b) |
