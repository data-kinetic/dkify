# Guided upgrade walkthrough

The CLI and both canonical skills are implemented. This walkthrough documents the reviewed workflow; it does not authorize changes to a real installation or fleet. [UPGRADING.md](../../../UPGRADING.md#reviewed-upgrade) defines the measured automatic activation boundary and manual routes.

1. Run `dkify upgrade --check` to compare immutable installed/upstream identities, including same-version commit changes.
2. Run `dkify upgrade` on a terminal to select registered projects, review shared impact/settings/actions, go back or cancel. On pipes/JSON the default is check.
3. Alternatively save a private plan:

   ```bash
   dkify --json upgrade --plan /private/path/upgrade.json --all
   # Inspect selection, exclusions, findings, shared impact and action_digest.
   dkify --json upgrade --apply /private/path/upgrade.json --yes
   ```

4. Clear active work and unmet prerequisites before applying. `--all` grants no consent; `--yes` cannot waive stale inputs or ownership/recovery checks. Applying pins the reviewed target rather than resolving its ref again.
5. Read per-root `verified`, `deferred`, `blocked`, `awaiting-trust` or `failed` outcomes, retained warnings and excluded-root compatibility uncertainty. Required doctor/sync proof and exact hook trust cannot be inferred from installation success.
6. Use `$dk-upgrade <plan-or-run-path>` for separately reviewed alignment repairs. Optionally invoke `$dk-memory-audit <scope and report destination>`; it reports recommendations without rewriting source memories.

A nonzero plan can still be useful. Changed inputs need a fresh plan/review. Supported interrupted runs use `--resume RUN_ID --yes` or `--rollback RUN_ID --yes`; restored runs require a fresh plan for forward work. A completed replay verifies target/postimages and makes no further migration changes. If the CLI cannot start, review and execute the exact run-root `recovery-command.txt` using its retained external Python/controller. Recovery refuses unknown partial files and later edits; follow the documented manual conflict route, not a force overwrite.

Preparation verifies actual offline reconstruction before automatic activation. Tests use private temporary uv tool/bin/home/cache directories and synthetic registries; they do not upgrade the maintainer’s installation. Existing installer execution remains a separate noninteractive `setup --sync-all` path.
