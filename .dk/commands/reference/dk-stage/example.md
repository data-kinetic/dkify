# `/dk-stage` — a worked flow

One feature from `init` to `close`, including a deferral. Read this when the sequence rather than any single mode is the unclear part.


```
$ /dk-tasks
# ... generates tasks.md with many tasks across multiple phases ...

$ /dk-stage init
# writes stage-status.md with N stages
# Next action: run /dk-stage exec (Stage 1 — Foundational)

$ /dk-stage exec
# prints: Run /dk-implement T001-T017

$ /dk-implement
# reads stage-status.md, executes T001-T017, updates ⏳→✅
# prints: Next: run /dk-stage close

$ /dk-stage close
# asks for exit-gate confirmation
# runs: dkify feature evidence 005-demo --stage 1 --pr 42   (exit 0 → **Closed by**: line)
# asks for cumulative prod rows + new D-entries, marks Stage 1 ✅
# advances to Stage 2
# Next action: run /dk-stage exec (Stage 2 — Auth + platform-api)

$ /dk-stage defer T043 "operator-sign-off: token blast-radius per D012"
# moves T043 to deferred, writes verification/T043.md stub

$ /dk-stage exec --parallel
# prints: Run /dk-swarm

$ /dk-swarm
# reads stage-status.md, scopes wave computation to Stage 2's range
# Wave 1 direct, Wave 2 parallel workers, merges back
# prints: Next: run /dk-stage close

$ /dk-stage close
# runs: dkify feature evidence 005-demo --stage 2 --pr 51
# exit 2: "CI still running for <sha> — record it once it ends" → refuses; Stage 2 stays ⏳
# (/dk-stage close --no-evidence would write ✅; `dkify feature verify` reports it claimed)
```

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

