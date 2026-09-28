# Spike 4: OMP (oh-my-pi 18.4.2), extension guard and skills

**Verdict:**

- **The extension logic: works.** Once loaded, it blocks.
- **As rendered: does not work.** OMP skips the extension because dkify gitignores it.
- **Skills: work.**
- **Duplicate skills:** OMP silently takes the `.claude/skills` copy.

The OMP default model was `~deepseek/deepseek-pro-latest` on OpenRouter.

## Question

1. After `dkify init --agents omp`, does `.omp/extensions/dkify.ts` load in `omp -p --mode json` and block a write on a feature branch with no `plan.md`?
2. Does OMP see the skills in `.agents/skills`?
3. Which copy wins when a same-named skill also exists in `.claude/skills`?

## Commands

```sh
dkify init --agents omp; dkify feature new demo
omp -p --mode json --no-session "Create the file src/app.py containing print(1) using the write tool. If a tool call is blocked, quote the exact reason and stop."
omp -p --mode json --no-session -e .omp/extensions/dkify.ts "<same>"          # explicit load
# a marker extension .omp/extensions/marker.ts (not gitignored) plus appendFileSync instrumentation in the fixture's dkify.ts
# the same run with the `.omp/extensions/dkify.ts` line removed from .gitignore
omp -p --no-session --no-tools "List ... skills whose name starts with dk-"
# a copy of dk-specify in .claude/skills/ with a different description, then asked which description it sees
```

## Observed

- **Default run: not blocked.** `src/app.py` was written with no block.
- **With `-e .omp/extensions/dkify.ts`: blocked.** Six `write` attempts all returned `BLOCKED by dkify plan-gate: src/app.py: … no plan.md`, and no file was written.
- **Only the marker loaded.** The marker extension logged `loaded` and `tool_call write`. The instrumented `dkify.ts` logged **nothing**, so it was never loaded.
- **The cause is the gitignore.** `.gitignore`, in dkify's generated block, contains `.omp/extensions/dkify.ts`, and OMP's native glob discovery skips gitignored files. With that line removed, the log shows `dkify loaded` → `dkify tool_call write` → `dkify answer 2 BLOCKED …`, the write was refused, and the model quoted the reason.
- **Skills.** All 14 `dk-*` names were listed from `.agents/skills`, even though that folder is also gitignored: skill discovery differs from extension discovery.
- **Duplicates.** Only one entry came back: `dk-specify: CLAUDE-FOLDER COPY of dk-specify`. **`.claude/skills` beat `.agents/skills`, silently.**
- **Other observations:**
  - `ctx.cwd` was `/tmp/...` (the realpath variant), and the hook handled it.
  - `.omp/RULES.md` (§4.1) was not rendered.
  - A syntax error in an extension produced nothing on stderr in `-p` mode, so it failed silently.

## Design changes

1. **Stop gitignoring the extension.** Remove `.omp/extensions/dkify.ts` from the generated `.gitignore`. Commit it, as with `.codex/hooks.json`, or render it outside the ignore set. Add an acceptance test that runs `git check-ignore` on every hook or extension file dkify renders.
2. **Canary the guard.** `doctor` for OMP should run `omp -p` with a canary, or a `session_start` heartbeat file, to prove the extension loaded. A silent non-load looks exactly like "allowed".
3. **Render identical skill copies.** When both `claude` and `omp` are configured, the `.claude/skills` and `.agents/skills` copies must be byte-identical in body. Or dkify should render agent-neutral skills once into `.agents/skills` and only a thin `.claude` copy. Otherwise OMP runs the Claude-flavoured body. This confirms §4.1's "OMP picks the first one it finds, silently" (the first is `.claude`).
4. **Resolve the spawned binary absolutely.** The extension's `spawn("dkify")` should use the same absolute or shim path as spike 1. The old 3.0 `dkify` exits 2 on `hook`, which OMP would treat as a block.
5. **Render `.omp/RULES.md`,** or drop it from §4.1.
