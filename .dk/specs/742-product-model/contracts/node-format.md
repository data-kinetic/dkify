# Contract: the product model's files and the spec line

The product model is committed markdown, `.dk/model/<area>.md`. People and agents write it by hand from `templates/model.md` (`dkify path templates/model.md`) or through `/dk-model`. dkify writes only three things into it: a generated section's body, its digest, and the citation of that section's source line (`dkify model render`), plus digests (`ground.pin`).

## Files

- One file per area: `.dk/model/<area>.md`, where `<area>` matches `^[a-z0-9][a-z0-9-]*$`.
- Any other file in `.dk/model/` is ignored, with one warning per file:
  `ignoring .dk/model/<name>: not an area file (<area>.md, lowercase letters, digits and hyphens)`
- No index file. `dkify model show` lists every node.

## A node

```
## <id>: <claim>
For: <who relies on it>
Changed by: `.dk/specs/<feature>/`
<one or more source lines>
<optional prose, invariants, and at most one generated section>
```

- The heading is 741's fact heading, `^## (?P<id>[a-z0-9][a-z0-9-]*): (?P<claim>\S.*)$` (741 `contracts/note-format.md`). A node runs until the next level-1 or level-2 heading or the end of the file. A level-2 heading that does not match ends the node and starts none.
- The id is unique within the file. A node is cited as `<area>/<id>`.
- The claim is one line: what the product does now, for its users, stated so that it can be checked.
- Lines may come in any order inside the node.

| Line | Grammar | Required | Checked |
|---|---|---|---|
| source line | 741's `CITE`: `` Sources: `<path>`[, …] @ <commit>[ (digest <12 hex>)][ — <note>] ``, or `Proof:` | one or more | `ground.check`: anything but `fresh` is a finding |
| `For:` | `^For: (.+)$` | no | shown only |
| `Changed by:` | `` ^Changed by: `\.dk/specs/([^/`]+)/`$ ``, one feature folder | no | FR-009: a finished feature that changes the node must be named here |
| invariant | `**<AREA>-<n>**`, outside backticks, `<AREA>` the area in capitals (`jobs` gives `JOBS`) | no | 740's trace: a test cites it, or `[DOC: <path>]` / `[MANUAL: <evidence>]` in its block exempts it |
| generated section | below | at most one | its digest, and its source line through `ground.check` |

The first source line of a node with a generated section cites that section's sources of truth: the configuration files and the renderer.

## A generated section

```
<!-- dk:render <command> -->
<body: the command's standard output>
<!-- dk:render:end <digest> -->
```

- Pattern (multi-line): `^<!-- dk:render (?P<cmd>\S.*?) -->\n(?P<body>(?:.*\n)*?)<!-- dk:render:end (?P<digest>[0-9a-f]{12}) -->$`.
- `<command>` runs in a shell from the project root, only under `dkify model render`. Never under `dkify check`, `model status` or `model show`.
- `<body>` is the command's standard output decoded as UTF-8 (undecodable bytes replaced), with trailing newlines cut to one.
- `<digest>` is the first 12 hex characters of the SHA-1 of the body's UTF-8 bytes.
- A node with a start marker and no end marker, with two sections, or with an end marker alone, has the problem `a generated section needs one start and one end marker, once per node`.

## Invariant ids

- The prefix is the area in capitals. The number is any decimal: `JOBS-1`, `JOBS-01` and `JOBS-001` are one id (740's identity rule).
- An id is defined once in the whole model. A second definition is a finding: `<ID>: defined twice in the model (<file>:<line>, <file>:<line>)`.
- An area whose capitals are one of `check.trace_prefixes` (`FR`, `SC` by default) is a finding: `model/<area>: its invariant prefix <AREA> is also a requirement prefix (check.trace_prefixes)`.
- Tests cite an invariant by writing its id anywhere in a file that `check.trace_tests` matches, as for requirements.

## The spec line

In `spec.md`, anywhere (`/dk-specify` writes it under the header):

```
**Product model**: changes `<area>/<id>`[, `<area>/<id>` …][; relies on `<area>/<id>`[, …]]
**Product model**: relies on `<area>/<id>`[, …]
**Product model**: no product change
```

- Pattern (multi-line): `^\*\*Product model\*\*:(.*)$`. The first such line counts.
- Parts are split on `;`. A part starting `changes` lists nodes the feature changes; a part starting `relies on` lists nodes it relies on. Node ids are backticked `<area>/<id>`. Anything else in the line is text for people.
- A line with no node and no other part (`no product change`) asks nothing more of the feature.
- A node listed under both counts as changed.
- `templates/spec.md` carries the forms as an HTML comment. A comment line never matches, so an unfilled template is "no line".

## Example

From the reduced fixture (`tests/fixtures/model-example/model/jobs.md`, copied to `.dk/model/jobs.md`):

```markdown
# Model: jobs

What the scheduled jobs do now. …

## job-b: job-b posts what changed since yesterday to #channel-a, and nothing on a quiet day
For: the people who read #channel-a each morning
Changed by: `.dk/specs/002-job-b-quiet-days/`
Sources: `src/job_b.py` @ 1a2b3c4 (digest 0f1e2d3c4b5a)
Proof: `tests/jobs.sh` @ 1a2b3c4 (digest 5a4b3c2d1e0f)

**JOBS-3** job-b posts nothing on a day when nothing changed.
```

And the spec of the feature that made that change:

```markdown
**Product model**: changes `jobs/job-b`; relies on `jobs/inventory`
```
