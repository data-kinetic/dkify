# Implementation plan: Per-project dkify pins

**Feature**: `849-project-dkify-pins`   **Spec**: `spec.md`   **Date**: 2026-10-25

## Summary

A repo declares its dkify build (`[dkify] pin`), or dkify reads the CI pin files it already recognises. A new
`pins` module resolves the pin.
- **Dispatch:** `cli._run` checks the pin first and `execv`s a kept build when the repo pins one other than the
  running build, so hooks and every command run the pinned build.
- **Kept builds:** `dkify versions add|list|remove` keeps builds under `<DKIFY_HOME>/versions/<sha>/`, built through
  the trusted-source pipeline the reviewed upgrade already uses.
- **Sync:** `setup --sync-all` holds pinned repos instead of rendering them.
- **Install:** `install.sh` over an existing install first shows each repo's pin status and inherited setting
  changes. It applies through `dkify upgrade` when it can, and otherwise prints a read-only plan from the candidate.
- **Doctor:** reports the pin state.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12 (runs on 3.14), POSIX sh for `install.sh` |
| Primary dependencies | stdlib; `uv` (already required by `install.sh` and the reviewed upgrade) |
| Storage | `<DKIFY_HOME>/versions/<sha>/` (tools, receipt.json); no project-side cache |
| Testing | pytest: `tests/unit/` and black-box `tests/acceptance/` with a temp `DKIFY_HOME`; timing tests (`-m timing`) |
| Target platform | macOS and Linux developer machines (CI already pins) |
| Performance goals | SC-004: `--version` < 60 ms, hooks < 80 ms; a pinned repo pays one extra exec (R1) |
| Constraints | AGENTS.md conventions; core line budget 20,000 (18,397 used); `proc.run` for children; atomic writes |

All unknowns are resolved in `research.md` (R1–R4).

## Principles check

- **1. Plan before code:** three PR-sized stages (see Rollout), one task per commit.
- **2. Verify before done:** each FR is proven by a test that fails first. Full and timing gates run per task.
- **3. Portable and agent-native:** stdlib only. The dispatch keeps the startup budgets. No agent runtime is added.
- **4. Predictable scaffolding:** sync-all writes nothing in a pinned repo (FR-006). Kept builds are written to
  temp then renamed. User-owned files are untouched.
- **5. Consumer contracts:**
  - A new config key (`[dkify] pin`, with its explanatory comment).
  - New commands (`versions`) and flags (`setup --sync-all --plan`), each with `--help` text.
  - A new event (`registry.pinned`). Doctor's `ci-pin-mismatch` finding changes for pinned repos.
  - CHANGELOG and UPGRADING are updated, and nothing is renamed.
- **6. Optional integrations:** no pin means exactly today's behaviour. The install consent gate applies only over an
  existing install.
- **Non-negotiables:** the trust and authority rules are unchanged. Kept builds use the reviewed upgrade's trusted
  sources, and consent stays with the person.

## Project structure

```
src/dkify/pins.py                       NEW  resolve(project) -> Pin|None (source order, validation); kept(sha) -> Path|None;
                                             dispatch(argv) -> never returns when it execs a kept build
src/dkify/versions.py                   NEW  `dkify versions add|list|remove` (register(sub)); builds via upgrade + upgrade_bootstrap helpers
src/dkify/cli.py                        CHG  _run: pins.dispatch(argv) before the --version fast path; COMMAND_MODULES += versions;
                                             setup's parser (cli.py:201) gains --plan and --previous
src/dkify/scaffold.py                   CHG  sync_registered: hold pinned repos (registry.pinned event); `--plan` read-only listing
src/dkify/doctor.py                     CHG  ci_findings: pin-aware findings (doctor.pin-missing, doctor.pin-active, doctor.pin-conflict)
src/dkify/share/config.defaults.toml    CHG  [dkify] pin = "" with its explanatory comment
install.sh                              CHG  existing install: warn with the impact, then apply via `dkify upgrade` or fall back
CHANGELOG.md, UPGRADING.md              CHG  user-visible behaviour
tests/unit/test_pins.py                 NEW  FR-001, FR-002, edge cases (conflict, malformed, branch rejected, worktree)
tests/acceptance/test_pinned_dispatch.py NEW FR-004, FR-005, SC-001, SC-005 (two projects, one temp DKIFY_HOME, a fake kept build)
tests/acceptance/test_sync_all_pins.py  NEW  FR-006, SC-002
tests/acceptance/test_versions_cli.py   NEW  FR-003 (add from a local trusted fixture is not possible: list/remove plus add's refusal paths)
tests/acceptance/test_install_impact.py NEW  FR-007..FR-010, SC-003 (install.sh with a stub dkify and a candidate checkout)
tests/acceptance/test_doctor.py         CHG  FR-011
tests/acceptance/test_hooks.py          CHG  SC-004 timing case for a pinned repo (marked timing)
```

## Design

### Components

- **pins** resolves a repo's pin, in this order:
  - `.dk/config.toml` `[dkify] pin`, read with `tomllib` directly. The full `config.load` layering is not needed and
    costs startup.
  - `.github/dkify.pin`.
  - a `dkify-tools.json` object naming `data-kinetic/dkify`.

  Doctor's existing reader moves here. Each source returns a `Pin(value, source)`:
  - A tag is resolved to a commit through `versions/<sha>/receipt.json` (by tag) offline. A tag with no kept build
    is "absent".
  - A pin equal to `build_sha()` is satisfied by the machine install.
  - A worktree resolves from its own checkout, which carries the committed `.dk/config.toml` and `.github/`.
- **dispatch** (in `pins`):
  - It skips when `DKIFY_PIN_EXEC` is set, when `argv[0]` is `versions`, `setup`, `upgrade` or `doctor`, or when no
    project or pin is found.
  - Pin equal to this build: it returns.
  - Kept build present: it `execv`s its Python with `-m dkify` and argv, `DKIFY_PIN_EXEC=1` set.
  - Kept build absent: it writes one line to stderr (pin, source and `dkify versions add <pin>`) and exits 2. A hook
    therefore blocks loudly (FR-005), and nothing falls back to the machine build.
- **versions**:
  - **add** runs `upgrade.resolve_target` → `upgrade.stage_target` (cache `<DKIFY_HOME>/versions/.staging`), then
    the build steps of `upgrade_bootstrap.prepare_candidate`. These are factored into a shared function that
    takes the target and a destination; it does not copy them. The result goes to `versions/<sha>/tools`, with a
    probe (`python -m dkify --version` reports the sha), then `receipt.json` is written and the directory is renamed
    into place.
  - **list** shows the kept builds, with the registered repos that pin each.
  - **remove** refuses a build a registered repo pins, unless `--force` is given.
- **sync_registered** computes the pin per live project. A pin other than `build_sha()` goes into a held-pinned list,
  emitted as `registry.pinned` with each root, pin, source and presence. `--plan` runs the same classification, plus
  each unpinned project's `config.review(project, previous)` inherited changes, and writes nothing.
- **install.sh**, on an existing install:
  - With a trusted ref, it runs `dkify upgrade --plan` and summarises the plan.
  - Without that, it runs the candidate's `setup --sync-all --plan --previous <json>`, where the json comes from the
    installed build's `dkify --json config` per project.
  - Any inherited change is printed as a warning first; it then applies through
    `dkify upgrade --apply` (trusted) or today's path (fallback).

### Data model

- **Pin**: value (40-hex commit, or tag `vX.Y.Z`), source (config, dkify.pin, dkify-tools.json), resolved commit or
  none.
- **Kept build**: directory `versions/<sha>/` with `tools/` (uv tool dir) and `receipt.json`. The receipt holds
  commit, version, tag (if added by tag), python path, repository and added_at. A directory without a receipt is
  ignored and cleaned up by the next `add`.
- **Impact row**: root, pin status (unpinned, pinned-present, pinned-absent, held-legacy), and inherited changes as
  key, old, new and keep (R4).

### Interfaces

- `dkify versions add <sha|tag>` / `list` / `remove <sha> [--force]`, all with `--json`. Exit codes: 0 ok, 1 build
  failed, 2 usage or untrusted ref.
- `dkify setup --sync-all --plan [--previous FILE]` writes nothing; exit 0, or 1 when any inherited change or absent
  pin exists. It emits a `dk.upgrade-impact.v1` result.
- Event `registry.pinned` with `{pinned: [{root, pin, source, present}]}`.
- Config key `[dkify] pin`, documented in `config.defaults.toml`.
- Environment: `DKIFY_PIN_EXEC` (internal).

### Error handling

- **Malformed pin:** a doctor error, and dispatch exits 2 with the file and value (never a guess).
- **Two sources disagree:** the config wins, and doctor reports `doctor.pin-conflict`.
- **Kept build missing:** dispatch exits 2 with the fix (FR-005). sync-all holds and names it.
- **`versions add` with no network:** the `DiscoveryError` message, exit 1. A partial build directory is never
  renamed into place.
- **Exec failure** (a corrupted kept build): exit 2 naming `dkify versions remove/add <sha>`.

## Testing strategy

| Test | Proves | Gate |
|---|---|---|
| `tests/unit/test_pins.py` | FR-001, FR-002, edge cases | pytest |
| `tests/acceptance/test_pinned_dispatch.py`: a fake kept build is a tiny Python package whose `dkify --version` prints a marker, installed under the temp `DKIFY_HOME` | FR-004, FR-005, SC-001, SC-005 | pytest |
| `tests/acceptance/test_sync_all_pins.py` | FR-006, SC-002 | pytest |
| `tests/acceptance/test_versions_cli.py`: list, remove, refusals; `add` against the trusted network is skipped offline | FR-003 | pytest |
| `tests/acceptance/test_install_impact.py`: install.sh with `DKIFY_SOURCE` pointing at this checkout and a stub installed dkify, asserting the warning precedes any write and the install proceeds | FR-007–FR-010, SC-003 | pytest |
| doctor cases | FR-011 | pytest |
| a timing case for dispatch in a pinned repo | FR-012, SC-004 | `pytest -m timing` |

## Rollout

- **Stage 1:** `pins`, the config key and doctor findings (US4, FR-001, FR-002, FR-011). No behaviour change for
  anyone.
- **Stage 2:** `versions`, dispatch and the sync-all hold (US1, US2). Opt-in: only a repo that pins changes.
- **Stage 3:** install.sh impact and consent, plus `setup --sync-all --plan` (US3). Changes the install
  experience; documented in UPGRADING.
- **Reversal:** delete a repo's `[dkify] pin` (or the CI pin file), or remove kept builds. Without a pin,
  everything is as today.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | Dispatch in Python at `cli._run`, not in the sh shim (R1) | Reliable TOML/JSON and worktree reading; about 15 ms of extra startup, only in pinned repos | sh parsing; per-project shims |
| 2 | Kept builds through the reviewed upgrade's trusted pipeline (R2) | No new trust path | user tool dir; `pip install git+` |
| 3 | US3 reuses `dkify upgrade` and `config.review`'s `inherited-change`, with a candidate-run fallback (R3, R4) | Default changes are already detected, and consent, journal and rollback exist | a hand-kept behaviour-changes register |
| 4 | Pinned repos are held by sync-all, never rendered by another build (clarification) | The simplest way to guarantee FR-006 | delegating to the kept build's sync |

## Risks

- **Repos that already pin in CI** (midnight and mega-surgeo have `.github/dkify.pin`) would exit 2 on every dkify call once dispatch ships, until their builds are added. T012 makes `setup --sync-all` add them, and UPGRADING says so.

- **The install warns, then proceeds** (owner, 2026-10-25), so someone who skips the warning still upgrades
  unpinned repos. Mitigations: the warning prints before anything is written, `--plan` gives a dry look, and pins
  protect repos that opt in.
- **Kept builds older than this feature cannot dispatch further.** Harmless: `DKIFY_PIN_EXEC` prevents loops, and an
  old build ignores pins.
- **Exec doubles startup in pinned repos.** Measured headroom: about 15 ms against a 60 ms budget. The timing test
  guards it.
- **Factoring `prepare_candidate`'s build steps** touches upgrade code with heavy recovery tests. Keep the factored
  function pure, and run the upgrade acceptance tests in that task.
- **`versions add` cannot be tested end to end offline in CI.** The trusted network fetch is skipped without
  network. The build path is covered by the upgrade tests that share it.
