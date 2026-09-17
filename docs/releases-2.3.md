# dkify 2.3.0

Built from main, including PR135. This update carries the 2.2 pilot harness and the user-feedback recovery fixes.

## Changes since 2.2.0rc8

- Preserve clarification boundaries, pending questions and scoped user answers through resume; completion requires validated resolution evidence.
- Honor explicit Goose provider/model configuration, retain model provenance and native session references, and avoid rewriting shared credentials.
- Prevent recursive auto execution and mutating preview behavior; improve headless clarification and generated instructions.
- Provide the canonical MCP connection command while retaining the compatibility alias.
- Require actual pinned Goose rendering checks in CI and package release verification.

## Release and adoption

The package version is 2.3.0. GitHub candidate status and shared Carbon certification are separate from that version. Exact wheel tests, offline standalone acceptance, checksums and source provenance accompany the build. Staging local-worker/E2B/ARC and authenticated API/app acceptance must be recorded against these exact artifacts before stable certification. No PyPI publication is authorized.

Published rc7 and rc8 remain immutable rollback choices. Carbon staging remains on its previously verified rc7 baseline until an explicit adoption completes. Outer Goose selection before dkify starts remains controlled by the caller. Organization selection, dedicated OAuth branding and unified adoption still have remaining work.
