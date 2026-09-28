# Process: comms

**Skill:** `/kw-comms [slug]` · **Goal:** review a contact's correspondence and maintain the comms log.

## Inputs
- `.dk/packs/kw/config.yaml: contacts` (each contact's `search_terms`).
- Gmail via the connected Gmail MCP. **Read-only.**
- Any existing thread index your tracks maintain (to fold in).

## Steps
1. Pick contacts: `$ARGUMENTS` = a single `slug` to focus, else **all**.
2. For each contact, run its `search_terms` with Gmail `search_threads`
   (add `newer_than:` to scope re-runs). Capture each thread's Gmail ID.
3. For substantive threads, `get_thread` (FULL_CONTENT) and write a **detailed**
   summary: from→to, date, direction, a real summary, and **extracted
   commitments / asks / action items / figures** — quoted verbatim where
   possible, marked `(quoted)` vs `(inferred)`. Pay special attention to anything
   that bears on a fact your tracks rely on.
4. Append to `outputs/<contacts-area>/comms-log.md` (newest first;
   `templates/comms-log-template.md`) and write/refresh
   `outputs/<contacts-area>/<slug>/comms.md`
   (`templates/investor-comms-template.md`).
5. Record every thread ID in `.dk/packs/kw/memory/sources.md` (status FOUND). Mark
   contacts with no correspondence as `NOT FOUND` — never drop them.
6. Update each contact's **Last contact** date, then refresh `contacts.md` (or
   note to run `/kw-contacts`).
7. Cross-link any finding that bears on a track fact to `memory/decisions.md`
   and record any surprise in `memory/lessons.md`.

## Output
- `outputs/<contacts-area>/comms-log.md`; `outputs/<contacts-area>/<slug>/comms.md`;
  updated `memory/sources.md`.

## Rules
- **Read-only Gmail** — never send, reply, label, archive, or modify anything.
- Summaries + thread IDs only — **never paste full raw email bodies** into committed files.
- Never invent a date, sender, or commitment; `get_thread` to confirm before logging.
- Idempotent: re-running updates existing thread rows; never duplicates.
