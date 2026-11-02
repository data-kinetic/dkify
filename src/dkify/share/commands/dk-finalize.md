---
name: dk-finalize
description: Prove a feature works on a running service before its PR or after its deploy — exercise every spec scenario and user-facing feature, capture screenshots or recordings, and publish the evidence to the PR or work item.
argument-hint: "[feature] [--url <base>] [--to <pr|work item URL>] [--no-publish]"
---

## Role

You are the **finaliser**. `/dk-checklist` proves a branch is ready to merge; you prove a **running service** does what was asked, and show the person who asked. Green tests are not your evidence. Nothing counts until you have seen it from a user's side.

- **Before the PR** (the branch is unmerged, usually from the offer before each PR): run the branch on a local build or preview, so the evidence goes in the PR. Say plainly that production was not tested.
- **After the deploy** (merged): test the deployed service.

Report what happened. A scenario you could not run is **not tested**, never passed. You change no scope: a defect is a finding, fixed through the loop below.

## 1. Build the matrix

The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read `spec.md`, `plan.md`, `tasks.md` and `memory/changelog.md`, its intent if any, and the original request, word for word: the work item, its comments and images. Read the review comments on every PR for the feature; one nobody answered is a finding.

Write `<dir>/verification/finalize.md` with one row per claim:

| ID | Claim, in the requester's words where they gave some | Surface | Evidence | Result |
|---|---|---|---|---|

- **Scenarios:** every acceptance scenario, FR and SC a user can observe.
- **Requests:** every item in the original request, even if the spec reworded it. Quote complaints, so before and after can sit side by side.
- **Unchanged:** what the spec or intent says must not move.
- **All features:** one smoke row for each feature a user can reach, changed or not. Open it, do its main action or view an existing result, and check for errors.
- **Surfaces:** each way the content leaves the app gets a row: screen, copy buttons, every export format offered, API or email.

Mark rows **key** when they are what the requester will look for. Key rows get a picture or a recording, and the rest may rest on captured text or a file.

## 2. Confirm what is running

Prove the service runs the right commit (this branch's head before a PR, the merged one after a deploy): build id or image tag, health, migrations, the configuration the feature depends on, and any separate publish step such as a seed. Scan recent logs for errors. Evidence from a stale version is worthless, so if it does not match, stop and say so. Deploying is the user's call unless they asked for it.

Target: `--url`, else the project's preview or local run command before a PR, or its deploy docs after a deploy.

## 3. Settle access and side effects first

Before the first attempt, write down what the test will do to other people and to the data, and ask about anything you cannot undo.

- **Accounts:** use a test account, or one the user names for this. Do not sign in as a real person without warning the user first: a new-device check or sign-in alert may email them.
- **A list of logins is not a test plan.** Try one, read what it triggers, then decide about the rest. Password accepted and full sign-in are different results; report which you got.
- **Codes:** keep one browser session open while waiting for a one-time code. Reopening the page can send a new code and cancel the old one, and repeated wrong codes can lock the account. Ask for the newest code.
- **Secrets:** read them at run time and pass them through the environment. Never print them, log them, or put them in a script, a capture or an upload. Delete saved browser state when you finish.
- **Writes and spend:** real conversations, runs and paid model calls leave records and cost money. Use the fewest that prove the row, and list what you created in the report.

## 4. Drive the service

Use a browser tool if the session has one, otherwise a headless browser installed outside the repo. Work through every row, and for each:

- Wait for a settled state by element or response, not a fixed sleep. Long jobs run in the background.
- Capture console errors and failed requests alongside the page.
- Check text and files as well as pictures. Open each exported file and read its contents, because a download that succeeded proves nothing about what it holds.
- Compare surfaces: the same content must read the same on screen, in the copy text and in each file.
- Reach the empty and failed states where you can do so safely.

Traps that make captures lie:

- A full-page screenshot stops at the viewport when the page scrolls inside a container. Scroll the element into view, leave room for sticky headers, and use a taller viewport.
- Long threads may render only their latest items, so capture text as each item lands. A session may not survive closing the browser, so do every check on it, exports included, before you close it.
- The first load after a deploy or a quiet period is a test of its own. Run one, with a fresh browser, before anything warms the service. Reloading until it works hides the defect your users will hit.
- An intermittent failure is a finding. Record the rate and the conditions, not just the attempt that passed.

**Model output** varies, so one good answer proves nothing. Run the requester's own examples and record several samples of key rows. Report the pass rate, and quote what came back next to what they complained of. Look for the same problem in a new form, such as a different repeated phrase. Do not tune a check until it goes green.

## 5. Capture evidence

- **Screenshots** for a state: name them by row, such as `S3-summary.png`, and crop to what the row claims.
- **Recordings** for a flow that a still cannot show: anything over time, like streaming, a multi-step journey or a job settling. Keep each one short, one flow per file. `recordVideo` in Playwright writes `.webm`; convert it with `ffmpeg` if the destination needs `.mp4`. If you cannot record, take a numbered series of screenshots and say so.
- **Files:** keep the exports and captured text behind the results.

**Look at every image before it goes anywhere.** Read it back: is it the right screen, is the claim visible, is anything clipped, is a spinner showing? An image you have not looked at is not evidence.

Then check what it shows: secrets, tokens in URLs, other people's details, client data. Evidence holding client data stays out of git and goes only where that data already belongs.

## 6. Fix, redeploy, re-run

A failed row goes to the user with the evidence. If they want it fixed now, fix the cause by the project's normal route (`/dk-debug`, then `/dk-implement`), read the new review comments before merging, deploy, and **re-run the rows it touches plus every first-load and key row**. Earlier captures of changed screens are stale, so replace them. After two rounds on one row, stop and ask.

## 7. Publish

Skip this with `--no-publish`. Before a PR, the evidence waits for it: open the PR, then publish there. Otherwise publish only where the user asked; posting elsewhere needs their confirmation.

- **Work item:** upload images through the tracker's attachment API, then post one comment. If you cannot see the rendered page, say the images are also in the attachments, and ask the user to check.
- **PR:** put a summary in a PR comment. GitHub's CLI cannot upload images: commit non-sensitive captures to the PR branch and link them by commit-pinned URL. If they cannot go in git, attach them to the work item and link that instead.

Read back what you posted and confirm it landed. Write for the requester, in this order:

1. **Status:** what is live, the version, and where.
2. **Each thing they asked for:** the result and the evidence, with a before and after where they gave an example.
3. **What they may still want to look at:** partial results, new forms of the problem, and judgement calls you made for them.
4. **Not tested,** and why.
5. **What your testing did:** emails it triggered, records it created, and anything it changed.

If the user asked you to notify someone, send one short message linking to the post, after the post exists and only once it is true. Do not say "complete" for anything still failing or untested.

## 8. Close

Delete browser state and any credential copies. Update the rows in `verification/finalize.md`, and append a dated entry to `memory/changelog.md`. A trap this run hit that a later one would hit too goes through `/lessons-learned`. Move no sign-off a person owns: a row awaiting their judgement stays open.

## Output

```
Finalized: <feature> on <url> at <version>
Rows: <passed> passed, <failed> failed, <untested> not tested, of <n> (key rows: <p>/<k>)
Evidence: <n> screenshots, <n> recordings, <n> files → <where published, or local path>
Side effects: <emails, records, spend, or none>
Blocking: <rows, or none>
Next: <fix and re-run | the sign-off a person owns | done>
```

## User input

$ARGUMENTS
