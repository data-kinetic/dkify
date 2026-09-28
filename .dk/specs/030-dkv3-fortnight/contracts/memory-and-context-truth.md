# Contract: memory adoption, blocker ids, block warnings, claim check (Stage 6)

## `dkify implement recover --adopt-file T:path` (#462)

| Path | Behaviour |
|---|---|
| `.dk/specs/*/memory/*.md` | `git merge-file -p <ours=HEAD file> <base> <theirs=retained>`. The base is `git show <recovery.commit>^:<path>`, falling back to `git merge-base HEAD <worktree HEAD>`. |
| clean merge | write the result; exit 0 |
| conflict | print the conflict hunks, leave the file unchanged, exit 1 |
| no base version (the file is new in both) | treat the base as empty, which is a two-way union merge through the same call |
| any other path | `shutil.copy2`, as today |

## Blocker ids at task commit (#461)

At task commit, for `.dk/specs/<F>/memory/blockers.md` in the task diff, the engine:

1. takes the headings newly defined in the diff that match `_DEFINED_BLOCKER_RE`;
2. rewrites every heading that is unscoped (`B\d+`, no task prefix) or duplicates an id
   already on the base as `<task>-B<next>`, using the `record_blockers` allocator;
3. prints `blockers: renumbered B076 → T012-B001 (duplicate)` to stderr.

The command body `templates/commands/dk-implement.md` step 6 tells agents to report blockers
in the result payload. The engine writes the file, and agents do not allocate ids.

## Hand-edited block warning (#430)

The warning fires when the manifest `CLAUDE.md` row has `block_sha256` **and** it differs
from `sha256(_generated_block(on-disk text))`. Text outside the markers never triggers it.

## DK028 for a symlinked context file (#430)

When `CLAUDE.md` (or another context file) is a symlink whose resolved target contains the
full pre-3.0 generated block (not the `@AGENTS.md` pointer), doctor reports `DK028` (warn).
The remedy is to replace the block in the target by hand, or to replace the link.
`upgrade` never writes through the link.

## Doctor — `DK<next>` `context_claims` (FR-053)

The claims come from `scaffold.context.enforcement_claims(root, agents)`:

| Claim | Backed when |
|---|---|
| claude enforces plan-before-edit | `.claude/settings.json` wires `bash .claude/hooks/plan-before-edit.sh` under PreToolUse **and** the file exists |
| "`dkify doctor` reports this" (attribution) | a `Check` whose `run` is `doctor_checks.agents.attribution` is registered |
| active tag `[X]` listed | `.dk/tags.yaml` has X `active: true` with at least one runnable `enforce` |
| "Agents configured for this project: …" | equals `.dk/config.yaml` `ai:` |

Each unbacked claim is one `warn` finding naming the claim and the missing artifact. Drift of
the block itself is `upgrade --check`'s job and is not repeated here.
