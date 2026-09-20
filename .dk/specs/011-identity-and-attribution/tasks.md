# Tasks — 011-identity-and-attribution

## Phase 1 — One source

- [x] T201 `src/dkify/attribution.py` — parse `.dk/memory/attribution.md`; `identity()`, `trailer()`, `banned_phrases()`
- [x] T202 Packaged default reproducing today's identity and trailer byte-for-byte
- [x] T203 [P] Test: absent file -> default; malformed file -> default + doctor finding
- [x] T204 [P] Test: editing the file changes `identity()` with no regeneration

## Phase 2 — Collapse the literals

- [ ] T210 `pipeline/implement.py:36,778,836`
- [ ] T211 `pipeline/auto.py:217,234`
- [ ] T212 `pipeline/swarm.py:126` — stop repeating the constant
- [ ] T213 [P] `mesh/backends/git.py:28`, `mesh/backends/local.py:52`
- [ ] T214 [P] `execution/worker.py:96,97,167,172`
- [ ] T215 [P] `local_worker.py:160,161`
- [ ] T216 [P] `project_cli.py:78,79,85`
- [ ] T217 Test: no `"Dkify by Data Kinetic"` literal outside the packaged default

## Phase 3 — Reach every agent

- [ ] T220 Every adapter surfaces `.dk/memory/attribution.md` (today: `agents/opencode.py:96` only)
- [ ] T221 The generated context block names the authorship rule
- [ ] T222 [P] Test: each agent's generated context references the rule file

## Phase 4 — Enforce

- [ ] T230 Strip banned phrases at commit-message construction, warning with phrase + rule file
- [ ] T231 Same at PR-body construction
- [ ] T232 [P] Test: a `Co-Authored-By: Claude` line cannot reach a dkify commit
- [ ] T233 [P] Test: the configured trailer appears exactly once, never duplicated

## Phase 5 — Credential clarity

- [ ] T240 `doctor`: is `gh` authenticated for the host?
- [ ] T241 `doctor`: can git reach `origin` with the configured helper?
- [ ] T242 `doctor`: flag authenticated-but-unreachable; name `gh auth setup-git`
- [ ] T243 [P] Docs: the two-credential-store trap (gh keyring vs osxkeychain) — `docs/user-guide/auth.md`

- [ ] T244 Correct the rationale in `attribution.md`: author identity does not survive `gh pr merge --squash` (observed on #166); the `Co-Authored-By` trailer is the only mechanism that reaches a squash-merged `main`
