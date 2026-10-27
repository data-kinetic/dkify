---
id: "029"
title: "A machine upgrade never changes a repo that pins another dkify"
kind: "feature"
status: "ready"
owner: "Nick King"
created: "2026-10-25"
updated: "2026-10-25"
version: "1.0.0"
appetite: "one stage, two or three PRs"
issues: [901]
features: ["849-project-dkify-pins"]
---

# Intent: each repo runs the dkify it pins, and an upgrade says what it changes first

## Outcome

On a shared machine, upgrading dkify changes only the repos that follow the machine version. Hooks, `task verify`
and `sync` in a repo that pins another build keep running that build. Before an install, every repo owner can see
which files and which behaviours would change for them, and how to keep the old behaviour.

## Users and situation

When the owner upgrades dkify on a machine that holds several teams' repos, each repo's agent wants its local runs to
keep matching its CI pin until it upgrades on purpose, so a release never changes a repo by surprise.

## Current state (verified)

Checked on main at 3b659de0:

- `~/.dk/bin/dkify` (the hook shim every rendered hook calls) is one line: `exec <uv tool venv>/bin/python -m dkify "$@"`.
  Every repo runs the single machine install.
- `dkify setup --sync-all` (`scaffold.py`, around line 325) renders every registered project with the running
  build. It holds only 3.x projects (`registry.legacy`, #880).
- `doctor.ci_findings` (`doctor.py:91`) already reads a project's dkify pins (`.github/dkify.pin`, or a
  `dkify-tools.json` object naming `data-kinetic/dkify`). It only warns (`doctor.ci-pin-mismatch`).
- 2026-10-25: the 3.10.1 install put #881's `verify.undeclared = "new"` into dk-os's local sessions, while dk-os's CI
  pins 3dc362b7 and its tasks rely on the old sweep. The notices to peers were written by hand (A2A), and the first
  one missed the behaviour change.

## Workstreams

### W1. One project pin, read in one place (P1)

- **Do:** a single resolver for a project's dkify pin, in this order:
  - a new `[dkify] pin` key (sha or tag; documented in `config.defaults.toml`);
  - `.github/dkify.pin`;
  - a `dkify-tools.json` entry for `data-kinetic/dkify`.

  Doctor's pin check uses it.
- **Done when:** unit tests cover each source, their order, no pin, and a malformed pin (a loud error, never a guess).

### W2. Pinned builds side by side, and a shim that dispatches (P1)

- **Do:**
  - `dkify versions add|list|remove`: a pinned build lives under `<DKIFY_HOME>/versions/<sha>/`, installed once
    from the configured source (uv) and usable offline afterwards.
  - `sync` writes the resolved sha to a gitignored `.dk/runs/dkify.sha`.
  - The shim (POSIX sh) finds the project root, reads that one file, and execs the pinned build when it is present.
  - A pinned build that is missing makes hooks say so loudly (with the `dkify versions add` command) rather than
    silently run the machine build.
- **Don't:** add a Python start to the shim's no-pin path, or let a missing pin block anything but that repo.
- **Done when:**
  - A black-box test with two projects under one temp `DKIFY_HOME`, one pinned to a second build, shows hooks and
    `task verify` in the pinned project running the pinned build (its `--version`), and the other running the
    machine build.
  - Hook p95 stays under the 80 ms budget through the shim; `dkify --version` stays under 60 ms.

### W3. `sync-all` honours pins (P1)

- **Do:** a pinned project whose build is present is rendered by that build; one whose build is absent is held
  and listed (an event like `registry.legacy`). The machine build never renders a pinned project.
- **Done when:** the two-project test shows `setup --sync-all` writing nothing in the pinned project and naming it.

### W4. An upgrade plan, from a behaviour-change register (P2)

- **Do:**
  - `share/behaviour-changes.toml` holds one entry per consumer-facing default or contract change: key, old, new,
    first version, PR, and how to keep the old behaviour. #881's `verify.undeclared` is the first entry.
  - `dkify setup --sync-all --plan` (and `install.sh` before installing) prints, per registered project: its pin,
    the files a render would change, and every register entry between its version and the new one. It writes
    nothing.
  - The plan is also an event (`dk.upgrade-impact.v1`), so DK-OS or A2A can deliver it.
- **Done when:**
  - `--plan` on the two-project fixture lists the #881 entry for the project still on 3.10.0, and writes nothing
    anywhere.
  - A test fails when `config.defaults.toml` changes a default without a register entry.

## Constraints

- Python ≥ 3.12, stdlib only, plus PyYAML as today. Startup budgets as in AGENTS.md. Never touch the real `~/.dk` in
  tests (temp `DKIFY_HOME`).
- Children through `proc.run()`; writes through `scaffold.Transaction` or temp-then-`os.replace`.
- No version bump and no release; no change to `.github/`, existing gates or `.dk/config.toml`.
- Commits and PRs as dkify (the AGENTS.md author and trailer); PRs opened by the dkify account for owner approval.

## Out of scope

- Hosted or CI installs (CI already pins).
- Changing 3.x's legacy hold.
- Delivering upgrade notices over A2A (an event is enough here; #823 is post-launch).

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Whether `install.sh` refuses to install without `--yes` once a plan lists behaviour changes | Nick King | W4 |
| Merge each PR | Nick King | each stage |

## Verification

- The two-project black-box test (W2 and W3), the `--plan` test (W4), and the budget tests, all in CI.
- A dry `--plan` on this machine, posted to the owner before any real install.

## Open questions

1. Should a repo with no pin follow the machine build (today's behaviour) or default to the version it was last
   synced with? Default: follow the machine build. Pinning stays opt-in, so an unpinned repo upgrades as now.
