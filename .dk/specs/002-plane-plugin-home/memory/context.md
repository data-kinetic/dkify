# Feature memory: 002-plane-plugin-home

Short-lived context for this feature, read at the start of every session that works on it. The changelog (`changelog.md`) is the diary.

## Key constraints

- `.dk/memory/principles.md`; `AGENTS.md` conventions (stdlib only, tests unit + acceptance with `DKIFY_HOME` in a temp dir, never the real `~/.dk`).
- `CORE_LINES` is not raised (D004): `src/dkify/marketplace.py` keeps its line count.
- Decisions are never rewritten: D006 supersedes what D005 says about the plugin's home.
- No version bump (`AGENTS.md`: only when asked).
- Attribution: author `Dkify by Data Kinetic <dkify@datakinetic.com>`, trailer `Buy the ticket. Take the ride.` + `Co-Authored-By: Dkify <dkify@datakinetic.com>`.

## Important context

- The plane plugin lives in `data-kinetic/dk-harnesses` `plugins/plane`: PR #14 merged 2026-10-07 as `9060143d`, tag `plane--v0.1.0` on that commit, decision D025 there.
- Checked 2026-10-10: the four captured documents (`1`, `2`, `3`, `pointer`) are the same bytes in dkify (`tests/fixtures/stage-status/plane-plugin/`), in dk-harnesses at `plane--v0.1.0` (`plugins/plane/runtime/tests/stage/fixtures/stage-status/verified/`) and in dkify-marketplace-private #3 (`e551dbd`).
- The plugin's stage view is built by `dk_plugin_plane/stage/view.py` there (dkplane: `local/stageview.py`). A link-only push with an unlinked stage exits 3 there (dkplane: 7).
- What keeps the old name, and why, is the table "What stays" in `plan.md`.
- The owner's clone of this repository is `…/DataKinetic/dkify-repo` (origin `data-kinetic/dkify`); `…/DataKinetic/dkify` is another project.

## Open questions

- None.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Blockers: `memory/blockers.md`
