# Contract: `dkify model`, the `model` leg of `dkify check`, and the config key

Exact strings. `<node>` is `<area>/<id>`; `<feature>` is a folder name under `.dk/specs/`; `<where>` is a branch as `for-each-ref` names it (`topic/sandbox-control`, `origin/fix/job-b-command`) or `this checkout`.

## Config

`share/config.defaults.toml`, in `[check]` after `require_tags`:

```toml
# The `model` leg of `dkify check`, once `.dk/model/` holds an area file: error (a finding fails the check),
# warn (findings are warnings, the leg passes) or off (the leg is a SKIP). Overlapping open specs are always warnings.
model = "error"
```

`config.CHOICES` gains `"check.model": ("error", "warn", "off")`. A wrong value fails the `config` leg and stops whatever reads the key (`config.choice`).

## Findings

Each is one line. A finding fails the leg under `error`.

| Finding | When |
|---|---|
| `<node>: <reason> (check the node against the code, cite HEAD in its source line, then dkify model render <area>)` | a source line of the node is not `fresh`; `<reason>` is 741's text (`src/job_a.py changed since 1a2b3c4`, `commit 1a2b3c4 is not in this clone`, `src/job_a.py has uncommitted changes`, …) |
| `<node>: <problem>` | 741's fact problems (`no Sources or Proof line`, `line <n>: not "<label>: `path`, … @ <commit>"`, `id <id> is used twice (lines <a> and <b>)`), and `a generated section needs one start and one end marker, once per node` |
| ``<node>: the generated section was edited by hand: `dkify model render <area>` restores it`` | the body does not match the end marker's digest |
| `model/<area>: its invariant prefix <AREA> is also a requirement prefix (check.trace_prefixes)` | the area's capitals are a requirement prefix |
| `<ID>: defined twice in the model (<file>:<line>, <file>:<line>)` | one invariant id defined twice, in one area or two |
| `model/<area> <ID>: no test cites it` | 740's trace: no test file cites it and no marker exempts it |
| `model/<area> <ID>: [DOC: <path>] no such file`, `… [DOC: ] names no evidence`, `… [MANUAL: ] names no evidence` | 740's trace: a broken exemption |
| `<file>:<line>: cites <ID>, which no spec defines` | 740's trace: a test cites an id of an area's prefix that no node defines |
| `<feature>: the spec names no product model nodes: add **Product model**: changes `<area>/<id>`; relies on `<area>/<id>` (or **Product model**: no product change)` | a feature in this checkout, not finished on the default branch, whose `spec.md` has no line |
| `<feature> changes <node>, but no task declares .dk/model/<area>.md` | the same feature changes a node, it has a `tasks.md`, and no row declares `.dk/model/<area>.md` or `.dk/model/` |
| `<feature> relies on <node>, which the model does not have` | the same feature relies on a node no area file holds |
| `<feature> changes <node>, which the model does not have` | the same feature's rows are all done or held here, and the node does not exist |
| `<node>: changed by <feature>, which is not recorded in it` | the same feature's rows are all done or held here, and the node's `Changed by:` names another feature or none |

Order: node findings in file and line order, hand edits, prefix collisions, duplicate ids, spec findings per feature in directory order, then the trace's findings.

## Warnings

Printed with `emit.warn` (`warning: ` on stderr; a `warning` event in `--json`) whenever the leg or `model status` runs:

```
two open specs touch <node>: <feature> changes it (<where>) and <feature> relies on it (<where>)
two open specs touch <node>: <feature> changes it (<where>) and <feature> changes it (<where>)
origin has <n> branch(es) this clone has not fetched (<names>): their specs were not checked for overlapping product model nodes; fetch to check them (git fetch origin)
could not list origin's branches; overlapping product model nodes were checked against this clone only
could not read .dk/specs on this clone's branches; overlapping product model nodes were checked against this checkout only
ignoring .dk/model/<name>: not an area file (<area>.md, lowercase letters, digits and hyphens)
```

- One overlap warning per node and pair of features, the pair in name order, nodes sorted. A pair warns only when at least one of the two changes the node.
- A feature's stance is its first copy: this checkout, then local branches, then remote-tracking branches.
- A feature finished on the default branch is in no pair.

## `dkify check` — the `model` leg (the last row)

| State | Row |
|---|---|
| no area file | `SKIP  model    no product model (.dk/model/<area>.md)` |
| `check.model = "off"` | `SKIP  model    check.model = off` |
| no finding | `PASS  model    <n> node(s) in <k> area(s): 0 finding(s), <o> overlap(s)` |
| findings, `warn` | `PASS  model    <n> node(s) in <k> area(s): <f> finding(s), <o> overlap(s) (warning: check.model = "error" fails them)` |
| findings, `error` | `FAIL  model    <n> node(s) in <k> area(s): <f> finding(s), <o> overlap(s)`, and the last line `dkify check: FAIL — model` |

Findings print before the table: as plain lines on stdout under `error`, as warnings under `warn`. With `--format github`, a FAIL adds `::error title=dkify check: model::<detail>` (`check.py:163-165`). An exception inside the leg is a FAIL (`check.run`, fail closed). The leg runs no render command.

`--json` leg: `{"leg": "model", "status": "PASS"|"FAIL"|"SKIP", "detail": "…", "findings": [str], "overlaps": [str]}` (`findings` and `overlaps` absent on a SKIP).

## `dkify model status [<area> …]`

The leg for the named areas (all when none), at any `check.model`. Findings print as plain lines, overlaps as warnings, then:

```
model: <n> node(s) in <k> area(s): <f> finding(s), <o> overlap(s)
```

With areas named, everything covers only those areas: node and trace findings, and the spec rules and overlaps for nodes in them. A spec that relies on `jobs/job-b` is not a finding under `dkify model status channels`. With none named, as in `dkify check`, everything covers the whole model.

| Exit | When |
|---|---|
| 0 | no finding (overlaps may be printed) |
| 1 | one finding or more |
| 2 | an unknown area: `no model area <name>[, <name>]; areas: <a>, <b>` (or `areas: none`); or the config does not load |
| 3 | no area file: `model: no product model yet (.dk/model/<area>.md; dkify path templates/model.md)` |

`--json` result: the leg's dict as above.

## `dkify model show [<area> …]`

Per node, in file order:

```
FRESH     jobs/job-b  job-b posts what changed since yesterday to #channel-a, and nothing on a quiet day
  for: the people who read #channel-a each morning
  changed by: .dk/specs/002-job-b-quiet-days/
  JOBS-3: tests/jobs.sh:9
```

- The state is first, in capitals, padded to 9: `FRESH`, `STALE`, `UNKNOWN`, `INVALID`, `UNSOURCED`, the worst of the node's lines as in 741.
- `for: -` when the node has no `For:` line. `changed by: not recorded` when it has no `Changed by:` line.
- `rendered by: <command>` when the node has a generated section.
- One line per invariant the node defines: the first citation `<file>:<line>`, or `<KIND>: <evidence>` for an exempt one, or `no test cites it`.
- No staleness reasons: `model status` gives them.

| Exit | When |
|---|---|
| 0 | the nodes were shown, whatever their state |
| 2 | an unknown area, or the config does not load |
| 3 | no area file |

`--json` result: `{"nodes": [{"node", "state", "claim", "for", "changed_by", "render", "invariants": {"<ID>": "<file>:<line>" \| "<KIND>: <evidence>" \| "no test cites it"}}]}`. `for`, `changed_by` and `render` are null when absent.

## `dkify model render [<area> …]`

For each node of the named areas with one well-formed generated section and a source line, in file order:
1. Refused, and listed as failed, when a reason of its state names uncommitted changes or git that could not be read, or HEAD has no commit: `<node>: not rendered: <reason>[; <reason>]`.
2. Runs `<command>` in a shell from the project root, for at most 120 s (`proc.run`; a signal or the timeout ends it and everything it started).
3. Refused when the exit is not 0, it timed out, or its output holds `<!-- dk:render`: `<node>: not rendered (exit <code>[, timed out]): <first 300 characters of stderr>`.
4. Otherwise the body becomes the output, the end marker gets its digest, the node's first source line cites `git rev-parse --short HEAD` with its digest removed, and `emit.event("model.render", "<node>: rendered", node=…, digest=…)` is logged.

Each file is written once, temp-then-`os.replace`. Then `ground.pin` pins every unpinned source line of the named areas. Failures print as `error` events. The result:

```
model: <r> section(s) rendered, <f> not, <p> line(s) pinned
```

`--json`: `{"rendered": r, "failed": [str], "pinned": p, "files": [rel paths pinned], "left": l}`.

| Exit | When |
|---|---|
| 0 | every section rendered (or none to render) |
| 1 | one section or more not rendered; the others were written |
| 2 | an unknown area, or the config does not load |
| 3 | no area file |

## Codex

`share/hooks/codex-dkify.rules` gains two read-only allow rules, after `dkify graph waves`:

```
prefix_rule(pattern = ["dkify", "model", "status"], decision = "allow", justification = "dkify: product model findings (read-only)")
prefix_rule(pattern = ["dkify", "model", "show"], decision = "allow", justification = "dkify: product model nodes (read-only)")
```

`dkify model render` runs project commands, so it keeps Codex's prompt.
