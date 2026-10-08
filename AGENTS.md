# dkify 3.5 (Plan Lazarus) — working in this repo

This repo is **the dkify tool**, rebuilt from scratch per `_research/plan-lazarus.md` (approved 2026-09-28; read §2 principles and the section for your module before writing code). Research that backs every decision is in `_research/` — `_research/native/features.md` has the exact behaviour to port.

## Conventions (every module)

- **Python ≥ 3.12, stdlib only** (dkify runs on 3.14: `.python-version`, `install.sh`), plus PyYAML (import it lazily, inside functions, and only to read harness/plugin/marketplace YAML). No other dependency without the owner's approval.
- **Startup budget.** `dkify --version` < 60 ms, hooks < 80 ms. Module top-levels import only stdlib and other dkify modules; anything heavy goes inside functions.
- **Commands register themselves.** A command module exposes `register(sub)` (argparse subparsers) and sets `fn=` handlers returning an int exit code. `cli.COMMAND_MODULES` lists the modules. Never add a flag without `--help` text.
- **Emit, never hide** (`dkify/emit.py`): `emit.event(kind, human_line, **data)` for every state change (it also appends to `.dk/runs/events.jsonl`); `emit.result(payload, human)` for the final answer; `emit.warn`. Every command works with the global `--json` (NDJSON).
- **Shared files** resolve through `paths.resolve(rel, project)` (override > machine > central > packaged). Never read `src/dkify/share/` directly.
- **Features** resolve through `features.resolve(project, name)` — never guess.
- **tasks.md** is parsed only by `dkify/tasks.py`.
- **Task attempts** are recorded only through `runlog.record_attempt()` (`dk.task-attempt.v1`; add fields, never rename).
- **Config** through `config.load(project)`; new keys go in `share/config.defaults.toml` with a comment above them (that comment is `dkify config explain`).
- **The DK-OS connection** (`.dk/runs/ops/`, dkify-ops writes it) is read only at `config.ops_dir(project)` (`paths.connection_root`): a git worktree's is its main checkout's, and nothing of it is copied into a worktree or back.
- **Exit codes:** 0 ok, 1 finding/failure, 2 usage or precondition, 3 "nothing to check" where a command defines it, 128 + n when signal n stopped it.
- **Children:** a project's or a plugin's command, or a git call that runs hooks, starts through `proc.run()` (`dkify/proc.py`), never `subprocess.run`: it leads its own session, a signal to dkify or a timeout ends its whole group, and a watchdog does it if dkify is killed (`watchdog=False` only for git, which is short).
- **Tests:** `uv run pytest`. Unit tests in `tests/unit/`, black-box tests (run the `dkify` binary in a temp repo with `DKIFY_HOME` set to a temp dir) in `tests/acceptance/`. Every behaviour you port gets the test that proves it. Never touch the real `~/.dk`.
- **Writes** go through `scaffold.Transaction` or write-temp-then-`os.replace`. Nothing half-written.

## Versions and releases

- The version is `pyproject.toml`'s, mirrored in `src/dkify/__init__.py` for the `--version` fast path (a test holds them equal); `dkify --version` adds the commit. **Bump it only when asked:** `uv run scripts/bump_version.py patch|minor|major|X.Y.Z --dry-run`, then the same with `--pr`. When that PR merges, `.github/workflows/tag-version.yml` tags `main` `vX.Y.Z`.
- **No wheels and no GitHub releases** until the PR and issue backlog is clear (owner, 2026-10-05). The `package-release` workflow is disabled. Installs come from `main` (or `DKIFY_REF=vX.Y.Z`) through `install.sh`.
- **3.x is frozen:** `release/3.0` takes security fixes only. Work goes to `main`, under epic #553.

## Commits

Author `Dkify by Data Kinetic <dkify@datakinetic.com>`. End every commit message with:

```
Buy the ticket. Take the ride.

Co-Authored-By: Dkify <dkify@datakinetic.com>
```

No `Co-Authored-By: Claude/GPT/Codex…` or "Generated with" lines.
