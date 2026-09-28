# dkify 3.5

Spec-driven development for **Claude Code, Codex and OMP**. The agent does the work, natively, in its own session. `dkify` **reports and verifies**: what is true about your tasks, which can run in parallel, whether the gates pass, and what happened.

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
cd your-repo && dkify init            # < 1 s, offline, ~10 files
```

Re-run the same line to update: `main` is the release. On dkify 3.x? Run `dkify adopt` in each project — see [UPGRADING.md](UPGRADING.md).

Then, in your agent: `/dk-specify <brief>` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze` → `/dk-implement` or `/dk-swarm` — or `/dk-auto <brief>` to plan and `/dk-build` to build every stage to completion.

- **Installed once, overridable per repo.** Commands, templates and agent definitions live in `~/.dk/share`. Put your own version at the same path under `.dk/overrides/` and it wins.
- **One config file.** `.dk/config.toml`, layered over `~/.dk/config.toml`. `dkify config` shows every value and where it came from; `dkify config explain <key>` says what it does.
- **Emits, never hides.** Every command prints what it did (`--json` for NDJSON); every change lands in `.dk/runs/events.jsonl`.
- **Offline by default.** Connecting to DK-OS (`dkify connect`) is opt-in.

The rebuild plan is [`_research/plan-lazarus.md`](_research/plan-lazarus.md); the DK-OS runtime plan is [`_research/plan-runtime.md`](_research/plan-runtime.md).
