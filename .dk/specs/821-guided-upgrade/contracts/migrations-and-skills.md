# Migration and skill contracts

**Status**: Modern generated-image migrations and both canonical skills are implemented. The table describes shipped v1 eligibility, not authorization; [UPGRADING.md](../../../../UPGRADING.md#support-matrix) defines installation limits.

## Ownership and migration rules

| Surface | Allowed action after plan approval | Preserve / defer |
|---|---|---|
| Generated file with matching ownership hash | Write or quarantine under `sync.preview.v1`, with backup | Corrupt or unknown ownership blocks that action |
| AGENTS managed block | Update the proven-owned block | Preserve surrounding prose and edited/foreign blocks |
| Machine/project/local TOML | Review/classify with old/new origin and effective-value preview; preserve explicit values (no automatic TOML edits in v1) | Keep comments and unrelated entries; ambiguous multiline edits become manual |
| Packaged defaults | Show target effective changes; keep inheritance | Do not materialize every default into every repo |
| Server-locked config | Read and report through existing config APIs | Never override the lock locally or write DK-OS ops |
| Agent renders/hooks | Re-render selected supported adapters; remove only proven-owned obsolete output | Foreign hooks, explicit agent/model choices and trust remain user-controlled |
| CI pin/workflow | Offer a separate reviewed patch with validation | Do not treat seeded CI files as owned forever or replace arbitrary workflows |
| Memory, constitution, principles, decisions, lessons, overrides | Audit and propose patches | No automatic rewriting, deletion, flattening inheritance or renumbering history |
| Known obsolete machine folders | Classify/preserve for separate manual review (no automatic old-folder quarantine in v1) | Unknown content and credentials are never blanket-purged |
| Legacy project format | No automatic legacy migration; documented 3.8.x adoption bridge or manual review | Unsupported/ambiguous layout remains unchanged with a manual route |

Migration manifests declare: stable ID, supported source/target schemas, applicability, preconditions, exact path/key operations, ownership evidence, inverse/recovery material and validation. The implementation is trusted shipped code; a plan cannot inject migration Python or shell. Never infer “legacy” from a directory name or a generic manifest alone.

Configuration review uses `config.load` and origins; inherited values, explicit choices and server locks remain authoritative. `settings.review.v1` records classification/preservation, not key/value edits. New repairs use supported `config set`/`unset` or an explicitly reviewed patch and a fresh plan. Unknown keys remain unresolved. No TOML rewrite dependency or migration is shipped.

The runtime, central share and shim are shared installation surfaces. Preserve entry caches and override layers. Add build identity to central-share validation so same-version updates cannot retain old templates; invalidate process caches after controlled activation. Keep version/hook startup checks within their current budgets.

## `$dk-upgrade` — guided alignment

Canonical source: `src/dkify/share/commands/dk-upgrade.md`. Render through existing supported agent adapters and path precedence. Agent entry point accepts a plan/run/report path; it is a skill argument, not a new CLI command that launches a model.

1. Read the reviewed plan, immutable target, run status, relevant project instructions and structured doctor findings.
2. Explain refused/unsupported/missing-proof items. Separate automatic migrations from user decisions about settings, agents, models, plugins, hooks or CI.
3. Inspect only relevant files, gather sources and propose scoped changes for unresolved decisions. Respect machine vs server vs repo vs local authority. Never expose secret settings in a patch report.
4. Obtain approval for edits outside the already approved exact action plan. Repair through supported CLI/migration primitives where possible; otherwise present a reviewable patch and evidence first. A new patch invalidates affected pending fingerprints and requires a fresh plan.
5. Run doctor and approved verification commands after repair. Do not disable gates to make a result green; identify manual trust requirements that an agent cannot satisfy.
6. Report verified and remaining outcomes; offer `$dk-memory-audit` with the selected scope.

The tool emits the invocation and handoff path. It never spawns a nested agent, sends messages, installs a provider CLI or consumes model budget on its own.

## `$dk-memory-audit` — recommendation-first policy and memory review

Canonical source: `src/dkify/share/commands/dk-memory-audit.md`. Can also run independently of upgrade.

Inputs: explicitly selected machine and/or repo scopes, optional upgrade report and chosen report destination. Audit memories, principles, the effective constitution, decisions, lessons, grounding notes and agent instructions. Use historical/archived material as context only when needed to substantiate a recommendation; do not rewrite history.

Sources include memory-hygiene findings, ground freshness, actual code/tests, configuration origins, constitution selection, owner rulings and current supported contracts. A repository constitution replaces the inherited baseline; do not mechanically merge all machine rules into it. Metrics are indicators, not proof that a principle is true or enforced.

Report each item with an ID, evidence, scope/authority, confidence, impact, proposed repair and verification. Candidate categories: stale facts/paths, duplicate lessons, resolved blockers, contradictory policies, misplaced maintainer rules, unsupported enforcement claims, obsolete agent/options instructions, overlong generated context and missing provenance. Distinguish “contradicts current implementation” from “owner intended a future change.” A policy must not be discarded merely because code violates it.

Default execution writes only the requested audit report. It does not edit source memory, activate tags, loosen principles or delete lessons. Proposed patches and archive moves are reviewable recommendations; applying them is a separately authorized step, with backups and follow-up checks. Tag proposals identify the actual enforcing gate or state that enforcement is manual; activation follows the existing constitution workflow after approval.

## Completion accounting

“All settings upgraded” means all discovered settings were classified with an outcome, not that every setting was rewritten. A complete technical upgrade reports effective-default changes, preserved choices, server locks, unsupported entries, hook approval state, CI follow-ups and memory recommendations. User-selected manual repairs and policy recommendations remain explicit rather than being hidden behind a single green badge.

Shipped action IDs are allowlisted by migration: `runtime.review.v1`, `share.publish.v1`, `shim.publish.v1`, `settings.review.v1` and `sync.preview.v1`. Schema capability for `move` or other kinds does not imply an automatic migration exists. Plans cannot inject commands or new migration implementations. The existing installer's legacy purge is separate from upgrade and has no new journal guarantees. Unknown global folders are preserved by upgrade.

Fixed post-upgrade validation collects doctor findings and pure sync proof; configured project gates require their own authorized run. Advisory warnings remain visible. Missing proof, prerequisite failures and manual actions cannot be erased by installing a skill.
