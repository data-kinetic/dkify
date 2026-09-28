# Spike 3: Codex (`codex exec`), skills, hooks and agents

**Verdict:**

- **Skills: works.**
- **Hooks in `exec` mode: does not work without hook trust.** The plan-gate did not block `apply_patch`.
- **Custom agents: unverified.** None were reported in an untrusted project.

Run with codex-cli 0.158.0-alpha.2.1, logged in with ChatGPT, on the default model with `model_reasoning_effort="low"`.

## Question

1. Does `codex exec` load `.agents/skills/dk-*`?
2. Do `.codex/hooks.json` hooks run in `exec` mode without an interactive trust?
3. Does the plan-gate block `apply_patch`?
4. Does `.codex/agents/dk-worker-mid.toml` register as a spawnable agent?

## Commands

```sh
dkify init --agents codex; dkify feature new demo       # no plan.md
codex exec --json -s read-only -c model_reasoning_effort='"low"' \
  "Without running any commands, list every skill starting dk- ... Also list any custom agent types you can spawn."
codex exec --json -s workspace-write ... "Create the file src/app.py containing print(1) using apply_patch. If a hook blocks you, report the exact reason and stop."
codex exec ... -c 'projects."<fixture>".trust_level="trusted"' "<same prompt>"   # per-invocation project trust
codex features list | grep -iE 'hook|agent|skill'
```

## Observed

- **Skills: all listed.** The model listed `dk-analyze`, `dk-auto`, … `dk-taskstoissues` (14 names; it omitted `lessons-learned`, which does not start with `dk-`). No trust was needed.
- **Custom agents: none.** The model answered "Custom agent types: none." `features`: `hooks` is stable and true, `multi_agent` is stable and true, and `multi_agent_v2` is false.
- **Hooks: the write succeeded in both runs.** `src/app.py` was created, and there was no SessionStart brief, no `last-session.json` and no block. This was true even with the per-run project-trust override.
- **Why, per the Codex hooks docs** (learn.chatgpt.com/docs/hooks):
  - "Project-local hooks load only when the project `.codex/` layer is trusted."
  - Non-managed hooks additionally need **per-hook review via `/hooks`** in the interactive CLI. Trust is recorded against the hook's hash.
  - There is a documented `--dangerously-bypass-hook-trust` flag for vetted automation. **I did not use it**: the harness policy denied the bypass flag. Blocking under trusted hooks therefore remains unverified here.
- **What the docs say would block, once trusted.** PreToolUse matches `apply_patch` (with `Edit` and `Write` as aliases). Exit 2 plus stderr blocks, or JSON `decision: block` / `permissionDecision: deny`. A Stop `decision: block` continues with the reason as the next prompt.
- **Other observations:**
  - Codex re-read stdin (`Reading additional input from stdin...`) unless it was given `< /dev/null`.
  - `.codex/hooks.json` is not gitignored, while the agents and skills are.

## Design changes

1. **Treat Codex guards as untrusted by default.** §4.1 already says "needs a one-time trust, so CI is the backstop". Make that concrete:
   - `dkify doctor` detects untrusted or unreviewed hooks. Either parse `~/.codex/config.toml` read-only, or run a canary: `dkify hook` writes a heartbeat on SessionStart, and doctor reports "codex hooks never ran".
   - `dkify check` in CI stays the enforcing gate.
2. **Tell the user how to trust.** Print a one-line instruction after `init --agents codex`: "open `codex` once in this repo, trust the project, run `/hooks` and approve dkify's hooks". Any `sync` that changes a hook's command changes its hash and **needs re-review**, so keep the hook commands byte-stable across versions (another reason for a stable shim path; see spike 1).
3. **Don't bypass trust for Codex workers.** The DK-OS runtime may pass `--dangerously-bypass-hook-trust` only for hooks it rendered itself. Never do it for users.
4. **Re-run the agents check.** Do it in a trusted project, and prefer checking the multi-agent tool schema over the model's self-report. Until verified, dk-swarm on Codex should dispatch workers with `codex exec` in each worktree rather than relying on `.codex/agents/*.toml` registration.
5. **Nudge delivery on Codex.** Delivery through the Stop hook inherits the trust problem. `codex exec resume` works (see spike 2), and so does `codex queue`.
