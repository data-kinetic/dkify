# Research: 001-dkv3-port

## R1 — Is 3.x's stage-status contract reusable on 3.5?
- **Decision**: yes. Copy v1 verbatim and generate v2.
- **Rationale**: every v1 field maps onto 3.5's `stage.parse_text` output (see `contracts/stage-view.md`). The v1 schema's own descriptions define the gate derivation.
- **Alternatives**: a 3.5-native `stage status --json --all`. Rejected: it forks the contract the Plane plugin and DK-OS read.

## R2 — Default branch resolution
- **Decision**: reuse `tags.default_branch` (moved to `paths`).
- **Rationale**: it already resolves `origin/HEAD`, then `main`/`master`/`origin/*`, and `tags --changed` uses it.
- **Alternatives**: a second resolver in `stage.py`. Rejected: duplication.

## R3 — The CI conclusion for a SHA
- **Decision**: `gh run list --commit <sha> --json url,conclusion,status`. Every run must be completed. Success needs all of them to be `success`, `skipped` or `neutral`. Otherwise the conclusion is the first failing one's, and the URL is that run's (or the first run's when all pass).
- **Rationale**: a SHA's check suite is the aggregate of its workflows (030 A-003).
- **Alternatives**: `gh pr checks`. Rejected: it needs the PR open or recent, and prints text, not JSON, on older `gh`.

## R4 — Trailer-block boundaries
- **Decision**: the trailer block is the last paragraph whose non-empty lines all match `^[A-Za-z][A-Za-z0-9-]*: `, or `(cherry picked from …)`. This is what git's `interpret-trailers --parse` treats as trailers.
- **Rationale**: stdlib, no subprocess per commit, and it matches git's rule for the cases dkify writes.
- **Alternatives**: `git interpret-trailers --parse` per message. Rejected: it adds a subprocess inside hooks and loops.

## R5 — Atomic append
- **Decision**: `os.open(O_WRONLY|O_APPEND|O_CREAT)` + a single `os.write` + `os.fsync`.
- **Rationale**: on local POSIX filesystems an `O_APPEND` write is positioned atomically. Python's buffered text I/O may split a line larger than its buffer (8 KiB) into several `write(2)` calls.
- **Alternatives**: `fcntl.flock`. Rejected: it is not needed for a single write, and it is POSIX-only anyway.
