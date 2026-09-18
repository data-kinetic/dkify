# Agent runtimes

dkify renders one canonical command pipeline into every agent runtime a project uses, and
— for the ones that can be driven headlessly — runs them.

```bash
dkify agents list                              # what each CLI can do, and whether it is here
dkify agents plan claude dk-plan -m impl-mid   # the exact command line; spends nothing
dkify agents conformance                       # does each adapter honour its own declaration
```

## The seven

Every flag below was read from `--help` on an installed binary, not from documentation.

| agent | binary | tier | headless | json | worktree | budget | resume |
|---|---|---|---|---|---|---|---|
| claude | `claude` | A | `-p` | ✓ | ✓ | **✓** | ✓ |
| codex | `codex` | A | `exec` | ✓ | | | ✓ |
| goose | `goose` | A | `run --recipe` | | | | ✓ |
| cursor | **`cursor-agent`** | B | `-p` | ✓ | ✓ | | ✓ |
| gemini | `gemini` | B | `-p` | ✓ | | | |
| qwen | `qwen` | B | `-p` | ✓ | | | |
| opencode | `opencode` | C | — | | | | |

Cursor's CLI is **`cursor-agent`**; `cursor` is the editor. That is exactly the hazard
`cli_binary` exists for — a PATH probe that assumed the key would report a working install
as missing.

## Tiers

Emitting for seven agents is cheap. *Certifying* seven headless runtimes is not — each
needs a conformance suite, a model-alias map, and a maintained answer to "what changed in
their CLI this month".

- **A — certified.** claude, codex, goose. Covered in CI. `dk-swarm` and `dkify auto` will
  bet a budget on these.
- **B — best effort.** cursor, gemini, qwen. They work; conformance is advisory.
- **C — emit only.** opencode. Command files are written; headless execution is not
  claimed. It is C because nobody has run the suite against a real binary, not because it
  cannot work.

All seven get artifacts regardless of tier.

## Budget cannot be delegated

**Only claude has `--max-budget-usd`.** goose has turn caps. The rest have neither.

So dkify enforces the ceiling itself — pre-flight against accumulated ledger spend, and a
timeout as the hard stop — and `doctor` (`DK025`) says plainly where a budget is advisory.
`dk-swarm` used to write `--max-budget-usd 10` into a **goose recipe**, and a goose user
reading that believed in a cap that was not there.

## Model aliases

`.dk/models.yaml` maps one alias to seven concrete ids:

```yaml
models:
  impl-mid:
    tier: mid
    claude: sonnet
    codex: gpt-5.6-terra
    cursor: sonnet-4-thinking
    goose: {provider: anthropic, model: claude-sonnet-4-5}
```

goose is an **object** rather than a string because it does not read `ANTHROPIC_API_KEY`
and cannot select a provider from a flag — it needs a provider block written to its config
before dispatch, which the adapter does for you.

An unknown alias **raises**. There is no fallback to the agent's default: a run that
silently used a different model produces a leaderboard row, a cost figure, and a review
verdict all attributed to the wrong thing.

Tiers (`cheap`, `mid`, `premium`) are what the `MDLFL` efficiency budget clamps against,
so a docs task cannot route to a premium model.

## How a result comes back

Four channels, in order:

1. **The result file** — `.dk/runs/<run_id>/result.json`. Universal. The only channel that
   works for all seven, because goose has no machine-readable stdout at all — and goose is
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

The generated block goes into every configured agent's own context file — `CLAUDE.md`,
`GEMINI.md`, `QWEN.md`, `.goosehints` — and into **`AGENTS.md`**, which is written for
every project whether or not an agent claims it. codex, opencode and cursor read
`AGENTS.md` natively; for everything else it is the canonical copy, the conventional name
an agent arriving later will look for.

**The per-agent files are not reduced to pointers**, and that is a deliberate departure
from the obvious de-duplication. Each of those files is what its CLI loads
*automatically*; a pointer trades that certainty for the hope that the model follows it —
the same class of failure `dkify mcp serve` exists to remove. `dkify context refresh`
rewrites all of them from one function, so they cannot drift, and the duplicated bytes buy
a guarantee.

One difference between the copies is intended: an agent's own file names that agent's
discipline (whether plan-before-edit is enforced for it, how it receives the session
brief), while `AGENTS.md` carries the union — it is addressed to whoever turns up.
