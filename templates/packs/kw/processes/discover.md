# Process: Discover

> Find every source document and record where it lives. Backs `/kw-discover`.

## Inputs
- `.dk/packs/kw/config.yaml` — `sources:` (which systems to search), `tracks:`,
  `dataset:` (local data), and the `contacts:` roster.
- `.dk/packs/kw/memory/sources.md` — the running provenance record.
- Connected MCP servers: Gmail, Google Drive (read-only).

## Steps

1. **Local first.** Confirm any on-disk dataset (`config.yaml: dataset`) and
   other local artifacts. Mark them `LOCAL` in `memory/sources.md`.
2. **Search each enabled source.** For every artifact your tracks need:
   - Run the Drive query (`search_files`) and/or Gmail query (`search_threads`)
     for each enabled `sources:` entry.
   - For a hit, capture the file/message **ID** and a one-line description.
   - Where useful and retrievable, download the file content
     (`download_file_content` / `read_file_content`, or Gmail `get_thread`) and
     store it under the relevant track folder.
3. **Hard-to-read sources.** If a source exists but its content is unreadable
   (a scanned image, a binary over the download limit, an inaccessible export),
   mark it `PARTIAL` with a note — do not guess what it contains.
4. **Unreachable systems.** If a system is not MCP-reachable, mark the artifacts
   it would hold `NOT FOUND` and note where their values come from instead.
5. **Record everything.** Update `memory/sources.md` (status + ID for every row)
   and write each track's `discovery-log.md` from
   `templates/discovery-log-template.md`.

## Output
- Updated `memory/sources.md` (a status for every artifact)
- Each track gets a `discovery-log.md`
- Downloaded source docs stored in the right track folders

## Rules
- Never invent an ID or a value. `NOT FOUND` is a valid, required result.
- Do not send/modify anything in Gmail/Drive — discovery is read-only.
