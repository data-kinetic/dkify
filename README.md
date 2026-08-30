# dkify

The spec-driven delivery harness for multi-agent codebases.

`dkify` scaffolds a `.dk/` tree into a repository and renders **one** canonical command
pipeline into **every** agent runtime the project uses — so the same road works whether the
person at the keyboard is driving Claude Code, Codex, goose, Cursor, Gemini, Qwen, or opencode:

```
/dk.specify → /dk.clarify → /dk.plan → /dk.tasks → /dk.stage → /dk.implement
```

One source of truth for the work. Six other people's CLIs.

## Install

```bash
uv tool install dkify        # or: pipx install dkify
```

## Quickstart

```bash
cd your-repo
dkify init your-project --ai claude,codex,goose
```

Then, in your agent of choice:

```
/dk.constitution         # establish conventions and activate principle tags
/dk.specify brief.md     # a spec, on its own feature branch
/dk.plan                 # plan, research, data model, contracts
/dk.tasks                # a dependency-ordered task list
/dk.implement            # execute it
```

`dkify doctor` answers "will this run *here*, from *this* clone?" — run it after a fresh
checkout or a move.

## Agent runtimes

Every agent gets the same commands in its own native format. Tiers reflect how far each one is
certified for *headless* execution, not how well the commands render — all seven get artifacts.

| Agent | Commands land at | Context file | Tier |
|---|---|---|---|
| Claude Code | `.claude/skills/<name>/SKILL.md` | `CLAUDE.md` | A — certified |
| Codex | `.codex/skills/<name>/SKILL.md` | `AGENTS.md` | A — certified |
| goose | `.goose/recipes/<name>.yaml` | `.goosehints` | A — certified |
| Cursor | `.cursor/commands/<name>.md` | `AGENTS.md` | B — best effort |
| Gemini CLI | `.gemini/commands/<name>.toml` | `GEMINI.md` | B — best effort |
| Qwen Code | `.qwen/commands/<name>.toml` | `QWEN.md` | B — best effort |
| opencode | `.opencode/commands/<name>.md` | `AGENTS.md` | C — emit only |

Adding an agent is one module in `src/dkify/agents/` plus one line in its registry. Everything
downstream — `init`, `upgrade`, `pack add`, `check`, `doctor`, and the parametrized parity
suite — picks it up with no further edits.

## Profiles and packs

A **profile** filters the core command set; a **pack** adds a domain bundle. They are different
mechanisms on purpose — a profile is one, exclusive, and owns nothing; a pack is many, additive,
and owns the files it brings.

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
  runs/              the run ledger — every invocation, typed and durable
  graph/             the dependency DAG the planners actually read
  packs/<slug>/      an installed domain pack
  manifest.json      what dkify wrote, so regeneration never clobbers your edits
  .venv/             the one interpreter every pack runtime uses
```

## Regeneration is non-destructive

`.dk/manifest.json` records the hash of **what dkify wrote**, not what the template holds. So
`dkify upgrade` can tell a file you edited from a file that simply drifted, and it leaves yours
alone. A file you changed *and* a template that moved is reported as a conflict and nothing is
written. Generated blocks inside files you own — `CLAUDE.md`, `AGENTS.md` — are marker-spliced,
and a half-present marker pair raises rather than truncating your prose.

## Relationship to `dk-cli`

`dkify` 1.0 is the clean-room successor to `dk-cli` 0.6.x. The package, the CLI namespace, and
the module layout are new; the command pipeline, the pack catalogue, and the manifest/refresh
engine carry forward. Existing projects migrate with `dkify migrate --from dk-cli`.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

CI runs four jobs, each for a failure a laptop does not catch: the declared Python floor in a
clean environment, the **wheel** (the install mode users actually get), a full **scaffold**
end-to-end with every pack and every agent, and a **hygiene** grep for credentials and for
someone's home directory baked into a template.

## License

MIT — see [LICENSE](LICENSE).
