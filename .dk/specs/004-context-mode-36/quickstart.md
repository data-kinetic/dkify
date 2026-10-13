# Quickstart: checking 004-context-mode-36 by hand

All commands run from a dkify checkout `DK` on this branch, against a dkify 3.7 project `P` (`.dk/config.toml`; the feature was built on 3.6 and ported to 3.7.2 on 2026-10-09).

```bash
DK=~/Code/dkify    # this checkout
cd "$P"

# 1. The seam: inside Claude Code, a task attempt names its session
dkify task verify T001 && tail -1 .dk/runs/tasks.jsonl | python3 -m json.tool | grep -E 'agent_session_id|"command"'

# 2. Capture and inspect usage (safe to repeat; one record per attempt)
uv run --project $DK python $DK/scripts/run_usage capture --since 2026-10-05
uv run --project $DK python $DK/scripts/run_usage show

# 3. Export for dkify-ops (stdout = records only; diagnostics on stderr)
uv run --project $DK python $DK/scripts/run_usage export --since 2026-10-05 > records.ndjson; echo "exit $?"

# 4. The opt-in (Claude on Haiku for a smoke check)
uv run --project $DK python $DK/scripts/context_mode bootstrap
uv run --project $DK python $DK/scripts/context_mode check
uv run --project $DK python $DK/scripts/context_mode run --arm on -- --model haiku

# 5. Nothing under ~/.claude belongs to Context Mode
test ! -e ~/.claude/context-mode && echo "SC-4: no ~/.claude/context-mode"
```

SC-4's differential method (before and after the same small task, without and with the opt-in):

```bash
find ~/.claude ~/.npm -path '*/projects/*' -prune -o -type f -print0 | xargs -0 shasum > before.txt
# … run the task …
find ~/.claude ~/.npm -path '*/projects/*' -prune -o -type f -print0 | xargs -0 shasum > after.txt
diff before.txt after.txt   # the `with` change set must be a subset of the `without` one
```

The replay (needs dk-os 012's 3.x-era `replay-tasks.json`, X-C; dkify#607's `dkify.budget` is on main since 3.7.0):

```bash
uv run --project $DK python $DK/scripts/context_mode replay --tasks pilot/replay-tasks.json \
    --repo ~/Code/dk-os --root /tmp/dk-replay --out .dk/specs/004-context-mode-36/verification/replay
```
