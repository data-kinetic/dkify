---
id: "030"
title: "Offer evidence from a running service before each PR"
kind: "feature"
status: "ready"
owner: "Nick King"
created: "2026-11-02"
updated: "2026-11-02"
version: "1.0.0"
appetite: "one PR"
issues: []
features: []
---

## Outcome

A developer is asked, before each PR, whether to prove the feature on a running service. If they say yes, `/dk-finalize` exercises the spec's scenarios and every user-facing feature, and puts screenshots or recordings in the PR or work item.

## Why

The loop came from a real delivery: tests were green and the merge was clean, yet live testing found a blank first-load login page, a summary paragraph restating its bullets, and sign-in tests that emailed clients. None of that is visible to a gate.

## Done when

- `/dk-finalize` works before a PR and after a deploy.
- `gh pr create` on a feature branch waits for the developer's answer, and each new PR asks again.
- `[finalize] offer = "off"` turns the question off, and branches with no feature are not asked.
