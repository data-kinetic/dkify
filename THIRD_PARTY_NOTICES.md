# Third-party and imported-material notices

The licenses for dkify-owned files do not replace the licenses of dependencies or imported material. This is a source/distribution boundary inventory, not a claim that all reachable history or container components have completed legal clearance.

## Python runtime dependency

**PyYAML** is the only declared third-party Python runtime dependency. The current lock selects 6.0.3. Its [upstream MIT license](https://github.com/yaml/pyyaml/blob/6.0.3/LICENSE) names Copyright (c) 2017–2021 Ingy döt Net and Copyright (c) 2006–2016 Kirill Simonov. The dependency is installed separately; its source is not vendored in dkify. When redistributing PyYAML, retain its copyright and permission notice, including the copy provided by its distribution. The bounded 2026-10-23 review also checked the LICENSE from the lock-hash-verified 6.0.3 source archive; it did not verify a final installed image. These records do not change the dependency's terms.

## dkav3 contract and corpus

`src/dkify/share/contracts/dkav3.app.v1.schema.json` and `tests/fixtures/dkav3-conformance/` originate in `data-kinetic/dk-alchemy-v3`, platform-v1.0.0 at commit `f3f78f16`. The schema digest is `192b87b16b77d1f4f880840b67d4df6ea23f62e8066815b44a50e23ed50a6a18`; its bytes and corpus provenance remain unchanged.

**MIT authorization recorded:** Data Kinetic Corp owns these imported files (ownership originally confirmed on 2026-10-22) and authorizes their publication under the MIT License. REUSE.toml records the explicit grant; the existing origin/digest records remain unchanged. This authorization covers these vendored files, not the whole upstream repository or independent third-party material.

## Other internal imports and fixtures

- `tests/fixtures/attribution/evasions.json` is Data Kinetic Corp-authored in `data-kinetic/dk-os#57`; its cases are generic evasion strings and no third-party content was identified. Provenance is retained in the file.
- `schemas/contracts/README.md` records legacy dkify and DK-OS sources, pinned digests and corrections. This PR preserves their bytes; retain the source records and verify ownership/contributor rights during publication review.
- `tests/fixtures/transcripts/` holds de-identified structural fixtures: timestamps shifted to a synthetic baseline, identifiers/paths/UUIDs rewritten, and no message text, thinking, tool results or prompts. Usage counters are retained as non-content test vectors. The fixture README records the transform; no real-session content or dates remain.

## Build tools, development tools and container components

pytest, pytest-xdist, Hatchling and their dependencies are development/build tools, not new dkify runtime dependencies. Git, uv, Python, the Debian base and packages, agent CLIs, plugins and external services keep their own licenses. A lockfile or SPDX label does not replace their notices or any corresponding-source obligations. The source recipe copies dkify license files and does not explicitly remove installed component copyright files; this does not prove final-image notice closure. Before public image distribution, bind the actual per-platform component inventory/SBOM, licenses and notices to final image digests, identify modifications and fulfill applicable corresponding-source obligations. PyYAML and Python/OS components enter the final runtime; uv and Hatch are build-stage inputs without explicit final-stage copies. Actual image inspection must confirm the complete component set.

Python retains PSF and incorporated-component terms; the current Python documentation is not an exhaustive component inventory. Debian package copyright records and referenced common-license texts must be inspected in the actual image. Git's GPLv2 binary redistribution conditions require an applicable corresponding-source route; the source recipe, general upstream link and image license label do not fulfill that duty by themselves. This does not relicense independent dkify files by aggregation. See the [licensing review](docs/licensing-review.md) for primary references and precise remaining evidence. Image redistribution and GHCR visibility remain separate held decisions; these future image obligations do not alone block publication of the source recipe.
