# Research: guided upgrade

**Date**: 2026-10-21 · **Status**: Recommendations for approval

Code baseline: `1ea45a5539023a11c795fddf99f7caea1d9c6e3c`. Links below deliberately reference that commit, so the proposal remains reviewable after implementation. Local facts are also recorded in [grounding](../../ground/upgrade.md).

## 1. Is another upgrade entry point justified?

**Decision proposed**: Yes, as a reviewable upgrade workflow built on existing installation and sync capabilities.

**Evidence**: [install.sh](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/install.sh) already clones upstream, stamps a build receipt, installs with uv and calls `setup --sync-all`. [setup/sync_registered](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/scaffold.py) already enumerates registrations and skips certain active projects. It lacks a reviewed fleet plan, durable recovery, explicit selection and complete per-setting outcomes.

**Rationale**: The value is safe coordination and visibility, rather than another command that simply reruns the installer.

**Alternatives**: Keep installer-only updates (insufficient selection/recovery); wrap `sync --all` in a skill (cannot safely replace its own runtime); fully autonomous agent updater (violates the agent-native boundary and obscures deterministic guarantees).

## 2. What does “latest” mean?

**Decision proposed**: Default to the trusted dkify upstream's `main`, resolve it once to a full commit and apply exactly that target. Show version and commit, allow explicit tag/commit selection, and require separate acknowledgement for a downgrade or a changed source. Never derive the tool source from a consumer project's Git remote.

**Evidence**: Current [release policy](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/AGENTS.md) distributes through main, with no wheels or GitHub Releases until the backlog is clear. [_build.json reader](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/__init__.py) identifies installed commits; the existing receipt lacks repository provenance. [`git ls-remote`](https://git-scm.com/docs/git-ls-remote) provides ref/object discovery; annotated tags need commit resolution rather than treating a tag object as a commit.

**Rationale**: A new main commit may ship changes without a version bump. Resolve/fetch/verify once so a moving ref cannot change an approved plan.

**Alternatives**: Semver-only detection (misses changes); latest release API (wrong distribution channel); arbitrary app origin (wrong repository); fetch main again during apply (changes the approved target).

## 3. Can uv replace the tool atomically?

**Decision proposed**: Use uv's supported installation interface, with candidate verification and a stable external bootstrap helper. Do not promise atomic replacement or move virtual environments into place. Prove recovery before enabling mutation.

**Evidence**: [uv tools](https://docs.astral.sh/uv/concepts/tools/) explains isolated tool environments and upgrade constraints. This installer uses a transient checkout followed by a forced install, so `uv tool upgrade dkify` alone is not a reliable exact-source contract. [uv storage](https://docs.astral.sh/uv/reference/storage/) separates tool environments and executable locations. [Python venv documentation](https://docs.python.org/3.14/library/venv.html) explains that environments should be recreated rather than moved or copied.

**Design inference**: Verify the candidate in a separate stable environment; retain the exact old package/source and dependency inputs needed to recreate it; keep a recovery helper outside the environment being replaced. The old process must hand off before replacement and target validation must run in a fresh process. A staged environment cannot be promoted by renaming it. Recovery must work after network loss and termination. How uv behaves at each interrupted replacement boundary is an implementation spike with injected failures, not an assumed guarantee.

**Alternatives**: Rename a staged uv environment (invalid path assumptions); execute curl-piped installer from the running tool (no durable handoff); claim a Git SHA alone is a complete offline rollback artifact (dependencies can be missing).

**Approval gate**: Unknown/editable/pip-managed installation provenance is preview-only initially. A failed recovery spike blocks automatic installation; do not weaken recovery claims to ship it.

## 4. What can sync and doctor already do safely?

**Decision proposed**: Reuse ownership-aware sync, but separate pure assessment from mutation and extract structured doctor findings. Do not parse doctor prose or equate a successful sync exit code with full alignment.

**Evidence**: [scaffold](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/scaffold.py) preserves edited generated files, protects managed AGENTS blocks and fails closed on corrupt ownership records. `sync --check` uses a dry transaction, but rendering may hydrate caches. Normal sync can retain refused files and still return zero. Its Transaction only retains rollback snapshots in memory. `setup` replaces central share, writes the shim and calls legacy purge, which is unsuitable as an unchecked upgrade primitive. [doctor](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/doctor.py) reports extensive diagnostics but lacks stable finding codes and a repair-action taxonomy.

**Rationale**: A read-only planner must restrict/cache its own assessments deliberately. Recovery needs a write-ahead journal beyond Transaction. Unknown legacy content must be preserved or quarantined with consent rather than passed through unconditional purge.

**Alternatives**: `setup --sync-all` unchanged (too broad); `sync --force` as universal cleanup (overwrites customization); doctor text matching (unstable contract).

## 5. What is machine-wide even when projects are excluded?

**Decision proposed**: Show shared-runtime impact separately from project-file selection. Check activity across registered main checkouts and their worktrees before activation; defer known active work. Unreachable or unregistered consumers remain an explicit compatibility uncertainty requiring acknowledgement.

**Evidence**: The [shim](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/scaffold.py) points to the installed interpreter; replacing that tool changes shared behavior. [`git worktree list --porcelain -z`](https://git-scm.com/docs/git-worktree) supports worktree inventory, including locked/prunable states. Do not prune an offline or locked worktree merely because its path is unavailable. [paths.connection_root](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/paths.py) makes DK-OS ops main-checkout-owned; those files must remain read-only.

**Additional gap**: `paths.central_current()` compares only VERSION. A newer build with the same version can use stale machine templates. Add a cheap build/content-identity receipt; do not hash the full share on every hook invocation.

**Alternatives**: Claim excluded projects are unaffected (false); add per-project runtime isolation now (major separate design); whole-home discovery (not authorized inventory).

## 6. How far should settings, agent updates and “scrub” go?

**Decision proposed**: Classify all settings and managed paths. Automatically apply only declared migrations with ownership proof. Keep inherited defaults inherited, show effective before/after values and origins, and preserve user-owned policies and overrides.

**Evidence**: [config](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/config.py) layers packaged, machine, server, project and local values, reapplying server locks. Extension tables are intentionally open. Target-supported agent choices currently include claude, codex and omp; discovering another binary does not establish support. [render](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/render.py) owns specific agent surfaces. CI workflow/pin seeding is one-time; updating tracked CI pins needs an explicit reviewed patch. Codex hook changes may require renewed `/hooks` approval, which no migration can grant for the user.

**Rationale**: Unknown does not mean obsolete. Filling every new default into every project freezes inheritance. Changing an agent, model, plugin, credentials or trust is a user decision, not a migration side effect.

**Alternatives**: Remove all unknown keys/directories (data loss); normalize every TOML file (comment loss); enable every newly supported agent (unwanted behavior).

## 7. How are old formats and folders advanced?

**Decision proposed**: Start with modern TOML projects. Detect true legacy YAML installs and describe the supported historical bridge, then add an explicitly gated bridge only if fixtures and recovery prove it. Allowlisted owned moves/removals use backups; never rewrite historical decision IDs or Git history.

**Evidence**: [UPGRADING.md](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/UPGRADING.md) documents retired adoption and the archived bridge. [paths.live_3x](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/paths.py) distinguishes an actual old install from an unrelated manifest. Current sync intentionally refuses the former.

**Rationale**: A claim to migrate every historical layout is not supportable without versioned migrators and fixtures. User-organized memory folders are not necessarily obsolete generated output.

**Alternatives**: Restore the retired adoption engine wholesale (core size and scope); generic folder rename/delete (no ownership proof).

## 8. Can the TUI remain dependency-free?

**Decision proposed**: Use a small optional curses interface on supported POSIX terminals, loaded only when invoked, with numbered line prompts as fallback and the same plan engine for NDJSON automation.

**Evidence**: [Python's curses guide](https://docs.python.org/3/howto/curses.html) documents the terminal library and its platform limitations. It does not provide a complete selection-widget framework; keyboard selection, resize handling and readable status must be implemented and tested.

**Rationale**: The repo permits stdlib plus narrowly scoped PyYAML. A simple four-screen flow needs no Rich/Textual dependency. Unsupported terminals must remain usable.

**Alternatives**: Textual/Rich (new dependencies requiring approval); TUI-only (breaks scripts and inaccessible terminals); bespoke GUI (unnecessary scope).

## 9. Which skills are missing?

**Decision proposed**: Add canonical `$dk-upgrade` and `$dk-memory-audit` skills after deterministic planning/repair contracts exist. The CLI offers handoff instructions; the user's current agent runs the skill.

**Evidence**: [lessons-learned](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/share/commands/lessons-learned.md) records or consults lessons. [dk-constitution](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/src/dkify/share/commands/dk-constitution.md) establishes policy and enforcement; neither is a comprehensive recommendation-only memory audit. Existing memory-hygiene/grounding checks provide useful evidence but cannot establish semantic truth or authorize new policy.

**Rationale**: Migrations are deterministic; contradictions, obsolete lessons and authority conflicts need judgment. Agent findings require sources and approval before source-memory edits. No new provider runtime or automatic agent spending belongs in core.

## 10. Can this fit the current core budget?

**Decision proposed**: Make a size/recovery spike the first approval milestone. No runtime implementation or budget change is authorized by this proposal.

**Evidence**: [budget gate](https://github.com/data-kinetic/dkify/blob/1ea45a5539023a11c795fddf99f7caea1d9c6e3c/tests/acceptance/test_budgets.py) allows 15,350 nonblank Python lines; the inspected tree has exactly 15,350. [#740](https://github.com/data-kinetic/dkify/issues/740) tracks core reduction; its proposed lower target is not a newly approved limit.

**Rationale**: A full updater, recovery helper and terminal interface cannot be assumed free. First measure a prototype's responsibilities and reclaim opportunities, then obtain approval for an exact implementation allocation or a deliberate budget change. Moving Python under packaged share still counts; hiding code there is not a solution.

**Alternatives**: Silently raise the cap (violates owner authority); compress code to evade a gate (hurts maintainability); commit to an unmeasured line estimate (not evidence).

## Baseline verification

Research only: `uv run pytest tests/unit/test_sync_check.py tests/acceptance/test_init_sync.py tests/unit/test_config_typed.py -m 'not timing' --verbosity=-1` → **147 passed, 6 deselected**. These establish existing behavior; they do not prove the proposed updater. No real installation, registry, policy or consumer repository was upgraded.
