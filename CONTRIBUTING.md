# Contributing to dkify

Start with [the development guide](docs/development.md), AGENTS.md and the maintainer principles/lessons. Capture multi-step changes in a feature plan, keep changes scoped, and run the configured gates. Tests must use isolated temporary homes and projects. Never commit credentials, private transcripts, customer material or content you lack permission to share.

## Contribution rights and licenses

By intentionally submitting a contribution for inclusion, you offer your original contribution under the applicable license identified in [LICENSING.md](LICENSING.md) and [REUSE.toml](REUSE.toml): Apache-2.0 by default, MIT-0 for the explicitly listed scaffold files. Contributions to Apache-2.0 files are also governed by its section 5. No copyright assignment or additional contributor agreement is required by this policy.

You must have authority to submit and license the work, including any necessary employer permission. Preserve other contributors' copyright notices. For copied or adapted material, identify its source, version/commit, license, modifications and required notices in the PR; update THIRD_PARTY_NOTICES.md and the file map as appropriate. A matching organization name, AI-generated answer, public URL or lockfile entry is not evidence of redistribution permission. Do not silently replace an imported file's license with the repository default.

A PR must explain the contribution's provenance and confirm the submitter has the required rights. A human contributor may use a [Developer Certificate of Origin 1.1](https://developercertificate.org/) sign-off (`git commit -s`) to record that certification. Use the real certifying person's identity; dkify's automated commit attribution is not a substitute for that person's certification. Reviewers check contribution authority manually; CI does not currently enforce DCO sign-offs or establish copyright ownership.

New scaffold assets default to Apache-2.0 until a maintainer deliberately adds their exact paths to the MIT-0 annotation. Keep code, contracts and data out of that annotation unless their reuse and ownership have been specifically reviewed. Keep the standard license texts unchanged and preserve applicable notices when modifying Apache-licensed files.

## Review and validation

Include the problem, changed behavior, validation and any remaining limitations in the PR. Run the relevant focused checks and the full non-timing gate; run timing checks serially as described in the development guide. Licensing changes also need the licensing regressions and distribution-content verification. Do not add a runtime dependency without owner approval.

The existing [public-readiness intent](.dk/intents/017-public-readiness-and-repository-cleanup.md) and [licensing review](docs/licensing-review.md) govern unresolved publication work. A merged PR or a license file alone does not authorize a public release, history rewrite or repository visibility change.
