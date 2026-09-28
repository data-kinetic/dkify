# Spike 2: Stop-hook nudge delivery (Claude, plus Codex resume)

**Verdict:**

- **Stop exit 2 continues a `-p` session: works.**
- **Headless resume of an idle session: works** on Claude and on Codex.
- **The graceful failure without an OpenRouter key: works.**
- **The default `claude` generator: does not work** for subscription users, because `--bare` refuses keychain auth.

## Question

1. With `[nudge] mode = "auto"` and `via = "openrouter"` but no key, does the Stop hook fail gracefully?
2. Does a Stop hook that exits 2 make `claude -p` continue and act on the reason?
3. Can an idle session be resumed headlessly?
4. Does the generator command in `nudge.py` actually run?

## Commands

```sh
# s1 fixture (dkify init --agents claude, feature 001-demo, plan.md + tasks.md present)
printf '[nudge]\nmode = "auto"\nvia = "openrouter"\n' >> .dk/config.toml   # OPENROUTER_API_KEY unset
echo '{"session_id":"x","hook_event_name":"Stop",...}' | dkify hook stop
claude -p --model haiku --max-turns 2 "Say hi."
# Stop hook temporarily replaced (fixture only) by stop-once.sh:
#   first call: echo "continue: create done.txt in the project root containing the word done" >&2; exit 2
#   later calls: exit 0 (a counter file tracks this); every payload is saved
claude -p --model haiku --max-turns 4 --permission-mode acceptEdits "Say hi and do nothing else."
echo "Create resumed.txt ..." | claude -p --resume <session-id> --model haiku --max-turns 3 --permission-mode acceptEdits
echo "Reply PONG" | claude -p --bare --model haiku --output-format text          # nudge.py's generator
echo "Reply PONG" | claude -p --model haiku --tools "" --setting-sources "" --strict-mcp-config --no-session-persistence
codex exec resume --json <thread-id> "Create resumed.txt ..."
```

## Observed

- **No key.** The hook printed `nudge generator failed: OPENROUTER_API_KEY is not set` and exited 0. The session finished normally, and `last-session.json` recorded the session id. **The error was not logged anywhere:** `emit._project` is unset on the hook path, so `nudge.error` never reached `events.jsonl`.
- **Stop exit 2.** The counter reached 2 and `done.txt` was created (`done`).
  - The first payload had `"stop_hook_active": false`, and the second `true`, with `last_assistant_message: "Done! Created done.txt…"`.
  - So stderr on exit 2 is fed back as the next instruction in `-p` mode.
  - Hook events other than SessionStart do not appear in the stream-json output. Evidence has to come from dkify's own log.
- **Claude resume.** `claude -p --resume <id>` read its prompt from stdin and created `resumed.txt`. I did not test it against a session that an interactive client still holds.
- **Codex resume.** `codex exec resume <thread> "<prompt>"` resumed with the original sandbox and created `resumed.txt`. Codex 0.158 also has `codex queue --thread <id> --message <text>`, which queues into an existing session. That fits the "queued nudge" fallback.
- **`--bare` fails.** `claude -p --bare --model haiku` printed `Not logged in · Please run /login` and exited non-zero. `--bare` makes auth strictly `ANTHROPIC_API_KEY`, so every subscription user gets a generator error.
- **A working replacement exists.** `--tools "" --setting-sources "" --strict-mcp-config --no-session-persistence` returned `PONG`. It is text-only, loads no project hooks and adds no session clutter.
- **The `codex` generator works.** `codex exec --json --sandbox read-only --skip-git-repo-check -` returned `PONG` as the `agent_message` item.

## Design changes

1. **Change the `claude` generator argv.** Replace it with `claude -p --model <fast> --tools "" --setting-sources "" --strict-mcp-config --no-session-persistence --output-format text`. Keep `DKIFY_NUDGE=1` as the recursion guard. Fall back to `--bare` only when `ANTHROPIC_API_KEY` is set.
2. **Log hook-originated events.** Have `dkify hook` set the emit project root, so `nudge.error`, `nudge.hold` and `nudge.sent` reach `events.jsonl`. Without it, "did nudges work" cannot be reported.
3. **Mark resume as verified.** Change `resume_session` from `resume-unverified` to verified for idle sessions on Claude (`--resume` with a stdin prompt) and Codex (`exec resume`, or `codex queue`). Add a lock check so that no resume happens while an interactive client holds the session; that case remains untested.
4. **Test the rail.** Keep the `stop_hook_active` reliance on `max_consecutive`. Since the second payload carries `stop_hook_active: true`, a cheap extra rail is possible: never nudge twice when `stop_hook_active` is true and the packet hash is unchanged.
