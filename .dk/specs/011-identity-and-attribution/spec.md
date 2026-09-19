# Feature: Identity and Attribution

Make `attribution.md` true: one source for who commits, enforced rather than
requested, visible to every agent.

**Implementation home:** dkify
**Date:** 2026-09-19

---

## Summary

`.dk/memory/attribution.md` declares itself the canonical, immediately-effective
rule for commit authorship that "every agent honors." It is parsed by nothing,
surfaced to one agent out of seven, and the identity it documents is hardcoded
in 17 places across 8 modules using 3 different git mechanisms. Its banned-phrase
list forbids exactly the trailer the Claude Code harness appends by default, and
no agent but opencode can see the ban.

This feature makes the file load-bearing, collapses the literals to one resolver,
surfaces the rule to every agent, and enforces the ban. It changes no
credentials and never touches the user's global git config.

---

## User Scenarios & Testing

### US-1: Editing the rule changes the behaviour (P1)

```gherkin
Given .dk/memory/attribution.md names author "Acme Bot <bot@acme.test>"
When dkify implement commits a completed task
Then the commit author is "Acme Bot <bot@acme.test>"
And no regeneration or upgrade step was required

Given .dk/memory/attribution.md is absent or malformed
When dkify commits
Then the packaged default identity is used
And doctor reports the file as unreadable, naming the parse error
```

### US-2: Every agent knows the rule (P1)

```gherkin
Given a project configured for claude, goose, cursor and codex
When the context files are generated
Then each agent's context names .dk/memory/attribution.md as the authorship rule
And an agent that reads only CLAUDE.md still learns it
```

### US-3: A banned trailer cannot survive (P1)

```gherkin
Given an agent produces a commit message containing "Co-Authored-By: Claude …"
When dkify finalizes that commit
Then the banned trailer is removed
And a warning names the phrase and the rule file
And the configured trailer is present exactly once

Given a PR body containing "🤖 Generated with <tool>"
When dkify creates the PR
Then the same rule applies
```

### US-4: "Logged in" and "can push" are asked separately (P2)

```gherkin
When I run `dkify doctor`
Then it reports whether gh is authenticated for the host
And whether git can reach origin with the configured credential helper
And flags the case where gh is authenticated but git cannot reach origin
And names `gh auth setup-git` as the remedy for that specific case
```

---

## Requirements

- **FR-201** `dkify.attribution` exposes `identity(project_root) -> str` and
  `trailer(project_root) -> str`, parsed from `.dk/memory/attribution.md`, with
  a packaged default that reproduces today's behaviour exactly.
- **FR-202** All 17 literals are replaced by calls to FR-201. `pipeline/swarm.py:126`
  stops repeating `pipeline/implement.py:36`'s string.
- **FR-203** One mechanism by default (`--author=`). `GIT_AUTHOR_*` env and
  `git config user.*` writes remain only where a detached checkout needs a
  committer identity (`execution/worker.py:96-97`, `local_worker.py:160-161`),
  and read FR-201.
- **FR-204** Every agent adapter surfaces the rule, and the generated context
  block names it. Not just `agents/opencode.py:96`.
- **FR-205** Banned phrases are enforced at commit and PR-body construction:
  stripped, with a warning naming the phrase and the rule file.
- **FR-206** The user's global git config is never written.
- **FR-207** `dkify doctor` asks, and reports separately: is `gh`
  authenticated; can git reach `origin`; do they agree. The
  authenticated-but-unreachable case names `gh auth setup-git`.
- **FR-208** Malformed `attribution.md` is a doctor finding with the parse
  error, never a silent fallback.

### Non-goals

- **NG-201** Reading, writing, relocating or rotating any credential.
- **NG-202** Modifying the user's global git identity.
- **NG-203** Choosing the attribution text. The default stays as shipped.
- **NG-204** Changing how any agent harness attributes work outside dkify.

---

## Success criteria

- Editing `attribution.md` changes the next commit, with no regeneration.
- `grep -rn "Dkify by Data Kinetic" src/dkify --include='*.py'` outside the
  packaged default returns nothing.
- A `Co-Authored-By: Claude` line cannot reach a dkify-produced commit.
- An agent reading only `CLAUDE.md` learns the authorship rule.
- `dkify doctor` distinguishes "gh logged in" from "git can push".
