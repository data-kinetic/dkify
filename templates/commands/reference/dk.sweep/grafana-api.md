# `/dk.sweep` — Grafana, Loki and Mimir queries

The exact endpoints and query shapes. Read this when a query returns nothing and you
need to know whether the query or the data is wrong.

## Grafana API Reference

All URLs, UIDs, and credentials come from `.dk/debug-sweep-config.json`. Example commands:

```bash
# Load config values
GRAFANA_URL=$(jq -r .grafana.url .dk/debug-sweep-config.json)
LOKI_UID=$(jq -r .grafana.datasources.loki_uid .dk/debug-sweep-config.json)
MIMIR_UID=$(jq -r .grafana.datasources.mimir_uid .dk/debug-sweep-config.json)
API_KEY_SOURCE=$(jq -r .grafana.api_key_source .dk/debug-sweep-config.json)
GRAFANA_API_KEY=$(eval "$API_KEY_SOURCE")

# Query Loki logs
curl -s -H "Authorization: Bearer $GRAFANA_API_KEY" \
  -G "${GRAFANA_URL}/api/datasources/proxy/uid/${LOKI_UID}/loki/api/v1/query_range" \
  --data-urlencode 'query={container="<service>"} |~ "<error_pattern>"' \
  --data-urlencode "start=$(python3 -c 'import time; print(int(time.time()-1800))')" \
  --data-urlencode "end=$(python3 -c 'import time; print(int(time.time()))')" \
  --data-urlencode 'limit=50'

# Query Mimir metrics
curl -s -H "Authorization: Bearer $GRAFANA_API_KEY" \
  -G "${GRAFANA_URL}/api/datasources/proxy/uid/${MIMIR_UID}/api/v1/query" \
  --data-urlencode 'query=up{job=~".*platform.*"}'

# Check alert states
curl -s -H "Authorization: Bearer $GRAFANA_API_KEY" \
  "${GRAFANA_URL}/api/prometheus/grafana/api/v1/rules"
```

