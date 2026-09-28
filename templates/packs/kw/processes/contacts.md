# Process: contacts

**Skill:** `/kw-contacts` · **Goal:** build/refresh the master contact list.

## Inputs
- `.dk/packs/kw/config.yaml: contacts` (the tracking roster).
- Any per-contact data your tracks maintain (positions, records, status).
- `outputs/<contacts-area>/comms-log.md` (for last-contact dates), if it exists.

## Steps
1. Read the `contacts:` roster from `.dk/packs/kw/config.yaml`.
2. For each contact, assemble: name, entity, email(s), phone, category, flags,
   and any per-contact data you track. Use `[NEEDS SOURCE]` for anything not yet
   known (e.g. a missing email).
3. Derive **last contact** per contact from `comms-log.md` (most recent thread
   date), if present.
4. Render `outputs/<contacts-area>/contacts.md` from
   `templates/contacts-template.md`, grouped by `category`.
5. Write `outputs/<contacts-area>/contacts.csv` (same data, one row per contact,
   for export).

## Output
- `outputs/<contacts-area>/contacts.md`, `outputs/<contacts-area>/contacts.csv`.

## Rules
- Never invent an email/phone — cite a source or write `[NEEDS SOURCE]`.
- Per-contact figures use the authoritative/confirmed source, not a draft.
- Idempotent: regenerate cleanly; never duplicate rows.
