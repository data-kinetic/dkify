# Data model — 030-dkv3-fortnight

Every entity below extends something that already exists. Schema contracts are in
`contracts/`. Python dataclasses are the source of truth; `python -m dkify.schemas` generates
the JSON Schemas (research R1).

## Stage (extends `pipeline/stage.py` `Stage`) — Stage 2

| Field | Type | Source | Notes |
|---|---|---|---|
| `number` | int | `## Stage N — title` heading | unchanged |
| `title` | str | heading | unchanged |
| `mark` | `✅ ⏳ ⏸ ⛔` or empty | heading | unchanged; **the claim** |
| `evidence` | `StageEvidence \| None` | the first `**Closed by**:` line in the stage section | new |
| `closure` | `verified \| claimed \| unverifiable \| contradicted \| open` | derived (below) | new, computed at read time and never stored |
| `closed` | bool | `mark == "✅"` | **unchanged** (FR-024, research R2) |
| `verified` | bool | `closure == "verified"` | new |

**Closure derivation** (FR-022). It is evaluated in order, and the first match wins:

| # | Condition | closure |
|---|---|---|
| 1 | mark ≠ ✅ | `open` (evidence, if any, is still reported in v2) |
| 2 | ✅ and no evidence | `claimed` |
| 3 | ✅, evidence, `git cat-file -e <sha>^{commit}` fails | `unverifiable` (remedy: `git fetch`) |
| 4 | ✅, evidence, SHA not an ancestor of the default branch, **or** `ci_conclusion ≠ success` | `contradicted` |
| 5 | otherwise | `verified` |

Evidence branch, first match wins: `dkify feature verify --branch <ref>`, then `stage_evidence.branch` in `.dk/config.yaml`, then `origin/HEAD`, then `main` (added in review of #507: 3.x stages merge into `release/3.0` once `main` is the 3.5 rebuild). With no git repository, every ✅ stage with
evidence is `unverifiable` and the reason says so.

## StageEvidence (new) — Stage 2

| Field | Type | Validation |
|---|---|---|
| `sha` | str | `^[0-9a-f]{40}$` (40-hex; a short SHA is resolved to full before writing) |
| `ci_url` | str | `^https://` |
| `ci_conclusion` | str | GitHub's vocabulary, passed through: `success, failure, cancelled, timed_out, skipped, neutral, action_required, stale` |
| `recorded_at` | str | RFC 3339 UTC, `Z` suffix |
| `source` | `gh \| actions \| manual` | `manual` appears in the line; `gh` and `actions` are implicit |

**Line grammar** (one per stage, FR-021):

```
**Closed by**: <sha> · CI <ci_url> · <ci_conclusion> · recorded <recorded_at>[ · source: manual|actions]
```

Placement: the line goes immediately after the stage's `**Exit gate**:` line, or after the
heading when there is none. Re-recording the same evidence — `(sha, ci_url, ci_conclusion, source)`, only the recording time differing — is a no-op (a changed URL or source replaces the line; review of #507). Different
evidence replaces the line, and the old line goes to stderr.

## StageStatus v2 view — Stage 2

`StageStatus.to_dict_v2(feature)` = `to_dict(feature)`. Each stage object also gains:

- `closure`;
- `evidence`, which is `null` or `{sha, ci_url, ci_conclusion, recorded_at, source}`.

The top level adds `default_branch` (the ref judged, or `null` without git). `schema` is
`dk.stage-status.v2`. Contract: `contracts/dk.stage-status.v2.md`.

## Plane stage work item — Stage 1

| Field | Value |
|---|---|
| `local_ref` | `stage:<feature>/<n>` (maptable key; never matched by title, A-002) |
| `plane_type` | `work_item` |
| `name` | `<feature> · Stage <n> — <title>` (create only; a linked item keeps its name) |
| `parent` | the feature's epic id (`feature:<feature>` maptable row) |
| `state` | `verifying` state id when `closure ∈ {verified}` (or ✅ with `closure_source: mark`); else `doing` if any child task is ticked; else `todo` |
| labels | `dk:managed`; `dk:verifying` when the project has no Verifying state |

Task work items gain `parent = stage:<feature>/<n>`'s plane id when the stage view mapped the
task (`task_parents_mapped`). A ticked task maps to `verifying`, never `done`.

**Binding options** (in the `plane:` config block, `init.py` defaults):

| Key | Default | Values |
|---|---|---|
| `stage_maps_to` | `work_item` | `work_item`; `cycle` is unsupported (doctor error; upgrade migrates the unedited default) |
| `stage_items` | `create` | `create \| link-only` |
| `labels.verifying` | `dk:verifying` | label name |
| `state_map.verifying` | `Verifying` | state name |
| `state_map.verifying_label_fallback` | `true` | bool |

**Done guard state**: the schema cache gains `completed_ids`, a list of state ids in group
`completed`. Any write whose payload `state` is in it raises `DoneStateRefused`.

## Sync row (extends `operational_run_sync`) — Stage 4

No column is added. Recurrence is derived when it is needed:

| Derived | Definition |
|---|---|
| `recurrence(run, dest)` | `count(*)` of rows with `state = 'accepted'` for `(json_extract(payload,'$.run.run_id'), destination)` |
| "later accepted differs" | ∃ an accepted row with `rowid >` the matching row's and a different `mutation_id` |

State transitions are unchanged (`pending → accepted | held | rejected | superseded`, and
`superseded → pending` on revival). A recurrence adds a **new** `pending` row. It never mutates
an accepted one (`[IMMUT]`).

The recovery pass reads `LedgerStore.index()`. Candidates are rows with `ended_at` set,
`dry_run = false`, and no `operational_run_sync` row whose `$.run.run_id` matches for the
bound destination.

## Attribution rule (reuses `attribution.Attribution`) — Stages 5 and 6

Unchanged: `identity`, `trailer`, `banned`, `source`, `error`, `mode`.

**New derived output** — `finalize_message(message, root) -> (message', warnings)`:

| Input region | Banned match | Configured trailer |
|---|---|---|
| trailer block (git trailer rule, research R9) | line removed and warned | every copy removed, then appended once |
| body | warned only, bytes unchanged | untouched |
| `mode == "none"` | nothing | nothing |

The Stage 6 T244 edit touches `## Rationale` only. The invariant is `_parse(template) ==
(DEFAULT_IDENTITY, DEFAULT_TRAILER, DEFAULT_BANNED)`.

## Plan-gate resolution (Stage 3)

| Input | Source | Output |
|---|---|---|
| `DK_FEATURE` | env (exported by `dkify implement`) | `requested` |
| `feature/<name>` branch with `.dk/specs/<name>/` | `git branch --show-current` | `branch` |
| exactly one spec dir | filesystem | `only` |
| anything else | — | none, which means the branch-plan rule applies |

**Branch plan** (A-004): a path under `.dk/plans/*.md` (not README), `.dk/bugs/*/report.md`,
`.claude/plans/*`, `todo.md` or `*.plan.md` that is in `git diff --name-only <merge-base>` or
is untracked.

## Enforcement claim (new, doctor-only) — Stage 6

| Field | Type | Notes |
|---|---|---|
| `claim` | str | the sentence as the render function emits it |
| `source` | `_discipline_lines \| _attribution_lines \| active_tags \| agents` | the render function it came from |
| `artifact` | str | what backs it, e.g. `.claude/settings.json → bash .claude/hooks/plan-before-edit.sh` |
| `backed` | bool | checked against the filesystem, `.dk/tags.yaml` and the doctor registry |

`scaffold/context.py` gains `enforcement_claims(project_root, agents) -> list[Claim]`. The
render functions (`_discipline_lines`, `_attribution_lines`) build their enforcement sentences
from that same list, so the text in the block and the claims doctor checks cannot drift apart.
Claims are never regexed out of the file. `backed = false` is a `warn` finding.

## Manifest entry (extends `.dk/manifest.json` rows) — Stages 5 and 6

| Field | Added by | Notes |
|---|---|---|
| `block_sha256` | Stage 6 (#430) | on the `CLAUDE.md` row only; the sha256 of the text between the `dk:generated` markers |
| `warned` | Stage 5 (#438.2) | on the `principles.md` row; the `_section_hash` of the edited §6 already warned about, so the same edit warns once |

Both keys are optional. An absent key reads as "not recorded", and the manifest schema number
is unchanged.
