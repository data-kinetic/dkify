# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->

## B002 — Frozen wire contracts cannot carry `<plugin>-<verb>` run records (Resolved)

- **Found**: /dk-plan, 2026-09-27. `dk.run.sync.v1/v2` and `dk.run.v2` pattern `run.command` as `^dk`, so US7's "the plugin's run records flow through the outbound paths" conflicts with SC-010.
- **Resolution**: D035. Public plugin command records are refused by name in 3.2. Core records that touch public plugin files are sent, which is the "public passes" case the tests use. DEP-2 or a later wire version lifts it.
- **Evidence**: `schemas/dk.run.sync.v2.json` `run.command.pattern = ^dk-[a-z][a-z0-9-]*$`; `run_sync.py:190-192`.

## B003 — The clarified content-hash layout lets two trees collide (Resolved)

- **Found**: /dk-plan, 2026-09-27. Under Q1's `path, NUL, bytes` layout, the file pair `a`=`X`, `b`=`Y` produces the same bytes as the single file `a`=`Xb\0Y`.
- **Resolution**: D034 adds an 8-byte big-endian length per file. FR-021 and `data-model.md` §10 are updated.
