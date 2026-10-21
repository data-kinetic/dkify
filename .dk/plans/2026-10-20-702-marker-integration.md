# Narrow #702 to the surviving project-marker regression

Owner authorized clearing dkify merges. Source #702's lexer has since landed with newer quote/timing fixes, while main's doctor pin/budget behavior must be preserved. Its broader YAML workflow-discovery proposal remains historical follow-up evidence, not part of this narrowed fix.

1. Merge current main into #702 in this isolated worktree. Keep main's doctor/parser/OMP behavior and tests; retain only the uncommitted .dk/config.toml refusal in swarm and its end-to-end regression.
2. Prove the existing regression fails without the guard, then passes with it, preserving user work and creating no worktree/stash before refusal. Run the full non-timing gate and dkify check under an isolated DKIFY_HOME.
3. Push the verified descendant to the original PR head, rewrite its title/body to the actual remaining scope, require fresh CI and merge with a merge commit. Keep original broader source/history available through #702/#747. No dependency, version or budget changes.
