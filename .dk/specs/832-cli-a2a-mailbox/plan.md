# Implementation plan: CLI-only A2A mailbox

**Feature**: `832-cli-a2a-mailbox`   **Spec**: `spec.md`   **Date**: 2026-10-25

## Summary

`dkify a2a` becomes the supported form of dk-os's interim mailbox: the same six commands, the same `dkos.a2a.v1` files under the same root, so sessions on the script and on dkify talk during the move; plus `--json`, a bounded `inbox --wait`, and an unread count in the session brief for addresses registered to the project. It lives in core as one lean module (≈170 lines), chosen over a plugin and a separate package below. This PR is Stage 0: spec, plan, contracts and the rows for Stages 1–2, held until Nick merges it.

## The budget question (first)

`CORE_LINES` 20,000; f87126ed 18,397; queued 827 (≈236–286), 828–831 (≈170): ≈1,100 left. Full table in research R3.

| Option | Core lines | Cost | Forfeits |
|---|---|---|---|
| **O1 in core, lean (chosen, D-20261025-a2a-in-core)** | ≈170 (150–190) | ≈11% of what is left; one more module inside the hook budget; adds to #740's 4.0 reduction | nothing asked for |
| O2 dkify plugin | 0 | private marketplace + token per machine, per-project install, own release; no brief hook → replies still need polling | US4 scenario 2; "built-in" (#879 K6) |
| O3 separate package | 0 | second tool to version, install and pin; no brief hook unless core calls it | single install; the session-start count |

No raise is asked: O1 fits the current cap with the queue. Every code row measures `src/dkify` and stops (a `memory/blockers.md` entry) if its stage exceeds its estimate by more than 20%.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib (`json`, `os`, `uuid`, `re`, `time`) |
| Primary dependencies | none new |
| Storage | the `dkos.a2a.v1` file layout (`contracts/message-v1.md`) under `$DK_A2A_DIR` or `~/.dk/a2a` |
| Testing | pytest: `tests/unit/test_a2a.py` (store, limits, refusals, formats), `tests/acceptance/test_a2a_cli.py` (black-box CLI, exit codes, `--json`, wait), `tests/acceptance/test_a2a_interop.py` (against the real script named by `DK_A2A_SCRIPT`, skipped without it or `node`, required in the proof row) |
| Target platform | macOS and Linux |
| Performance goals | `dkify --version` unchanged (its fast path imports no command module); `dkify.a2a` imports only light stdlib at module level, since every other command imports every command module to build the parser (`cli.py:252-254`); brief's added cost < 5 ms at 500 unread (measured 0.61 ms at 1,000) |
| Constraints | `CORE_LINES`; `HOOK_BUDGET_MS` 80; no doctor code; no configuration key; no network; the script's format byte for byte |

## Principles check

- **2 Verify before done**: every refusal proves it wrote nothing; interop is proven against the real script, both ways.
- **3 Portable core**: stdlib only; polling, not kqueue/inotify.
- **5 Consumer contracts**: the on-disk format is dk-os's, unchanged; dkify adds no field.
- **Non-negotiable — truthful enforcement**: a message is untrusted data on every path; nothing it says changes what dkify allows.
- Tags: none active.

## Project structure

```
src/dkify/a2a.py                 root, addresses, register/who/send/inbox/ack/thread, views, wait, unread(), register(sub)
src/dkify/cli.py                 "a2a" in COMMAND_MODULES (one line)
src/dkify/hooks.py               brief(): one line from a2a.unread(root) (Stage 2)
tests/unit/test_a2a.py           store and limits
tests/acceptance/test_a2a_cli.py CLI, exit codes, both --json forms, --wait
tests/acceptance/test_a2a_brief.py the session-brief line, its failure modes and cost
tests/acceptance/test_a2a_interop.py   against the real a2a.mjs from a dk-os checkout (`DK_A2A_SCRIPT`); no copy in this repository
tests/fixtures/a2a/message.json  a synthetic message in the contract's format, written by hand (823: this history becomes public, so no dk-os code is copied)
docs/a2a.md, GETTING_STARTED.md, CHANGELOG.md, capabilities.toml
```

## Design

### Components

- **Store** (`a2a.py`) — `root()`; `check(addr)`; `dir_of(addr)`; `_write_once(path, text)` (`os.open(O_CREAT|O_EXCL|O_WRONLY, 0o600)` on `<path>.<pid>.tmp`, then `os.replace`); `register`, `who`, `send`, `inbox`, `ack`, `thread` with the script's checks in the script's order (kind, recipients, registrations, empty, size, credential), so the same input gives the same exit code from either tool.
- **Credential check** — `paths.data("secret-patterns")["patterns"]` plus the URL-with-password shape; compiled lazily on first send.
- **Views** — the script's text rendering; `--json` through `emit` (the envelope, never re-keyed).
- **Wait** — `inbox --wait s`: if unread is empty, poll the inbox and acks listings every 0.5 s until non-empty or the deadline; exit 4 on timeout.
- **`unread(project)`** — for each `agents/*/registration.json` whose `repo` resolves to the project root: count inbox names ending `.json` whose id is not in `acks/`. Any error → `{}`.
- **Brief** (`hooks.brief`) — after the feature lines, one line per address with a non-zero count (contract text). Imported lazily inside `brief`.

### Data model

`contracts/message-v1.md`. No dkify state outside the root.

### Interfaces

`contracts/cli-a2a.md`.

### Error handling

`Refused` → exit 1, `Usage` → exit 2, both one stderr line; a refused body never echoed; an unreadable registration in `who` or `thread` is skipped with a warning; the brief never fails on the mailbox.

## Testing strategy

| Requirement | Test | Stage |
|---|---|---|
| FR-001, FR-002 | `test_register_who_send_inbox_ack_thread` (unit), `test_cli_round_trip_and_exit_codes` (black box, every command with and without `--json`) | 1 |
| FR-003, SC-001 | `test_files_match_the_contract_format` (unit: a message written by dkify equals `tests/fixtures/a2a/message.json` byte for byte once id and time are replaced); `test_interop_both_ways` (acceptance: `node "$DK_A2A_SCRIPT"` and `dkify a2a` on one root; skipped without `DK_A2A_SCRIPT` or `node` in the gate, required in T008 and T013) | 1, proof |
| FR-004, SC-002 | `test_credential_bodies_are_refused_and_nothing_is_written` (parametrized over every packaged pattern's sample and the URL shape; root listing identical before and after; stderr never contains the body) | 1 |
| FR-005 | `test_every_view_says_untrusted` | 1 |
| FR-006 | `test_wait_returns_on_arrival_and_times_out` (a thread sends after 1 s; `--wait 5` returns within 1.5 s; `--wait 1` with nothing exits 4) | 2 |
| FR-007, SC-003 | `test_brief_counts_unread_for_this_project` (registrations for this project and another; acked and unacked; zero → no line), `test_brief_ignores_a_broken_root`, `test_brief_mailbox_cost` (500 unread: `unread()` under 5 ms; marked `timing`) | 2 |
| FR-008 | `test_no_network_or_loop` (static: `a2a.py` imports no `socket`, `urllib`, `http`, `subprocess`) | 1 |
| FR-009, SC-004 | `test_core_line_budget`; each code row's commit message carries the count | every code row |

Red-first: tests import the module inside each test, `xfail(strict=True, raises=ModuleNotFoundError)` before T005 creates it, `raises=AssertionError` after (a test of a function not yet written asserts `hasattr` first); one `research/red-first-T0NN.md` per test row.

## Stages

| Stage | Rows | PR | Gate |
|---|---|---|---|
| 0 — spec and plan | none | this PR | merged (accepts O1, unless Philipp rules O2/O3 → replan) |
| 1 — the mailbox | T001 (held: the ruling), T002–T008 | one PR | interop both ways; refusals write nothing; core within estimate |
| 2 — wait, brief, guidance | T009–T013 | one PR, stacked | wait and brief tests; brief time; docs |
| 3 — HTTP transport to `/v1/messages` | not planned | — | a reachable dk-os instance |

## Rollout

Additive command; nothing changes for projects that do not use it. The interim script keeps working on the same root; dk-os can switch its guidance to `dkify a2a` once a dkify with Stage 1 is installed there. Release per #879 K6 (after launch). Reversal: revert; the root is untouched.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | D-20261025-a2a-in-core: `dkify a2a` in core, ≈170 lines, within the current cap | only core can surface replies at session start; #879 K6 "built-in"; fits with the queue | O2 plugin, O3 package (costs above); an uncounted second package (games the measure) |
| 2 | D-20261025-a2a-script-format: the on-disk format and arguments are `a2a.mjs`'s, byte for byte | three repositories use it now; the API envelope is the same fields | a dkify envelope (a flag day) |
| 3 | D-20261025-a2a-brief-by-registration: the brief counts unread for addresses registered with this project as `repo` | no configuration key; the registration already says where an address works | an `a2a.address` key; an env var per session |

## Decisions (the planning PR states them)

- **The core-line choice**: Philipp chose O1 (≈170 lines) over O2/O3 (0 lines, lose the session-start count), 2026-10-25. Merging this PR accepts it.
- **Release timing**: per #879 K6, after launch; Stages 1–2 can land on main before (Philipp decides).
- **dk-os's script**: keep it as the reference until Stage 1 is installed in dk-os, then point its guidance at `dkify a2a` (a dk-os change, not this feature).

## Risks

- Format drift: if dk-os changes `a2a.mjs`, interop breaks. The contract pins e1dc604b; T002's baseline and the proof row compare dk-os origin/main's script with it and record any change.
- Polling cost: 0.5 s listings for up to 600 s; negligible at this volume, bounded by the cap.
- Same machine only: sessions on two machines cannot use it until Stage 3.
