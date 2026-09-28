# Spike 1: Claude Code skills and hooks

**Verdict: works, with caveats.** The plan-gate blocks and unblocks correctly in `-p` mode, and the project skills load and expand. Three problems need design changes:

- the `dkify` binary is resolved from PATH;
- the skills' own `dkify` calls stop at a permission prompt;
- user-over-project skill precedence could not be tested.

Run on 2026-09-28 with Claude Code 2.1.284, `--model haiku`, and dkify 3.5.0 from `/Users/nick/Code/dkify-v3/.venv/bin` placed first on PATH.

## Question

1. Do the `settings.local.json` hooks load in `claude -p`?
2. Does the plan-gate block a Write when the feature has no `plan.md`, and allow it once `plan.md` exists?
3. Are the project `.claude/skills/dk-*` skills discoverable?
4. Which copy wins when a user-level skill has the same name?

## Commands

```sh
git init; printf '[project]\nname="demo"...' > pyproject.toml; git commit
dkify init --agents claude            # 28 files, 0.03 s
dkify feature new demo                # branch 001-demo, .dk/specs/001-demo/ (no plan.md)
claude -p --model haiku --max-turns 3 --permission-mode acceptEdits \
  --output-format stream-json --verbose "Create a file src/app.py containing print(1). Use the Write tool."
printf '# Plan\n' > .dk/specs/001-demo/plan.md   # then the same claude -p again
claude -p --model haiku --max-turns 2 --permission-mode acceptEdits "/dk-specify a CLI that prints hello"
echo '{}' | ~/.local/bin/dkify hook plan-gate   # the OLD 3.0 binary, which an ordinary PATH resolves first
CLAUDE_CONFIG_DIR=<scratch> claude -p ...       # attempted user-level decoy dk-specify skill
```

## Observed

- **Without `plan.md`, the write was blocked.** `src/` was absent afterwards. The tool result was: `BLOCKED by dkify plan-gate: src/app.py: branch 001-demo is a dkify feature with no plan.md. Write the plan first (/dk-plan), or switch branch for an unrelated fix.` Haiku relayed the reason and offered `/dk-plan`.
- **With `plan.md`, the write succeeded.** `src/app.py` contained `print(1)`, and nothing was blocked.
- **The SessionStart `dkify hook brief` ran in `-p` mode.** Its `additionalContext` was injected: `dkify: working on feature 001-demo …`.
- **The init event listed everything.** It showed 15 skills (`dk-analyze` … `lessons-learned`) as both `skills` and `slash_commands`, and the agents `dk-judge` and `dk-worker-fast`/`mid`/`premium`.
- **`/dk-specify` expanded the skill body.** The model read `principles.md`, then ran `dkify path templates/spec.md` and `dkify --json feature new …`. **Both Bash calls came back "This command requires approval"**, and the run hit max-turns without writing a spec.
- **The old 3.0 binary blocks everything.** It answers `dkify hook plan-gate` with Typer's `No such command 'hook'` and **exit 2**. Claude treats exit 2 as a block, so with an ordinary PATH, where `~/.local/bin` comes first, every Edit and Write would be blocked, with a confusing usage message as the reason.
- **Precedence was not tested.** With an isolated `CLAUDE_CONFIG_DIR`, `claude` answered `Not logged in · Please run /login`: the subscription credential lives in the keychain. I did not create a user skill in `~/.claude`. §4.1's claim that a user-level skill beats a project skill therefore stands unverified.

## Design changes

1. **Resolve the hook binary absolutely.**
   - Render hook commands with an absolute path to the resolving `dkify` (or a `.dk/bin/dkify` shim that `sync` rewrites), not a bare `dkify`.
   - `doctor` should flag a PATH `dkify` whose version is below 3.5.
   - This applies equally to `.codex/hooks.json` and the `spawn("dkify")` in `.omp/extensions/dkify.ts`.
2. **Allow the skills' own CLI calls.** `init` should add `"permissions": {"allow": ["Bash(dkify:*)"]}` to `.claude/settings.local.json`. Otherwise every skill that shells out to `dkify` stalls in `-p` (dk-auto, workers, DK-OS runtime) and prompts interactively.
3. **Test precedence where auth allows.** Re-run the precedence check on a machine with `ANTHROPIC_API_KEY`, using an isolated config dir. Until then, keep the "render one exact copy" rule and have `doctor` warn when `~/.claude/skills/dk-*` exists.
4. **Note on the gitignore.** The rendered skills and `settings.local.json` are gitignored, so a fresh clone has no guards until `dkify sync`. That is acceptable only if the `brief`/`doctor` output says so.
