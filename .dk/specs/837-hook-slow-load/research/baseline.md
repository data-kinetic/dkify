# Baseline (T001), measured on main before any change

## Source size
`find src/dkify -name '*.py' -exec cat {} + | grep -c '[^[:space:]]'` = **18397** non-blank Python lines.

## Existing tests
`uv run --frozen pytest tests/unit/test_feedback.py -q` = all pass (28 dots, 100%, no failures).

## Stored hook_slow incident (forced with `HOOK_BUDGET_MS = -1`)
Reproduced in a throwaway test (deleted afterwards) using the `project` fixture and the idiom of
`test_a_hook_over_budget_is_recorded` / `test_a_tags_own_command_is_not_dkifys_slow_hook`.
dkify version at measurement: 3.10.1 (fingerprint uses the minor, `3.10`).

`hooks.run("tag-gate")` with an Edit payload on `a.py`:
- command: `hook tag-gate`, kind: `hook_slow`, exc_type: "", frame: ""
- fp: `fcae5c79e7167fe5`
- summary: `hook tag-gate took over -1 ms`
- detail: `{'ms': 1, 'tag_commands_ms': 0, 'generator_ms': 0}`  (ms varies per run)

`hooks.run("brief")` for comparison:
- fp: `f832022e39eee827`
- summary: `hook brief took over -1 ms`
- detail: `{'ms': 1, 'tag_commands_ms': 0, 'generator_ms': 0}`

## Fingerprint control
`record()` computes `fingerprint(kind, command, exc_type, frame, text if kind == "friction" else "")`, so for
hook_slow the text and frame are empty and the message wording does not enter the fingerprint:

- `feedback.fingerprint("hook_slow", "hook tag-gate", "", "", "")` = `fcae5c79e7167fe5`
- `feedback.fingerprint("hook_slow", "hook brief", "", "", "")` = `f832022e39eee827`

The hash includes `major.minor` of `__version__`, so a control test should compute against the live
`feedback.fingerprint(...)` call (equal to the stored `rec["fp"]`) rather than hard-code the hex, which changes at the next minor.

## How tests read incidents back
- `feedback.incidents()` returns the stored records (`rec["kind"]`, `rec["command"]`, `rec["fp"]`, `rec["summary"]`, `rec["detail"]`).
- The last occurrence's detail: `json.loads((feedback.store() / "occurrences.jsonl").read_text().splitlines()[-1])["detail"]`
  (a `str(dict)`, parsed with `re.search(rf"'{key}': (\d+)", detail)`).
