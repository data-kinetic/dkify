# Contract: `dkos.a2a.v1` on disk (shared with dk-os `scripts/a2a/a2a.mjs`)

Byte-compatible with the script at dk-os e1dc604b: either tool reads and writes a root the other created.

## Layout

```
<root>/                                  $DK_A2A_DIR, else ~/.dk/a2a
  agents/<name>/                         <name> = the address without "agent:", "/" replaced by "~"
    registration.json                    {"schema","address","repo","roles","registered_at"}, replaced on re-register
    inbox/<15-digit ms>-<id>.json        one immutable message; same file name in every recipient's inbox
    acks/<id>                            ack marker: an ISO timestamp and a newline; its presence is the ack
```

New directories are created 0700 and new files 0600 by dkify (the script uses the umask); existing modes are kept.

## Message

```json
{
  "schema": "dkos.a2a.v1",
  "id": "<uuid4>",
  "thread_id": "<id of the first message of the thread; this id when new>",
  "causation_id": "<id this replies to, or null>",
  "from": "agent:<name>",
  "to": ["agent:<name>", "…"],
  "kind": "note | question | handoff | handoff_update",
  "body": "<UTF-8, ≤ 32 KiB after removing U+200B–U+200F, U+202A–U+202E, U+2060–U+2069, U+FEFF>",
  "created_at": "<UTC ISO 8601 with milliseconds and Z>",
  "untrusted": true
}
```

- Written as `JSON.stringify(m, null, 2)` + newline (Python: `json.dumps(m, indent=2, ensure_ascii=False) + "\n"`), keys in this order.
- Created exclusively: write `<file>.<pid>.tmp` with `O_EXCL`, then rename onto the final name. Never rewritten.
- Address: `^agent:[a-z0-9][a-z0-9._/-]{0,127}$`. Recipients: 1–20, deduplicated in order. Sender and every recipient registered under the root.
- A body matching any credential shape (dkify's `share/data/secret-patterns.json`, plus `\b[a-z][a-z0-9+.-]*://[^\s:@/]+:[^\s@/]+@` case-insensitive) is refused before anything is written.

## Mapping to dk-os `/v1/messages` (Stage 3, not planned)

`to`, `kind`, `body`, `thread_id`, `causation_id` map one to one; `data`, `attachments`, recipient sequence, org and duplicate coalescing exist only in the API. `from` and `created_at` are set by the server there.
