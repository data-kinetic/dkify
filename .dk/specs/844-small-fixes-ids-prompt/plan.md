# Implementation plan: skills follow the project's own id format; ordinary prompts never import nudge

**Feature**: `844-small-fixes-ids-prompt`   **Spec**: `spec.md`   **Date**: 2026-10-27

## Summary

Guidance: one sentence, the same stable phrase, in eight bodies. Code: `hooks.prompt` tests a shared `/dk-build` pattern before importing `dkify.nudge`. About +4 core lines. Third item: the `test_heal.py` flake (data-kinetic coordinator ruling, 27 Oct), test-side only.

## The budget question

+4 against the 20,000 cap (main is 18,542). The triage estimated +1; sharing one pattern definition costs a constant and an import line in `nudge.on_prompt`.

## Technical context

| | |
|---|---|
| Language | Python ≥ 3.12 stdlib; Markdown bodies |
| Testing | `tests/unit/test_memory_ids.py` (the rule in every body), `tests/acceptance/test_hooks.py` (`sys.modules` test, `test_prompt_p95_latency`, marker `timing`, `HOOK_P95_MS` × `SLACK`), `tests/unit/test_skill_lint.py` (9 KiB per body: `dk-build.md` is 8,995 bytes, so its edit stays under +200) |
| Constraints | hooks < 80 ms; module top levels import only stdlib and dkify modules; keep the change inside `hooks.prompt` (spec 837 and PRs #910/#911 edit other parts of `hooks.py`) |

## Principles check

- **2 Verify before done**: both red-first tests fail on main. **5 Consumer contracts**: skill text and seeds are public templates; the date form stays the default, the example heading is unchanged, and `hook prompt`'s output and exit code do not change.

## Project structure

```
src/dkify/hooks.py                          BUILD_PROMPT, hooks.prompt
src/dkify/nudge.py                          on_prompt uses hooks.BUILD_PROMPT
src/dkify/share/commands/dk-plan.md         the rule (line ~32)
src/dkify/share/commands/dk-constitution.md (line ~49)
src/dkify/share/commands/dk-build.md        (line ~47; under +200 bytes)
src/dkify/share/commands/dk-stage.md        (line ~43)
src/dkify/share/commands/lessons-learned.md (lines ~28-34; #850)
src/dkify/share/memory/decisions.md         header text (lines 3, 5)
src/dkify/share/memory/lessons.md           header text (lines 3, 5)
src/dkify/share/templates/stage-status.md   comment (line ~65)
tests/unit/test_memory_ids.py, tests/acceptance/test_hooks.py
CHANGELOG.md, capabilities.toml
```

## Design

**The rule** (RULE_PHRASE = `the format the file's existing headings use`), spelled in each body in its own voice:

> A new id follows the format the file's existing headings use (`D###` with the next free number, never renumbering an old one); a file with no ids, or with date ids, uses `D-YYYYMMDD-<slug>`.

Lessons say `L###` and `L-YYYYMMDD-<slug>`. The seeds keep the date-form example comment; their header text states the rule instead of "Ids are `D-YYYYMMDD-<slug>`".

**The prompt hook**:

```python
BUILD_PROMPT = re.compile(r"\s*[/$]dk-build\b")  # hooks.py, next to the other module patterns

def prompt(root, payload):
    if not BUILD_PROMPT.match(str(payload.get("prompt") or "")):
        return 0  # an ordinary prompt never imports nudge (#826)
    from dkify import nudge
    return nudge.on_prompt(root, payload)
```

and in `nudge.on_prompt`: `from dkify import hooks` (it already does this at line ~598) and `hooks.BUILD_PROMPT.match(...)` in place of the inline `re.match`. nudge keeps its `sid` test, so a `/dk-build` prompt without a session id still returns 0 there.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261027-id-follows-the-file: a new decision or lesson id follows the format the file's existing headings use; date ids only for a file with no ids or with date ids; the seeds keep the date example | a tool must not tell agents to break the project's own gate (#878); #706's collision-free ids stay the default where no project chose otherwise | detect the format in code (nothing parses ids; the agent reads the file it appends to); revert to numbers everywhere (reopens #706's collisions) |
| 2 | D-20261027-build-prompt-pattern-in-hooks: the `/dk-build` pattern is one constant in `hooks.py`, tested in `hooks.prompt` before `nudge` is imported; `nudge.on_prompt` reads the same constant | `dkify.nudge` costs 27-38 ms warm and 174 ms cold to import and only `/dk-build` prompts need it (#826); one definition cannot drift | a copy in each module with an equality test (two definitions to keep); moving the pattern to a new light module (a file for one line) |
| 3 | D-20261027-prompt-red-first-is-sys-modules: the red-first proof for #826 is a subprocess check that `dkify.nudge` is not in `sys.modules` after an ordinary prompt; `test_prompt_p95_latency` is a guard | a module-import fact does not depend on machine load; a p95 over 20 runs may pass on main on a warm machine | a monkeypatched slow import as the proof (same fact, more machinery) |
| 4 | D-20261027-heal-tests-bound-silence: the heal tests' subprocess helper bounds a run by its silence, not its total time (`run_bounded`, `SILENT_S = 300`), test-side only | the fixed 120 s total cap fails a healthy run on a loaded machine (the flake at `test_heal.py:45`) while only guarding against a hang; silence is what a hang looks like, and the gate's own `timeout_s = 60` bounds the one silent phase | a bigger fixed cap (still load-dependent, hides a hang for longer); scaling the cap by `os.getloadavg()` (the outcome still depends on load); a `src/dkify` change (nothing in dkify is slow: it is the test that is impatient) |

**The heal flake** (`tests/unit/test_heal.py:45`, `dk()` inside the `red` fixture): every heal test runs `python -m dkify task begin`/`verify`/`heal` as subprocesses with a total cap `timeout=120`. A heal runs the full `task verify` twice (the red attempt, then in the heal worktree), each with interpreter start, git and the gate subprocess, so under machine load (load 40+ on the shared Mac) a healthy run passes 120 s and the test errors with `TimeoutExpired`, which says nothing about heal. The 120 only protects against a hung child: the only user command, the fixture gate, already ends at its own `timeout_s = 60`, and `[gates] budget_timeout_s` ends a budget wait. The fixture's `DKIFY_HOME` is per test, so no cross-test slot contention is involved.

Fix, in `test_heal.py` only: a module function

```python
def run_bounded(argv, *, silent_s, **kw) -> CompletedProcess  # Popen, output to two temp files, poll 0.1 s
```

kills the child and raises `subprocess.TimeoutExpired` only when its stdout+stderr size has not grown for `silent_s`; it returns `CompletedProcess` like `subprocess.run`. `dk()` calls it with `SILENT_S = 300` (5 x the gate's 60 s timeout). A slow but progressing run is no failure; a hang is still caught. The red-first test plants the slowness with stubs (`python -c` loops that sleep 0.2 s and print for 3 s, and one that sleeps silently), with a 1 s guard, so it does not depend on machine load. On this head `run_bounded` does not exist, so the test fails by assertion (`hasattr`). Rejected alternatives are in Decisions.

## Risks

- `dk-build.md` has 221 bytes of lint headroom; the edit there is the shortest form of the rule (the phrase and the date fallback).
- `hooks.py` merges with 837 and #910/#911: the edit is two small hunks, one at the module patterns and one in `prompt`.
