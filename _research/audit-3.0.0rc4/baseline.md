# dkify essentials audit — main @ 278cdc29 (2026-09-28)

Read-only. Probes ran in scratchpad/audit/{p-*,g-*} with HOME redirected to scratchpad/audit/home.
Two binaries: `.dk/.venv/bin/dkify` (editable -> src at main, reports 3.0.0rc4) and `~/.local/bin/dkify` (installed rc4 wheel).

## Scale then vs now
| | v1.0 (187e1448) | main (278cdc29) |
|---|---|---|
| src Python LOC | 9,837 | 69,518 (232 files) |
| tests | (in 746-file commit) | 303 files / 87,476 LOC |
| top-level CLI groups | init/upgrade/check/doctor/pack/migrate | 42 (auth, connect, fleet, services(Postgres+Metabase), project, repository, execution-profile, feature, routing, fidelity, worker, conductor, store, models, telemetry, mesh(14 subcmds), distributor(12), secrets, upgrades, harness...) |
| `init --help` options | few | 24 |
| command bodies | pipeline | 25 in templates/commands, 126 KB; dk-implement 9.5 KB and tells the agent `dkify implement` "runs the cycle around you" |

## Probe results
- **init, main (.dk/.venv), empty repo / Node repo: CRASH** in 0.3 s — `ValueError: comment-preserving YAML rendering refused` from `config/sparse_migrate.py:100` via `init_steps.py:505` (non-Python stack path). Root cause: the dogfood `.dk/.venv` has stale deps (dist-info says dkify-2.5.1; `ruamel` missing though pyproject declares it); `yaml_write._fallback` writes a warning to stderr and `convert()` turns any stderr warning into a hard error. AGENTS.md tells agents to use exactly this binary. Doctor did not prevent it.
- **init, main, Python repo:** OK, 7.2 s, 151 files + 105 MB `.dk/.venv` (ruff, mypy, pytest), plus it ran an editable install of the user's package (left `x.egg-info/` in the repo root).
- **init, rc4 wheel, empty/Node repo:** OK, 0.9 s, 147 files + 105 MB `.dk/.venv` even in a repo with no code. Scaffold includes plane-bindings.yaml, prices.yaml, distributor.yaml (131 lines), debug-sweep-config.json, dkify.sqlite, 14 templates, 11 bash scripts (incl. update-agent-context.sh, "retired" in #3), 3 copies of context (AGENTS 9.3 KB, .goosehints 9.0 KB, CLAUDE pointer).
- **doctor** 2.0 s on a fresh scaffold: warns DK033 (provider keys unset), DK034 (central dkd runtime not ready) — distributor warnings on a project with the distributor off.
- **upgrade --check** 0.17 s: prints "Up to date", exits 2 (unexplained; help says non-zero means pending).
- **tag check** on a fresh scaffold: `SKIPPED zero tag checks ran`, exit 2 — and the scaffold CI template maps exit 2 to success.
- `--version` 0.12 s. Startup is not the problem; weight is in what init writes and what commands delegate to.

## 1–2. Essential capability expectations and current state

Sources: README@187e1448 ("scaffolds .dk/ and renders one canonical pipeline into every agent runtime"; "regeneration is non-destructive"), field guide §1–3, notes.md, owner brief.

| # | Expectation | State | Evidence |
|---|---|---|---|
| C1 | `init` scaffolds any repo in seconds, offline, with no side effects on the app | **BROKEN on main / OVERBUILT on rc4** | main dogfood binary crashes on every non-Python repo (sparse_migrate.py:100, stale .dk/.venv lacking ruamel); rc4: 0.9 s but builds a 105 MB `.dk/.venv` (ruff/mypy/pytest) even for an empty repo; Python repos: 7.2 s and an editable install of the app (egg-info left behind). notes.md rc4 gaps (uv workspaces) are the same venv. |
| C2 | One canonical body per command, rendered to each agent | **WORKS** | command_bodies.py resolves override → legacy → wheel; renders to .claude/skills, .codex/skills, .goose/recipes; manifest-tracked. |
| C3 | Shared files live centrally; files in the repo override them | **PARTIAL** | Right model already exists for command bodies (`.dk/overrides/commands/<name>.md` > wheel). Not for anything else: 14 templates, 11 scripts, reference bundles, gates/distributor/prices/models/plane seeds are copied per repo; seeded-file refresh covers 2 files (DK-U-04, artifacts.py:161). Spec 017 (move scripts/templates/reference into the wheel) awaits a go. |
| C4 | Upgrade never clobbers local edits (manifest hashes) | **WORKS, OVERBUILT** | manifest.py + retirement/retired_hashes/retired_scaffold_hashes/rehome/command_migration/command_release_hashes/owned; schema 2 + ManifestRefused (016 S1) set a rollback floor; `upgrade --check` exits 2 while printing "Up to date". |
| C5 | `install.sh` installs dkify from main | **WORKS** | install.sh dev mode = `uv tool install` of main tip, stamped; certified-manifest mode also present. Conflicts with owner ruling "project-local dkify matching the pin" (#494) still in notes. |
| C6 | specify → clarify → plan → tasks as plain agent prompts | **WORKS** | dk-specify 0 CLI calls, dk-plan 1, dk-tasks 2; agent does the work in-session. |
| C7 | implement with verification gates, rollback on red | **OVERBUILT** | dk-implement body (9.5 KB, 19 `dkify` calls): "`dkify implement` runs the cycle around you"; pipeline/implement.py 2,046 LOC spawns agent CLIs headless; refuses without a refinement certificate. An `interactive` mode (next/verify) exists and is the lightweight core worth keeping. This is the "black box". |
| C8 | Parallel waves from a dependency graph | **WORKS** | `dkify graph waves/cycles/blast-radius/critical-path`; swarm.py 448 LOC with worktrees, PARLL cap. graph has 13 subcommands incl. triage/refine/adopt (weight). |
| C9 | Stage big task lists into PR-sized stages, resumable | **PARTIAL** | dk-stage + stage-status.md; "one stage = one PR" and "Next action" are prose (BL-WORK-05, BL-REPO-12). |
| C10 | Hook blocks an edit without a plan | **BROKEN** | plan-before-edit exits 1 (claude.py:130,174) — non-blocking in Claude Code; tests pin 1; AGENTS.md claims it blocks. Matcher Edit|Write. |
| C11 | Tag-check hook feeds violations back to the agent | **BROKEN** | tag-check exit 1 (claude.py:209); exits 0 silently if dkify not on PATH. |
| C12 | Principle tags are executable checks | **WORKS** | tags/model.py refuses tags without enforce[]; manual → SKIP. But a fresh scaffold activates zero tags. |
| C13 | Tags enforced in the scaffolded repo's CI | **BROKEN** | templates/scaffold/github-ci.yml:56-57 exit 0 when dkify missing; :65 treats "zero checks ran" as pass. |
| C14 | Memory: principles, decisions, lessons (+ lessons-learned skill) | **WORKS / PARTIAL** | files + skill exist; lessons.md 520 lines/45 entries, no index/prune; `constitution.md` referenced by tags.yaml but never created. |
| C15 | One context file (AGENTS.md), CLAUDE.md as pointer, accurate | **WORKS for scaffolds / PARTIAL for dkify** | fresh CLAUDE.md = 216-byte @AGENTS.md; dkify's own CLAUDE.md duplicates the preamble; generated block overclaims hook blocking; .goosehints is a 9 KB full copy. |
| C16 | Attribution: one identity, fixed trailer, banned lines | **PARTIAL** | attribution.md rule + generated context; attribution.py has identity()/trailer()/banned_phrases() but no commit-msg hook runs them on agent commits (DK-U-08). |
| C17 | Session naming | **WORKS, OVERBUILT for core** | SessionStart/End hooks, `namespace` 8 subcommands, ~/.dk/sessions.jsonl ledger, DK051–53. Useful to the owner's fleet; not core harness. |
| C18 | Offline by default | **PARTIAL** | /dk-* bodies work offline; but CLI refreshes caches by default (`--no-refresh` opt-out), init shells to uv to build a venv (network on cold cache), doctor warns about OpenRouter/dkd on a project with the distributor off. |
| C19 | Fast, legible health check | **OVERBUILT** | doctor 2 s, codes to DK066 reserved; distributor warnings on a distributor-off project. |
| C20 | Autonomous pipeline (dk-auto) | **WORKS, OVERBUILT** | one process per phase, resumable, ledger records; useful but pure orchestration weight. |
| C21 | Multi-model distributor | **OVERBUILT (off by default)** | vendored dkd (templates/scaffold-distributor, ~125 files incl. 71 of its own tests), central dkd runtime, lanes, prices, OpenRouter catalog. |
| C22 | Run ledger | **OVERBUILT** | SQLite store (11 subcmds), telemetry (7), run sync to DK-OS, redaction; the field guide adds capture bundles + watch on top. |
| C23 | Extend with project-specific commands | **PARTIAL** | packs deprecated (stderr notice); app harness (spec 015) on main, unreleased; marketplace/plugins Stage 1 of 8. The override dir (C3) already covers the simple case. |
| C24 | The tool's own dev loop is trustworthy | **BROKEN** | dogfood venv drifted (dist-info 2.5.1, missing ruamel) → init crash; all .github/workflows deleted in the working tree (uncommitted); 87k LOC of tests; releases held for rc4 gaps; version in two places (pyproject.toml:7, __init__.py:13). |

Tally: WORKS 6 (C2, C5, C6, C8, C12, C14-ish) · PARTIAL 6 · BROKEN 5 (C1-main, C10, C11, C13, C24) · OVERBUILT 7.

## 3. Re-triage of dkify.json (83 BL + 18 DK-U = 101)

Counts: **ESSENTIAL 29 · NICE-TO-HAVE 32 · OUT-OF-SCOPE 40** (4 of the OUT are already n-a).

- OUT = dkify's own GitHub Actions governance (BL-CI-G-01..10, 14..16, 23..30; DK-U-09..13: SHA pinning, timeouts, concurrency, annotations, `dkify ci lint`, flake/minutes metrics), GitHub objects as files (BL-WORK-06..10), control plane/telemetry/run sync (BL-WORK-20, DK-U-06/07), advanced roles (BL-WORK-17/18), pinned-image rollout (DK-U-18), work orders (BL-REPO-14), push denylist (BL-WORK-15).
- Staleness vs dkify.md (abe65074): every ESSENTIAL item spot-checked is **unchanged** — the 015/016 work did not touch hooks, CI template, seeds or context accuracy. Changes since: #470 narrowed agents to 3 (BL-REPO-03 improved); manifest gained schema 2 + save guard (BL-REPO-19, more weight); lessons grew 504→520 lines; DK-U-06 (run sync to /v1/run-sync) is now **done** per notes (#480/#481) — dkify.md's "missing" is stale; version is rc4 in both places, not rc3; `.github/workflows/*` deleted in working tree makes BL-CI-G/BL-HOOK-06 "met via ci.yml" claims contingent.
- Most of the 13 stages (S3, S4, S9, S11, S12, S13 and half of S2) are OUT. Only S1 (hooks exit 2), S2 template fail-closed + DK-U-04 seed refresh, S5 tags truth, S7 context truth are essential.

| class | id | state @abe65074 | title | current state @278cdc29 |
|---|---|---|---|---|
| ESSENTIAL | BL-CI-G-11 | missing (abe65074) | exit 0 when the checking tool is missing (dkify scaffold ci.yml template — ships to every repo) | unchanged: templates/scaffold/github-ci.yml:56-57 exit 0 when dkify unavailable. |
| ESSENTIAL | BL-CI-G-12 | missing (abe65074) | treating 'zero suites/checks ran' as success (DK-OS make test: 'all 0 suites passed') | unchanged: github-ci.yml:65 maps "zero checks ran" (exit 2) to success; a fresh scaffold has zero active tags, so its tag job is always a green no-op. |
| ESSENTIAL | BL-CI-G-17 | met (abe65074) | Every tag declares enforce[] (grep must:absent / command must_exit:0 / file_exists / manual); none -> refused at load | met. |
| ESSENTIAL | BL-CI-G-18 | met (abe65074) | manual legs report SKIP, never PASS | met. |
| ESSENTIAL | BL-CI-G-21 | partial (abe65074) | CI tag job: dkify tag check --severity error on every PR and main push, from the pinned image | partial: dkify's own CI did this, but all .github/workflows/* are deleted in the uncommitted working tree. |
| ESSENTIAL | BL-HOOK-01 | partial (abe65074) | An edit under .dk/specs/<feature>/ needs that feature's plan.md; pre-plan artifacts (spec.md, clarify output, plan.md) are exempt. | BROKEN, unchanged: claude.py:130,174 and .claude/hooks/plan-before-edit.sh:72,116 exit 1 (non-blocking in Claude Code). |
| ESSENTIAL | BL-HOOK-03 | partial (abe65074) | Run `dkify tag check --changed --severity error`; on failure tell the agent to fix the violation or change the tag, never to switch it off. | BROKEN, unchanged: tag-check hook exit 1 (claude.py:209); also silently exit 0 when dkify not on PATH. |
| ESSENTIAL | BL-HOOK-09 | partial (abe65074) | Hooks are plain bash, read the JSON payload from stdin, and never discard it (the old hook `cat > /dev/null`-ed the path it needed). | met in practice (payload=$(cat)). |
| ESSENTIAL | BL-HOOK-10 | partial (abe65074) | Each hook's header states what it cannot catch. | partial (plan hook has HONEST LIMIT; others do not). |
| ESSENTIAL | BL-HOOK-11 | partial (abe65074) | Tests assert the blocking exit code (today tests pin 1 — change to 2). | unchanged: tests/test_plan_hook.py:41,60 still assert returncode 1, pinning the bug. |
| ESSENTIAL | BL-REPO-01 | partial (abe65074) | context: AGENTS.md | still partial. Hand header still names carbon as control plane and 009-012 as unimplemented; generated block still says "an edit without a plan file is blocked" (false: hook exits 1). Unchanged since abe65074. |
| ESSENTIAL | BL-REPO-02 | partial (abe65074) | context: CLAUDE.md | split: fresh scaffolds get a 216-byte pointer CLAUDE.md (good); dkify's own CLAUDE.md is still a hand copy of the AGENTS.md preamble + @AGENTS.md, so Claude loads it twice. |
| ESSENTIAL | BL-REPO-03 | partial (abe65074) | .goosehints / .codex / other agent surfaces | improved: #470 narrowed to claude/codex/goose. .cursor state is deleted only in the uncommitted working tree. Renders = 20 skills x agent + 21 goose recipes + 9 KB .goosehints copy. |
| ESSENTIAL | BL-REPO-04 | met (abe65074) | .dk/memory/principles.md | met (principles.md). |
| ESSENTIAL | BL-REPO-05 | partial (abe65074) | .dk/memory/lessons.md | still partial: lessons.md now 520 lines / 45 entries (was 504/43); no index or pruning. |
| ESSENTIAL | BL-REPO-07 | met (abe65074) | .dk/memory/attribution.md | met as a rule file; enforcement is prose (see DK-U-08). |
| ESSENTIAL | BL-REPO-11 | met (abe65074) | .dk/specs/<NNN-feature>/{spec,plan,tasks}.md | met. |
| ESSENTIAL | BL-REPO-12 | partial (abe65074) | .dk/specs/<NNN-feature>/stage-status.md | partial: stage-status contract is prose. |
| ESSENTIAL | BL-REPO-15 | met (abe65074) | .dk/tags.yaml | met: tags without enforce[] refused at load. |
| ESSENTIAL | BL-REPO-16 | met (abe65074) | .dk/gates.yaml | met, but a fresh scaffold writes a 109-line gates.yaml; for non-Python stacks the sparse-gates conversion is the step that crashes init when ruamel is absent (see capability C1). |
| ESSENTIAL | BL-REPO-18 | partial (abe65074) | .claude/settings.json | still partial: PreToolUse matcher Edit|Write (claude.py:362). |
| ESSENTIAL | BL-REPO-19 | met (abe65074) | .dk/manifest.json | met; 016 Stage 1 adds schema 2 + sources + ManifestRefused save guard (more machinery, raises rollback floor to 3.1.0rc1). |
| ESSENTIAL | BL-REPO-22 | met (abe65074) | .dk/** except .dk/*.sqlite, raw run logs, .venv | met. |
| ESSENTIAL | BL-WORK-01 | met (abe65074) | 3+ steps -> plan file first; clear-root-cause bug fixes may skip (significant bugs get .dk/bugs/<date>/{report,fix}.md) | met as rule; hook enforcement broken (BL-HOOK-01). |
| ESSENTIAL | BL-WORK-11 | met (abe65074) | waves come from the dependency graph (dk-graph), never from [P] markers; conflicts abort, not auto-resolve | met: dkify graph waves/cycles/blast-radius exist. |
| ESSENTIAL | BL-WORK-12 | met (abe65074) | one agent per git worktree; one session per tree, named <org>/[<program>/]<project>/<focus> | met (swarm uses worktrees; DK052 checks shared trees). |
| ESSENTIAL | DK-U-01 | missing (abe65074) | Hook exit codes: exit 2 everywhere a hook means 'no' | still missing (see BL-HOOK-01/03/11). |
| ESSENTIAL | DK-U-02 | missing (abe65074) | Scaffold CI template fails closed and runs a pinned dkify | still missing (see BL-CI-G-11/12). |
| ESSENTIAL | DK-U-04 | missing (abe65074) | Make seeded-file fixes reach repos that never touched them, and flag the rest | still missing: REFRESH_UNTOUCHED_SEEDS (artifacts.py:161) covers distributor.yaml/models.yaml only. This is the core of "central files + local override". |
| NICE | BL-CI-G-13 | partial (abe65074) | test-guarded checks `[ ! -f <test> ] // …` that pass when the test is deleted |  |
| NICE | BL-CI-G-19 | partial (abe65074) | Activate a tag only in the commit that makes its check pass (alch-D-12) |  |
| NICE | BL-CI-G-20 | missing (abe65074) | Budgets say how they are enforced — hard (refused at spend time) or scored (measured after); SPEND says hard but only warns today |  |
| NICE | BL-CI-G-22 | partial (abe65074) | Every gate ships a deliberately broken fixture and a self-test that must reject it (and accept a good one), reachable from a pull_request workflow. |  |
| NICE | BL-HOOK-02 | partial (abe65074) | Warn when a write lands outside the session's project; a hook cannot judge whether that is instrumental or a new mandate. |  |
| NICE | BL-HOOK-04 | met (abe65074) | Name the session for its mandate (<org>/[<program>/]<project>/<focus>); append spawn to ~/.dk/sessions.jsonl; brief cross-repo status. |  |
| NICE | BL-HOOK-05 | met (abe65074) | The harness, not the agent, records session close (P7). Alchemy defines no SessionEnd hook today (alch-B-06). |  |
| NICE | BL-HOOK-06 | partial (abe65074) | sed -i / shell writes bypass Edit/Write matchers -> CI tag check over the whole tree |  |
| NICE | BL-HOOK-07 | partial (abe65074) | Codex and Goose have no hooks -> same CI gates apply to every PR regardless of author |  |
| NICE | BL-HOOK-08 | partial (abe65074) | hooks exit 0 when dkify is missing -> CI runs dkify from a pinned image |  |
| NICE | BL-REPO-06 | partial (abe65074) | .dk/memory/decisions.md |  |
| NICE | BL-REPO-08 | partial (abe65074) | .dk/memory/tags.md |  |
| NICE | BL-REPO-09 | missing (abe65074) | .dk/memory/constitution.md |  |
| NICE | BL-REPO-10 | partial (abe65074) | .dk/plans/YYYY-MM-DD-<topic>.md |  |
| NICE | BL-REPO-13 | met (abe65074) | .dk/specs/<NNN-feature>/memory/{context,blockers,changelog}.md |  |
| NICE | BL-REPO-17 | met (abe65074) | .dk/models.yaml |  |
| NICE | BL-REPO-20 | partial (abe65074) | Scaffold/install commits contain only scaffold-owned files and land as their own PR (dkify principle 7). |  |
| NICE | BL-REPO-21 | missing (abe65074) | Put .dk/memory under the freshness gate (Alchemy exempts it today, alch-C-05). |  |
| NICE | BL-WORK-02 | met (abe65074) | implement/swarm refuse without a refinement certificate fingerprinting spec/plan/tasks (require_refinement) |  |
| NICE | BL-WORK-03 | met (abe65074) | each phase runs as its own process (dk-auto) so every boundary is a resumable checkpoint |  |
| NICE | BL-WORK-04 | met (abe65074) | drive phases through the CLI, not an in-context skill call — a skill call has no process boundary |  |
| NICE | BL-WORK-05 | partial (abe65074) | One stage = one PR. stage-status.md records each stage's PR URL and merge SHA and a non-empty Next action. |  |
| NICE | BL-WORK-14 | met (abe65074) | hard caps, e.g. 4 workers / 4 worktrees (PARLL) |  |
| NICE | BL-WORK-16 | met (abe65074) | Tasks carry [model:<lane>] / [fallback:<lane>]; lanes (impl-premium, impl-mid, docs-cheap) map to each CLI's model id. Budgets SPEND, MDLFL, PARLL, CTXBG. |  |
| NICE | BL-WORK-19 | partial (abe65074) | attribution: one bot author + fixed trailer; per-model Co-Authored-By banned; enforced by commit-msg hook + CI check |  |
| NICE | DK-U-03 | missing (abe65074) | `make test` fails when zero suites are registered |  |
| NICE | DK-U-05 | missing (abe65074) | tags.md generated from tags.yaml |  |
| NICE | DK-U-08 | missing (abe65074) | Attribution enforced: commit-msg hook + CI check, shipped as generated artifacts |  |
| NICE | DK-U-14 | missing (abe65074) | Tag loader refuses test-guarded command legs; `dkify tag migrate --guards` |  |
| NICE | DK-U-15 | missing (abe65074) | One place sets dkify's version |  |
| NICE | DK-U-16 | partial (abe65074) | Retire lingering surfaces of retired agents |  |
| NICE | DK-U-17 | partial (abe65074) | Canonical-name sweep (glossary) |  |
| OUT | BL-CI-G-01 | met (abe65074) | A pull_request trigger is never restricted by base branch. |  |
| OUT | BL-CI-G-02 | met (abe65074) | Workflows that provide a required check carry no `paths:` filter; never rename them (add jobs instead). |  |
| OUT | BL-CI-G-03 | missing (abe65074) | group: ${{ github.workflow }}-${{ github.ref }}; cancel-in-progress only for pull_request. Never cancel main/schedule — a cancelled main run reads as verified. |  |
| OUT | BL-CI-G-04 | missing (abe65074) | timeout-minutes on every job |  |
| OUT | BL-CI-G-05 | partial (abe65074) | top-level permissions: contents: read; widen per job |  |
| OUT | BL-CI-G-06 | missing (abe65074) | Third-party actions pinned by full SHA + version comment; grouped Dependabot |  |
| OUT | BL-CI-G-07 | partial (abe65074) | Org tooling consumed as a pinned image digest, never a moving tag |  |
| OUT | BL-CI-G-08 | n-a (abe65074) | Bot PRs opened with a GitHub App token (GITHUB_TOKEN PRs trigger no checks) |  |
| OUT | BL-CI-G-09 | met (abe65074) | `// true` on a gating command (Alchemy lint: yamllint // true, then grep 'error') |  |
| OUT | BL-CI-G-10 | met (abe65074) | continue-on-error / soft_fail on a required leg |  |
| OUT | BL-CI-G-14 | missing (abe65074) | skip-green on a missing secret on automatic triggers ([LOUD], alch-D-06) |  |
| OUT | BL-CI-G-15 | n-a (abe65074) | Unrecognized or mixed paths fail the path classifier (.github/path-classifier.yaml) |  |
| OUT | BL-CI-G-16 | missing (abe65074) | Shallow clone fails freshness rather than guessing (exit 2) |  |
| OUT | BL-CI-G-23 | n-a (abe65074) | One file maps changed paths to classes (infra-direct-to-main, staging-first, gitops-two-approver, manual-promotion-only, npm-publish; mixed-requires-split emitted); fail closed; one labelled override. |  |
| OUT | BL-CI-G-24 | missing (abe65074) | emissions: annotations `::error file=,line=,title=[TAG]::what — fix: how` + one-screen step summary on every PR workflow |  |
| OUT | BL-CI-G-25 | partial (abe65074) | PRs write '## Unreleased'; a bot assigns VERSION after merge via App PR. One place sets each version; CI passes no override (alch-D-11). |  |
| OUT | BL-CI-G-26 | missing (abe65074) | flake rate by workflow |  |
| OUT | BL-CI-G-27 | missing (abe65074) | runner minutes per PR |  |
| OUT | BL-CI-G-28 | missing (abe65074) | time to green per PR |  |
| OUT | BL-CI-G-29 | missing (abe65074) | checks ran vs required (catches #1144-class regressions) |  |
| OUT | BL-CI-G-30 | missing (abe65074) | annotation led to a fix without a human |  |
| OUT | BL-REPO-14 | missing (abe65074) | .dk/plans/work-orders/ |  |
| OUT | BL-WORK-06 | missing (abe65074) | CODEOWNERS + ruleset required reviews |  |
| OUT | BL-WORK-07 | missing (abe65074) | sub-issues + `Closes #n` in PR body |  |
| OUT | BL-WORK-08 | missing (abe65074) | PR template with stage/spec/plan links |  |
| OUT | BL-WORK-09 | missing (abe65074) | versioned ruleset export (gh api) in repo |  |
| OUT | BL-WORK-10 | missing (abe65074) | committed labels file + sync workflow |  |
| OUT | BL-WORK-13 | n-a (abe65074) | one throwaway test DB per worktree (PR #28) |  |
| OUT | BL-WORK-15 | partial (abe65074) | sub-agents cannot push; publishing is a human (or App) step — today a regex denylist in dkd only; enforce with branch protection instead |  |
| OUT | BL-WORK-17 | partial (abe65074) | supervisor runs brief -> merged PR and escalates on exactly four triggers (destructive, unresolvable ambiguity, …) |  |
| OUT | BL-WORK-18 | partial (abe65074) | critic subagents end with a machine-parseable VERDICT line; irreversible items need an ADR + two-critic quorum |  |
| OUT | BL-WORK-20 | partial (abe65074) | telemetry: off by default, 3-key opt-in, whitelist projection via outbox; DK-OS v3 is the control plane |  |
| OUT | DK-U-06 | missing (abe65074) | Run-sync client to dk.run.sync.v2 at POST /v1/run-sync (work order W5, run-sync part) |  |
| OUT | DK-U-07 | missing (abe65074) | Telemetry endpoint consistency (events.py probe, flush.py, exporter, AGENTS.md, docs) |  |
| OUT | DK-U-09 | missing (abe65074) | Step-summary / annotation helper every scaffolded repo gets |  |
| OUT | DK-U-10 | missing (abe65074) | Action SHA pinning + Dependabot (dkify and template) |  |
| OUT | DK-U-11 | missing (abe65074) | Job timeouts on every job |  |
| OUT | DK-U-12 | missing (abe65074) | Concurrency never cancels main |  |
| OUT | DK-U-13 | missing (abe65074) | `dkify ci lint`: one workflow-policy checker shipped to every repo |  |
| OUT | DK-U-18 | partial (abe65074) | Pinned-image rollout to consumers |  |

(DK-U-06 verified landed: /v1/run-sync in run_sync.py, operational_sync.py, feature_sync.py. DK-U-07 still open: telemetry/events.py:3,62 probes /orgs/:orgId/harness/runs.)

## 4. Planned direction vs "lightweight, fast, accurate, central files + local override"

| Planned item | Verdict | Why |
|---|---|---|
| Central install (spec 017: scripts/templates/reference into the wheel; dkd from wheel) | **HELPS — do first** | Directly the owner's model. Extend command_bodies' override→wheel lookup to every shared file (`.dk/<path>` beats packaged). Drop the "version pin in config.yaml" half. |
| Scaffold prune (382→175 files; stop copying templates, typesafe tests, logos, dup CI) | **HELPS** | Go further: no per-project `.dk/.venv` (105 MB, source of rc4 uv-workspace bugs and the init crash class), no plane/prices/distributor/debug seeds unless enabled, no .goosehints full copy if goose can import. |
| Split init/upgrade/doctor, retire harnesses.py, one version source | **HELPS** | Only if it deletes code. |
| Plane out of core | **HELPS** (−6k lines) | But not via plugin/marketplace machinery — just delete it from core; a project that wants it copies skills into its override dir. |
| Repo-local app harness (015, landed) | **MIXED** | The need (app-specific skills rendered to every agent) is real, but a local override/extra-commands dir already provides it. 015 added registry, owners, requires.dkify ranges, verify with exit-code contract, namespace rules, CLI `--describe` contract, [NOHRN] gate. Keep the render-from-dir core; freeze the rest. |
| Marketplace + plugins + lock + git hardening + cache + leak rule + customer scope (016, 8 stages; S1 on main, S2 held) | **ADDS WEIGHT** | Builds a package manager. Manifest schema 2 already raised the rollback floor. Stryker "copy diverged" problem is solvable with a git submodule/subtree or a shared central dir. Recommend stop after S1 or revert it. |
| Lock (`dkify.lock`), pin-aware launcher (#494), certified release manifests, signed provenance | **ADDS WEIGHT; contradicts owner** | Owner: "don't care for a pinned release, clean main". |
| Capture bundle (P0) | **MIXED** | Useful only as "keep the gate log and diff on failure, locally". The spec (argv, config diff, host identity, env verdict, redaction, size caps) is heavy. |
| `dkify watch pr/run/feature/ci` | **ADDS WEIGHT** | `gh pr checks --watch` exists. |
| DK-OS wiring (run sync, mesh /v1, enrollment, fleet, worker, execution-profile, services, project/repository) | **OUT OF CORE** | Separate package/plugin. It is why the CLI has 42 command groups. |
| v4: harness-first init, org policy, missions, sandboxed plugin runtimes, structured-everything/MCP-for-every-command, execution contract v3 | **ADDS WEIGHT** | Moves further from a lightweight harness. "Vocabulary as code" and "capture-driven lessons" are the only cheap ones. |
| Unification baseline S1/S2(template)/S5/S7 | **HELPS** | Small, correctness-restoring. S3/S4/S9/S11/S12/S13 are CI/enterprise governance for dkify itself. |

## Suggested lightweight core (for the rebuild conversation)
Keep: init/upgrade/check (manifest, non-destructive), command bodies + override resolution extended to all shared files, agent renderers (claude/codex/goose), spec→plan→tasks→stage prompts, `graph waves`, `implement verify` (gates → commit/rollback) run by the agent in-session, `tag check`, hooks that actually block (exit 2), memory files, attribution rule + optional commit-msg hook, a fail-closed CI template.
Move out or delete: distributor/dkd, mesh, fleet, services, auth/connect/project/repository/worker/execution-profile/feature/routing/fidelity/runs sync/telemetry/store, conductor, jev, marketplace, plane, packs, per-project venv, headless `implement run`/swarm spawn orchestration (keep as optional).
