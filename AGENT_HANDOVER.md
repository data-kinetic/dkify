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

- **The CLI is reinstalled, stamped and live as of 2026-09-20 00:06.** `_build.json` carries
  `c47a4408a3ff1ddd7762e5cd239d937882a5bdc7`, which is `origin/main` exactly; `dkify namespace`
  and DK050–053 all answer. Until 2026-09-19 the stamp read `5c5a498` (#180, four merges behind)
  and the whole scheme was inert — §2 asserted the stamp matched `main`, and it had not since
  #180.
- **The install is a shared artifact with no lease, and it was clobbered mid-verification.**
  One session stamped a clean detached `origin/main` tree, installed from it and verified the
  stamp. Four minutes later a *different* session reinstalled over it at 00:03:07, and a check
  at that moment found no `_build.json` at all. Both readings were true, four minutes apart.
  `~/.local/share/uv/tools/dkify` is one binary for nine sessions, `uv tool install --force`
  overwrites it silently, and a plain source install carries **no** stamp, because `_build.json`
  is generated and gitignored rather than committed. So any session reinstalling without running
  `scripts/stamp-build.py` first downgrades provenance for everyone, with no warning — and an
  absent stamp is worse than a stale one: `installed_identity()` falls through to
  `provenance: "unknown"`, `sha: None`, and `release_baseline.compare()` can never match once
  the sha is `None`. A stale stamp is a wrong answer you can catch; no stamp is no answer.
- **PR #182 is merged** (`3e169ae`), closing #181. `main` has since taken #184 (this document
  and the naming plan), #185 (the naming scheme and `~/.dk/namespace.yaml`) and #186
  (`c47a440`, merged 2026-09-20). The tree is clean.
- `.dk/plans/2026-09-19-agent-naming-and-namespace-registry.md` is the roster-review session's
  work, not mine. Part 4 was approved 2026-09-19, and the file is now committed verbatim — see
  PR #184, which also carries this handover. It is the mandate for the session named in §7 below.

### First real run of DK050–053 (2026-09-20, post-reinstall)

The naming checks had never executed against a live fleet before the reinstall. First run:

| check | finding |
|---|---|
| DK051 | **6** live session names the registry does not recognise — most are pre-scheme names, but one is a session carrying a *valid* name set by `/rename`, which no surface can see (see OQ1) |
| DK052 | three shared trees: `~/Code/carbon` (2), `~/Code/dkify` (2), `~/hydrogen` (**3**) |
| DK053 | 1 session reported done and still on the roster |

`~/hydrogen` with three sessions in one tree is the largest collision on the machine and nobody
has claimed it. `dkify namespace roster` also prints a *name* in the ref column when it has no
ref for a session, which is open question 4 showing up in dkify's own output.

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

**PR #182 — merged as `3e169ae`; nothing to do.** #186 has since merged too (`c47a440`),
splitting `done` from `close` in the session ledger, degrouping the duplicate `claude agents
--json` rows that let DK052 report a session as colliding with itself, and correcting the hook
that told every un-upgraded project to fix a registry that was never the problem. **No dkify PR
is open.** The original note follows, for the record. Closes #181, defines `schemas/dk.run.v2.json`
(transcribed from four already-agreeing inline copies) and makes `project_sync_run` / `envelope`
version-aware, removing the `worker.py:586` patch that dotted a command, validated against v1,
then re-dashed and relabelled it.

**Proposed check, not this mandate's to build:** `dkify doctor` could compare
`installed_identity().sha` against `origin/main` and report an unstamped or drifted install,
rather than leaving provenance to whoever happens to look. It is the DK052 problem one level up
— a shared artifact with no lease — but the artifact is the installed binary, not a working
tree, and nothing about it is naming. Under 6.3 that makes it independent work: it belongs to
`release-hardening` or to a new mandate, not to `agent-namespace`.

**The registry has gaps that block naming.** `~/.dk/namespace.yaml` lists only `~/Code/dkify`
and `~/Code/dkify-namespace` under `dkify-cli`. Three live worktrees — `~/Code/dkify-plugreg`,
`~/Code/dkify-spec013`, and any `~/Code/dkify-release` — resolve to `None`, so a session started
in one cannot derive a name. This is deliberate refusal, not a bug: `entry_snippet()` offers YAML
for a human to paste rather than writing the file, "a tool that edits it silently on a cache miss
would let a typo become a project." The rows need a human.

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

`carbon-dev-pikachu` **retired 2026-09-19**, tree clean, no branch held. The protocol below
held all session and is recorded because the next carbon session should adopt it, not because
anyone is currently on the other end. Do not wait for a reply from that address.

Every carbon fact in this section was **read back and confirmed by that session before it
signed off**, which is the only window in which anyone could confirm it. Treat it as verified,
not as my account of what I was told — the distinction matters here for the same reason the
naming plan's §6.7 puts the lineage ledger in the hook rather than in the agent's narration.

Carbon at retirement: `main` `19857f9`, 1074 passed / 7 skipped, typecheck and lint 24/24,
`contracts:check` clean, stack verified from that commit (app 307 → `/sign-in`, api `/health`
and `/health/rls` 200, dkify loop 9/9). #222–#232 merged; **#193 and #194 remain open**, older
codex work neither session touched.

Three scripts they left, worth pointing a successor at rather than rewriting:

- `scripts/verify-dkify-loop.sh` — staged, credential-free through stage 3, diagnoses a 401
  instead of guessing at it
- `scripts/clerk-diag.mjs` — asks Clerk *why*, across each `acceptsToken` set; prints reason and
  token type, never the token
- `scripts/rotate-local-dev-key.sh` — mints, stores masked, proves, *then* lists old keys to
  revoke. That order is the fix for the outage I caused by revoking before I could store a
  replacement.

Carbon's `.dk/memory/lessons.md` has six entries from that day, including the Cloudflare
response-shape tell and the `${VAR:-}` shape in §5 here.

**Left deliberately undone in carbon:** two inline `dk.run.v2` copies still need deduping
against a canonical file. Per B003 in hydrogen's `001-pack-harness-catalog` blockers, that file
belongs in **this** repo's `src/dkify/schemas/` as a Python definition behind
`python -m dkify.schemas --check`, not as a transcription in carbon — same reasoning as the
plugin registration schema. Give it a ledger-vs-projection header. The `m2m_token` gap (#183)
stays shut on purpose: `backend.test.ts:77` locks the omission, and it is a product decision
about metering and expiry, not a missing default.

The protocol, for the next carbon session:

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

Carbon `main` is `19857f9` as of this handover, with #223 (mine), #230, #231 and #232 merged and
nothing open from either session. Note that **no PR in carbon has had a human review** — every
approval reads as self-approval because both sessions push under one GitHub account, and Nick
instructed the other session to merge anyway. Treat carbon `main` as tested but unreviewed.

## 5. Gotchas that each cost 30+ minutes

- **`NO_COLOR=1 TERM=dumb pytest`.** A bare `pytest` reports ~40 phantom `JSONDecodeError`s that
  do not exist in CI. Cause is `FORCE_COLOR`, injected by the agent harness (issue #179).
- **`scripts/stamp-build.py` refuses if any tool cache is in the tree** — and `git status` stays
  clean, because ruff/pytest write a `*` `.gitignore` inside their own cache. Fixed in #174, but
  if a stamp refuses, that is the family.
- **The project venv goes stale after a pull.** `VIRTUAL_ENV=.dk/.venv uv pip install -e ".[dev]"`.
  DK048 now reports this; before #175 `doctor` said "0 to fix" while 62 test modules failed to
  collect.
- **`${VAR:-}` in a compose env map is not "absent" — it is "present and empty."** Three
  outages in this stack, each with a different downstream check, because the shape defeats
  *every* absence test rather than any one of them:

  | where | check | what the blank did |
  |---|---|---|
  | `prisma.config.ts` | `??` | "Connection url is empty" |
  | Carbon `backend.ts:25` | `??` | silent 401s on every request |
  | Carbon `keys.ts:21` (`CLERK_JWT_KEY`) | `.min(1).optional()` | **whole app 500** — `optional()` admits undefined, not `""` |

  The third was found by `carbon-dev-pikachu` on 2026-09-19 and fixed by *not declaring the
  key at all*, which is the only way compose's map form expresses absence. Treat `${VAR:-}`
  as a defect on sight; the default is never the fallback you think you are getting.
- **A passing container healthcheck proves liveness, not function.** `carbon-dev-app` reported
  Up with a green healthcheck while `GET /` returned 500 on every authenticated route — the
  failure was at first render of `app/(authenticated)/layout.tsx`, after boot. Verify a stack by
  fetching a real authenticated route and asserting the redirect, not by reading `docker ps`.
- **`api.clerk.com` 403 "error code: 1010" is Cloudflare, not Clerk.** Tell: `text/plain` +
  `CF-RAY` + bare body. A real Clerk rejection is JSON with an `errors` array. Use `curl`, not
  `urllib` — the Python UA is blocked. This nearly caused a pointless secret rotation.

## 6. Attribution

`.dk/memory/attribution.md` governs commits and PRs here: author
`Dkify by Data Kinetic <dkify@datakinetic.com>`, the two-line trailer, and **no**
`Co-Authored-By: Claude` or `🤖 Generated with`. It is banned there by name. Note the rule
currently reaches only the opencode adapter (spec 011) — a pointer lives outside the
`dk:generated` markers in `CLAUDE.md` so upgrades preserve it.

## 7. The next session

The naming plan (§2) supplies the grammar, so this handover names its own successor rather
than leaving the choice to whoever opens the terminal.

```
proposed name:  dk/dkos/dkify-cli/agent-namespace
kind:           interactive (recommended)
                run: cd ~/Code/dkify && claude "implement .dk/plans/2026-09-19-agent-naming-and-namespace-registry.md"
why that name:  org/program/project come from the plan's own registry (4.2), which already
                lists dkify-cli: { repos: [~/Code/dkify] }. Rule 2 puts `project` where the
                change lands, and every enforcement surface in Part 3 is dkify's — the
                SessionStart hook, a doctor check beside DK048, and the context block that
                `dkify context refresh` renders. hydrogen only receives the result through
                `dkify upgrade`, so dkify-cli gates.
                `agent-namespace` is the mandate, not the task (Rule 1): handling this
                handover finishes in an hour, the scheme does not. 33 chars, focus segment
                15 — inside the 3.6 budget, which `agent-namespace-registry` (24) is not.
                No `-with-carbon-stack`: 3.4 reserves the suffix for jointly owned mandates,
                and carbon is adjacency here at most.
why interactive: 6.10's rule is that background needs complete exit criteria. Section 8 has
                three open questions — including whether the registry is generated from each
                project's `.dk/config.yaml` (OQ2) and whether `blai` gaining a `programs`
                layer breaks Rule 5 immutability (OQ3) — so the schema is not settled. The
                work also writes `~/.dk/namespace.yaml`, beside `credentials.json`, and will
                push and merge: approvals an agent should not self-grant.
inherits:       ~/Code/dkify on `main`; the plan file; this document; issues #179 and #183.
seed the registry from §1 and §4 here — the three repo paths and the observed session names
                in the plan's own migration table (7) are the first rows of namespace.yaml.
stays behind:   the release-hardening remainder — #179, #183, specs 009–012. Under 6.3's
                instrumental-vs-independent test these are a different mandate, not a
                prerequisite of the naming scheme. They belong to a second session,
                `dk/dkos/dkify-cli/release-hardening`, which is also the corrected name for
                the session that wrote this file (see the plan's migration table).
                6.4 caps one session per *working tree*, not per project, so the two may run
                together only if the second takes `.claude/worktrees/`. Sequencing is simpler.
```

Per 7 of the plan — *apply at session start, do not retrofit* — the session that wrote this
document is not being renamed. It retires under the name it had.
