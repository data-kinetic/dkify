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
- `stage_items` and `task_items` resolve as: the flag, else `plane.*` in `--config`
  (default `.dk/config.yaml`, relative to the project root), else `create`. The same
  holds for `pull` and `reconcile`.
- With `stage_items: link-only`, no stage item and no epic is created. `report.unmapped`
  lists each unlinked `stage:F/<n>` (and `specs/F/`), and `report.unmapped_remedy`
  gives the `plane-cli link <ref> <PROJECT>-<seq>` to run for each. While either list is
  non-empty, `push` and `sync` **refuse**, dry run included: no write, exit **7**
  (`EXIT_CONFLICT`, conflict-needs-human; error kind `unmapped`, `UnmappedRefused`),
  each remedy line on stderr, and the plan and report in the error envelope's
  `partial`. `pull` and `reconcile` report the same lists without refusing.
- The report adds `stage_source: dkify|headings`, `closure_source: evidence|mark`,
  `task_parents_mapped: bool`, and a reason when they are false or `mark`.
- A second identical run produces zero actions.
- With `task_items: none` (`--task-items none`), no task item is planned; each stage
  item's status carries its tasks' progress.
- An item already in a completed-group state is left alone: no `state` or `labels` in
  its payload, and `report.done_left_alone` lists `{local_ref, plane_id, reason:
  "already Done (validator-owned); state left alone"}`. `reconcile --merged` marks such
  an item `skipped` with the same reason.
- An item in a cancelled-group state (by group, else the names "cancelled"/"canceled")
  is left alone the same way: `report.cancelled_left_alone`, reason "already Cancelled;
  state left alone". A write TO a cancelled state is not refused.
- Several stages linked to one item produce one patch, never a rename. Its status is
  `verifying` when every sharing stage is, `todo` while none has started, else `doing`;
  `report.shared_stage_items` lists them.

## `plane-cli link <stage:F/<n> | specs/F/> <PROJECT>-<seq>`

Checks the bound project's `identifier`, fetches the item with `GET workspaces/<slug>/
work-items/<PROJECT>-<seq>/`, then writes `maptable.upsert(<local ref>, plane_type=
"work_item" | "epic", plane_id=<id>)`. Several stage refs may share one item; any other
sharing exits 7. It exits 1 when the reference is unknown and 2 when there is no binding.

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
