# Licensing dkify

Copyright 2026 Data Kinetic Corp. Other copyright holders retain their rights in their contributions and third-party material.

## Default and scaffold licenses

The dkify-owned implementation, documentation and other material in this revision are licensed under **Apache-2.0**, whose complete text is in [LICENSE](LICENSE) and [LICENSES/Apache-2.0.txt](LICENSES/Apache-2.0.txt). Existing explicit third-party terms and the imported-material dispositions in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) take precedence over this default.

The exact files assigned **MIT-0** in [REUSE.toml](REUSE.toml) are instead licensed under [LICENSES/MIT-0.txt](LICENSES/MIT-0.txt). They are the reviewed command/skill instructions, agent definitions, hooks, starter memory, templates, default configuration and stage-evidence helper intended for copying or rendering into other repositories. The file map enumerates them individually; a new file in one of those directories does not automatically receive MIT-0. Shared contracts and runtime data are not included by directory association.

REUSE.toml supplies machine-readable copyright and license annotations. Its last matching annotation applies; existing file-level licensing information is preserved by the map's `closest` precedence. A third-party file must retain its own accurate notice and an explicit map entry when needed. The MIT-0 scope is a division by file, not a choice to use the entire project under either license. The combined SPDX expression for dkify's Apache/MIT-0 distribution is **`Apache-2.0 AND MIT-0`**.

Data Kinetic Corp's ownership and Apache-2.0 authorization for the imported dkav3 schema and conformance corpus were confirmed by Nick on 2026-10-22. Those imports have an explicit Apache-2.0 annotation and retain their recorded origin and pinned bytes.

## Files produced in your repository

- Copies and rendered portions of the listed MIT-0 assets remain available under MIT-0. That license does not require retaining an attribution notice when reusing them.
- Running dkify does not license your independently authored application code, configuration values, specs, plans, memories or other original content to Data Kinetic Corp, and does not require you to publish them.
- This is not a blanket license exception for every possible output. An output containing substantive Apache-2.0 code, or material from a separately licensed plugin, override or third party, remains subject to the terms of that material.
- Project overrides, plugins, external harnesses, agent products and connected services have their own owners and terms. The dkify license does not relicense them.

## Redistribution and names

For Apache-2.0 material, distribute the license, preserve applicable notices (including NOTICE), and mark modified files as required by section 4. MIT-0 assets have the separate terms reproduced above. The licenses contain their applicable warranty and liability disclaimers.

Apache-2.0 includes the contributor patent grant and termination terms in section 3. It does not grant general trademark rights. These licenses do not grant rights to use the dkify or Data Kinetic names or logos as your product branding or to imply endorsement; ordinary descriptive use remains subject to applicable law. No extra use restriction is added to either standard license.

## Previous versions and contributions

Earlier metadata declared MIT without supplying a tracked license file. This change does not revoke a valid prior license grant, alter historical tags, or establish that every historical file had a particular license. Preserve evidence of any grant you rely on; a prior grant does not make all subsequent versions MIT-licensed.

Incoming contributions use the applicable license of the files they modify or add, as described in [CONTRIBUTING.md](https://github.com/data-kinetic/dkify/blob/main/CONTRIBUTING.md). No copyright assignment is required. Contributors must have authority to submit the work and disclose imported material and its terms.

## Distribution and publication status

The package includes these license texts, NOTICE, this guide, THIRD_PARTY_NOTICES.md and REUSE.toml in its distribution license files. Source-checkout installs retain them in the checkout; installed Python packages retain them in their `.dist-info/licenses/` directory. The optional container recipe also copies them under `/usr/share/doc/dkify/`; the actual final image still requires component-level verification before distribution.

File-map paths are relative to the source repository. In an installed Python package, source paths beneath `src/dkify/` correspond to files beneath the installed `dkify/` package; repository-only tools and fixtures are not thereby added to the Python package.

The container license label describes dkify's Apache/MIT-0 components, not every component in the image. Python, Debian packages, PyYAML and other independently installed components retain their own licenses and notices.

These licenses cover the source as it stands. Making the repository public is a separate owner decision; the remaining evidence is tracked in the [licensing review](https://github.com/data-kinetic/dkify/blob/main/docs/licensing-review.md). The transcript fixtures are de-identified and the attribution fixture is Data Kinetic Corp-authored; the full contributor/history review and the final-image component notices remain open. Outstanding items block the affected exposure until authentic decisions and evidence are recorded. Contributor/import/transcript rights may affect current source, selected distributions and proposed history. Publishing an optional dependency lock or image recipe alone does not redistribute its third-party binaries: actual optional runtime/service use and final-image redistribution need their own terms, notice and corresponding-source review. The bounded T036 technical review preserves settled grants and the original decision-packet binding; it does not complete T019 rights decisions, T014 contact/contribution policy, or final publication authorization.
