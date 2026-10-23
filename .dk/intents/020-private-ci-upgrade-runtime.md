---
id: "020"
title: "Run upgrade recovery proof from private CI executables"
version: "1.0.0"
created: "2026-10-21"
updated: "2026-10-21"
status: "complete"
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

## Remaining matrix findings and scoped repairs

Run `39683816621` passed the prior recovery barriers but exposed Git 2.55 background maintenance removing its lock between preservation snapshots, intermittent Linux signals while builtin terminal input waits, and a Python 3.15 dependency installation without native LibYAML. Disable automatic background maintenance in the two unit Git-fixture families and acceptance Git helper before their initial commits; retain the exact preservation assertions. Replace upgrade terminal input with a bounded select/read loop so Python can deliver signals while awaiting a line, cover both selection and final consent, and prove normal multi-line navigation still works. Native-recovery fixtures must explicitly report their missing-native prerequisite on the advisory interpreter; production ABI and activation checks remain intact. Validate on Linux and macOS before pushing the next matrix run.

Three actual Linux runs of the full 29-case terminal suite passed after the bounded-input change, alongside the focused macOS terminal/consent/settings/doctor checks. Preservation snapshots still include Git files and all their byte/mode assertions; no lock exclusion or production safety relaxation was introduced. The Python 3.15 native-fixture prerequisite is explicitly skipped only when the installed PyYAML lacks LibYAML, rather than manufacturing native ABI proof.

The 3.12 job also selected root-owned `/usr/bin/python3.12` instead of downloading a private managed interpreter. Require `--managed-python` during sync and immediately validate the actual base executable with the production `installed_bytes` precondition before running tests. This retains the owner check and prevents a machine Python from silently replacing the intended private runtime. Core footprint after bounded prompts:18,321/18,350 (29 lines remain).

## Completed merge verification

All six checks passed on `7cf29f19fffb04876920e0e3af5820b24c12c95c`: Python3.12,3.13,3.14, the advisory3.15 job, attribution and the image build. [CI run39685001933](https://github.com/data-kinetic/dkify/actions/runs/39685001933) and [image run39685002079](https://github.com/data-kinetic/dkify/actions/runs/39685002079) retain the results. [PR828](https://github.com/data-kinetic/dkify/pull/828) merged as `1140da4fe1fdef66560e63db2b268c1a2ed7c6f3`; the local main checkout was fast-forwarded. Platform/native-dependent skips retain their stated prerequisites. The owner separately requested the post-merge README version/install refresh and private beta invitation.
