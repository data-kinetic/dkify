# `/dk.debug` phase 4 — the fix loop

## Phase 4: Fix Loop

**Goal**: Resolve every open bug issue.

### Step 4.1 — Get Open Bugs

```bash
gh issue list --repo <CONFIG.github.repo> --label "<labels>" --state open --json number,title,body --limit 100
```

If zero open bugs, skip to Phase 5.

### Step 4.2 — Fix Each Bug

For each open bug, sequentially:

1. **Read** the issue body for reproduction steps
2. **Investigate** root cause — read source files, use Grep, use Agent tool for parallel investigation
3. **Implement** the fix — edit minimum files, follow existing patterns
4. **Re-test** the affected route via Chrome DevTools
5. **Close or update** the issue:
   - Fixed: `gh issue close <number> --repo <CONFIG.github.repo> --reason completed --comment "Fixed. Verified via Chrome DevTools."`
   - Partial: `gh issue comment <number> --repo <CONFIG.github.repo> --body "Partial fix. Remaining: <details>"`

### Step 4.3 — Regression Check

After fixing bugs, re-check affected routes for new issues. If found, create new bug issues and add to loop.

### Step 4.4 — Loop Until Clear

```
REPEAT:
  bugs = gh issue list --label "<labels>" --state open
  IF bugs is empty: BREAK → Phase 5
  ELSE: Step 4.2 with next bug
```

Rules:
- Never "won't fix" — every issue must be resolved
- Never remove a feature to fix a bug
- If genuinely blocked (third-party dependency), document in issue but do NOT close
- Use Agent tool for parallel investigation of unrelated bugs

### Step 4.5 — Update State

Update `.dk/debug-e2e-state.json` after each fix cycle.

---

