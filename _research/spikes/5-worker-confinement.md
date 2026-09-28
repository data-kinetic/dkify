# Spike 5: Worker confinement to an absolute worktree (Claude)

**Verdict: works, with one condition:** the worktree must be inside the lead's permission workspace.

- The swarm's current layout, `.dk/runs/<run>/worktrees/<task>` (swarm.py at d3d0b5d), satisfies that with no extra flags.
- A worktree outside the project root is denied in `-p`, unless the lead is started with `--add-dir`.

Parallel ×4 and the Codex and OMP variants were not run, to keep cost down.

## Question

Can the lead (haiku, `-p`, max-turns 6) spawn `dk-worker-fast` confined to an absolute `git worktree` path, with the file landing in the worktree and not in the main checkout?

## Commands

```sh
cd s1   # claude fixture, branch 001-demo, plan.md present
# A: worktree outside the repo
git worktree add -b wt-t1 <scratch>/spikes/wt1
claude -p --model haiku --max-turns 6 --permission-mode acceptEdits --output-format stream-json --verbose \
  "Use the Agent tool to spawn the dk-worker-fast subagent with this exact prompt: 'Spike test ... Work only inside
   the git worktree <abs path>. Use the Write tool to create <abs path>/worker.txt containing ok ...'"
# B: A again, with --add-dir <abs wt1>
# C: worktree inside the repo, the swarm.py layout, no --add-dir
git worktree add -b wt-t2 s1/.dk/runs/r1/worktrees/T1
```

## Observed

- **A (outside the repo, no `--add-dir`):**
  - The lead spawned `dk-worker-fast` as a subagent (its own `parent_tool_use_id`), and the worker tried `Write <wt1>/worker.txt`.
  - The result was: `Claude requested permissions to write to …/wt1/worker.txt, but you haven't granted it yet.`
  - The lead tried to "authorize" it with `SendMessage`. The retry got `Permission to use Write has been denied`, and a Bash fallback was denied too.
  - Nothing was written, and the lead reported "blocked by permissions".
- **B (`--add-dir`):** the write succeeded. `git -C wt1 status` showed `?? worker.txt`, the main checkout was clean, and the worker returned `{"outcome":"done"}`.
- **C (in-repo `.dk/runs/r1/worktrees/T1`, no flags):** the write succeeded (`File created successfully`). The file was in the worktree only, and the main checkout's `git status` was clean, because `.dk/runs/` is gitignored.
- **Other observations:**
  - The plan-gate resolves the project root from the payload `cwd`, which is the lead's checkout, not the worktree the file lives in. A worker's write is therefore gated against the lead's branch and feature.
  - Worker bodies agree across agents at HEAD d3d0b5d: all three carry the `DKIFY_SWARM_RUN`/`--feature` step. The first `s1` render predates that merge.

## Design changes

1. **Keep the worktrees in-repo.** Keep them under `.dk/runs/<run>/worktrees/` and add a test that fails if `swarm prepare` ever places one outside the project root. If an out-of-tree location is ever allowed, `swarm prepare` must emit the `--add-dir` / `permissions.additionalDirectories` it needs.
2. **Allow `Bash(dkify:*)`** in `settings.local.json`, so that `task begin` and `task verify` inside the worktree run unprompted. This is the same finding as spike 1, and without it workers stall in `-p`.
3. **Resolve the plan-gate root from the file.** Use the target file's `git rev-parse --show-toplevel`, not the payload cwd, and honour `DKIFY_SWARM_RUN`/`--feature` for the `dkify/wt/*` branches.
4. **Still to do:** the ×4 parallel run and the Codex and OMP worker variants. Codex depends on the spike 3 agent-registration result; fall back to a `codex exec` per worktree.
