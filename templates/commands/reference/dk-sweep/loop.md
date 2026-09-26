# `/dk-sweep` — the loop, phase by phase

One iteration: consult history, gather evidence, triage, dispatch, merge, verify,
repeat or stop. Read this when running the loop.

## Loop Execution

### Phase 0: Consult History

1. Read `.dk/memory/lessons.md` — look for previously documented issues in the target scope
2. List recent entries in `.dk/bugs/` (last 30 days) — skip re-investigating recently fixed issues
3. If the user named a specific issue, check if it matches any past `.dk/bugs/<date>-*/report.md` — if so, read the fix and consider whether this is a regression

### Phase 1: Gather Evidence

1. **Sync main**:

   ```bash
   git checkout main && git fetch origin --prune && git reset --hard origin/main
   ```

2. **Load Grafana API key** by executing the command in `grafana.api_key_source` from config

3. **Query Loki for errors** across target services (from `targets.services`, over `targets.default_time_range_minutes`):
   - Build LogQL query using `filters.error_patterns` and `filters.exclude_patterns`
   - Deduplicate by first 80 chars, count occurrences
   - Report unique error patterns with sample lines

4. **Query Mimir for anomalies** (if `grafana.datasources.mimir_uid` is set):
   - Check alert states via `/api/prometheus/grafana/api/v1/rules`
   - Check for metric gaps (expected metrics missing)
   - Check for high error rates

5. **Read any user-provided context files** (e.g., gap analysis docs, issue reports)

### Phase 2: Triage & Documentation

1. **Classify each issue** by severity:
   - **Critical**: Service crashes, data loss, security — fix immediately
   - **High**: Broken functionality, misleading dashboards, stale data
   - **Medium**: Missing features, suboptimal UX, incomplete instrumentation
   - **Low**: Cosmetic, documentation, nice-to-have

2. **For each Critical or High issue**, create a bug report in `.dk/bugs/YYYY-MM-DD-<short-desc>/report.md` **before** dispatching a fix. Use `.dk/templates/bug-report-template.md` as the starting structure and fill in severity, symptoms, reproduction, root cause, and planned fix.

3. **Create TaskCreate tasks** for each actionable issue:
   - Subject: imperative description of what to fix
   - Description: root cause, affected files, fix approach, bug report path
   - Set dependencies between tasks (zero-drift task blocked by all fixes)

4. **Always create a final "Verify zero drift" task** blocked by all other tasks

5. **Skip issues that are**:
   - Pre-existing and out of scope (document in `.dk/bugs/` but don't fix)
   - Already tracked in GitHub issues
   - Require user decision before acting

### Phase 3: Dispatch Sub-Agents

1. **Group tasks** that can run in parallel (different files/services)

2. **Dispatch sub-agents** using the Agent tool with `isolation: "worktree"`:
   - Each agent receives a complete, self-contained prompt with:
     - Path to the `.dk/bugs/<date>-<desc>/report.md` for context
     - Exact file paths to read and modify
     - The fix approach (be specific — don't leave design decisions to the sub-agent)
     - Instructions to create a branch, commit, push, and open a PR
     - Instructions to append `fix.md` to the same `.dk/bugs/` directory on completion
   - Commit message format:

     ```
     fix(<scope>): <description>

     <optional body>

     <the trailer block .dk/memory/attribution.md requires, if it requires one>
     ```

     Sub-agents MUST follow `.dk/memory/attribution.md` for the commit author and trailer. It
     names both, or, when the project sets `attribution: none`, defers to this repository's
     own authorship policy.

   - Sub-agents must run all `validation.scripts` from config before committing
   - Sub-agents must NOT merge PRs — only create them

3. **Parallelism limit**: `execution.max_parallel_agents` from config (default 5)

### Phase 4: Merge & Sync

1. **Check CI status** for each PR:

   ```bash
   gh pr checks <PR_NUMBER> | grep fail
   ```

2. **If CI fails**: read failure logs and determine fault:
   - Sub-agent's fault → fix in the orchestrator (small edit + push to same branch)
   - Pre-existing → note and merge if the fix itself is correct

3. **Squash merge each PR** sequentially (respect `execution.auto_merge` in config — if false, wait for user approval):

   ```bash
   gh pr merge <PR_NUMBER> --squash --subject "<title> (#<PR_NUMBER>)"
   ```

4. **Mark tasks as completed** after successful merge

5. **Run sync scripts** from `validation.sync_scripts` in config (e.g., Grafana dashboard/alert sync)

### Phase 5: Zero Drift Verification

1. **Sync main**:

   ```bash
   git checkout main && git fetch origin --prune && git reset --hard origin/main
   ```

2. **Clean up**:
   - Remove worktrees: `git worktree remove <path> --force`
   - Delete merged local branches

3. **Verify**:
   - `git branch` — only `main`
   - `git worktree list` — only repo root
   - `git status --short` — only expected untracked files
   - Run all `validation.scripts` from config — 0 errors
   - `gh pr list --state open` — 0 open PRs from this sweep
   - Alert health check via Grafana API — all alerts healthy

4. **Persist iteration state** to `.dk/debug-sweep-state.json` (gitignored):

   ```json
   {
     "iteration": N,
     "timestamp": "<ISO-8601>",
     "issues_found": [...],
     "prs_merged": [...],
     "bugs_documented": [...],
     "status": "clean" | "in_progress" | "stuck"
   }
   ```

### Phase 6: Repeat or Complete

1. **Re-run Phase 1** to check if fixes introduced new issues
2. **If new issues found**: create new tasks and dispatch agents (go to Phase 2)
3. **If no new issues**:
   - Report "Clean — no actionable issues found"
   - If any non-obvious patterns were discovered, append an entry to `.dk/memory/lessons.md` via the `lessons-learned` skill
   - Complete
4. **Maximum iterations**: `execution.max_iterations` from config (default 3). If issues persist, report remaining issues and ask user for guidance.

