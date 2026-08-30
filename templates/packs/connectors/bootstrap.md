# connectors pack — bootstrap notes.

The `connectors` pack centralizes the two CLI transports every harness needs:

- **gog** — Gmail read + label/archive via the pinned gog binary (verified against
  the live v0.35 contract; reads are always `--readonly`).
- **hubspot** — HubSpot Agent CLI (`~/.hubspot/bin/hubspot`, v0.13+): `objects
  create`, `associations create`. Writes always dry-run by default; real writes
  opt in via `dry_run=False` AND the harness write gate.

## Install

```bash
# binaries (operator action):
curl -fsSL https://api.hubapi.com/hub/cli/backend/hub-cli/latest/install.sh | sh  # hubspot
# gog is already installed via Homebrew in this workspace.

# auth (operator action):
hubspot auth login   # OR export HUBSPOT_SERVICE_KEY=...
```

## Consume

```python
from connectors import gog_client, hubspot_client

g = gog_client()                 # reads: g.search("in:inbox", limit=10)
h = hubspot_client()             # writes: h.create("notes", {"hs_note_body": ...}, dry_run=True)
```

Packs that need the CRM must import these transports; they must NOT shell out
directly or fork the HubSpot sync (constitution).