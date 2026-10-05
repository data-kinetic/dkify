# Attribution

Read by `dkify task verify` when the commit is made, and only when `attribution = "dkify"`
is set in `.dk/config.toml` (the default is `"none"`: git's own identity, nothing added).
Edit this file to change who a green task's commit is authored by and how it ends.

The format is deliberately small:

- one line `Author: Name <email>` — the commit's author (the committer stays you);
- a line starting `Trailer`, then one fenced block — appended verbatim to the end of the
  commit message. If the block's last paragraph is `Key: value` lines, dkify puts its
  `Run-Id:` line at the top of that paragraph so both stay git trailers.

Author: Dkify by Data Kinetic <dkify@datakinetic.com>

Trailer:

```
Buy the ticket. Take the ride.

Co-Authored-By: Dkify <dkify@datakinetic.com>
```
