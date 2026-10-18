# Quickstart: check 678 by hand

This uses a scratch repository with a bare `origin`, `DKIFY_HOME` pointing at a temporary directory, and this checkout's dkify (`uv run --project <worktree> dkify`). Never use `~/.dk`.

```sh
export DKIFY_HOME="$(mktemp -d)/home"; dk() { uv run --project /path/to/worktree dkify "$@"; }
git init -q --bare origin.git && git clone -q origin.git w && cd w
dk setup && dk init --agents claude && git add -A && git commit -qm init && git push -q origin HEAD:main
git remote set-head origin main
# replace the [gates] table in .dk/config.toml with a gate that fails only when both sides'
# changes are present (the #708 semantic conflict):
#   [gates]
#   preset = "none"
#   [[gates.extra]]
#   name = "both"
#   run = "sh -c '! { test -f from_main.txt && test -f from_feature.txt; }'"
git commit -qam gates && git push -q origin HEAD:main
dk feature new demo                      # 001-demo, on its own branch
# write .dk/specs/001-demo/tasks.md with T001 declaring from_feature.txt, commit it
dk task begin T001 && touch from_feature.txt && dk task verify T001   # green: a full-gate attempt
dk tasks                                  # no NOT VERIFIED
git switch -q main && touch from_main.txt && git add -A && git commit -qm main && git push -q origin main
git switch -q 001-demo && git fetch -q && git merge -q --no-edit origin/main
dk tasks                                  # NOT VERIFIED: HEAD took in origin/main at <12> (a merge or a rebase) …
dk gates run; echo "exit $?"              # exit 1; gates: fail; recorded as the full-gates run on <12>
dk tasks                                  # NOT VERIFIED: gate both failed on <12> (both: exit 1); fix it, commit, …
git rm -q from_feature.txt && git commit -qm "fix the conflict"
dk gates run && dk tasks                  # pass, recorded; no NOT VERIFIED
```

`dk --json tasks | tail -1` shows the same line under `merged_head`. `dk dashboard` writes it to the Pipeline panel, and `dk report log --md` puts it in the PR digest.
