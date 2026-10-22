# Public-readiness baseline

Facts checked at the licensed main baseline. Hosted observations and disposable build probes in feature 823 require refresh before execution; they are not publication clearance.

- The package declares Apache-2.0 AND MIT-0 with seven licensing payloads, an exact MIT-0 scaffold list and an approved dkav3 grant. [src: pyproject.toml, REUSE.toml, LICENSING.md, docs/licensing-review.md @ aa39fae4c051017505a9b9125507b39ca721a2bb]
- The wheel selects src/dkify and an optional build stamp; the source distribution has no explicit payload allowlist. [src: pyproject.toml @ aa39fae4c051017505a9b9125507b39ca721a2bb]
- The installer stamps a cloned source with its full commit/ref/repository, installs it and runs setup --sync-all; gh authentication is optional in the implementation. [src: install.sh @ aa39fae4c051017505a9b9125507b39ca721a2bb]
- The fast version path reads a validated local build receipt and does not obtain identity from a network lookup. [src: src/dkify/__init__.py, src/dkify/cli.py @ aa39fae4c051017505a9b9125507b39ca721a2bb]
- Main test CI can select self-hosted runners through CI_RUNNER; image CI is hosted/read-only and publication uses a separate tag workflow. [src: .github/workflows/ci.yml, .github/workflows/image.yml, .github/workflows/release-image.yml @ aa39fae4c051017505a9b9125507b39ca721a2bb]
- Dependency/startup constraints and the 18,350 nonblank Python-line cap remain enforced; readiness work grants no exception. [src: AGENTS.md, pyproject.toml, tests/acceptance/test_budgets.py @ aa39fae4c051017505a9b9125507b39ca721a2bb]
- Onboarding describes restricted beta access and distinguishes current-tree cleanup from historical publication clearance. [src: README.md, GETTING_STARTED.md, docs/development.md @ aa39fae4c051017505a9b9125507b39ca721a2bb]
