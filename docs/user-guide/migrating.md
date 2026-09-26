# Migrating from dk-cli

dkify v1.0 is a clean-room rebuild of `dk-cli` (`tumeke-stealth/tumeke-tools`, frozen at
0.6.x). A project scaffolded by that package keeps working, but it is missing everything
v1.0 added and it has no recorded answer to two questions the new layout asks.

```bash
dkify migrate --from dk-cli --check   # report, write nothing
dkify migrate --from dk-cli           # do it
```

## What it actually does

Most of the work is `upgrade`'s. dk-cli wrote `.dk/manifest.json` in the same schema, so
the manifest engine already reads it and can tell an untouched 0.6.x file from an edited
one — it refreshes the first and reports the second. Rehearsed against a real 0.6.0
project, that is 33 additions and 20 refreshes with zero conflicts.

`migrate` exists for the three things `upgrade` gets wrong on a dk-cli project, each of
which is a *silent wrong answer* rather than a missing step.

### 1. The profile is pinned

`resolve_profile` answers `full` for a config with no `profile` key, deliberately: the
project was installed with every command, and an upgrade that deleted five of them because
the default moved to `dev` would be exactly the destruction the manifest engine exists to
prevent. But nothing ever *writes* the key, so the fallback stays load-bearing forever.

`migrate` writes `profile: full` and `profile_overrides: {}`. Pass `--profile dev` if you
want the narrower set — the commands that drop out are named before anything is written,
and a dropped command is removed only if it is unmodified.

### 2. The tag table survives

This is the one that loses data quietly.

`.dk/tags.yaml` is *seeded*: `upgrade` writes the shipped catalogue, in which every tag is
`active: false`. A dk-cli project's constraints live in the `.dk/memory/tags.md` table,
which `upgrade` also leaves alone because it is seeded too. The result is a project whose
markdown says four constraints are enforced, whose YAML says none are, and which says
nothing about the disagreement — and `tags.md` is supposed to be *generated from*
`tags.yaml`, so the human view is now the stale one.

`migrate` reconciles them, in this order and for these reasons:

1. **The shipped catalogue lands first.** It carries real runnable greps for the tags dkify
   ships. Reading the markdown table first would produce a `tags.yaml` made entirely of
   `manual` placeholders, throwing away every runnable check.
2. **The markdown table contributes activation only.** A tag active anywhere in the
   document is active. A prose sentence never replaces a check.
3. **Anything not in the catalogue becomes `manual`,** carrying the prose from the old
   Enforcement column. `manual` reports SKIP, never PASS, so the debt is countable:
   `dkify tag check --lint` says how much is left.
4. **`tags.md` is re-rendered** from the reconciled file. A 0.6.x `tags.md` has no
   `dk:generated` markers, so the splice **appends** — the original prose table is kept
   above the generated block, nothing is deleted, and the run says so.

All of this happens **before** the file plan runs, because the generated agent-context
block renders the active-tag table. Reconciling afterwards would leave every agent's
`CLAUDE.md` naming the wrong constraints — and since it is a merge-class file, that would
not even register as drift.

### 3. You are told what happened, and what you still owe

Including the tag debt and the reminder to commit `.dk/manifest.json`.

## Projects with no manifest

`dk-cli` 0.5.x wrote no manifest at all. Without one, an unmodified generated file and a
carefully hand-edited one are the same bytes with no history, and dkify will not guess.

`migrate` stops and names both answers, because they lose things in opposite directions:

| | |
|---|---|
| `--adopt` | Keep every file exactly as it is and record a baseline. Nothing is refreshed — command bodies stay at their current version — but the next template change is reported instead of silently ignored. |
| `--force` | Take dkify's v1.0 version of each generated file. Anything replaced is copied to `.dk/.upgrade-backup/` first, and `git diff` shows the rest. |

`--adopt` is the reversible one. `--force` is the one that actually migrates the file
contents.

## Verifying

```bash
dkify migrate --from dk-cli --check   # exits non-zero while anything is pending
dkify migrate --from dk-cli
dkify upgrade --check                 # must be clean — "Up to date"
dkify doctor                          # anything the migration could not decide
dkify tag check --lint                # how many checks are still prose
```

`upgrade --check` being clean immediately afterwards is the acceptance criterion, and it is
also the honest test of whether the run finished: a migration that leaves pending drift has
not converged.

**Restoring the agent context files.** `migrate`/`upgrade` never overwrite what the project
wrote around a generated block in `AGENTS.md` or `CLAUDE.md` (whose block is the
`@AGENTS.md` pointer) — they are merge-class. `migrate --adopt` writes only the manifest;
the rest of the migration waits for the `dkify upgrade` after it. To regenerate that block (a stale version, a mangled one,
or a fresh clone that predates the manifest), run `dkify context refresh`. It re-splices
every configured agent's file plus the canonical `AGENTS.md`, keeps the prose outside the
`dk:generated` markers, and never aborts because one listed file is absent — an absent file
(root `AGENTS.md` on a docs-only `.dk/` project) is created. Do **not** reach for
`git checkout AGENTS.md CLAUDE.md` as the restore: on a project that does not track those
files it fails, and on one that does it throws away exactly the hand-written notes the
splice exists to keep.

## What is not migrated

- **`.dk/specs/`, `.dk/plans/`, `.dk/bugs/`, `.dk/memory/`** — yours, untouched, and never
  in any plan.
- **Pack content.** Installed packs are re-vendored only with `--packs`, and the vendored
  tree divergence guard still refuses to overwrite files it did not write.
- **`.goose/slash-commands.yaml` absolute paths** are rehomed by the same pass `upgrade`
  uses; pass `--no-rehome` to `upgrade` if you want them left alone. The file is
  machine-local and gitignored; if it was committed, `upgrade` untracks it
  (`git rm --cached`, the file stays on disk) and `doctor` reports it as `DK049` (#452).
