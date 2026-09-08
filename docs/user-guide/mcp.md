# The MCP server

`dkify mcp serve` is a stdio MCP server that answers questions about the project from the
same parsers the commands use.

It is registered with every agent that has an MCP surface at `dkify init`, and at
`dkify upgrade` for a project that predates it. Registration is merge-aware — servers you
declared yourself are kept.

## Why it exists

Every command in the harness tells the model to run a shell script and parse its output.
Each of those is a step that can be skipped and an output that can be mis-parsed, and one
of them is worse than that.

`check-prerequisites.sh` resolves the current feature from the branch name, and falls back
to:

```bash
ls -td .dk/specs/*/ | head -1
```

Off a feature branch, that silently targets whichever spec directory was touched most
recently. The model then plans, implements and commits against the wrong feature, and
nothing anywhere says a guess was made.

`dk_feature_context` returns **how** the answer was reached:

```json
{
  "branch": "main",
  "feature": "002-second",
  "source": "latest",
  "available": ["001-first", "002-second"],
  "warning": "no feature branch and more than one spec directory — this is the
              highest-numbered one, not necessarily the one you mean."
}
```

`source` is one of `branch` (read from the branch — trustworthy), `requested` (you named
it), `only` (there is one spec directory, so it is not a guess), `latest` (a guess, and
said so), `unknown`, or `none`.

## The tools

| tool | answers |
|---|---|
| `dk_feature_context` | which feature, how that was decided, which documents exist |
| `dk_stage_status` | the parsed stage plan: state, current stage, marks, ranges, deferrals |
| `dk_tasks` | tasks as data — id, done, story, declared dependencies, files written |
| `dk_graph_query` | `waves`, `cycles`, `orphans`, `critical-path`, `blast-radius`, `why` |
| `dk_tag_check` | the active principle tags, run — what passed, failed, or was skipped |
| `dk_mesh_digest` | the cross-project brief in one call |

`dk_graph_query` **refuses on a stale graph** rather than answering from it, and names
`dkify graph build` as the fix. Every planner in the harness used to re-derive its own
dependency model from prose, badly and differently; a graph that silently answered from
inputs that had since changed would be the same failure with better formatting.

## Trying it without an agent

```bash
dkify mcp tools                                    # list them
dkify mcp tools --call dk_feature_context          # run one
dkify mcp tools --call dk_graph_query -a query=waves
dkify mcp tools --call dk_tasks -a pending_only=true | jq '.tasks[].id'
```

The result goes to stdout; everything else this command prints goes to stderr, so piping
into `jq` works.

## The bash scripts stay

Not every agent has an MCP surface, and a tool the model declines to call has to degrade
to the thing it declines to call. `.dk/scripts/bash/` is unchanged.

`dkify doctor` reports **DK027** when a configured agent's MCP config does not name the
server — at `info`, because nothing is broken, it is just doing it the way that goes wrong
more often.

## How it is wired

```jsonc
// .mcp.json — claude. Every other agent's own format says the same thing.
{ "mcpServers": { "dkify": { "type": "stdio", "command": "dkify", "args": ["mcp", "serve"] } } }
```

The command is the bare name `dkify`, resolved on PATH, not an absolute path — so a clone
or a move needs no repair. The cost is that an agent launched with a PATH that lacks
`dkify` gets a server that will not start; a baked-in path to one machine's virtualenv
could not be repaired at all.

## Implementation notes

No MCP SDK dependency. The whole runtime dependency list is typer, pyyaml, tomli-w and
rich, and the surface a stdio server needs is four methods over newline-delimited
JSON-RPC — about a hundred lines against a transitive tree behind `pip install dkify`.

Two rules that framing imposes, both easy to break by accident:

- **stdout is the wire.** A stray `print` anywhere in a code path a tool touches would
  interleave with the protocol and end the session with a parse error nobody could
  attribute to anything. `serve()` redirects stdout for the duration of each call and
  forwards whatever was written to stderr.
- **A notification gets no reply.** A message with no `id` is a notification, and
  answering one is a protocol error rather than a harmless extra.
  `notifications/initialized` is the one every client sends.

A tool that raises is reported as a failed **result** (`isError: true`), not a JSON-RPC
error. A bad answer is something the model can read and react to; a protocol error reads
as a broken server and tends to end the session.
