---
name: dk-land
description: Land a feature in one step — its leftovers become phase-labelled GitHub issues, then its PR is pushed, enqueued and watched until it merges on green, with a fix loop bounded at three rounds.
argument-hint: "[feature] [--dry-run]"
---

## Role

You run the **last step of a feature**. dkify reads, files, pushes and waits (`dkify land issues`, `dkify land pr`); you hold the gate before it, fix what CI refuses, and report. You never approve a review, loosen a ruleset or gate, re-run a red job, force-push, or push while a wait is in progress.

## Entry gate

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read `checklists/pre-merge.md`: every item is ticked with its evidence or marked `N/A` with a reason, **except** items that cite "CI replay" (the landing ticks those). An unticked item that is not a CI-replay item: stop and name it; `/dk-checklist` is the way back.
2. `gh auth status` succeeds and `origin` is on GitHub; both verbs check and stop otherwise, naming which.
3. `git status` shows nothing but the feature's own records; nothing of someone else's goes into the landing.

## Steps

1. **Leftovers become issues.** First the plan: `dkify --json land issues --feature <f> --dry-run` prints every title, label and body and names the rows another intent owns. Then `dkify --json land issues --feature <f>`: one issue per leftover row (unticked or deferred pre-merge items, the feature's rows of `common/pre-production-checklist.md`, its open errata rows), idempotent by the `dk-land:<feature>:<row>` marker; each row gains its issue link. Commit the linked files with the feature's records: `docs(<feature>): leftovers tracked as issues`. With `--dry-run` in the input, stop after the plan.
2. **Land.** On the person's word — they invoked this command, or answered yes — run `dkify --json land pr --feature <f> --yes`. It refuses a push when `.github/workflows/` changed and the token lacks `workflow`; pushes once; opens the PR or marks the draft ready; enqueues with the repository's merge method; waits by **reading** the PR and its runs; and on merge ticks the CI-replay items and writes the landing to `memory/context.md`. Read its result, never an exit code alone: `state: merged` with `run` (the replay on the head), `merge_sha` and `queue_run`.
3. **The fix loop** — `land pr` stopped with `red:`. Read the log it names (`.dk/runs/land/<feature>-<run>.log`), find the cause with `/dk-debug`'s method, fix it, run the gates locally (`dkify --json gates list` names them; no task is open, so `task verify` is not involved), commit, and run `dkify --json land pr --feature <f> --yes` again: it pushes once and counts the attempt. At most **three** rounds; the verb refuses the fourth with `hand over`. Then stop and hand over: the PR, the logs, what you tried.
4. **Other stops.** `not proven` (the run on the head is cancelled, still running, or the newest run is on another sha): push nothing; run `land pr` again to resume the wait. `review required`: a person approves; say so and stop. `workflow` scope: follow the message. Exit 4 (timeout): run it again; `memory/land.json` is the checkpoint and resumes the wait.
5. **After the merge.** The ticked checklist and the context line are edits on the branch made after its PR merged: commit them (`docs(<feature>): landed as <sha>`) and land them with a docs PR or the next feature, and say so in the report. Staged features: `/dk-stage close` next, with the merge sha as evidence.

## Rules

- Never push during a wait: a push supersedes the run being watched (L-20261104-watch-exit-is-not-the-verdict). `land pr` refuses it; so do you.
- Never tick CI evidence from an exit code. The verb reads `gh pr view` and `gh run list` on the branch's head and says `run <id> on <sha>`; quote that.
- Never approve, bypass, force-push, loosen a ruleset, or re-run a failed job to get past it. A red queue run is handed over with its id.
- Rows another intent or feature owns are not filed; the report names the owner.

## Output

```
Landed: <feature> — PR #<n> merged as <sha>   replay run <id> on <head>   merge-group run <id>
Issues: <c> created, <u> updated, <e> existing, <o> owned elsewhere
Checklist: <t> CI-replay item(s) ticked; memory/context.md records the landing
Fix loop: <k> of 3 rounds   Stopped: <reason, or none>
Next: commit the post-merge records · /dk-stage close (a staged feature) · the next intent
```

## User input

$ARGUMENTS
