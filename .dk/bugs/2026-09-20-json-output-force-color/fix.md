# Fix and validation [NOLOG]

`dkify.output.emit_json` is now the only writer for machine-readable output. It
serializes with `json.dumps` straight to stdout and never touches a styled console.
Its signature mirrors `Console.print_json`, including the `indent=2`,
`ensure_ascii=False` defaults, so the 29 call sites swapped one name for the other
and the bytes are unchanged apart from the escapes. `graph waves --json` emits
through the same writer at `indent=None`, keeping its single compact line.

`tests/conftest.py` pins `NO_COLOR=1`, `TERM=dumb` and drops `FORCE_COLOR` at
conftest import — early enough to matter, because rich resolves colour once
(`no_color` in `Console.__init__`, `is_terminal` memoised on first access) and every
CLI module builds its console at import. A monkeypatched fixture lands after that
decision is already made. This makes the suite compare against the same bytes CI
produces whatever the developer's shell exports; it is not, and does not stand in
for, the product fix.

`tests/test_json_output_is_colour_proof.py` asserts the property in real
subprocesses that export `FORCE_COLOR=3` for themselves — unaffected by the conftest
block, and the only honest way to test it given rich's caching. It covers `upgrades
scan --json` (the command the issue names), `graph waves --json` (the markup path),
`store repair --json` (a path that was already plain, pinned so it stays that way),
the `emit_json` unit guarantee, and a source-level guard that fails if any new
`--json` path reaches for `console.print_json` again. Reverting either source fix
turns three of the five red.

Validation: the full suite runs identically under both environments — `42 failed,
2534 passed` before; `1 failed, 2580 passed, 53 skipped` after, with bare
`.dk/.venv/bin/pytest` and `NO_COLOR=1 TERM=dumb .dk/.venv/bin/pytest` now producing
the same result to the test. The one remaining failure,
`test_direct_runtime.py::test_parent_observes_budget_halt_from_real_direct_child`,
is unrelated and environmental: the child imports `dkd`, which is absent until
`distributor-bootstrap.sh` has run. It fails identically with colour off, and it
failed before this change.
