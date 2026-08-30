# `/dk.sweep` — the per-iteration report

## Output Format

After each loop iteration, report:

```
## Sweep Loop — Iteration N

### Issues Found
| # | Severity | Issue | Root Cause | Bug Report | Fix |
|---|----------|-------|------------|------------|-----|

### PRs Merged
| PR | Title |
|----|-------|

### Remaining Issues
| # | Issue | Reason Not Fixed |
|---|-------|------------------|

### Lessons Appended
| File | Summary |
|------|---------|

### Zero Drift Status
| Check | Result |
|-------|--------|
```

