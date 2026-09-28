# Binding global constraints

- **Consumers are live.** DK-OS-v3 and dk-alchemy run 3.0.0rc1. Every change to what `upgrade` writes, deletes or migrates needs all of the following:
  - it is exercised against `tests/fixtures/scaffold-3.0.0rc1.tar.gz` (Task 1) and the existing 2.5.1 and 2.6.0 fixtures;
  - `upgrade --check` exits 1 and names each pending change, and writes nothing (the tree hash is identical before and after);
  - a real `upgrade` followed by `upgrade --check` exits 0;
  - YAML edits go through `config/yaml_write.py`, so comments and layout survive, and a test asserts that a comment survives.
- **Never silently replace user work.** An edited file that dkify retires is backed up under `.dk/.upgrade-backup/<UTC-stamp>/<rel>` (a vendored tree) or moved to `.dk/overrides/` (a command body), and it is reported by name. Only bytes dkify is known to have shipped are deleted: a manifest sha, a `RETIRED_VENDORED_FILES` hash, or a `KNOWN_PRISTINE_UNTRACKED` hash.
- **`scripts/verify-installed-standalone.py` must pass after every PR.** Task 8 adds a from-wheel distributor variant. There is no network under the socket ban, and the startup refresh must be a no-op there (Task 15).
- **The CI-form suite must pass.** Only `test_doctor::test_a_venv_behind_the_declared_dependencies_is_reported` may fail locally.
- **The execution contracts are frozen:** `dk.execution.v2`, `dk.run.sync.v2` and `dk.routing.v1` stay byte-identical. The wheel-digest trust (Task 12) adds no request field.
- **dkd stays standalone.** Standalone means importable with the stdlib plus PyYAML and no dkify. Shared logic lives in dkd, and dkify loads it through `pipeline/retry_policy.py:packaged_dkd_module`; dkd never imports dkify.
- **Attribution on every commit:**
  - author `Dkify by Data Kinetic <dkify@datakinetic.com>`;
  - the message ends with `Buy the ticket. Take the ride.`, a blank line, then `Co-Authored-By: Dkify <dkify@datakinetic.com>`;
  - no Claude, GPT or other agent co-author line and no "Generated with" line;
  - never write the CI-skip token.
- **Fail first.** Each task's new tests fail on the previous task's HEAD and pass after it.
- **One PR per group.** PRs land in order, and main is releasable after each (the ordering table explains why).
- **Scaffold commits are clean (principles §7).** The dogfood `.dk/config.yaml` bump in Task 7 is its own commit with only that file.


## Approved overrides


These amendments take precedence over conflicting examples below. Approved by the
owner after review against `a040bfd`; implementation branch: `feat/hygiene-batch`.

**Owner scope update during implementation:** only **claude, codex, goose** are
supported going forward. This supersedes the Cursor-experimental decision and
every future all-seven-agent matrix below. Historical fixtures keep their original
agent lists. After behavior characterization (Tasks 1–4), PR 2 contracts the active
agent catalog, CLI/help, docs and test matrix to these three before scaffold pruning.
Upgrade migrates unsupported configured project targets and retires pristine
generated surfaces with the same hash guards; locally edited surfaces are preserved
and reported. Direct API/dkd execution is an engine, not a retired agent target.
The owner's live-checkout `.gemini/` and `.opencode/` deletions are separate user work
and must not be restored or swept into implementation commits.

1. **Tasks 1–4:** use unique cache-copy destinations; regenerate volatile Goose
   output after copying and normalize only documented volatile fields in goldens.
   Preserve all init output when introducing the shared plan: retain compatibility
   writers until their artifact coverage exists. Explicitly test `init --force`.
   Golden capture is characterization, so it passes before refactoring.
2. **Tasks 5–6:** update dkd package metadata with the README move, rewrite moved
   tests' source roots and verify packaging in the same group. Generate retirement
   hashes from pinned release history, never arbitrary local refs; ordinary tests
   must work in a shallow clone. Hash guards and preservation of user work remain
   mandatory.
3. **Tasks 7–9:** migrate `runtime/direct.py` together with distributor callers.
   Central runtime installation needs locking, atomic publication and invalidation
   for package/dependency metadata as well as source and interpreter identity.
   Advance a project's version pin only after required migrations succeed.
4. **Tasks 10–12:** use `command_bodies.py` rather than collide with the existing
   `commands.py:resolve`. Represent legacy provenance explicitly; preserve edited
   bodies before rendering, including unmanifested bodies and existing override
   collisions. Prove the resolved body reaches Goose even with a stale recipe.
   Update `scaffold/context.py` and command prose, not just context templates.
   Bake the trusted digest into the runner image, carry it through the sanitized
   server-to-worker environment, and exercise that boundary. Request-controlled
   credentials must not override image trust.
5. **Tasks 13–14:** preserve the real schemas: `models:` wraps model rows; prices
   use `prompt_per_mtok`/`completion_per_mtok`; gates use `command`. Extend typed
   resolution/provenance and include all readers, configured prices paths, reviewer
   settings, and empty/missing gate semantics. Capture migration baselines with
   legacy loaders; distinguish legacy full files from sparse files explicitly and
   derive deleted-gate tombstones before applying inheritance.
6. **Task 15:** preserve provider probes in `sync-models`. Refresh OpenRouter
   catalogue metadata/prices for configured models, not silently choose new model
   IDs. Explicit offline gates make zero calls; network failures may attempt one
   bounded fetch and preserve the last valid cache. Checks, hooks and MCP startup
   must remain side-effect-free; diagnostics go to stderr, never protocol stdout.
7. **Tasks 16–17:** preserve remote `auth mcp` target/credential/print contracts;
   consolidate shared rendering primitives only where equivalent, deferring module
   retirement if needed. Consolidate helpers through compatibility tests and
   adapters, preserving rollback safeguards and the strongest required durability.
   Definition-name scans alone are not acceptance evidence.
8. **Delivery:** retain six locally verified groups on the feature branch. Do not
   merge or publish releases as part of local implementation. Issue closures,
   comments and re-scoping in Task 20 are a separate approval operation; prepare
   the concrete proposed changes for review instead. Every group must leave the
   branch releasable and pass installed-wheel acceptance before advancing.
