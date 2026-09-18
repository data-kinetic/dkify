# `/dk-debug` phase 5 — verification and cleanup

## Phase 5: Verification

**Goal**: Confirm all user stories pass with zero issues remaining.

### Step 5.1 — Full Re-test

Re-run ALL user stories from Phase 3:

1. Execute all test steps per story
2. Screenshot + console + network at each step
3. If ANY new issues found → create bug issues → loop back to Phase 4

### Step 5.2 — Final Audit

```bash
# Zero open bugs
gh issue list --repo <CONFIG.github.repo> --label "<labels>" --state open --json number,title

# Total found and fixed
gh issue list --repo <CONFIG.github.repo> --label "<labels>" --state closed --json number | jq length

# All story issues
gh issue list --repo <CONFIG.github.repo> --label "dk-debug" --state all --json number,title,state
```

### Step 5.3 — Close Story Issues

```bash
gh issue close <number> --repo <CONFIG.github.repo> --reason completed --comment "All test steps passed in final verification."
```

### Step 5.4 — Summary Report

```
============================================
  E2E DEBUG AUDIT — FINAL REPORT
============================================

Project:     <CONFIG.project>
Environment: <selected env>
Started:     <timestamp>
Completed:   <timestamp>

SERVICES:
  <service>: <health status> (<url>)
  ...

USER STORIES:
  US-01: <title>    PASS
  US-02: <title>    PASS
  ...

ISSUES:
  Total found:    XX
  Total fixed:    XX
  Still open:     0

ROUTES TESTED:
  Pages:     X/X covered
  API:       X/X covered
  Webhooks:  X/X covered
  Cron:      X/X covered

ALL CLEAR — Zero open issues remaining.
============================================
```

### Step 5.5 — Cleanup State

```bash
rm -f .dk/debug-e2e-state.json
```

---

