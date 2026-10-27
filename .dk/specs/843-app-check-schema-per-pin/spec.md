# Feature specification: `app check` chooses the schema the app's pin names

**Feature**: `843-app-check-schema-per-pin`   **Branch**: `843-app-check-schema-per-pin`   **Created**: 2026-10-27
**Input**: data-kinetic/dkify#871 (feedback incident, 2026-10-24, from the platform-v1.1.0 adoption): "app check: with no committed .dk/platform/, it validates against the packaged platform-v1.0.0 schema whatever [platform].tag says, so a platform-v1.1.0 app.toml using database.needs[].role_identifiers is falsely refused until app pin commits the assets." #867 (24 Oct) made the tests choose the schema per pin and named this product limit as a follow-up. Lead instruction (27 Oct): choose the packaged schema by the pinned tag; an unknown tag exits 2 with a clear message; package v1.0.0 and v1.1.0 with their hashes; with `--releases`, take the pinned tag's schema asset after its SHA256SUMS check; a committed `.dk/platform/` schema keeps winning. Neither spec number nor issue number is the other: this is spec 843, not issue #843.

## User scenarios

### US1 — A v1.1.0 app is accepted without committed assets (P1)

**Acceptance scenarios**:

1. **Given** an `app.toml` pinned to `platform-v1.1.0` that declares `database.needs[].role_identifiers` and **no** `.dk/platform/`, **When** `dkify app check` runs, **Then** it validates against the packaged platform-v1.1.0 schema and exits 0 (`pin-published not checked` as today).
2. **Given** the same bytes with the tag changed to `platform-v1.0.0`, **Then** it is still refused: `("schema", "/database/needs/0/role_identifiers")`, exit 1. A v1.0.0 pin never gets a newer field.
3. **Given** a `[platform].tag` that dkify does not package and no verified source supplies (for example `platform-v9.9.9`), **Then** `app check` exits 2 and says to commit `.dk/platform/` with `dkify app pin`, or upgrade dkify. It reports no schema finding.

### US2 — A committed or supplied release still decides (P2)

**Acceptance scenarios**:

1. **Given** a committed `.dk/platform/dkav3.app.v1.schema.json`, **Then** it is the schema, whatever the tag, exactly as today.
2. **Given** `--releases <index>` listing the pinned tag, **When** that release's schema asset hashes to the entry in its `SHA256SUMS`, **Then** that asset is the schema (this is how a tag dkify does not package is checked). An asset that does not hash to its entry is not used: a packaged tag falls back to the packaged schema, any other tag exits 2.
3. **Given** an index (`--releases` or the committed `RELEASE`) that does not list the pinned tag and a tag dkify does not package, **Then** `app check` reports the `pin-published` finding (exit 1) rather than exit 2, as it does today.

### Edge cases

- A document with no readable `[platform].tag` (missing, not a string, not TOML) is checked against the newest packaged schema; its own findings (`toml-parse`, `schema-major`, `schema`: `platform` is required) come from the stages as today.
- `app compat-plan` and `app pin` are unchanged. The packaged schemas are verified against their own hash before use (the check #792 has today, per tag).

## Requirements

- **FR-001**: `app check` MUST choose the schema in this order: the committed `.dk/platform/` schema; the `--releases` asset for the pinned tag after its `SHA256SUMS` check; the packaged schema for the pinned tag; otherwise exit 2. *(US1, US2)*
- **FR-002**: dkify MUST package the platform-v1.0.0 and platform-v1.1.0 schemas, each with its sha256, and refuse (exit 2) a packaged schema whose bytes do not match. *(US1)*
- **FR-003**: The exit-2 message for an unknown tag MUST name the tag and the two ways out: `dkify app pin` with the release's assets, or upgrading dkify. *(US1)*
- **FR-004**: A pinned tag absent from a supplied release index and not packaged MUST yield the `pin-published` finding, not exit 2. *(US2)*
- **FR-005**: No new dependency, flag or configuration key; `src/dkify` within `CORE_LINES`; the added schema file is covered by the licensing grant and ships in the wheel. *(all)*

## Success criteria

- **SC-001**: A test checks `valid/dk-os-v1.1.toml` through `cli.main(["app","check"])` in a project with no `.dk/platform/` and gets exit 0; the same test fails on main (exit 1, `/database/needs/0/role_identifiers`).
- **SC-002**: The same bytes pinned to v1.0.0 exit 1 with that finding; `platform-v9.9.9` exits 2 with the message (red on main).
- **SC-003**: The full gate passes; the corpus tests (`valid/`, `invalid/`) and `test_licensing.py` pass unchanged in meaning.

## Clarifications

### Session 2026-10-27

- Q: Should an unknown tag fall back to the newest packaged schema with a warning? → A: No: the lead ruled exit 2 with a message; a fallback is the false finding #871 reports. (source: lead instruction)
- Q: Is the corpus's `releases.json` v1.1.0 schema asset usable? → A: No, and the plan does not rely on it: its assets are planted stubs (`{"title":"planted platform-v1.1.0"}`, sha `b36fbcc8…`), not the real schema (`2c9be4e5…`). The tests for the `--releases` path build their own index from the real file. (source: measured, see research/baseline.md)
- Q: Re-vendor v1.0.0 under a tag directory? → A: No: `contracts/dkav3.app.v1.schema.json` keeps its path (REUSE grant, licensing test, `app pin` fixtures name it); v1.1.0 goes beside it in `contracts/platform-v1.1.0/`. (source: assumption)
