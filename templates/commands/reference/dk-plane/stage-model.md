# `/dk-plane` — stage items, linking and task items

Read this before `push`, `link` or `reconcile` on a project whose Plane items were seeded
by hand. The spine (`/dk-plane`, "The stage model") says what a stage item is; this says
who creates items, how hand-seeded ones are adopted, and what a validator-closed item means.

## Who creates items

`plane-cli` reads `plane.stage_items` and `plane.task_items` from the project's
`.dk/config.yaml` itself (run it from the project root, or pass `--config`). The flags
`--stage-items` / `--task-items` override the config for one run, and with neither the
default is `create`. This holds for `push`, `pull` and `reconcile`, so a bare `push` in
a `link-only` project cannot create items.

`plane.stage_items` decides who creates stage items: `create` (default) lets `push`
create one per unlinked stage; `link-only` updates only linked items and creates none,
not even the epic, and reports each unlinked stage or epic as `unmapped`, with the
`plane-cli link` command to run (`report.unmapped_remedy`). Under `link-only`, `push`
**refuses** while any stage or the epic is unlinked, dry run included: it writes
nothing, exits **7** (conflict, needs a human; error kind `unmapped`), prints each
`plane-cli link <ref> <PROJECT>-<seq>` on stderr, and carries the plan in the JSON
`partial` (`partial.report.unmapped_remedy`). Link the refs it names, then push again.
`pull` and `reconcile` list unlinked refs without refusing. Adopt a hand-seeded item for a stage with
`plane-cli link stage:<feature>/<n> <PROJECT>-<seq>`, and one for the feature's epic
with `plane-cli link specs/<feature>/ <PROJECT>-<seq>`.

Several stages may share one item (link each of them to it). `push` plans that item
once and never renames it; it is Verifying only when every stage sharing it is closed,
Todo only while none has started, and In Progress otherwise. Any other sharing (a stage
onto a task's or the epic's item) is refused.

`plane.task_items` decides whether tasks get items: `create` (default) gives each
`tasks.md` row a work item under its stage's item; `none` plans no task items, tasks
stay in `tasks.md`, and each stage item carries their progress (a ticked task puts its
stage In Progress).

## Cycles

Cycles are a planning tool, not a stage: the client emits one only when
`plane.cycles` declares it, and assigns no work item to it.

## An item the validator closed, or someone cancelled

An item already in a completed-group state (Done) belongs to the validator
(DKOSPLAT-57). `push` and `reconcile --merged` never patch its state or its labels; they
report it (`report.done_left_alone`, or `skipped` on the reconcile entry) and move on.
A rename or re-parent still lands. The Done guard refuses any write TO a completed state,
so dkify can neither set Done nor undo it.

An item in a cancelled-group state (by group, else the name "Cancelled") is left alone
the same way: no state or label write, reported as "already Cancelled; state left
alone" (`report.cancelled_left_alone`, or `skipped`). Writing TO a cancelled state is
not refused: dkify's own mapping never resolves to one, and a hand-written manifest may
cancel on purpose.
