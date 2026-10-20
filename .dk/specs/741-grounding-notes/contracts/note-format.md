# Contract: the grounding note format (v3.9's), and the rules the planning commands follow

The format is dkify 3.9's, parsed by `src/dkify/ground.py` (005 T015, 4d7415b4). This feature does not change it. This file restates it for the template and the guidance, and adds the two rules planning follows.

## The file

`.dk/ground/<area>.md`, one per area, committed with the repository. `dkify ground status [<area>]` reads every `*.md` in `.dk/ground/` (`ground.py:35`).

## A fact

A fact is a bullet line (`-` or `*`) ending in a bracketed source (`ground.py:24`). Every other line is prose.

```
- <fact> [src: <path>, <dir>/ @ <sha>]        the system's own files, repository-relative
- <fact> [probe: <fixture path> @ <sha>]      an external system's behaviour, proved by a file in this repository
```

- Paths are separated by `,`. A `::symbol` suffix points at a symbol and is ignored for staleness (`ground.py:40`).
- `<sha>` is 4 to 40 hex characters. Anything else, or a sha this clone does not have, makes the fact unverifiable (`ground.py:42-46`).

Neutral example:

```
# scheduler

- `jobs.update` merges the delivery settings rather than replacing them [src: src/jobs.py::update @ 1a2b3c4d]
- the tracker's comment RPC accepts a card id and a body [probe: tests/fixtures/tracker/comment-rpc.json @ 1a2b3c4d]
```

## States (v3.9)

| State | When | Reported |
|---|---|---|
| stale | `git diff --name-only <sha> HEAD -- <paths>` names a file: a cited path changed, was added or was deleted since `<sha>` | `STALE` line; the `stale` list; exit 1 |
| unverifiable | the sha is not hex, or git cannot diff from it (not in this clone) | `UNVERIFIABLE` line; the `unverifiable` list; exit unchanged |
| fresh | neither | not listed |

## The trust rule (planning)

Only a fact `dkify --json ground status` lists neither in `stale` nor in `unverifiable` is true. A stale or unverifiable fact that a spec or plan relies on is re-read at its sources, corrected and re-cited before it is used.

## The citing rule (planning)

Cite the commit the sources were read at:
- if `git diff --quiet "$(git merge-base HEAD origin/<default>)" HEAD -- <paths>` succeeds, the cited paths are unchanged on this branch, so cite that merge-base (`git rev-parse --short <merge-base>`). It survives a squash merge as well as a merge commit;
- otherwise cite `git rev-parse --short HEAD`. After a squash merge that fact turns unverifiable, and the next run that relies on it re-checks it.

Cite the narrowest path that holds the fact, since staleness is per file.

## External facts

A `probe:` fact is only as checkable as its file. Save a probe's output as a fixture and cite it. "Fresh" then means the fixture is unchanged, not that the external system is.
