# Quickstart: checking 677-decision-files by hand

Do this in a scratch directory, never in a real project. Use this checkout's dkify (`uv run --project <checkout> dkify`; written `dk` below) and a throwaway `DKIFY_HOME`, so that `~/.dk` is never touched.

```bash
export DKIFY_HOME="$(mktemp -d)"; cd "$(mktemp -d)" && git init -q -b main
dk init --agents claude && git add -A && git commit -qm init
cat .gitattributes                         # the dkify block: .dk/memory/lessons.md merge=union
test ! -e .dk/memory/decisions.md && echo "no numbered file in a new project"

# Done-when 1: two branches, one decision each, a clean merge
git switch -qc a && dk decisions new "Context Mode on main" && git add -A && git commit -qm a
git switch -q main && git switch -qc b && dk decisions new "Slack ids once" && git add -A && git commit -qm b
git switch -q a && git merge --no-edit b && git status --porcelain     # exit 0, empty status
dk decisions list                                                       # both ids, unchanged

# Lessons: both appends kept
git switch -qc l1 && printf '\n## one (2026-10-18)\nx\n' >> .dk/memory/lessons.md && git commit -qam l1
git switch -q a && git switch -qc l2 && printf '\n## two (2026-10-18)\ny\n' >> .dk/memory/lessons.md && git commit -qam l2
git merge --no-edit l1 && grep -c '^## ' .dk/memory/lessons.md

# Done-when 2: an old number still resolves
cp <checkout>/.dk/memory/decisions.md .dk/memory/decisions.md
dk decisions show D014         # .dk/memory/decisions.md:<line>, then the entry
dk decisions show d14          # the same entry
dk decisions list; echo $?     # D001… then the files; 0
```

## Rendering dkify's own `.gitattributes`

Do this in the implementer's checkout. Claim the hooks directory, or sync installs the commit-msg hook into the shared `.git/hooks`. In zsh, these must be two separate lines:

```bash
hooks="$(git rev-parse --path-format=absolute --git-common-dir)/hooks"
GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0="$hooks" uv run dkify sync
```

Then commit only `.gitattributes`. `git status` must list nothing else that sync wrote; `tests/acceptance/test_dogfood.py` holds that.
