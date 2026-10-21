---
id: "020"
title: "Run upgrade recovery proof from private CI executables"
version: "1.0.0"
created: "2026-10-21"
updated: "2026-10-21"
status: "in-progress"
owner: "Nick King"
---

# CI runtime isolation before merging PR 828

The Linux matrix reproduced `Writable upgrade ancestry` during real recovery preparation. Tests selected the runner's shared Python under `/home/runner/.local/share/uv/python/`; at least one ancestor is writable. Production is correct to refuse this provenance. Do not relax or monkeypatch its ownership checks.

## Plan

1. Give each test job a private temporary runtime root outside the runner home. Copy the pinned standalone uv binary there and direct managed Python installation there before dependency sync. Remove only that job-owned root at completion; leave the runner's shared permissions unchanged.
2. Reproduce the advisory terminal failure with an inherited ignored SIGTERM. If confirmed, make the test driver emulate the fresh shell signal dispositions it claims to test, and prove both adapters still handle signals and restore terminal attributes.
3. Run focused checks and the hosted matrix, retain the image repair proof from intent 019, then complete the authorized merge and local fast-forward. No production runtime/security-policy change is intended.

## Evidence

Run `39682136410`: Python 3.14 had 3,795 passing tests, 16 recovery failures and 11 setup errors from unsafe executable ancestry; Python 3.15 additionally timed out waiting for a SIGTERM message in the numbered terminal adapter. Image run `39682136356` passed after the snapshot repair, as did actual local cacheless ARM64 reproducibility and all six image smoke checks.

The signal failure reproduced locally with the pytest process deliberately ignoring SIGTERM. After the test-driver repair, all 25 terminal tests passed under that same inherited disposition. Another 73 focused gate/workflow/memory checks passed. The private-runtime workflow change and unchanged production safety checks await the hosted matrix; merge status is tracked on [PR 828](https://github.com/data-kinetic/dkify/pull/828).

Run `39683083620` cleared executable ancestry, then correctly refused recovery because the initial CI sync mask `077` installed dependency directories as `0700`; the installer reconstructs the normal `0755` layout. Use the normal `022` install mask inside the already protected `0700` runtime root. Exact package-directory mode checks remain unchanged.

The mode mismatch reproduced locally by making only the copied dependency directories `0700`. With the copied directories at normal `0755`, actual offline reconstruction and direct recovery both passed. No real installation or runner permissions were changed by this proof.
