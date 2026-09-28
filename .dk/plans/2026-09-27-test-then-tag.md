# Test, then tag: parallel wheel suite, wheel-mode PR CI, hermetic HOME

v3.0.0rc1 and rc2 were burned: the suite passed editable on PRs and failed only
against the non-editable wheel, which ran for the first time after the tag was
pushed, serially, for ~40 minutes. Tests also read the developer's real `~/.dk`.

## Steps

1. **release.yml / build-runner.yaml** — install `pytest-xdist` into the wheel env;
   run `-n auto --dist worksteal -p no:cacheprovider`. Keep `env -u PYTHONPATH` and
   the exact-wheel install.
2. **ci.yml** — `wheel-build` job builds the release wheel once
   (`scripts/build-release.py`, as release.yml does) and uploads it; `wheel` job,
   Python 3.12, six shards (`--shard=N/6`), installs it non-editable into a fresh
   venv with release.yml's extras and runs the suite under `env -u PYTHONPATH`.
   Runs on pull requests.
3. **tests/conftest.py** — autouse fixture: per-test `HOME`; strip every variable that
   redirects a home-derived path (XDG_*, CLAUDE_CONFIG_DIR, GOOSE_PATH_ROOT,
   DK_MESH_DIR, DK_SERVICES_DIR, DK_PROVISIONS_HOME, DKIFY_UPDATE_HOME, UV_TOOL_DIR)
   so they derive from it; `$HOME/.gitconfig` carries a test identity and
   `commit.gpgsign=false` (a file under HOME, not GIT_CONFIG_GLOBAL/GIT_AUTHOR_*, so a
   test that swaps HOME to prove "no global identity" still can); pin
   `UV_CACHE_DIR` and `UV_PYTHON_INSTALL_DIR` to the real directories.
   Remove `_no_machine_dkd_generations`, the `dkd_runtime.ready` stub in
   `test_doctor_table.stable_machine`, and the first stub in
   `test_doctor::test_it_flags_an_unbootstrapped_dkd_venv`; prove redundancy by running
   the doctor tests with a populated fake `~/.dk/runtimes/dkd-0.0.1/`.
4. **release.yml gate** — on a tag push, before anything is built, require a
   successful `workflow_dispatch` run of release.yml for the same SHA (`gh api`,
   `actions: read`). Test the gate by running its shell against a fake `gh`.
   Document the procedure in `docs/release-baseline.md`; link from releases-3.0.md.
5. Verify: full editable suite (xdist), full wheel-mode suite as release.yml runs it,
   actionlint, lesson in `.dk/memory/lessons.md`.
