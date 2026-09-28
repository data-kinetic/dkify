# CLI Contract: vendored Plane client — stage work items (Stage 1)

This is the client under `templates/scaffold-orchestrate/plane/`, vendored into a project at
`.dk/plane/` and run as `plane-cli`. It adds no Plane surface to dkify core (#441).

## `plane-cli push [--dry-run] [--json]` and `/dk-plane populate`

The plan (`sync/plan.py` `build_plan`) now emits, per feature F:

| Action | `local_ref` | Payload |
|---|---|---|
| `create_epic` / `patch_epic` | `feature:F` | as today |
| `create_work_item` / `patch_work_item` | `stage:F/<n>` | `name: "F · Stage <n> — <title>"` (create only), `parent: <epic id>`, `state: <todo\|doing\|verifying id>` |
| `create_work_item` / `patch_work_item` | task ref | as today, plus `parent: <stage item id>` when mapped; ticked means `verifying` |

- There is never a `create_cycle` action (`generate.py`'s `DEFAULT_CYCLE` is removed).
- With `stage_items: link-only`, no stage item is created, and `report.unmapped` lists
  `stage:F/<n>`.
- The report adds `stage_source: dkify|headings`, `closure_source: evidence|mark`,
  `task_parents_mapped: bool`, and a reason when they are false or `mark`.
- A second identical run produces zero actions.

## `plane-cli link stage:F/<n> <PROJECT>-<seq>`

Resolves the work item by project `identifier` and `sequence_id`, then writes `maptable.upsert(
"stage:F/<n>", plane_type="work_item", plane_id=<id>)`. It exits 1 when the reference is
unknown and 2 when there is no binding.

## `plane-cli ref <work-item-id>`

Prints `<identifier>-<sequence_id>`, e.g. `DKOSPLAT-61`. `list_work_items` requests
`sequence_id`. `/dk-plane run` titles PRs `[<ref>] <conventional subject>`.

## Done guard

`PlaneClient._guarded_write` raises `DoneStateRefused` when the payload's `state` is in the
schema cache's `completed_ids`:

```
refusing to set <ref> to "<state name>" (Plane group: completed): only the validator
(DKOSPLAT-57) moves work to Done. dkify writes Verifying.
```

No HTTP request is issued. `push --dry-run` runs the same check against the planned payloads
and exits 1 on the first violation. A manifest asking for `state: Done` fails its dry run.

## `plane-cli doctor`

It adds one finding: `stage_maps_to: cycle` is unsupported (error). The remedy is `dkify
upgrade`, which migrates the old default.
