# Attribution

Read by `dkify task verify` when the commit is made, and only when `attribution = "dkify"`
is set in `.dk/config.toml` (the default is `"none"`: git's own identity, nothing added).
Edit this file to change who a green task's commit is authored by and how it ends.

Why the author line matters: when GitHub squash-merges a PR it rebuilds the commit and adds a
`Co-authored-by:` line for each branch commit author. The author field is the only lever over
that line, so keep it set; banned phrases are also checked in CI (`hooks/commit-msg.sh --range`, every line of every commit).

Always banned, however it is spelled (look-alike or invisible characters are folded first): AI credit in a
co-author key, in `Signed-off-by:` / `Assisted-by:`, or as "generated / made / written … with / by / using <an AI>"
anywhere in a line. A human co-author, "written by hand" or "generated with openapi-ts" is not AI credit and passes.

The format is deliberately small:

- one line `Author: Name <email>` — the commit's author (the committer stays you);
- a line starting `Trailer`, then one fenced block — appended verbatim to the end of the
  commit message. If the block's last paragraph is `Key: value` lines, dkify puts its
  `Run-Id:` line at the top of that paragraph so both stay git trailers. A task commit
  therefore ends `…` / blank / `Run-Id: <run>` / `Co-Authored-By: …`: a checker of this
  rule must allow that one `Run-Id:` line there (it links the commit to `.dk/runs/`).

Author: Dkify by Data Kinetic <dkify@datakinetic.com>

Trailer:

```
Buy the ticket. Take the ride.

Co-Authored-By: Dkify <dkify@datakinetic.com>
```
