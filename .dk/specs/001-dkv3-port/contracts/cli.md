# Contract: CLI surface added by 001-dkv3-port

Every command supports the global `--json` (NDJSON: `event` lines, then one `result`).
Exit codes: 0 ok, 1 finding or failure, 2 usage or precondition, 3 nothing to check.

## Stage evidence (D005)

- `**Closed by**: <sha> · CI <url> · <conclusion> · recorded <ts> · source: gh|actions|manual` is a stage field (3.0's line). /dk-stage writes it at close from `gh pr view` / `gh run list`; `dkify --json stage status --stage N` reports it as `stage.closed_by`.
- `dkify stage close` is unchanged from 3.5.0 (`--pr`, `--merge-sha`).
- Closure (`verified | claimed | unverifiable | contradicted | open`) and the dk.stage-status.v2 view are the plane plugin's (data-kinetic/dk-harnesses `plugins/plane`); proof from main before Done is the dk-os validator's. There is no `dkify stage verify`.

## `guards.plan_gate` (config)

| Value | Behaviour |
|---|---|
| `branch` (default) | A feature branch needs that feature's `plan.md`. Otherwise a code edit needs a `.dk/plans/*.md` (not README) or `.dk/bugs/*/report.md` added or changed relative to `merge-base(HEAD, default branch)`, or untracked. No git or no default branch: the `feature` behaviour, plus one stderr note. |
| `feature` | Exactly the 3.5.0 behaviour. |
| `off` | No gate. |

Block message (stderr, exit 2): `BLOCKED by dkify plan-gate: <rel>: no plan for this branch (<branch>). Add .dk/plans/<YYYY-MM-DD>-<slug>.md describing this change (or start a feature with /dk-specify), then edit again.`

## `share/hooks/commit-msg.sh` (DKOSPLAT-61, D004)

- `commit-msg.sh MSGFILE` is git's commit-msg hook, installed by `sync` into `git rev-parse --git-path hooks/commit-msg` when `attribution = "dkify"`, unless `core.hooksPath`, `.husky/`, `lefthook.yml` or a foreign hook owns it (then `sync` warns and prints the line to add; doctor warns). It removes banned lines from the trailer block, keeps each trailer line once, ends the message with the rule's trailer (loose trailers such as `Run-Id:` join its last paragraph), warns about banned phrases in the body, and always exits 0.
- `commit-msg.sh --range A..B [--body F]` is the CI check the dk.yml template runs (`sh "$(dkify path hooks/commit-msg.sh)" …`): exit 1 naming each commit and line (or the PR body line), exit 2 when the range does not resolve or the rule file is missing.
- Banned phrases: the rule file's "Banned phrases" list items, else the defaults (Claude, GPT, Gemini, Qwen, Codex and Copilot co-author lines, the robot "Generated with" footer, "Written by"). Case-insensitive prefixes, cut at `...`, `…` or `<placeholder>`.
