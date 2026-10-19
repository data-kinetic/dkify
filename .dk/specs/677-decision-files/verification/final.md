# Final verification (T016), 2026-10-19

- **Gate**: `pytest -n auto -m "not timing" -x` at two workers passed in every row's verify run (T001-T015). T016's own run is the last.
- **Timing tests**, serially and alone (`pytest -m timing -p no:xdist` through solo-run, load about 3.5): all pass (43 passed).
- **Core lines** (SC-005): `src/dkify` is **13,410** non-blank Python lines against **13,399** at the base: **+11**, all of it the `.gitattributes` block
  (`context.gitattributes`, one `merged()` call in `scaffold._sync`, one string in `taskrun.SYNC_MANAGED`). The command is `share/scripts/decisions.sh`: 0 core lines
  (ruling of 2026-10-18, D022). `CORE_LINES` = 13,500 is untouched.
- **Ledger**: `dkify doctor --self` shows `green L12 decision-files (10 tests)`, 37 green and 0 red.
- **No generated index**: `git ls-files` lists no decisions index; the only tracked file under a `decisions/` path is the test fixture
  `tests/fixtures/decisions/numbered-d001-d014.md`.
- **Quickstart** in a scratch directory with a throwaway `DKIFY_HOME`, this branch's dkify:
  - `init` writes `.gitattributes` with the lessons union block and no `.dk/memory/decisions.md`.
  - SC-001: two branches each ran `decisions.sh new`; `git merge` exited 0 with an empty status, and `list` showed both ids unchanged.
  - Lessons: two branches each appended a lesson; the merge exited 0 and both are present.
  - SC-002: with the committed fixture copy of main's D001-D014 file, `show D014` and `show d14` print `.dk/memory/decisions.md:75` and the entry; `list` exits 0.
- **Not met**: FR-014, the Codex allow rule for `list` and `show`. A script path cannot be a stable `prefix_rule` (D022); Codex prompts for it as for `stage-evidence.sh`.
