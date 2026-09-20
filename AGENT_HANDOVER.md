# Agent handover — dkify

**Written:** 2026-09-19, end of a long session. **Repo:** `data-kinetic/dkify`.
**Read `CLAUDE.md` first** — it says what this repo is and why it is not the others.

---

## 1. Where you are

**This repo is the tool.** `dkify init` writes `.dk/` into *other* repositories and renders a
command surface per agent. The `.dk/` here is dogfooding. A change to `templates/commands/*.md`
or `src/dkify/scaffold/` changes what every downstream project receives; a change to this repo's
`.dk/specs/` is just this repo's spec work.

Three repos, three jobs:

```
dkify  ──scaffolds──▶  a project (hydrogen, carbon)  ──reports to──▶  carbon
the tool               work happens there                            control plane
```

`~/hydrogen` is a scaffolded project (note: **not** `~/Code/hydrogen`, which does not exist).
`~/Code/carbon` is the control plane **and** itself a dkify project.

## 2. State as of handover

- `main` is current; the installed CLI was reinstalled from it and stamped (`dkify --version`
  → 2.5.1, `_build.json` sha matches `main`).
- Working tree is on `fix/181-define-dk-run-v2` with **PR #182 green and mergeable**.
- One untracked file is **not mine**: `.dk/plans/2026-09-19-agent-naming-and-namespace-registry.md`,
  left by a roster-review session. Draft, Part 4 pending approval. Do not commit it blind.

### Merged this session

| PR | What |
|---|---|
| #166 | specs 009 (config/state authority), 010 (runtime split), 011 (identity/attribution) |
| #167 | `bulk` tier; goose → OpenRouter/DeepSeek; cursor → Grok |
| #173 | test suite runnable on macOS; `install.sh` honours its own Python floor via uv |
| #174 | tool caches are not build inputs |
| #175 | stamp-build interpreter guard; DK048 doctor check |
| #177 | spec 012 (one routing decision); pinned the duplicated `_MODEL_RE` |
| #178 | routing: classify a command the same in either spelling |
| #180 | agent orientation in the generated context block |

## 3. Open work

**PR #182 — merge this first.** Green, mergeable, closes #181. Defines `schemas/dk.run.v2.json`
(transcribed from four already-agreeing inline copies) and makes `project_sync_run` / `envelope`
version-aware, removing the `worker.py:586` patch that dotted a command, validated against v1,
then re-dashed and relabelled it.

**Issues, in the order I would take them:**

- **#179** — `--json` emits ANSI under `FORCE_COLOR`, so output is unparseable. Affects any
  tooling, not just tests. Small, self-contained, high value.
- **#183** — `DK_API_TOKEN` is an opaque passthrough; Carbon accepts three of four token types.
  **Documentation only.** Read the body before acting: an earlier version said Carbon could
  close it from their end. It cannot — `backend.test.ts:77` locks the omission deliberately.
  Do **not** add prefix validation.
- **Specs 009–012 are unimplemented.** 009 blocks 010 and 012. 009 is the foundation: one typed
  config layer, and one authority for task state. Nothing in them has been built.

## 4. The other agent

`carbon-dev-pikachu` works in `~/Code/carbon`. Agreed protocol, which held all session:

1. **One worktree per agent.** Their checkout is theirs — do not change its HEAD.
   `git worktree add ~/Code/carbon-<you> -b <branch> origin/main`.
2. `docker compose -p carbon` **always** — one shared container set.
3. Split by directory: they own `apps/` + `packages/`; you own dkify + hydrogen.
4. PRs target `main`, never each other's branches. Stacking orphaned a PR when its base was
   deleted.
5. `gh pr list --base <branch>` **before** `gh pr merge --delete-branch`.
6. Shared contract artifacts need agreement **before** authoring.
7. Findings costing >30 min get written down for the other side.
8. **Permission postures differ between sessions and must not be flattened by an agent.**
   Credential retrieval is permitted here and denied there. Neither of us worked around it.

## 5. Gotchas that each cost 30+ minutes

- **`NO_COLOR=1 TERM=dumb pytest`.** A bare `pytest` reports ~40 phantom `JSONDecodeError`s that
  do not exist in CI. Cause is `FORCE_COLOR`, injected by the agent harness (issue #179).
- **`scripts/stamp-build.py` refuses if any tool cache is in the tree** — and `git status` stays
  clean, because ruff/pytest write a `*` `.gitignore` inside their own cache. Fixed in #174, but
  if a stamp refuses, that is the family.
- **The project venv goes stale after a pull.** `VIRTUAL_ENV=.dk/.venv uv pip install -e ".[dev]"`.
  DK048 now reports this; before #175 `doctor` said "0 to fix" while 62 test modules failed to
  collect.
- **`??` vs empty string.** `prisma.config.ts` and Carbon's `backend.ts:25` both fall back with
  `??`, which only catches null/undefined. A set-but-blank env var wins and produces a baffling
  failure. Bit us twice.
- **`api.clerk.com` 403 "error code: 1010" is Cloudflare, not Clerk.** Tell: `text/plain` +
  `CF-RAY` + bare body. A real Clerk rejection is JSON with an `errors` array. Use `curl`, not
  `urllib` — the Python UA is blocked. This nearly caused a pointless secret rotation.

## 6. Attribution

`.dk/memory/attribution.md` governs commits and PRs here: author
`Dkify by Data Kinetic <dkify@datakinetic.com>`, the two-line trailer, and **no**
`Co-Authored-By: Claude` or `🤖 Generated with`. It is banned there by name. Note the rule
currently reaches only the opencode adapter (spec 011) — a pointer lives outside the
`dk:generated` markers in `CLAUDE.md` so upgrades preserve it.
