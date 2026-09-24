"""`remote_hash(url)` — the git remote is identified only by a sha256 hash.

US-4 / FR-005 require that a telemetry payload never leaks the repo: no
hostname, no org name, no repository name, no path — the git remote appears
only as `remote_hash`. This module owns that guarantee:

  * `repo_remote()` reads the repo's `origin` URL from git — **read-only**:
    the only command it runs is `git remote get-url origin`, which reads
    `.git/config` and cannot prompt, write, or contact the network.
  * `remote_hash()` is a pure function of the URL string: deterministic
    (NFR-001), network-free, and one-way — the URL cannot be recovered from
    the hash, and the raw URL is never a payload field. It rides only in the
    outbox meta sidecar (`OutboxItem.meta.remote_hash`) and the span
    attributes, per `contracts/dk.run.v1-telemetry.md`.

The hash form is `sha256:<64 hex chars>` — exactly the value both wire
contracts show in the `remote_hash` field (`contracts/harness-runs-api.md`,
`contracts/otlp-spans.md`'s `dk.repo.remote_hash`), so the value this module
produces can be dropped into a sidecar, a span attribute, or a harness event
without translation (`[VERSN]`).

The hash is over the URL string exactly as `git remote get-url origin`
returns it — no canonicalization. A repo that reads the same URL on every
machine hashes the same on every machine; a repo whose origin is spelled
differently (https vs ssh, with or without a trailing `.git`) hashes
differently, which is the honest answer: it is a hash of *this repo's
configured remote*, not a guess at which repo the URL points at. (Doctor
T017 reads the URL itself, locally, to reason about org membership — the
raw URL is a local diagnostic input, never an outbound payload.)

Tags: `[PRIVY]` `[NOLOG]` `[VERSN]`.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

#: The discriminator prefix both wire contracts show in a `remote_hash` value —
#: kept here so every consumer (sidecar, span, harness event) writes the same
#: canonical form and no consumer re-derives it.
PREFIX = "sha256:"

#: The one git command this module ever runs. Read-only by construction: it
#: reads the `[remote "origin"]` section of `.git/config` and does nothing else.
#: `git config --get`, NOT `git remote get-url`, and the difference is the whole
#: point of this constant having a comment.
#:
#: `get-url` applies the reader's `url.<base>.insteadOf` rewrites. Those are a local
#: preference — a corporate mirror, or a proxy that rewrites `git@github.com:` to
#: `https://github.com/` so a credential helper can work — and they are common. Under
#: one, `get-url` reports a URL the repository does not contain.
#:
#: That matters here more than anywhere else in the tree, because `remote_hash` of
#: this value is "the only repository identity that egresses". With `get-url`, two
#: people on the SAME repository report DIFFERENT identities purely because one of
#: them has a rewrite rule configured — telemetry for one repo silently splits in
#: two, and nothing anywhere says why.
#:
#: `git config --get remote.origin.url` returns what the repository stores. The
#: identity of a repo is a property of the repo, not of who is reading it.
_REMOTE_GET_URL = ["git", "config", "--get", "remote.origin.url"]


def repo_remote(project_root: Path) -> str | None:
    """The repo's `origin` remote URL, or `None` when it has none.

    Pure in the sense that matters here: this function never writes — not the
    config, not the index, not the network. Anything git cannot answer (not a
    git repo, no `origin` remote, path does not exist, git not installed)
    returns `None` rather than raising, so callers can treat "no remote" as
    ordinary data and the exporter can compute `remote_hash` once at export.
    """
    if not project_root.is_dir():
        return None
    proc = subprocess.run(
        _REMOTE_GET_URL,
        cwd=str(project_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    url = proc.stdout.strip()
    return url or None


def remote_hash(url: str) -> str:
    """sha256 of a git remote URL — the only repository identity that egresses.

    Pure and deterministic (NFR-001): the same URL always produces the same
    hash, with no network, no git, and no filesystem involved. The output is
    one-way — the URL is unrecoverable from it — and, being a digest, never
    contains the URL it was derived from (`[PRIVY]`, `[NOLOG]`).

    The result is a payload-adjacent value, never a payload field: the
    projection (`scrub_run`) does not carry it, by contract — it belongs in
    the outbox meta sidecar and the `dk.repo.remote_hash` span attribute.
    """
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return f"{PREFIX}{digest}"