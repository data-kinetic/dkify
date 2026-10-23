---
id: "019"
title: "Keep the pinned image snapshot buildable after metadata expiry"
version: "1.0.0"
created: "2026-10-21"
updated: "2026-10-21"
status: "complete"
owner: "Nick King"
---

# PR 828 merge prerequisite: pinned snapshot expiry

The image check reproduced a failure in the unchanged OS stage: the fixed `20261015T000000Z` Debian updates/security Release files expired before run `39681247506`. A pinned archive must remain usable after its freshness deadline; advancing the date would change package inputs and repeat the failure later.

## Repair plan

1. Retain the dated snapshot and signed/hash-checked package verification. Apply the archive's documented `Acquire::Check-Valid-Until=false` option only to this snapshot update invocation, with no persistent global setting or authentication bypass. Source: [Debian snapshot usage](https://snapshot.debian.org/).
2. Extend the existing image-definition rule and planted negative controls to require the expiry treatment and reject disabled authentication. Run image tooling tests and actual cacheless reproducibility/build/smoke validation; let PR CI validate both architectures.
3. Commit/push the scoped repair to PR 828, wait for required CI, then merge the approved head and fast-forward the local main checkout.

## Evidence

Initial CI: `image/build` failed with expired `trixie-updates` and `trixie-security` Release files, exit 100. Python matrix jobs were still running. No merge or successful image proof is claimed yet.

Repair `aca3c955` passed the image tooling suite and the old-definition rejection control. Two actual cacheless local ARM64 builds matched, followed by all six smoke checks. Hosted image run `39682136356` passed reproducibility and both architecture smoke tests. The image repair is complete; [intent 020](020-private-ci-upgrade-runtime.md) records the separate Python-matrix prerequisite before merging.
