# dkify

The spec-driven delivery harness for multi-agent codebases.

`dkify` scaffolds a `.dk/` tree into a repository and renders **one** canonical command
pipeline into **every** agent runtime the project uses — so the same road works whether
the person at the keyboard is driving Claude Code, Codex, goose, Cursor, Gemini, Qwen or
opencode:

```
/dk.specify → /dk.clarify → /dk.plan → /dk.tasks → /dk.stage → /dk.implement
```

One source of truth for the work. Six other people's CLIs. And when you want it to run
unattended, the same commands execute headlessly with verification gates, a durable run
ledger, and a dependency graph that knows which tasks can safely run at once.

## Install

```bash
# from a clone
git clone https://github.com/data-kinetic/dkify && cd dkify && ./install.sh

# or piped
curl -fsSL -H "Authorization: Bearer $(gh auth token)" \
  https://raw.githubusercontent.com/data-kinetic/dkify/main/install.sh | bash
```

The `Authorization` header is not optional: `data-kinetic/dkify` is an **internal**
repository, and an anonymous request returns **404** — which reads as "no such repository"
rather than "you are not authenticated".

Prefers `uv`, falls back to `pipx`, then `pip`. Needs **Python 3.11+**.
See [docs/install.md](docs/install.md) for pinning a version, forks, and ssh.

## Quickstart

```bash
cd your-repo
dkify init your-project --ai claude,codex --profile dev
```

Then, in your agent of choice:

```
/dk.constitution         # conventions, and the tags this project enforces
/dk.specify brief.md     # a spec, on its own feature branch
/dk.plan                 # plan, research, data model, contracts
/dk.tasks                # a dependency-ordered task list
/dk.implement            # execute it, each task behind gates
```

Or without an agent session at all:

```bash
dkify auto run brief.md        # the whole pipeline, resumable
dkify implement run            # each task: gates, then commit or roll back
dkify graph waves              # what can safely run in parallel
dkify swarm run                # run those waves in isolated worktrees
```

`dkify doctor` answers "will this run *here*, from *this* clone?" — run it after a fresh
checkout or a move.

## Signing in

Everything above works with no credential. You need one only for the two things that leave
your machine — the hosted mesh and telemetry:

```bash
dkify auth login          # prompts for the token; verifies it before storing
dkify auth status         # org, subject, expiry — never the token itself
```

Stored at `~/.dk/credentials.json`, mode `0600`. **Never inside a repository**: everything
under `.dk/` is designed to be committed, and a token there is one `git add -A` from being
published.

For CI, `DK_API_TOKEN` / `DK_ORG_ID` beat the stored profile, so a job never needs a login
flow. Full detail in [docs/auth.md](docs/auth.md).

## Agent runtimes

Every agent gets the same commands in its own native format. Tiers reflect how far each is
certified for *headless* execution — all seven get artifacts regardless.

| agent | commands land at | context file | tier |
|---|---|---|---|
| Claude Code | `.claude/skills/<name>/SKILL.md` | `CLAUDE.md` | A — certified |
| Codex | `.codex/skills/<name>/SKILL.md` | `AGENTS.md` | A — certified |
| goose | `.goose/recipes/<name>.yaml` | `.goosehints` | A — certified |
| Cursor | `.cursor/commands/<name>.md` | `AGENTS.md` | B — best effort |
| Gemini CLI | `.gemini/commands/<name>.toml` | `GEMINI.md` | B — best effort |
| Qwen Code | `.qwen/commands/<name>.toml` | `QWEN.md` | B — best effort |
| opencode | `.opencode/commands/<name>.md` | `AGENTS.md` | C — emit only |

Adding an agent is one module in `src/dkify/agents/` plus one line in its registry.
Everything downstream picks it up with no further edits. See [docs/agents.md](docs/agents.md).

## What it gives you beyond the prompts

**Verification that has consequences.** `.dk/gates.yaml` runs after each task. Work that
fails its gates is rolled back, not left in the tree with a tick beside it.

**A dependency graph, not a keyword scan.** `dkify graph waves` returns topological levels
split so no two tasks in a wave write the same file — a check `[P]` alone cannot make.

**A durable run ledger.** `.dk/runs/` records every invocation: agent, model, tokens, cost,
gates, outcome, and a `parent_run_id` that makes `dkify auto resume` possible.

**Tags that execute.** `.dk/tags.yaml` holds runnable checks, and a tag with no check is
refused at load. Plus efficiency budgets for what the harness itself spends —
[docs/tags.md](docs/tags.md).

**Cross-project coordination.** The mesh: status, directed handoffs, and shared decisions
across repositories, on a local directory, a git remote, or the hosted API —
[docs/mesh.md](docs/mesh.md).

## Profiles and packs

A **profile** filters the core command set; a **pack** adds a domain bundle. Different
mechanisms on purpose — a profile is one, exclusive, and owns nothing.

```bash
dkify init myapp --profile dev      # the developer surface (default)
dkify pack add gtm                  # a domain pack, on any profile
```

## Layout

```
.dk/
  commands/          canonical command bodies — the single source of truth
  memory/            principles, constitution, decisions, lessons, stack
  specs/<feature>/   spec · plan · tasks · stage-status · verification
  runs/              the run ledger
  graph/graph.json   the dependency DAG the planners read
  tags.yaml          constraints that execute
  gates.yaml         verification gates
  models.yaml        one alias, seven concrete model ids
  manifest.json      what dkify wrote, so regeneration never clobbers your edits
  .venv/             the one interpreter every pack runtime uses
```

## Regeneration is non-destructive

`.dk/manifest.json` records the hash of **what dkify wrote**, not what the template holds.
So `dkify upgrade` can tell a file you edited from one that simply drifted, and leaves
yours alone. A file you changed *and* a template that moved is reported as a conflict and
nothing is written. Generated blocks inside files you own — `CLAUDE.md`, `AGENTS.md` — are
marker-spliced, and a half-present marker pair raises rather than truncating your prose.

## Documentation

[install](docs/install.md) · [migrating](docs/migrating.md) ·
[commands](docs/commands.md) · [agents](docs/agents.md) · [auth](docs/auth.md) ·
[mcp](docs/mcp.md) · [mesh](docs/mesh.md) · [tags](docs/tags.md) ·
[telemetry](docs/telemetry.md)

## Relationship to `dk-cli`

`dkify` 1.0 is the clean-room successor to `dk-cli` 0.6.x. The package, the CLI namespace
and the module layout are new; the command pipeline, the pack catalogue and the
manifest/refresh engine carry forward.

An existing dk-cli project moves across with one command:

```bash
dkify migrate --from dk-cli --check   # report, write nothing
dkify migrate --from dk-cli
```

It pins the profile the project has been running on, carries the `tags.md` table into the
executable `tags.yaml` without losing which tags were active, and delegates every file to
the same non-destructive engine described above. `dkify upgrade --check` is clean
immediately afterwards. See [docs/migrating.md](docs/migrating.md) — in particular for a
0.5.x project, which has no manifest and so cannot be migrated without you choosing between
keeping your files and taking dkify's.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

CI runs four jobs, each for a failure a laptop does not catch: the declared Python floor in
a clean environment, the **wheel** (the install mode users actually get), a full
**scaffold** end-to-end with every pack and every agent, and a **hygiene** grep for
credentials and for someone's home directory baked into a template.

## License

MIT — see [LICENSE](LICENSE).
