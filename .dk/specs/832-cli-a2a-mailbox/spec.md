# Feature specification: CLI-only A2A mailbox

**Feature**: `832-cli-a2a-mailbox`   **Branch**: `832-cli-a2a-mailbox`   **Created**: 2026-10-25
**Input**: data-kinetic/dkify#823 (owner feedback from Nick King, dkify 3.10.0, 2026-10-21): make agent-to-agent messaging a supported CLI-only dkify capability instead of dk-os's repo-local interim script `scripts/a2a/a2a.mjs`, which dk-os, dkify and dkav3 sessions already use to exchange contract questions, review concerns, commit references and readiness updates without a hosted dk-os service. Suggested scope: register, who, send, inbox, ack and thread with JSON output and harness guidance; addresses, immutable messages, thread and causation ids, per-recipient acks; transport compatibility with dk-os `/v1/messages`; credential-shaped body refusal and untrusted handling (messages never grant merge, scope or operator authority); no agent loop, no hosted dependency; bounded inbox waiting and start/stop inbox checks. #879 K6 lists "built-in A2A" for after launch. Planned to Stage 0 only (the planning PR); the core-line choice is made up front. no product change (this repository has no `.dk/model/`).

## User scenarios

### US1 — Two CLI sessions exchange messages through dkify (P1)

A dkify session and a dk-os session on one machine register addresses, send a question, read it, reply in the same thread and acknowledge, with `dkify a2a` alone; no service, no dk-os checkout.

**Why this priority**: it replaces the interim script, which today needs a dk-os checkout and Node.

**Independent test**: two `DK_A2A_DIR`-scoped processes run register, who, send, inbox, thread and ack, and read each other's messages.

**Acceptance scenarios**:

1. **Given** an empty mailbox root, **When** `dkify a2a register agent:dkify-v3` and `dkify a2a register agent:dk-os` run, **Then** `dkify a2a who` lists both, newest first, and `--json` gives their registration records.
2. **Given** both registered, **When** `dkify a2a send --from agent:dk-os --to agent:dkify-v3 --kind question --body-file -` runs, **Then** it prints the new message id and thread id, and `dkify a2a inbox agent:dkify-v3` shows the message once, labelled untrusted.
3. **Given** that message, **When** the dkify session replies with `--thread <id> --causation <id>` and acks the original, **Then** `inbox` no longer lists the acked message, `inbox --all` shows it acked, and `thread <id>` lists both messages in order.
4. **Given** an unregistered address, an unknown message id or a malformed address, **When** send, inbox or ack runs, **Then** it refuses (exit 1) or rejects the arguments (exit 2) and writes nothing.

### US2 — The mailbox is shared with the interim script (P1)

Sessions still on `a2a.mjs` and sessions on `dkify a2a` read and write the same messages during the move.

**Why this priority**: three repositories use the script now; a flag day would drop messages.

**Independent test**: on one root, a message sent by `node a2a.mjs` is read and acked by `dkify a2a`, and the reverse.

**Acceptance scenarios**:

1. **Given** one `DK_A2A_DIR`, **When** the script sends and dkify reads (and the reverse), **Then** both see identical envelopes (`schema: dkos.a2a.v1`) and the same ack state.
2. **Given** no `DK_A2A_DIR`, **When** either runs, **Then** both use `~/.dk/a2a`.

### US3 — A message never carries a credential or authority (P1)

**Why this priority**: messages cross sessions with different permissions; a pasted token or a "you may merge" must not travel as an instruction.

**Acceptance scenarios**:

1. **Given** a body containing a credential shape (dkify's secret patterns, or a URL with a password), **When** send runs, **Then** it refuses with exit 1, stores nothing and never echoes the body.
2. **Given** any message, **When** it is shown in text or JSON, **Then** it carries `untrusted: true` and the text view says "(untrusted)"; the CLI guidance says a message informs and never grants merge, scope or operator authority.
3. **Given** bidi or zero-width control characters in a body, **When** it is stored, **Then** they are removed first.

### US4 — Replies reach a session without polling (P2)

**Why this priority**: today a reply waits until someone thinks to run `inbox`.

**Acceptance scenarios**:

1. **Given** an empty inbox, **When** `dkify a2a inbox <addr> --wait 60` runs and a message arrives after 2 s, **Then** it prints that message and exits 0 within 1.5 s of its arrival (it polls every 0.5 s); with nothing in 60 s it exits 4.
2. **Given** an address registered with `--repo <this project's root>`, **When** a session starts in that project, **Then** the session brief says how many unread messages that address has (nothing when zero, or when no address names this project), within the hook budget.

### Edge cases

- Two senders writing at once: each message is its own file created exclusively; no lock.
- A recipient registered on another machine: not reachable by the file transport (same machine only, as the script); the guidance says so.
- An address with `/`: stored with `~` in its directory name, as the script does.
- A body over 32 KiB or more than 20 recipients: rejected (exit 2), as the API limits.

## Requirements

### Functional requirements

- **FR-001**: dkify MUST provide `dkify a2a register|who|send|inbox|ack|thread` with the script's arguments, including its trailing `--json` (the same JSON array), plus dkify's global `--json` (NDJSON events). *(US1)*
- **FR-002**: Messages MUST be immutable files, created exclusively, one per recipient inbox; acks MUST be per-recipient markers beside them; `thread_id` defaults to the message id; `causation_id` is optional. *(US1)*
- **FR-003**: The on-disk layout, envelope (`dkos.a2a.v1`), address rule, kinds and limits MUST match `a2a.mjs` at dk-os e1dc604b, so both read and write one root. *(US2)*
- **FR-004**: send MUST refuse a credential-shaped body (dkify's packaged secret patterns plus the script's URL-with-password shape) without storing or echoing it, and strip invisible controls before storing. *(US3)*
- **FR-005**: Every message MUST carry `untrusted: true`, and every view MUST mark it untrusted. *(US3)*
- **FR-006**: `inbox --wait <s>` MUST block at most `s` seconds (cap 600) and exit 4 when nothing arrived. *(US4)*
- **FR-007**: The session brief MUST report the unread count of each address registered with this project's root as its `repo`, from directory listings and registration files only (no message is parsed), inside `HOOK_BUDGET_MS`; no configuration key. *(US4)*
- **FR-008**: No network transport, no agent or model loop, no hosted dependency in Stages 1–2; exit codes 0 done, 1 refused, 2 bad arguments, 4 nothing arrived in time. *(all)*
- **FR-009**: `src/dkify` MUST stay within `CORE_LINES`; the feature's core cost MUST be measured against the recorded estimate at every code row. *(all)*

### Key entities

- **Address**: `agent:<name>`, lower case, `^agent:[a-z0-9][a-z0-9._/-]{0,127}$`.
- **Message**: the `dkos.a2a.v1` envelope (`contracts/message-v1.md`).
- **Mailbox root**: `$DK_A2A_DIR`, else `~/.dk/a2a`.

## Success criteria

- **SC-001**: The interop proof passes both ways on one root (script → dkify, dkify → script), envelopes and ack state identical.
- **SC-002**: Every refusal of US1 scenario 4 and US3 scenario 1 writes nothing under the root (file listing before and after).
- **SC-003**: The brief's added cost is under 5 ms at 500 unread messages, and the hook stays within `HOOK_BUDGET_MS`.
- **SC-004**: `src/dkify` grows by at most the recorded estimate plus 20% (≈170, so ≤ 204 lines) and stays within `CORE_LINES`.

## Assumptions

- Stage 0 is this planning PR only. Stages 1–2 are planned as rows behind a hold until the planning PR is merged, which records the core-line choice (plan.md, The budget question). A Stage 3 HTTP transport to `/v1/messages` is named, not planned: it waits for a reachable dk-os instance.
- The file transport is same-machine, as the script: the sessions that use it today share one Mac.
- The release follows #879 K6 (after launch); building on main is not a release.

## Clarifications

### Session 2026-10-25

- Q: Where does the code live: core, a plugin, or a separate package? → A: Core, lean (`src/dkify/a2a.py`, ≈170 lines, within the 20,000 cap with the queued features), recorded as D-20261025-a2a-in-core with all three costed; the merge of the planning PR confirms it, unless Philipp rules another. (source: assumption) #879 K6 asks for "built-in A2A", and only core can surface unread messages in the session brief.
- Q: New envelope or the script's? → A: The script's `dkos.a2a.v1`, byte-compatible on disk. (source: assumption) Three repositories' sessions use it today; the API's envelope is the same fields, so a later HTTP transport changes how a message travels, not what it says.
- Q: Which credential patterns? → A: dkify's packaged `secret-patterns.json` (14, shared with gates and validate) plus the script's URL-with-password shape, kept in the module. (source: assumption) One list to maintain; the extra shape is a2a-specific.
- Q: How does a session learn of a message? → A: A bounded `inbox --wait` and an unread count in the session brief for the addresses registered with this project as their `repo` (the script's `register --repo`); no daemon, no configuration key. (source: assumption) The issue asks for bounded waiting and start checks; a daemon is an agent loop the issue excludes; the registration already says which project an address works in.
- Q: Permissions on the root? → A: Directories created 0700, files 0600. (source: assumption) The script inherits the umask; messages can hold internal context and other local users must not read them. Existing roots keep their modes.
