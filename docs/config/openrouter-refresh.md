# OpenRouter catalogue refresh

With `OPENROUTER_API_KEY` set, ordinary CLI startup refreshes the catalogue after
24 hours. Configure `refresh.enabled: false` or `refresh.ttl_hours` (a positive
integer) in `.dk/config.yaml`. `DK_NO_REFRESH=1` and the global `--no-refresh`
option suppress automatic refresh and the optional cache phase of `sync-models`.
Help/version, doctor/check, check-only upgrade, dry runs, MCP, namespace hooks,
status and authentication surfaces do not refresh. No key means no cache writes.

These switches do **not** make deliberate network commands offline:
`distributor drift` still queries the catalogue; `distributor sync-models` still
probes every configured provider and stamps `last_synced` only after success.
Catalogue cache failure does not change the provider-probe result or stamp.

The cache is one atomically published `~/.dk/cache/openrouter/snapshot.json`
containing the complete model-ID catalogue, `fetched_at`, and optional ETag.
One request has a five-second caller deadline and no retries. Failure keeps the
previous snapshot and emits one generic stderr line. A timed-out HTTP worker
cannot publish later. Readers need only the standard library and PyYAML.

Explicit sparse documents inherit packaged defaults, then matching cached model
metadata/prices, machine configuration, and project configuration. Environment
and supported flag overrides still win. IDs are resolved without the cache;
cache records cannot choose models, rename aliases, or cross project identity
boundaries. Prices are converted from USD per token to USD per million tokens.
Legacy full documents and `inherit: none` replacements continue to mask lower
layers; custom price paths remain authoritative. Config explain labels cached
fields with their actual snapshot source. DK037 and distributor status report
snapshot age without fetching; more than seven TTL periods is a warning.

`models review` is also explicit catalogue discovery. It shares the bounded HTTP
transport but accepts ID-only lists and does not publish the price cache. Bearer
credentials, when provided, are sent only to the initial OpenRouter endpoint;
urllib redirects do not inherit them.
