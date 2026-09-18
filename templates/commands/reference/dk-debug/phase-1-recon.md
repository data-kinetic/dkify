# `/dk-debug` phase 1 — reconnaissance

## Phase 1: Reconnaissance

**Goal**: Assess deployed health and build a complete route map.

### Step 1.1 — Deployment Health

For each service in the selected environment's URLs:

```bash
for service in <services from CONFIG.deployment.environments[env]>; do
  URL="<service_url><health_endpoint>"
  STATUS=$(curl -sf -o /dev/null -w "%{http_code}" --max-time 10 "$URL" 2>/dev/null || echo "unreachable")
  echo "$service: $STATUS ($URL)"
done
```

If `CONFIG.deployment.logs_command` is not null, run it to capture recent error logs.

Record any unhealthy services.

### Step 1.2 — Route Discovery

For each pattern in `CONFIG.route_discovery`:

- **Pages**: Glob each pattern in `page_patterns`
- **API routes**: Glob each pattern in `api_patterns`
- **Webhooks**: Glob each pattern in `webhook_patterns`
- **Cron jobs**: Glob each pattern in `cron_patterns`

### Step 1.3 — Categorize Routes

Organize discovered routes into a table dynamically. For monorepos with multiple apps, group by app:

| App | Category | Routes |
|-----|----------|--------|
| app | Public | `/`, `/sign-in`, `/sign-up` |
| app | Auth | `/(organization)/*` |
| api | Webhooks | `/webhooks/stripe`, `/webhooks/github`, ... |
| web | Public | `/`, `/blog`, `/pricing`, ... |

> **Note**: Build this table entirely from Glob results — never hardcode routes.

### Step 1.4 — Observability Check

Check for Sentry, OpenTelemetry, or other observability:

```bash
# Check for Sentry
ls **/sentry.*.config.* 2>/dev/null
# Check for OTEL
grep -r "opentelemetry\|@repo/observability" --include="*.ts" -l | head -5
```

Note what observability is active.

### Step 1.5 — Save State

Save initial state to `.dk/debug-e2e-state.json`:

```json
{
  "project": "<CONFIG.project>",
  "environment": "<selected env>",
  "urls": { "<service>": "<url>", ... },
  "started_at": "<ISO timestamp>",
  "current_phase": 1,
  "route_map": {
    "<app>": {
      "pages": [...],
      "api": [...],
      "webhooks": [...],
      "cron": [...]
    }
  },
  "health": { "<service>": "<status>", ... },
  "user_stories": [],
  "bugs_found": []
}
```

### Step 1.6 — Report

Print the full route table, health status, and any log errors found.

---

