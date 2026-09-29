# Contract: CLI surface added by 001-dkv3-port

Every command supports the global `--json` (NDJSON: `event` lines, then one `result`).
Exit codes: 0 ok, 1 finding or failure, 2 usage or precondition, 3 nothing to check.

## `dkify stage evidence [--feature F] --stage N (--pr P | --sha S) [--ci-url U] [--ci-conclusion C]`

- Sources, in order:
  1. `--pr P` with `gh`: the merge commit, and the conclusion of the CI runs on that SHA (every run concluded; any non-success → that conclusion).
  2. Inside GitHub Actions (`GITHUB_ACTIONS=true`) with `--sha`: `U = $GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID`, and `C` from `--ci-conclusion` (required).
  3. `--sha S --ci-url U --ci-conclusion C` by hand: source `manual`.
- `--sha HEAD` (or any rev) is resolved to 40 hex.
- Writes one line under the stage: `**Closed by**: <sha40> · CI <url> · <conclusion> · recorded <RFC3339Z> · source: <gh|actions|manual>`.
- The same evidence again is a no-op (exit 0, "unchanged"). Different evidence replaces the line and prints the old one on stderr.
- Exit 2 with no usable source, an unknown stage, or a SHA that does not resolve. Nothing is written in those cases.
- Result: `{"feature","stage","evidence":{sha,ci_url,ci_conclusion,recorded_at,source},"changed":bool,"replaced":str|null}`.

## `dkify stage verify [--feature F] [--strict] [--v1]`

- Prints each stage's closure and reason.
- Warns on `claimed`. Errors on `contradicted`.
- Exit codes:
  - without `--strict`: 0, unless a stage is `contradicted` (then 1);
  - `--strict`: 1 on any `claimed`, `unverifiable` or `contradicted` stage;
  - 2 when the default branch cannot be resolved and some ✅ stage has evidence to judge.
- `--json` result: the `dk.stage-status.v2` document (see `stage-view.md`). With `--v1`, its v1 projection.

## `dkify stage close … [--no-evidence]`

- Unchanged, except that with `--pr` it records evidence through `stage evidence` before writing ✅.
- If recording fails, it exits 2 and writes nothing, unless `--no-evidence` was passed. Then ✅ is written, and `verify` later reports the stage as `claimed`.
- `--merge-sha`, when given, is still recorded verbatim. When evidence is recorded and `--merge-sha` is absent, `**Merge sha**` gets the evidence SHA.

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
