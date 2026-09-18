# `/dk-debug` phase 3 — systematic testing via Chrome DevTools

## Phase 3: Systematic Testing via Chrome DevTools

**Goal**: Execute every user story using Chrome DevTools MCP, capture all issues.

### Step 3.0 — Browser Setup

1. Use `list_pages` to check for available browser targets
2. If no pages exist, use `new_page` to create one
3. Use `select_page` to ensure we're on the right target

### Step 3.1 — Test Public Flows

For stories requiring no authentication, for each service URL:

1. `navigate_page` to the service URL
2. `take_screenshot` — verify page renders
3. `list_console_messages` — check for JavaScript errors
4. `list_network_requests` — check for failed requests (4xx/5xx)
5. `click` on navigation elements to visit each public page
6. `take_screenshot` at each page
7. Repeat console + network checks at each step

### Step 3.2 — Authenticate

If credentials were provided and `CONFIG.auth.provider` is not `none`:

1. `navigate_page` to `<primary_app_url><CONFIG.auth.sign_in_path>`
2. `take_screenshot` — capture sign-in page
3. `wait_for` the email input using `CONFIG.auth.sign_in_selectors.email_input`
4. `fill` the email field with the provided email
5. `click` the continue button using `CONFIG.auth.sign_in_selectors.continue_button`
6. `wait_for` the password field using `CONFIG.auth.sign_in_selectors.password_input`
7. `fill` the password field with the provided password
8. `click` the continue button again
9. `wait_for` navigation to complete
10. `take_screenshot` — verify successful login
11. `list_console_messages` — check for auth errors

> **If sign-in fails**: Use `take_snapshot` to inspect the DOM, adapt selectors dynamically. If all attempts fail, note that auth-protected stories cannot be tested.

### Step 3.3 — Test Auth-Protected Flows

For each authenticated user story, execute sequentially:

1. `navigate_page` to the target route
2. `wait_for` page content to load
3. `take_screenshot` — capture initial state
4. `list_console_messages` — record any errors
5. `list_network_requests` — record any failures
6. Perform story-specific actions using `fill`, `click`, `wait_for`, `evaluate_script`
7. `take_screenshot` after each action
8. Check console + network after each action

### Step 3.4 — Test API Endpoints

For API routes that cannot be browser-tested, use Bash:

```bash
for route in <discovered_api_routes>; do
  URL="<api_service_url>$route"
  STATUS=$(curl -sf -o /dev/null -w "%{http_code}" --max-time 10 "$URL" 2>/dev/null || echo "timeout")
  echo "$route: $STATUS"
done
```

For authenticated endpoints, extract auth cookies from browser session via `evaluate_script` first.

### Step 3.5 — File Bug Issues

For **every issue found** during testing — no matter how small:

```bash
gh issue create --repo <CONFIG.github.repo> --title "Bug: <concise description>" --label "<labels joined>" --body "$(cat <<'EOF'
## Bug Report

**Found during**: US-XX — <story title>
**Severity**: critical | major | minor | cosmetic
**Service**: <service name>
**Route**: <URL where issue was found>

## Reproduction Steps
1. Navigate to <URL>
2. <action>
3. Observe: <what went wrong>

## Expected Behavior
<what should happen>

## Actual Behavior
<what actually happened>

## Evidence
- Console errors: <paste relevant console messages>
- Network failures: <paste relevant failed requests>
- Screenshot: <description of what screenshot shows>

## Related Files
- <file paths that likely need fixing>
EOF
)"
```

> **CRITICAL**: No issues left behind. Every console error, every failed network request, every visual bug, every broken interaction — all get an issue.

### Step 3.6 — Update State

After testing each story, update the state:
- Mark story `status` as `"tested"`
- Add bugs to `bugs_found` with GitHub issue numbers
- Update parent story issue with test results comment

---

