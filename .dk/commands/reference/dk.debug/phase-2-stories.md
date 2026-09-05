# `/dk.debug` phase 2 — user story generation

## Phase 2: User Story Generation

**Goal**: Create testable user stories covering every discovered route, and file each as a GitHub issue.

### Step 2.1 — Generate Stories

Analyze the discovered routes and generate user stories. Group stories by:

1. **Public flows** — visitor-facing pages across all services
2. **Auth flows** — sign-in, sign-up, onboarding
3. **Core product flows** — one story per major section
4. **API health** — all API endpoints return expected status codes
5. **Integration flows** — webhook endpoints, external service connections
6. **Admin flows** — settings, billing, integrations

Each story must:
- Reference specific routes from the discovered route map
- List preconditions (authentication state, data requirements)
- Include test steps that can be executed via Chrome DevTools
- Cover at least one route — every route must appear in at least one story

### Step 2.2 — Create GitHub Issues

Ensure labels exist:

```bash
for label in <CONFIG.github.labels>; do
  gh label create "$label" --description "E2E debug audit" --color "D93F0B" --repo <CONFIG.github.repo> 2>/dev/null || true
done
```

For each user story, create a GitHub issue in `CONFIG.github.repo`:

```bash
gh issue create --repo <CONFIG.github.repo> --title "E2E: US-XX — <story title>" --label "<labels>" --body "$(cat <<'EOF'
## User Story
**As a** <user type>, **I want to** <action>, **so that** <outcome>.

## Preconditions
- <list preconditions>

## Test Steps
1. Navigate to <URL>
2. <action>
...

## Expected Results
- [ ] <expected outcome 1>
- [ ] <expected outcome 2>

## Status
- [ ] Tested
- [ ] All checks passed
EOF
)"
```

Record each issue number in the state file.

### Step 2.3 — Update State

Update `current_phase` to 2 and record all user stories with their GitHub issue numbers.

---

