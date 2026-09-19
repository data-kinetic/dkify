# Context — 011-identity-and-attribution

**Opened:** 2026-09-19
**Repo:** dkify
**Sibling:** [009-config-state-authority](../../009-config-state-authority/) —
this is the same defect class (config that documents a capability nothing reads)
applied to commit identity.

## Why this exists

Three identities are in play on a dkify project, and none of them knows about
the others.

| Layer | Identity | Where it is configured |
|---|---|---|
| Human commits | `Nick King <Nick@datakinetic.com>` | global `~/.gitconfig` |
| dkify agent commits | `Dkify by Data Kinetic <dkify@datakinetic.com>` | hardcoded in 8 modules |
| GitHub API / push | `no-hype-ai` | `gh` keyring + macOS keychain |
| Claude Code commits | `Co-Authored-By: Claude <noreply@anthropic.com>` | the Claude Code harness |

The fourth is **explicitly banned** by the third's own rule file, and the rule
file is invisible to the agent that needs it.

## Verified evidence (2026-09-19, dkify `main` @ `697bf60`)

### `.dk/memory/attribution.md` is inert

The file opens with:

> "Canonical rule for commit and PR authorship on this project. Every agent
> honors it. **Edit freely — changes take effect immediately; no regeneration
> needed.**"

Both sentences are false.

- **"Every agent honors it."** `attribution.md` is surfaced to exactly one
  agent: `agents/opencode.py:96` lists it in `opencode.json`'s `instructions`.
  Counting `attribution` mentions per adapter: claude 0, goose 0, cursor 0,
  codex 0, gemini 0, qwen 0, **opencode 1**.
- **"Changes take effect immediately."** Nothing parses the file. The identity
  it documents is hardcoded in Python in **17 places** across 8 modules, and the
  banned-phrase list is enforced nowhere at all.

### The identity is hardcoded 17 times, three different ways

```
pipeline/implement.py:36        COMMIT_AUTHOR = "Dkify by Data Kinetic <…>"
pipeline/implement.py:778,836   "Co-Authored-By: Dkify <…>"
pipeline/auto.py:217,234        _ARTIFACT_COMMIT_AUTHOR + trailer
pipeline/swarm.py:126           inline literal (not the constant)
mesh/backends/git.py:28         AUTHOR = "…"
mesh/backends/local.py:52       TRAILER = "…"
execution/worker.py:96,97       git config user.name / user.email
execution/worker.py:167,172     trailer + --author=
local_worker.py:160,161         git config user.name / user.email
project_cli.py:78,79,85         GIT_AUTHOR_* / GIT_COMMITTER_* env + trailer
```

Three mechanisms for one fact: `--author=` on the commit, `GIT_AUTHOR_*` and
`GIT_COMMITTER_*` in the environment, and `git config user.*` written into a
checkout. `pipeline/swarm.py:126` does not even use `pipeline/implement.py:36`'s
constant — it repeats the string.

### The Claude Code collision is real and active

`attribution.md` "Banned phrases" forbids, verbatim:

- `Co-Authored-By: Claude ...`
- `🤖 Generated with <any tool>`

Those are exactly the two lines the Claude Code harness instructs an agent to
append to commits and PR bodies. Claude Code's own guidance defers to a project
rule ("the user's own instructions about these lines, such as a CLAUDE.md or
memory rule, take precedence") — but **only if the agent can see it**, and the
generated block in `CLAUDE.md` / `AGENTS.md` / `.goosehints` / `.cursor/rules/dk.mdc`
never mentions `attribution.md`. Grepping a live project's `CLAUDE.md` and
`AGENTS.md` for "attribution", "co-authored" or "commit" returns nothing.

So on any dkify project using Claude Code, goose, cursor, codex, gemini or qwen,
the default behaviour is to emit a banned trailer, and the rule that bans it is
unreachable.

### The credential layer had two stores, both stale

Observed before re-auth on 2026-09-19:

- `gh` held an OAuth token in its keyring — present but revoked (`gh api user`
  -> 401).
- macOS keychain held a **separate** `github.com` internet-password entry for
  account `no-hype-ai`, which is what `git` actually used via the system-level
  `credential.helper=osxkeychain` from
  `/Library/Developer/CommandLineTools/usr/share/git-core/gitconfig`.
- No `credential.https://github.com.helper` was configured, so `gh auth
  setup-git` had never been run and gh's token was **not** reachable by git.

Re-authenticating `gh` restored both, so the two stores are being refreshed
together on this machine now. The structural point stands: two independent
credential stores for one account, and a `gh auth status` that says "logged in"
tells you nothing about whether `git push` will work.

## Constraints

- The identity must remain **distinct from the human's**, which is the stated
  rationale in `attribution.md`: bot commits should be visually separable in
  `git log` and GitHub's author filter, "while leaving the user's global git
  config untouched." Any fix preserves that.
- Secrets never under `.dk/`. This spec touches identity, never credentials.
- No new runtime dependency.

## Observed 2026-09-19: squash merge defeats the author identity

While merging PR #166 (the spec kits themselves), the rule was followed to the
letter: the commit was made with
`--author="Dkify by Data Kinetic <dkify@datakinetic.com>"` and carried the
prescribed trailer. After `gh pr merge --squash`:

```
author:    Nick King <nick@datakinetic.com>
committer: GitHub <noreply@github.com>
```

The trailer survived. **The author did not** — GitHub's squash merge attributes
the resulting commit to the merging account, discarding the `--author` of every
squashed commit.

This matters because the author identity is the half `attribution.md` argues
for by name:

> "This keeps bot commits visually distinct from human commits in `git log` and
> in GitHub's author filter, while leaving the user's global git config
> untouched."

On any squash-merge workflow, that benefit does not exist. The `Co-Authored-By`
trailer is the only part that reaches `main`, which inverts the file's own
emphasis — it treats the author as the primary mechanism and the trailer as
supporting detail.

**Consequence for this spec:** FR-205 (enforce the trailer) is load-bearing and
FR-202 (one identity resolver) is mostly about `git log` on feature branches and
on non-squash workflows. Neither changes, but the rationale in `attribution.md`
should be corrected so a reader does not expect author-based filtering to work
on a squash-merged repo. Add a task.
