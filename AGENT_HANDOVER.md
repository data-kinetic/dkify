# Agent handover — dkify

**Written:** 2026-09-22, end of a merge-train session. **Repo:** `data-kinetic/dkify`.
**Read `CLAUDE.md` first** — it says what this repo is and why it is not the others.
Supersedes the 2026-09-19 handover; §4 is carried forward unchanged, since nobody has been on
the carbon side since.

---

## 1. Where you are

**This repo is the tool.** `dkify init` writes `.dk/` into *other* repositories and renders a
command surface per agent. The `.dk/` here is dogfooding. A change to `templates/commands/*.md`
or `src/dkify/scaffold/` changes what every downstream project receives; a change to this repo's
`.dk/specs/` is just this repo's spec work. `~/Code/dkify` is the canonical checkout.

```
dkify  ──scaffolds──▶  a project (hydrogen, carbon, …)  ──reports to──▶  carbon
the tool               work happens there                                control plane
```

`~/Code/hydrogen` is a scaffolded project. `~/hydrogen` does **not** exist (an earlier
handover had these reversed; `~/.dk/namespace.yaml` still lists both). `~/Code/carbon` is the control
plane **and** itself a dkify project.

## 2. State as of handover

- **`origin/main` was `72219e3` (#240) when this was last updated (2026-09-23), and no PR is
  open.** Every local-only commit that existed at session start is on `main` or intentionally
  retired (§3).
- **Rollout to downstream projects is cleared and handed out** as a prompt: one agent per
  machine runs the installer, then each project runs `dkify upgrade` → `dkify check` →
  `dkify config validate` on a branch and opens a PR. Before release, main was installed with
  the one-liner into an isolated `UV_TOOL_DIR`, and clones of carbon and hydrogen were upgraded
  with it: `check` 97/97 and 123/123, and `config get execution.mode` answers on both.
  Carbon's one remaining `validate` failure is its own dead key,
  `gates.yaml reviewer.prompt_template`, which nothing reads; carbon should delete it.
  The stryker-portfolio-dashboard session deferred its reinstall to a stage boundary. It was
  mid-way through a paid run.
- **Installing is now one line** (#232). The repo is internal, so it goes through `gh`:

  ```bash
  gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
  ```

  With no `DKIFY_MANIFEST`, `install.sh` clones `DKIFY_REF` (default `main`), **stamps it with
  its commit**, and runs `uv tool install --force`. `DKIFY_SOURCE=<checkout>` builds a local
  clone's committed HEAD. Setting `DKIFY_MANIFEST` selects the certified-release path, which is
  unchanged. This closes the 2026-09-19 hazard where a reinstall silently dropped `_build.json`
  and left every session on the machine with `provenance: unknown` — **for the installer path
  only.** A hand-typed `uv tool install --from <dir>` is still unstamped; use
  `DKIFY_SOURCE=<dir> bash install.sh` instead. Since #240, `DKIFY_REF` also takes a
  **full 40-char sha**; pin one when a rollout must be reproducible. The installer now warns
  when another `dkify` earlier on `PATH` shadows the one it just installed.
- **The install is still one shared binary with no lease.** Reinstalling replaces it for every
  session on the machine. That is intended, but say so before doing it.

### Specs

| spec | state |
|---|---|
| 009 config/state authority | **done** — 47/47 tasks, Phases 0–6 (#199–#212) |
| 010 runtime split | Phases 1, 3, 4 merged (#217–#219); **3 open**: T120/T122/T126 (Phase 2 — does each agent CLI resolve a pointer to `.dk/commands/<name>.md` in print mode; render a pointer where it does) |
| 011 identity/attribution | Phases 1–3 merged (#220–#222) — the rule reaches every agent; **9 open**: Phase 4 (strip banned trailers at commit/PR construction, T230–T233) and Phase 5 (`doctor` credential checks, T240–T244) |
| 012 one routing decision | research kit only (`README.md` + `memory/`), no tasks yet. 009 no longer blocks it |

### Merged this session (2026-09-22)

| PR | What |
|---|---|
| #227 | `--json` gets a writer that cannot be styled — **closes #179**. Written 2026-09-20, never pushed until now |
| #228 | pipeline: every success status is success, closed boundaries are closed; swarm actually runs a wave in parallel |
| #229 | interactive execution mode (`dkify implement next/begin/verify/abandon`) and `implement advise`, **ported onto 009's config registry**: `execution.mode` is a declared enum; a resolver fix makes a leaf under an absent block resolve to its default (`config get mesh.mode` used to claim the key did not exist) |
| #232 | `install.sh` dev channel, above |
| #226 | declared outputs read from the declaration clause only; directories as outputs; `/dk-nudge`; the layout cap measures reachable instructions; dogfood `dkify upgrade` (166/166 `dkify check`) |
| #236 | `002-telemetry-flip-on` parked under `.dk/plans/parked/`; `004-fleet-watcher` recorded as already landed |
| #237 | **closes #230**: a retried `verify` is no longer blocked by dkify's own `runs.jsonl`. The trigger was the log dirty at `begin` *plus* a retry; `verify` writes it, not `begin` as reported |
| #238 | first item of #233: each agent's `/dk-implement` passes its own `--agent`; the CLI no longer defaults to `claude` and refuses to guess between several configured agents |
| #239 | `mesh.api_base`, `mesh.org_id` and `goose` declared. dkify writes or reads all three, and undeclared they made `config get` fail for **every** key in carbon's config. Found by the pre-rollout upgrade, not by a test |
| #240 | (another session) `DKIFY_REF=<full sha>`, certified-path errors name the failing check, PATH-shadow warning. Merged with corrected attribution |

**How they got here, because it will happen again.** #226 was opened as a one-function fix but
carried 16 commits. The whole interactive-mode stack sat on a local `main` that was 15 commits
ahead of `origin/main`, built on a base from before 009. Three conflicts, one of them a
modify/delete against the `config.py` that 009 turned into a package. It was split into #228,
#229 and a narrowed #226, each rebased onto `main` and merged in order. Nothing was stacked:
`lessons.md` 2026-09-20 records a squash-merge losing a stacked PR's work. **Check
`git rev-list --count origin/main..main` at session start.** A non-zero count is unpushed work
that no PR shows.

## 3. Open work

In the order I would take it:

1. **#231** — a spec edit made during implementation stales the refinement certificate, and the
   only remedy is `graph adopt`, which the docs warn against. Split the error message first.
   Also in there: `upgrade --adopt`'s help says "writing no files" and it wrote 168. Unowned.
2. **#235** — `verify` says "no changes outside pipeline files" for an EMPTY diff, which hides
   that `begin` already captured the work (work done before `begin` is in its baseline). A
   wording fix. The untracked-file half of the original report was withdrawn; don't chase it.
3. **#233 — agent parity**, items 2–9. Item 1 is done (#238). Next: plan-before-edit for the
   non-Claude CLIs, which starts by checking each one's current hook API against the real binary.
4. **011 Phase 4** (T230–T233, strip banned trailers at commit/PR construction). Moved up:
   #240 arrived with a personal author, `Co-Authored-By: Claude`, `Claude-Session:` and a 🤖
   line, all banned, and nothing stopped it. Also a small follow-up from #240: `run()` in the
   certified path now prints child stderr, so its `[NOLOG]` comment should cover that or strip
   credential-shaped text.
5. **010 Phase 2** (T120/T122/T126), then **011 Phase 5**.
6. **#224/#225** (tagcheck), **#183** (docs only; read the body — do **not** add prefix
   validation).

**Stale branches — resolved 2026-09-22:**

- `feature/002-telemetry-flip-on` is **parked**. Its plans are in
  `.dk/plans/parked/002-telemetry-flip-on/`, with a banner explaining why. The code is kept
  unchanged at `origin/parked/002-telemetry-flip-on` (`a3b96ac`), and it has moved too far to
  rebase. There is also a local stash for it (`stash@{0}`, "local mesh on-http + telemetry
  enabled").
- `feat/004-fleet-watcher` was **already on main**. #79, #83 and then #86 landed it as
  `dkify fleet watch`, and only squash hashes hid that. See `.dk/plans/parked/README.md`.
- `backup/local-main-2026-09-22` was checked by file against `main` and deleted. The only
  differences were the three conflicts ported in #229.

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

- **~~`NO_COLOR=1 TERM=dumb pytest`~~ — fixed by #227 (closes #179).** A bare `pytest` used to
  report ~40 phantom `JSONDecodeError`s under the agent harness's `FORCE_COLOR`. `--json` now has
  its own unstyled writer (`dkify.output.emit_json`). If phantom JSON errors come back, look for
  a new `console.print_json` call site first.
- **Testing a worktree through the main checkout's venv lies.** `.dk/.venv` is an editable
  install of `~/Code/dkify/src`. `PYTHONPATH=src` fixes imports in-process, but tests that spawn
  `python -m dkify` or build an isolated venv then run the *other* tree, and they fail in ways that
  look real (3 phantom failures on 2026-09-22). Give each worktree its own venv:
  `uv venv .wt-venv && VIRTUAL_ENV=.wt-venv uv pip install -e ".[dev]"`.
- **`test_direct_runtime.py::test_parent_observes_budget_halt_from_real_direct_child` fails
  locally, and not because of your change.** It needs `openai`, from the `runtime` extra, which
  the dev venv does not install. CI is green on it.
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

- **A failed `cd` in a `;`-chained command runs the rest in the WRONG tree.** On 2026-09-22
  a clone of a missing path failed, and the `dkify upgrade` that followed ran against
  `~/Code/dkify` itself. Harmless that time (one manifest hash, reverted). When acting on a
  path, use `( set -e; cd "$dir"; [ "$(pwd)" = "$dir" ]; … )`.
- **`.dk/manifest.json` churns one hash per machine for `.goose/slash-commands.yaml`.** That
  file is declared volatile (goose needs absolute recipe paths), so upgrade never compares it,
  but it re-records its hash from wherever it runs. A one-line manifest diff after `upgrade` in
  a new checkout is expected, not drift.

## 6. Attribution

`.dk/memory/attribution.md` governs commits and PRs here: author
`Dkify by Data Kinetic <dkify@datakinetic.com>`, the `Buy the ticket. Take the ride.` +
`Co-Authored-By: Dkify` trailer, and **no** `Co-Authored-By: Claude` or `🤖 Generated with`.
Since 011 Phase 3 (#222) the rule is rendered into every agent's generated context block, not
just opencode's. A harness that injects its own trailer is overridden by this file. Enforcement
at commit construction is 011 Phase 4, still open, so for now it is on you.

Squash merges on GitHub record the merging account as author. The `Co-Authored-By: Dkify`
trailer is what survives (T244).

## 7. The next session

```
proposed name:  dk/dkos/dkify-cli/agent-parity
kind:           interactive
                run: cd ~/Code/dkify && claude "work issue #233, starting with the --agent default"
why that name:  the mandate is #233 — the six non-Claude agents reaching the Claude surface.
                It outlives any one item on the list, which is Rule 1's test. `project` is
                dkify-cli because every adapter and hook it touches is rendered here, and
                downstream projects receive it through `dkify upgrade`.
why interactive: item 2 needs each agent CLI's current hook API checked against the real
                binaries, and the answers change the design. That is a human-in-the-loop
                question, not complete exit criteria.
inherits:       ~/Code/dkify on main; this document; #233 (items 2–9), #231, #235.
stays behind:   010 Phase 2 and 011 Phases 4–5. They belong to `release-hardening` (this
                session's mandate) and can run in parallel in their own worktree.
```

Use one worktree per session, and a venv per worktree (§5).
