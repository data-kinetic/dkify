# Contact List

**[ORG NAME] · as of [DATE] · confidential**

> Master contact list for every tracked relationship. Built by `/kw-contacts`
> from `.dk/packs/kw/config.yaml: contacts`, enriched with any per-contact data and
> last-contact dates from `comms-log.md`. Every email/detail traces to a source
> (Gmail thread ID or document) or is marked `[NEEDS SOURCE]`. Group the tables
> below by the `category` values you use in `config.yaml`.

## [Category A]

| Name | Entity | Email(s) | Phone | [Per-contact data] | Flags | Last contact | Source |
|---|---|---|---|---|---|---|---|
| [Name] | [entity] | [email or [NEEDS SOURCE]] | [phone] | [value/status] | [flag] | [date] | [src] |

## [Category B]

| Name | Email(s) | Role | Flags | Last contact | Source |
|---|---|---|---|---|---|
| [Name] | [email] | [role] | [flag] | [date] | [src] |

## Notes

- **Flags:** define the flags you use (e.g. `related-party`, `key`, `vip`).
- Per-contact figures use the confirmed/authoritative source, not a draft.
- `[NEEDS SOURCE]` = detail not yet found; `/kw-comms` may surface it.

## Source

`.dk/packs/kw/config.yaml: contacts`; per-contact data from the relevant track;
emails/last-contact from `comms-log.md` + `.dk/packs/kw/memory/sources.md`.
