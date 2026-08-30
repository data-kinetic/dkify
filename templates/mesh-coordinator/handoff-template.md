# Handoff: <from> → <to> — <topic>

**Opened**: <ISO-8601 UTC timestamp>
**From**: <project-name>
**To**: <project-name>
**Status**: open

## What I need

One paragraph. Be concrete: exact function/endpoint/schema shape; no hand-wave.

## Why

One paragraph. Link to spec/plan/PR if relevant. This is the reason the
receiving agent should prioritize this over their current work (or not).

## Definition of done

Bulleted, testable conditions. Examples:

- `POST /v2/auth/refresh` returns `{ token, expires_at }` on 200.
- `dk_cli.mesh.session_start_hook` tests green on `tests/test_mesh.py`.
- Migration `0042_user_schema.sql` merged to `main` and backfilled in staging.

If the receiving agent can't tick off every bullet, the handoff is not done.

## References

- <spec link>
- <PR link>
- <commit hash>

---

## Responses (append-only)

Newest response first.

### <ISO-ts> — <responder>

<message>

<!--
Keep the `**Opened**:` line and the `### <ISO-8601 UTC> — <responder>` header shape exactly as
written: `dkify mesh status` / `check` derive handoff expiry from those two timestamps (git
does not preserve mtimes, so file dates are useless after a clone). A handoff with no
parseable stamp falls back to mtime and will read as brand new on every machine that clones
this repo. A response resets the expiry clock.
-->

---

Buy the ticket. Take the ride.

Co-Authored-By: Dkify <dkify@datakinetic.com>
