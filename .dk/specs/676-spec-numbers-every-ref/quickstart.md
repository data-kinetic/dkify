# Quickstart: check 676 by hand

These steps reproduce research R1 in a throwaway directory, so a reviewer can see the defect on v3.8.1 and the fix on this branch. They never touch `~/.dk` or a real repository. Run them in bash. In zsh, put the binary path in a variable and call it as `"$DK"`, never `$DK` with flags embedded.

```bash
S=$(mktemp -d); cd "$S"
export DKIFY_HOME="$S/dkhome" GIT_CONFIG_GLOBAL="$S/gitconfig" GIT_CONFIG_NOSYSTEM=1 DKIFY_NO_EVENTS=1
printf '[user]\n\tname = T\n\temail = t@t\n[init]\n\tdefaultBranch = main\n' > gitconfig
DK=<checkout>/.venv/bin/dkify          # this branch's checkout (or a v3.8.1 one, to see the defect)

git init -q --bare origin.git
git clone -q origin.git seed && (cd seed && mkdir -p .dk/specs/001-base && echo x > .dk/specs/001-base/spec.md \
  && printf 'agents = []\n' > .dk/config.toml && git add -A && git commit -qm init && git push -q origin main)
git clone -q origin.git b && (cd b && git switch -qc topic/x && mkdir -p .dk/specs/007-x && echo x > .dk/specs/007-x/spec.md \
  && git add -A && git commit -qm x && git push -q origin topic/x)
git clone -q origin.git a && (cd a && git fetch -q origin)
```

1. **US1, Done-when 1**: `cd a && "$DK" --json feature new --no-branch mine`. Expected: `008-mine`. v3.8.1 prints `002-mine`. Then `rm -rf .dk/specs/008-mine .dk/runs`.
2. **US2, Done-when 2**: in `b`, `git switch -qc topic/y main`, add `.dk/specs/009-y/spec.md`, commit and push. Back in `a`, without fetching, run the same command again. Expected: one warning naming `topic/y` and `fetch to check it`, still `008-…`, exit 0. v3.8.1 prints no warning.
3. **Control**: `git fetch -q origin`, then run it again. Expected: no warning, `010-…`.
4. **US1, local branch**: in `a`, commit `.dk/specs/011-z/` on a new local branch `local/z`, switch back to `main`, and run it again. Expected: `012-…`.
5. **US3**: `git worktree add -b fix/w ../a-wt main && mkdir -p ../a-wt/.dk/specs/020-w/memory`, then run it again from `a`. Expected: `021-…`.
6. **Cost**: in dkify's own clone, time `uv run python -c 'from pathlib import Path; from dkify import features; print(max(features.taken_numbers(Path("."))))'`. Expected: at most about 200 ms more than `git ls-remote --heads origin` alone (research R2: 50 ms).
