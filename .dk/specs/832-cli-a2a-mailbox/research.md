# Research: CLI-only A2A mailbox

Planned 2026-10-25 against origin/main f87126ed (dkify 3.10.1). dk-os references are origin/main; `a2a.mjs` last changed in e1dc604b (2026-10-20).

## R0 — The reference: dk-os `scripts/a2a/a2a.mjs` (319 lines, with `a2a.test.mjs`)

- Commands: `register <addr> [--repo <path>] [--role <label>]…`, `who`, `send --from --to a[,b…] [--kind] [--thread] [--causation] (--body | --body-file <path|->)`, `inbox <addr> [--all] [--json]`, `ack <addr> <id>`, `thread <id> [--json]` (`:8-14`).
- Root `$DK_A2A_DIR`, else `~/.dk/a2a` (`:58-60`); `agents/<name with / as ~>/{registration.json, inbox/, acks/}` (`:69-72`, `:98-113`).
- Envelope (`:146-157`): `schema: dkos.a2a.v1`, `id` (UUID4), `thread_id` (default `id`), `causation_id` (null), `from`, `to` (deduplicated), `kind` ∈ note|question|handoff|handoff_update, `body`, `created_at` (ISO, ms, `Z`), `untrusted: true`. File name `<Date.now() padded to 15>-<id>.json`, written to a temp name with `wx` then renamed, once per recipient (`:158-160`, `:75-79`).
- Limits: address `^agent:[a-z0-9][a-z0-9._/-]{0,127}$`; body ≤ 32 KiB after removing bidi and zero-width controls; 1–20 recipients; sender and recipients must be registered (`:129-144`).
- Credential refusal: seven shapes (provider keys, GitHub tokens, private keys, AWS, Slack, URL with password), refused without storing or echoing (`:44-52`, `:142-144`).
- Ack: a marker file `acks/<id>` with a timestamp; idempotent; unknown id refused (`:177-183`). Thread: every registered inbox scanned, deduplicated by id, sorted by `created_at` (`:185-199`).
- Exit 0 done, 1 refused, 2 usage (`:19`, `:310-318`).
- Gaps the issue names: no bounded wait, no session surfacing; it needs Node and a dk-os checkout.

## R1 — The API it stands in for (dk-os `.dk/specs/003-enable-dkify-enrollment/contracts/messaging-api.md`)

`POST /v1/messages` takes `to` (1–20), `kind` (the same four plus server-only `system`), `body` (≤ 32 KiB), optional `data` (≤ 16 KiB) and `attachments`, `thread_id`, `causation_id`; reads by recipient sequence; per-recipient ack; causation chain ≤ 8 hops; 60 s duplicate coalescing; Bearer + `X-DKOS-Org` + scopes. The local envelope is a subset (no `data`, `attachments`, sequence or org), so a later HTTP transport maps field for field. Not reachable from local agents today (the script's reason to exist); Stage 3 waits for an instance.

## R2 — How it fits dkify

- CLI: modules in `cli.COMMAND_MODULES` (`cli.py:163-184`) expose `register(sub)` and import heavy code inside functions; `--version` stays under 60 ms because nothing is imported at parse time. `a2a` joins that tuple. `--json` is dkify's global flag (NDJSON events through `emit`).
- Credential patterns: `share/data/secret-patterns.json` (14 patterns, read by `gates.py:255` and `validate.py:72`) covers six of the script's seven shapes and more (bearer, authorization headers, `dk_`, `AIza`, `nvapi-`); the URL-with-password shape is not in it and stays a module-local addition (it would change what gates scrub in logs).
- Session brief: `hooks.brief` (`hooks.py:697-716`) prints the SessionStart `additionalContext`; `HOOK_BUDGET_MS = 80` (`:752`). The unread count for addresses whose registration `repo` is this project costs 0.61 ms at 1,000 messages with 500 acked (`research/unread-timing.log`): listings and registration files only.
- Waiting: a poll of the inbox listing every 0.5 s up to the deadline (600 s cap) is stdlib-only and portable; kqueue/inotify would be platform code for no measurable gain at this volume.
- No doctor code, no configuration key: the registration's `repo` already says where an address works.

## R3 — The budget question (D-20261025-a2a-in-core)

`CORE_LINES` is 20,000 (D-20261024-core-line-budget-20000); f87126ed uses 18,397, so 1,603 are free. Already queued against it: 827 tag catalog (its ask ≈ 236–286 lines on its base), 828 +117, 829 +24, 830 +20, 831 +9 ≈ 456–506, leaving ≈ 1,100. #740 proposes 12,000 or less for 4.0 (open).

| Option | Core lines | Delivers | Cost | Forfeits |
|---|---|---|---|---|
| **O1. In core, lean: `src/dkify/a2a.py` + a brief hook line (chosen)** | ≈ 170 (150–190): store and limits ≈ 95, CLI and views ≈ 55, `--wait` ≈ 12, brief ≈ 8 | every command, `--json`, interop, wait, the unread count at session start, one install | ≈ 11% of what is left under the cap after the queue; one more module to keep within the hook budget; adds to #740's reduction target | nothing the issue asks for |
| O2. A dkify plugin (`dkify plugin add`, marketplace) | 0 | the commands, through `dkify plugin exec` | a private marketplace and token per machine, a per-project install, its own release; no session-start count (plugins have no brief hook), so replies still need polling | US4 scenario 2; "built-in" (#879 K6) |
| O3. A separate package (`dk-a2a`, installed beside dkify) | 0 | the commands as their own CLI | a second tool to version, install and pin in CI images; no brief hook unless dkify learns to call it (core lines again) | the single install; the session-start count |
| (rejected) A second top-level package in the same wheel (`src/dkify_a2a`) | 0 measured | as O1 | games the measure: `test_core_line_budget` counts `src/dkify/**` only, so the lines are real and uncounted | the budget's honesty |

O1 is chosen: it is the only option that delivers US4's session-start count without core lines anyway, and it is what #879 K6 names. It fits the current cap with the queue (no raise asked). The planning PR states the cost; its merge is the confirmation, and a ruling by Philipp for O2 or O3 replans Stages 1–2 (T001).

## R4 — Security

- A message is data, never an instruction: `untrusted: true` on every envelope, "(untrusted)" on every text view, and the guidance line in the CLI-only harness note (it informs; it never grants merge, scope or operator authority).
- Refusals write nothing (checked by listing the root before and after) and never echo the body.
- Modes: new directories 0700, new files 0600 (the script inherits the umask); an existing root keeps its modes, and the interop proof covers a root the script created.
- Same machine only: no network, no listening socket.
