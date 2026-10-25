# Quickstart: checking 827 by hand

Run from this checkout with an isolated home, in a scratch repository. Nothing here touches `~/.dk`.

```bash
export DKIFY_HOME="$(mktemp -d)" ; repo="$(mktemp -d)" ; cd "$repo" && git init -q && git commit -q --allow-empty -m base
dk() { uv run --frozen --project <this checkout> dkify "$@"; }
dk init --agents claude
```

**A reference with parameters (US1)**

```bash
dk tag add TYPED                                   # exit 2: needs --param typecheck=… --param no_any=…
dk tag add TYPED --param typecheck=true --param no_any=true
grep -A3 '^\[tags.TYPED\]' .dk/config.toml         # use = "dk/TYPED@1" and params, no copied rules
dk tag check                                       # self-test of TYPED first, then two command rules PASS
```

**A collision warns (US1, N1)**: add `[tags.NOLOG]` with a local grep by hand; `dk tag list` prints the warning and
the fix; an edit through the hook prints nothing about it.

**Proof reuse (US3)**: simulate one CI job.

```bash
export GITHUB_ACTIONS=true GITHUB_RUN_ID=1 GITHUB_RUN_ATTEMPT=1 GITHUB_JOB=check RUNNER_NAME=local \
       GITHUB_WORKFLOW_REF=o/r/.github/workflows/dk.yml@refs/heads/x RUNNER_TEMP="$(mktemp -d)"
# a rule: { command = "touch ran.marker && <test command>", proven_by = ["tests/test_a.py"] }
dk proof run --junit .dk/runs/junit.xml -- python3 -m pytest tests/test_a.py --junitxml=.dk/runs/junit.xml
dk tag check            # PASS "proven by .dk/runs/junit.xml (1 tests, run 1/1)"; ran.marker not created
export GITHUB_RUN_ATTEMPT=2 ; dk tag check          # the real command runs; ran.marker created
```

An unstamped build never reuses proof: write `_build.json` into this checkout's `src/dkify/` only in a throwaway copy.

**Modes (US4)**

```bash
dk config set check.pr_mode affected
GITHUB_EVENT_NAME=pull_request dk check --changed --base "$(git rev-parse HEAD~1)"   # narrowed
GITHUB_EVENT_NAME=push dk check --changed --base "$(git rev-parse HEAD~1)"           # full
dk --json check --changed | tail -1                 # mode, reason, changed, seconds per leg and tag
```
