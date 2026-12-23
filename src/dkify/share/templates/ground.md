# <area>

<!--
A grounding note: what is true of this area of the system today, with the files each fact came from.
Save as .dk/ground/<area>.md and commit it. `dkify ground status [<area>]` checks every fact against the repository.

A fact is a bullet that ends in a bracketed source. Every other line is prose.
  - <fact> [src: <path>, <dir>/ @ <sha>]     the system's own files, repository-relative; "::symbol" after a path is ignored
  - <fact> [probe: <fixture path> @ <sha>]   an external system's behaviour, proved by a file in this repository

Trust: `dkify --json ground status` lists stale and unverifiable facts. Every fact it does not list is true.
Re-read the sources of a stale or unverifiable fact, correct the fact and cite it again before relying on it.

Citing: cite the commit you read the sources at. When
  git diff --quiet "$(git merge-base HEAD origin/<default>)" HEAD -- <paths>
succeeds, the paths are unchanged on this branch: cite that merge-base (`git rev-parse --short <merge-base>`).
It survives a squash merge. Otherwise cite `git rev-parse --short HEAD`. Cite the narrowest path that holds the fact.

A fresh probe: fact means its fixture is unchanged, not that the external system is. Save the output you relied on
as a fixture and cite it.
-->

- `jobs.update` merges the delivery settings rather than replacing them [src: src/jobs.py::update @ 1a2b3c4d]
- the tracker's comment RPC accepts a card id and a body [probe: tests/fixtures/tracker/comment-rpc.json @ 1a2b3c4d]
