# `/dk-debug` — generating and reading the config

Phase 0 in full, plus the schema. Read this the first time the command runs in a
project, or when a config key is not doing what you expected.

## Phase 0: Config Generation

**FIRST**: Check if `.dk/debug-e2e-config.json` exists at the project root.

- **If it is an existing, completed project config**: Read it, parse it, store as `CONFIG`, and skip to Argument Parsing.
- **If it does NOT exist, was freshly seeded, or still contains template fields**: Follow every Auto-Generation Step below, including project introspection and user confirmation. File existence alone does not mean configuration is complete. Write the confirmed result to `.dk/debug-e2e-config.json`, then store as `CONFIG`.

### Auto-Generation Steps

Run `dkify check --debug-config` to seed `.dk/debug-e2e-config.json` from the installed wheel's template when absent. Read that file for the expected structure, then populate every field by introspecting the project:

#### 1. Project Name

- Read `package.json` at the repo root (or monorepo root). Use the `name` field.
- If a monorepo, prefer the root `package.json` name. Fall back to the directory basename.

#### 2. Deployment Type

Detect from project files:
- `Dockerfile` or `docker-compose.yml` → `"docker"`
- `vercel.json` or `.vercel/` → `"vercel"`
- K3s/Kubernetes manifests (`k8s/`, `deploy/`, `*.yaml` with `kind: Deployment`) → `"k3s"`
- None of the above → `"custom"`

#### 3. Environments & Services

- **Services**: Scan for apps in the monorepo (`apps/*/` directories) or treat a single-app repo as one service named after the package.
- **Ports**: Read each app's `package.json` `scripts.dev` for port numbers, or check `next.config.*` / `vite.config.*` for port settings. Default: 3000 for the first app, incrementing for each additional.
- **Local environment**: Build from discovered services + ports (e.g., `"web": "http://localhost:3000"`).
- **Staging/Production**: If a context file or deployment config mentions domains, use them. Otherwise, leave only `"local"` and set `default_environment` to `"local"`.

#### 4. Health Endpoints

- Grep for health/readiness routes: `Grep` for `health`, `readiness`, `liveness` in API route files.
- Common patterns: `/api/health`, `/health`, `/health/liveness`.
- If none found, set to `"/api/health"` as a default (will be tested in Phase 1 and updated if 404).

#### 5. Auth Detection

- `"none"` if no auth dependencies found.
- Detect provider by checking `package.json` dependencies across all apps:
  - `@clerk/nextjs` → `"clerk"`, selectors: `input[name='identifier']`, `input[name='password']`, `button[data-localization-key='formButtonPrimary']`
  - `next-auth` / `@auth/core` → `"nextauth"`, selectors: generic form inputs
  - `@auth0/nextjs-auth0` → `"auth0"`, selectors: generic form inputs
- If no auth package found, set `"provider": "none"` and omit `sign_in_selectors`.
- Look for sign-in page files to determine `sign_in_path` (e.g., `app/sign-in/`, `app/(auth)/sign-in/`).

#### 6. Route Discovery Patterns

- Build glob patterns from the actual app structure:
  - For each app directory, generate `"<app_path>/**/page.tsx"` for pages.
  - For API routes: `"<app_path>/api/**/route.ts"`.
  - For webhooks: look for `webhooks/` directories in API apps.
  - For cron: look for `cron/` directories.
- If single app (not monorepo), use relative paths like `"src/app/**/page.tsx"`.

#### 7. GitHub Repo

- Run `git remote get-url origin` and parse `owner/repo` from the result.
- If no remote, leave as `""` and warn that GitHub issue filing will be skipped.

#### 8. Logs Command

- If deployment type is `"k3s"`, set to `null` (logs require cluster access — user can override).
- If `"docker"`, set to `"docker compose logs --tail=50 --since=1h"` if `docker-compose.yml` exists.
- Otherwise, `null`.

### Write & Confirm

Write the generated config to `.dk/debug-e2e-config.json`. Print a summary of what was detected:

```
Config generated → .dk/debug-e2e-config.json

  Project:      <name>
  Deployment:   <type>
  Services:     <list>
  Auth:         <provider or "none">
  GitHub:       <owner/repo or "no remote">
  Environments: <list of env names>
```

Ask the user to confirm or adjust before proceeding. If the user input contains `--auto`, skip confirmation and proceed immediately.

### Config Schema Reference

```json
{
  "project": "string — project name",
  "deployment": {
    "type": "string — k3s|vercel|docker|custom",
    "environments": {
      "<env_name>": {
        "<service_name>": "https://url"
      }
    },
    "default_environment": "string — which env to use by default",
    "health_endpoints": {
      "<service_name>": "/path/to/health"
    },
    "logs_command": "string|null — shell command to fetch recent logs, or null if unavailable"
  },
  "auth": {
    "provider": "string — clerk|auth0|nextauth|custom|none",
    "sign_in_path": "/sign-in",
    "sign_in_selectors": {
      "email_input": "CSS selector",
      "password_input": "CSS selector",
      "continue_button": "CSS selector"
    }
  },
  "route_discovery": {
    "page_patterns": ["glob patterns for page files"],
    "api_patterns": ["glob patterns for API route files"],
    "webhook_patterns": ["glob patterns for webhook handlers"],
    "cron_patterns": ["glob patterns for cron jobs"]
  },
  "github": {
    "repo": "owner/repo",
    "labels": ["label1", "label2"]
  }
}
```
