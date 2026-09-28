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

## `dkify attribution check [--range A..B] [--pr-body-file F] [--commit-msg FILE [--fix]]`

- It is a no-op pass (exit 0, "attribution = none") unless `attribution = "dkify"`.
- `--range`: for each commit, its author must equal the rule's identity when one is set, and its trailer block must carry no banned phrase. A finding names the SHA, the line and `.dk/memory/attribution.md`. An unresolvable range exits 2 with `git fetch` as the remedy.
- `--pr-body-file`: checks for any banned phrase anywhere in the body.
- `--commit-msg FILE --fix`: finalizes the file in place (this is what the git hook runs). Exit 0.
- Exit 1 on any finding.

## `dkify hook commit-msg <file>`

- The git `commit-msg` hook's target. It finalizes the message in place, warns on stderr naming the stripped phrase and the rule file, and always exits 0.
- The installed shim runs `<hook_bin> hook commit-msg "$1" || true`. When the shim binary is missing it prints one line and exits 0.

## `dkify check`: `attribution` leg

- SKIP when `attribution != "dkify"`.
- On `pull_request` (`GITHUB_BASE_REF` set): range `origin/$GITHUB_BASE_REF..HEAD`, plus the PR body from `$DK_PR_BODY_FILE` when set.
- On `push`: `$DK_PUSH_BEFORE..$DK_PUSH_AFTER`.
- Locally: `<default branch>..HEAD`.
- An unresolvable range fails the leg. It never passes by seeing nothing.
