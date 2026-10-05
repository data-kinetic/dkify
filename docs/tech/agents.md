# Agent runtimes

dkify renders one canonical command pipeline into every agent runtime a project uses, and
— for the ones that can be driven headlessly — runs them.

```bash
dkify agents list                              # what each CLI can do, and whether it is here
dkify agents plan claude dk-plan -m mid        # the exact command line; spends nothing
dkify agents conformance                       # does each adapter honour its own declaration
```

## Supported project targets

Every flag below was read from `--help` on an installed binary, not from documentation.

| agent | binary | tier | headless | json | worktree | budget | resume |
|---|---|---|---|---|---|---|---|
| claude | `claude` | A | `-p` | ✓ | ✓ | **✓** | ✓ |
| codex | `codex` | A | `exec` | ✓ | | | ✓ |
| goose | `goose` | A | `run --recipe` | | | | ✓ |

## Tiers

Each supported runtime has a conformance suite, a model-lane map, and a maintained
headless invocation contract.

- **A — certified.** claude, codex, goose. Covered in CI. `dk-swarm` and `dkify auto` will
  bet a budget on these.
Only these three receive new project command artifacts.

## A headless Claude run is a worker, not your session

`claude -p` loads your user scope by default: `~/.claude` settings with their plugins and
hooks, your MCP servers, your account's claude.ai connectors, `~/.claude/CLAUDE.md` and
auto-memory. A worker runs with `--dangerously-skip-permissions`, so dkify keeps only the
project's own config (DKOSPLAT-83):

- `--setting-sources project,local` keeps the plan gate and tag hooks.
- `--strict-mcp-config`, with `--mcp-config <project>/.mcp.json` when the file exists, keeps
  the dkify and pack servers and nothing else.
- `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, because auto-memory is not a setting source.

**Headless runs need Claude Code 2.1.221 or newer.** Older versions are unsafe with these
flags. Before 2.1.101, leaving `user` out of `--setting-sources` made cleanup delete
conversation history older than 30 days. Before 2.1.221, `--mcp-config` servers were not
connected for the first `-p` turn. dkify runs `claude --version` once per process before the
first launch. It refuses an older or unreadable version, before anything starts, with the
upgrade command (`claude update`). It never falls back to a run without isolation. Building
an argv (`agents plan`, `--dry-run`) never runs the probe.

## Budget cannot be delegated

**Only claude has `--max-budget-usd`.** goose has turn caps. The rest have neither.

So dkify enforces the ceiling itself — pre-flight against accumulated ledger spend, and a
timeout as the hard stop — and `doctor` (`DK025`) says plainly where a budget is advisory.
`dk-swarm` used to write `--max-budget-usd 10` into a **goose recipe**, and a goose user
reading that believed in a cap that was not there.

## Model lanes

`.dk/models.yaml` maps one **lane** (`fast`, `docs`, `mid`, `premium`, `judge`) to a
concrete id per backend — the supported agent CLIs, and a `dkd` column with the provider block
`dkify distributor run` calls (#414). The vocabulary, its tiers and the shipped table live
in `templates/scaffold-distributor/src/dkd/lanes.py`, the one standard-library file the
engine and the vendored dkd both read:

```yaml
models:
  mid:
    tier: mid
    claude: sonnet
    codex: gpt-5.6-terra
    goose: {provider: openrouter, model: deepseek/deepseek-v4.1-flash}
    dkd: {provider: openrouter, id: anthropic/claude-sonnet-5, ctx: 1000000,
          tags: [reasoning, code, long, "family:anthropic"]}
```

Pre-3.0 names (`impl-mid`, `sonnet`, …) resolve to their lane, and a models file written
with them still answers for the lane; `dkify upgrade` renames them.

goose is an **object** rather than a string because it does not read `ANTHROPIC_API_KEY`
and cannot select a provider from a flag — it needs a provider block written to its config
before dispatch, which the adapter does for you.

An unknown lane **raises**, and `dkify implement` checks every lane a batch will use
before it dispatches anything. There is no fallback to the agent's default: a run that
silently used a different model produces a leaderboard row, a cost figure, and a review
verdict all attributed to the wrong thing.

Tiers (`bulk`, `cheap`, `mid`, `premium`) are what the `MDLFL` efficiency budget clamps against,
so a docs task cannot route to a premium model.

## How a result comes back

Four channels, in order:

1. **The result file** — `.dk/runs/<run_id>/result.json`. Universal. The only channel that
   works for all three, because goose has no machine-readable stdout at all — and goose is
   what Carbon runs in production.
2. **The native envelope** — telemetry, not the result: tokens, cost, session id. Five
   vendors, five shapes, churning between releases.
3. **The sentinel line** — `DK_RESULT_V1:{…}` on stdout, recorded as
   `result_channel: "sentinel"` so the degradation is visible. This was `dk-swarm`'s *only*
   mechanism, grepped out of `/tmp`.
4. **Artifact inspection** — against the command's own `writes:` frontmatter.

Missing all four is `outcome: "no_result"` — a real outcome, not an exception.

## Adding an agent

One module in `src/dkify/agents/`, one line in the registry. `init`, `upgrade`,
`pack add`, `check`, `doctor`, the context block, and the parametrized parity suite all
pick it up with no further edits.

Declare `capabilities` honestly. `supports()` refuses an invocation the agent cannot
honour rather than dropping the constraint silently — which is the difference between a
budget and a wish.

## Context files, and which one is canonical

**`AGENTS.md` is the one complete context file** (#299). claude and codex
read it natively — Claude Code since v2.1.277, when a project has no
`CLAUDE.md` — and it carries the union: every configured agent's discipline and session
brief lines, whichever agent's refresh wrote it. It is written for every project.

`.goosehints` gets a copy of the block for goose. `dkify context refresh`
rewrites active context files from one function, so they cannot drift.

`CLAUDE.md` is a thin, dkify-managed pointer: `@AGENTS.md` between the markers and nothing
else of dkify's, because Claude Code does not read `AGENTS.md` everywhere (Bedrock, Vertex,
Foundry, versions before 2.1.277, a CLAUDE.md-only `/config`). A 2.x full block becomes the
pointer on `upgrade`, notes outside the markers are kept, a deleted file comes back as the
pointer, and a symlinked `CLAUDE.md` is never written through (`scaffold.context`,
`pointer_merge`). `claude.context_file: CLAUDE.md` in `.dk/config.yaml` renders the full
block there instead.

## The rendered surface, measured

*Historical measurement from 2026-09-20 against a six-surface scaffold (212 files).
The retired surfaces below describe that earlier release, not current init output.*

| surface | files | bytes | vs canonical |
|---|---:|---:|---:|
| canonical `.dk/commands/` | 23 | 101,399 | 1.00x |
| claude `.claude/skills/<n>/SKILL.md` | 23 | 100,665 | 0.99x |
| codex `.codex/skills/<n>/SKILL.md` | 23 | 100,657 | 0.99x |
| gemini `.gemini/commands/<n>.toml` | 23 | 102,846 | 1.01x |
| qwen `.qwen/commands/<n>.toml` | 23 | 102,830 | 1.01x |
| goose `.goose/recipes/<n>.yaml` | 23 | 172,721 | 1.70x |
| opencode `.opencode/commands/<n>.md` | 23 | 100,142 | 0.99x |
| **per-agent total** | **138** | **679,861** | **6.71x** |

Every per-agent render carries the canonical body **verbatim** — verified by probing for a
body line inside each rendered file, not by comparing sizes. goose is 1.70x because the
recipe wraps the same text in YAML.

### What this means for the sandbox question

US-3 asks for "a project surface small enough to hand a sandbox". The measurement says
that question is almost entirely about one directory:

| | bytes | |
|---|---:|---|
| per-agent command duplication | 679,861 | 0.65 MB |
| `.dk/.venv` | 80,260,578 | 76.5 MB |

**The venv is ~118x everything the pointer work could remove.** So FR-109 — the `DK_VENV`
seam, which keeps the venv out of a headless run entirely — is where this feature's value
is, and `pipeline/gates.py preflight()` is where it is load-bearing: it runs *before* any
agent dispatch, so a preflight insisting on a project-local `.dk/.venv` refuses every
headless run before a token is spent. `tests/test_gates_dk_venv.py` pins that, and was
verified red against a `preflight` that ignores `DK_VENV`.

The 0.65 MB of duplication is still real duplication, and it is why command bodies carry a
size budget (`COMMAND_BODY_BUDGET`, `tests/test_command_layout.py`): a paragraph added to a
command body is re-rendered into six surfaces, so it costs seven.

### Pointer renders: what is still unmeasured, and why

D207 says a per-agent render stays a full copy **only** where the agent CLI genuinely
cannot resolve a pointer, and to measure per agent rather than blanket-change. That
measurement has **not** been made, and this section exists so the next person does not
mistake the claim below for it.

What *is* verified, in `agents/runtime.py`, is that **`/dk-plan` slash syntax** does not
resolve in codex's headless mode — codex takes a
prompt and nothing else. That is a different question from the one T120 asks. A pointer
render would not use slash syntax; it would be a body whose text says *read
`.dk/commands/dk-plan.md` and follow it*. Whether that works turns on whether the agent has
**file-read tooling in print mode**, which the slash-resolution finding says nothing about.

To settle it, run each agent's print mode against a pointer body and record whether the
command's declared `writes` artifacts appear:

```bash
# per agent, in a scaffolded project, with that agent's CLI installed
printf 'Read .dk/commands/dk-specify.md and follow it exactly.\n' > /tmp/pointer.txt
claude   -p "$(cat /tmp/pointer.txt)"
codex    exec "$(cat /tmp/pointer.txt)"
goose    run --recipe .goose/recipes/dk-specify.yaml
```

The 2026-09-20 measurement covered only `claude`. Pointer behavior for the
other supported runtimes remains unmeasured; T122 still requires direct probes.
