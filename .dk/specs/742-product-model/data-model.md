# Data model: 742-product-model

Nothing new is stored outside committed markdown. The model is `.dk/model/<area>.md` files (`contracts/node-format.md`). Everything below is computed on each run and never cached.

## Entities

### Area file

| Field | Source | Rule |
|---|---|---|
| `area` | the file stem | `^[a-z0-9][a-z0-9-]*$`; any other file in `.dk/model/` is ignored with a warning |
| `prefix` | `area.upper()` | must not be one of `check.trace_prefixes` |
| `nodes` | the fact headings in it | ids unique in the file |

### Node

| Field | Source | Rule |
|---|---|---|
| `node` | `<area>/<id>` | cited this way by specs and shown this way |
| `claim` | the heading | one line |
| `line`, `end` | `ground.facts` | the heading's line and the node's last line |
| `for` | `For:` | optional |
| `by` | `Changed by:` | optional; one feature folder name |
| `cites` | its `Sources:` / `Proof:` lines | one or more; parsed by `ground.cite` |
| `problems` | `ground.facts`, plus the marker rule | a problem makes the node a finding |
| `state` | the worst of its lines' states (`ground.check`), `invalid` with a 741 problem, `unsourced` with no line | `invalid` < `unsourced` < `unknown` < `stale` < `fresh` |
| `reasons` | problems, then each line's reasons | printed by `model status` |
| `block` | its generated section | at most one: `cmd`, `body`, `digest` |
| `invariants` | `**<AREA>-<n>**` in its text | each with its first citation, its exemption, or none |

**State transitions** of a node:
- `fresh` → `stale`: a commit changes a cited path, or a cited path has uncommitted changes.
- `stale` → `fresh`: the node is checked against the code, its line cites HEAD (which holds the code), it is pinned and committed.
- `fresh` (pinned) → `fresh`: a squash merge drops the cited commit; the digest still matches HEAD.
- `fresh` (unpinned) → `unknown`: the cited commit leaves the clone and the line has no digest.

### Generated section

| Field | Rule |
|---|---|
| `cmd` | the start marker's command |
| `body` | the lines between the markers |
| `digest` | the end marker's 12 hex; equals `sha1(body)[:12]` unless the body was edited by hand |

Transitions: rendered (digest matches) → edited by hand (a finding) → rendered again by `dkify model render`. A config change committed without a render makes the node's first source line stale (a finding) until `render` re-cites it.

### Spec line

| Field | Rule |
|---|---|
| `changes` | the set of node ids in parts starting `changes` |
| `relies on` | the set of node ids in parts starting `relies on` |
| absent | the spec has no `**Product model**:` line |

### Feature, as the model sees it

| Field | Source |
|---|---|
| `name` | the folder under `.dk/specs/` |
| `finished` (on the default branch) | the default branch's `tasks.md` for it has rows, each done or held. With no default branch: its rows in this checkout |
| `done here` | its `tasks.md` in this checkout has rows, each done or held |
| `copies` | this checkout and every branch tip whose `.dk/specs` tree holds it; the first copy is its stance |

Transitions: open (not finished) → done here (FR-009 applies) → finished on the default branch (history: no rule, no overlap).

### Overlap

A node, two open features, and for each its kind (`changes` or `relies on`) and where it was found. It exists when at least one kind is `changes`. It is a warning only.

### Finding

A string (`contracts/cli.md`, Findings). Under `check.model = "error"` any finding fails the leg.

## Records written

- `emit.event("model.render", "<node>: rendered", node=<node>, digest=<digest>)` in `.dk/runs/events.jsonl`, once per rendered section. This file is per checkout and never committed.
- The area files themselves, written only by `dkify model render`, with temp-then-`os.replace`.

No other file, no cache, and no new path under `.dk/runs/`.
