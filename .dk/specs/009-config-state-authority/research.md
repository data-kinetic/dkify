# Research — Config and State Authority

All measurements taken 2026-09-19 against **installed dkify 2.5.1**
(`~/.local/share/uv/tools/dkify/lib/python3.12/site-packages/dkify`), in the
project `~/hydrogen`, immediately after `dkify upgrade` to 2.5.1.

> The checkout at `~/Code/dkify` is **2.2.0rc3** (`bf272cb`, 2026-09-14) and
> predates the rename entirely — it has no `command_names.py` and no
> `control_plane.py`. `git fetch` fails with `Invalid username or token`.
> Pull before implementing; these line numbers are 2.5.1's.

## R1 — the config layer is one file's worth of a layer

| Measure | Value |
|---|---|
| `config.py` | 105 lines, owns `.dk/config.yaml` only |
| Modules calling `yaml.safe_load` directly (excl. `templates/`) | **31** |
| Modules importing `dkify.config` | 22 |
| `.dk` config files referenced from code | **16** |

The sixteen: `config.yaml`, `gates.yaml`, `models.yaml`, `tags.yaml`,
`routing.yaml`, `prices.yaml`, `secrets.yaml`, `distributor.yaml`,
`extensions.yml`, `plane-bindings.yaml`, `pipelines/auto.yaml`,
`integrations/plane/map.yaml`, `debug-e2e-config.json`,
`debug-sweep-config.json`, `manifest.json`, `credentials.json`.

`config.py`'s docstring is worth quoting, because it already diagnoses this for
one file and then stops:

> "Before v1.0 four modules each did their own `yaml.safe_load` on this file and
> each carried its own idea of what a missing key meant. That is survivable
> while the file has three keys and fatal once it has a profile in it."

That is true of the other fifteen.

## R2 — the rename break, traced

`command_names.py` (2.5.1) is correct and complete:

```python
def normalize_command(value): ...   # "dk.plan" -> "dk-plan"
def to_v1_command(value):    ...    # back to dotted, for the frozen wire
```

It is called from **two modules**: `runs_cli.py:33`, `commands.py:54,58`.

`pipeline/auto.py:149` is the gap:

```python
phases.append(Phase(
    command=str(entry["command"]),   # <- no canonical_name()
    ...
```

Everything downstream compares dashed literals — `auto.py:345, 358, 359, 365,
435, 461`. With a project-owned `auto.yaml` still saying `dk.specify`:

- `:358` — `arguments = phase.arguments or (brief if phase.command == "dk-specify" else (feature or ""))`.
  Specify receives `feature or ""`. **The brief is dropped.**
- `:365` — clarify never gets its autonomous body.
- `:345` — the specify-resume guard never arms.

`dkify upgrade` rewrote `.dk/config.yaml` and `.dk/manifest.json`
(mtime 2026-09-19) and left `.dk/pipelines/auto.yaml` and `.dk/tags.yaml`
untouched (mtime 2026-09-14). Project-owned files naming commands were not part
of the migration.

**Reproduced:** with the dotted `auto.yaml` restored, `dkify check` printed
`120/120 checks passed — all good!` and `dkify doctor` printed
`0 to fix, 0 to look at`. `doctor.py` contains no reference to
`pipelines/auto.yaml`, `canonical_name` or `normalize_command`.

### Adjacent defects found while tracing

- `pipeline/auto.py:65` — `parent.get("command") not in ("dk-auto", "dk-auto")`.
  Duplicated tuple element; one was evidently meant to be the legacy `"dk.auto"`.
  `reconcile_phase` therefore cannot address a pre-rename pipeline run.
- `agents/goose.py:458` builds the slash-command block from
  `recipes_dir.glob("*.yaml")`, so **any orphan file in `.goose/recipes/`
  becomes a live slash command**. A stale `dk.status.yaml` survived the rename
  and was still registering `/dk.status`. `.goose/slash-commands.yaml` is not in
  `.dk/manifest.json` (188 entries), so `upgrade` could not prune it.
- `agents/goose.py:440` and the emitted `slash-commands.yaml` header still say
  `/dk.*`.

## R3 — config that is documented and dead

`.dk/extensions.yml` ships with:

```yaml
# hooks:
#   after_specify:
#     command: git.commit
```

Readers of `extensions.yml` in the codebase: `check.py:190` (existence only),
`scaffold/init.py:946` (copy), `scaffold/artifacts.py:46` (seeded list). **No
parser.** The `.goose/extensions.yaml` hits in `agents/goose.py` are a different
file — goose MCP extensions, unrelated.

`tags.yaml` `applies_to:` is parsed at `tags/model.py:278` into
`applies_to: tuple[str, ...]` and read by nothing.

## R4 — two authorities, one batch join

| Claim | Source |
|---|---|
| "Refresh work_items from tasks.md, stage-status.md, and sqlite runs." | `store/work.py:1` |
| "SQLite (`.dk/dkify.sqlite`, …) is the local run authority." | `docs/unified-runtime.md:3` |

So markdown owns task state and SQLite owns run state, and:

- `ingest_work()` is called from **`store/cli.py:99` and `store/cli.py:138`**
  and nowhere else. Not from `pipeline/implement.py`, not from `swarm.py`, not
  from `auto.py`. The read model is stale unless a human runs a store command.
- `.gitignore:14-15` excludes `.dk/runs/` and `.dk/dkify.sqlite`.
  `.dk/specs/*/tasks.md` is committed.

**Task state travels by git. Run state travels by HTTP sync to Carbon. There is
no transaction and no shared identity between the two transports.** Any headless
runner (see [010](../010-runtime-split/)) widens the gap, because the two halves
then also travel at different times from a different machine.

The symptom is already recorded, independently, in the hydrogen pack-catalog
kit's `memory/blockers.md` B001:

> "`dkify implement status` reports 64 pending tasks because the ledger counts
> unticked rows; it does not know the rows target another repo."

`store/work.py` reads `tick = 0 if m.group("mark") == " " else 1` — a checkbox,
with no notion of who ticked it or whether a run backs it.

## R5 — what the existing code already gets right, and should be reused

- `ledger/store.py` docstring states the durability posture explicitly (atomic
  `tmp` + `os.replace`, append-with-flush, `[NOLOG]` redaction) and contrasts it
  with the mesh's bare `write_text`. That posture is the one to extend.
- `run_sync.py` already has RFC8785 canonical bytes and `content_hash()`.
  FR-015's `tasks_sha` should use them rather than invent a hashing scheme.
- `pipeline/auto.py:55 reconcile_phase` is already the "audited operator verdict"
  pattern, with an allow-list of outcomes and a mandatory non-empty reason.
  The hand-tick path in FR-015 should follow it rather than invent one.
- `pipeline/gates.py:96 preflight` already solves the worktree-has-no-venv
  problem via `DK_VENV` (`gates.py:113`, set at `implement.py:365`). That seam
  is the right one for [010](../010-runtime-split/) and must not be regressed.
- `commands.py`'s frontmatter-is-the-declaration design is exactly the pattern
  this spec generalises to config: the declaration lives with the thing.
