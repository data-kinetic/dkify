# Process: crm

**Command:** `/gtm-crm` · **Goal:** pull the CRM pipeline (read-only) into a snapshot the runtime reads.

## Inputs
- **Primary:** the CRM's CLI (e.g. the HubSpot Agent CLI `~/.hubspot/bin/hubspot`), authenticated
  (`auth login` or `HUBSPOT_ACCESS_TOKEN`). Config: `sources.hubspot.cli`.
- **Fallback:** the CRM's MCP (e.g. `claude_ai_HubSpot` read-only `search_crm_objects`).

## Steps (CLI — preferred)
1. Confirm authenticated + the right portal/account (`sources.hubspot.portal_id`).
2. Pull deals to JSONL (read-only search only — never create/update/delete), e.g.:
   ```
   ~/.hubspot/bin/hubspot objects search --type deals \
     --properties dealname,dealstage,amount,closedate,pipeline,deal_currency_code,hs_is_closed_won,hs_is_closed \
     --limit 200 --format jsonl > data/hubspot-raw-<date>.jsonl
   ```
3. `python -m gtm ingest data/hubspot-raw-<date>.jsonl` → builds `data/hubspot-<date>.json` (open/won via
   the `hs_is_closed`/`hs_is_closed_won` booleans; stage/pipeline labels from `config.yaml`).
4. `python -m gtm crm` to confirm. Record the pull in `memory/sources.md`.

## Steps (MCP — fallback)
- Call the CRM MCP search (objectType deals, same properties) → save JSON → `python -m gtm ingest <that.json>`
  (the ingest accepts both shapes).

## Output
- `.dk/packs/gtm/data/hubspot-<date>.json` (gitignored).

## Rules
- Read-only. Cite the portal + record IDs. Stop if the portal isn't the expected account.
- Adapt the property names if your CRM isn't HubSpot (the ingest is tuned for HubSpot's deal fields).
