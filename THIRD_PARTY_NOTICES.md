# Third-party and imported-material notices

The licenses for dkify-owned files do not replace the licenses of dependencies or imported material. This is a source/distribution boundary inventory, not a claim that all reachable history or container components have completed legal clearance.

## Python runtime dependency

**PyYAML** is the only declared third-party Python runtime dependency. The current lock selects 6.0.3. Its [upstream MIT license](https://github.com/yaml/pyyaml/blob/6.0.3/LICENSE) names Copyright (c) 2017–2021 Ingy döt Net and Copyright (c) 2006–2016 Kirill Simonov. The dependency is installed separately; its source is not vendored in dkify. When redistributing PyYAML, retain its copyright and permission notice, including the copy provided by its distribution. The bounded 2026-10-23 review also checked the LICENSE from the lock-hash-verified 6.0.3 source archive; it did not verify a final installed image. These records do not change the dependency's terms.

## Optional Context Mode tooling

The repository-owned `scripts/context_mode/` wrapper and pin metadata are Apache-2.0. The pinned **context-mode 1.0.169** dependency is **Elastic-2.0**, as recorded in `scripts/context_mode/package-lock.json`. The dependency is not vendored into the repository or dkify's Python package. Opt-in bootstrap installs it into a separate runtime outside the checkout; the runtime and its transitive dependencies retain their upstream terms.

[Elastic License 2.0](https://www.elastic.co/licensing/elastic-license) has separate conditions, including a restriction on providing substantial software functionality as a hosted or managed service. Do not treat it as Apache-2.0 or MIT-0. Preserve protected notices and license functionality, supply recipients with the terms, and identify modified copies as required by that license. Retain the installed dependency's actual license and notices; review its exact usage before redistribution or service integration. The historical internal-pilot decision did not resolve the broader licensing questions; see the licensing review.

A bounded 2026-10-23 passive read verified the locked archive integrity and retained selected LICENSE/package metadata. It did not install or execute the package, retain the entire archive, or review all 140 locked packages. No NOTICE was found at three checked canonical filenames; differently named, embedded and transitive notices remain unreviewed. These limits and exact source/license digests are recorded in the licensing review. Publishing the wrapper/lock alone does not redistribute the optional package.

`tests/fixtures/context-mode/hooks-structure.json` identifies itself as synthetic structure written from a research table, not copied package source. The existing package-exclusion regression remains in force.

## dkav3 contract and corpus

`src/dkify/share/contracts/dkav3.app.v1.schema.json`, `src/dkify/share/contracts/platform-v1.1.0/dkav3.app.v1.schema.json` (the platform-v1.1.0 release asset; digest `2c9be4e5957da3e8951ee0f5d18c513618334f911f83126a6cd50ff85b38862b`) and `tests/fixtures/dkav3-conformance/` originate in `data-kinetic/dk-alchemy-v3`, platform-v1.0.0 at commit `f3f78f16`. The schema digest is `192b87b16b77d1f4f880840b67d4df6ea23f62e8066815b44a50e23ed50a6a18`; its bytes and corpus provenance remain unchanged.

**Apache-2.0 authorization recorded:** on 2026-10-22 Nick confirmed that Data Kinetic Corp owns these imported files and authorizes their publication under Apache-2.0. REUSE.toml records the explicit grant; the existing origin/digest records remain unchanged. This authorization covers these vendored files, not the whole upstream repository or independent third-party material.

## Other internal imports and fixtures

- `tests/fixtures/attribution/evasions.json` records its origin in `data-kinetic/dk-os#57`; preserve that provenance and confirm redistribution rights during publication review.
- `schemas/contracts/README.md` records legacy dkify and DK-OS sources, pinned digests and corrections. This PR preserves their bytes; retain the source records and verify ownership/contributor rights during publication review.
- `tests/fixtures/transcripts/README.md` documents reductions of real developer-session transcripts, including retained real timestamps and usage counters. The reduction is not itself a privacy, confidentiality or rights clearance. The publication disposition remains pending.

## Build tools, development tools and container components

pytest, pytest-xdist, Hatchling and their dependencies are development/build tools, not new dkify runtime dependencies. Git, uv, Python, the Debian base and packages, agent CLIs, plugins and external services keep their own licenses. A lockfile or SPDX label does not replace their notices or any corresponding-source obligations. The source recipe copies dkify license files and does not explicitly remove installed component copyright files; this does not prove final-image notice closure. Before public image distribution, bind the actual per-platform component inventory/SBOM, licenses and notices to final image digests, identify modifications and fulfill applicable corresponding-source obligations. PyYAML and Python/OS components enter the final runtime; uv and Hatch are build-stage inputs without explicit final-stage copies. Actual image inspection must confirm the complete component set.

Python retains PSF and incorporated-component terms; the current Python documentation is not an exhaustive component inventory. Debian package copyright records and referenced common-license texts must be inspected in the actual image. Git's GPLv2 binary redistribution conditions require an applicable corresponding-source route; the source recipe, general upstream link and image license label do not fulfill that duty by themselves. This does not relicense independent dkify files by aggregation. See the [licensing review](docs/licensing-review.md) for primary references and precise remaining evidence. Image redistribution and GHCR visibility remain separate held decisions; these future image obligations do not alone block publication of the source recipe.
