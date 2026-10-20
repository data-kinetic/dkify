# Data model: 742-product-model

Re-scoped on 2026-10-20 against v3.9.0. The model's files are v3.9's (`src/dkify/ground.py:8-12`). This feature stores nothing new; it reads two more things and returns one more key.

## Entities

### Node (v3.9)

`.dk/model/<area>/<name>.md`, id `<area>/<name>`, read by `ground.nodes` (`ground.py:73-76`) into `{"path", "cites", "tests"}`.

| Field | From | 742 |
|---|---|---|
| `path` | the file, repo-relative | unchanged |
| `cites` | `**Cites**:`, comma-separated paths (`dir/` for a folder) | unchanged |
| `tests` | `**Tests**:`, comma-separated `path` or `path::name` | each entry must resolve, or the leg has a finding |

### Citation (v3.9, narrowed)

`[model: <area>/<name>]` in a `spec.md`. 742 requires the slash (`CITE`), so a lane marker `[model:<lane>]` is not a citation.

### The specs a check compares (742)

The set `mine`:
- the active feature (`features.active`: the branch, a swarm lane, or `.dk/runs/active-feature`);
- every feature `F` with a changed file under `.dk/specs/F/` (`tags.changed_files`: since the merge-base with the default branch, the working tree, the index and untracked files).

`ids` maps each id cited by a spec in `mine` to the feature that cites it. Another `NNN-*` ref's spec that cites an id in `ids` is an overlap.

### Shown node (742 adds `spec`)

The `show` result per node: v3.9's `id`, `path`, `cites`, `tests` and `last`, plus `spec`. `spec` is the first `.dk/specs/(NNN-…)/` path in the node's last commit, or null.

### Generated lines (project-owned)

Lines of a node between two markers that the project's renderer owns. They are not a dkify entity: dkify neither parses nor writes them. The node's `**Cites**:` names the renderer and its configuration, and a `command` tag runs the renderer's check (`contracts/node-format.md`).

## Records written

None. The commands keep v3.9's events (`model_init`, `model_render`).
