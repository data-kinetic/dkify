## User Input
$ARGUMENTS

Sanity-check the shared CLI transports (gog + HubSpot Agent CLI):

```bash
# from the project root
connectors          # or: python -m connectors
```

Expected output:

```
gog: ~/.local/bin/gog
hubspot: ~/.hubspot/bin/hubspot
  auth: <authenticated user / token state>
```

If `hubspot: MISSING`, install the Agent CLI:

```bash
curl -fsSL https://api.hubapi.com/hub/cli/backend/hub-cli/latest/install.sh | sh
```

If `auth: NOT AUTHENTICATED`, authenticate (operator action):

```bash
hubspot auth login            # OAuth browser flow
# or set the service key (constitution: HUBSPOT_SERVICE_KEY, never stale tokens):
export HUBSPOT_SERVICE_KEY=pat-na1-...
```

Every harness in this repo family imports these transports through the
`connectors` package — never its own private subprocess copy.