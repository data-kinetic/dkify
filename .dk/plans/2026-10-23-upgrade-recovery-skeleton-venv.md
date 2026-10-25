# Upgrade recovery: clear a venv uv never finished

Not a feature: a bug fix in the guided upgrade's runtime recovery (`upgrade_bootstrap.helper_main`).

## Bug

If uv is killed before it writes `pyvenv.cfg`, the tool directory keeps `bin/python*` and no `lib/` or `pyvenv.cfg`. Recovery runs `uv tool install --force` over it. uv does not see a venv, takes `bin/python` (a symlink to the base interpreter) for a system Python, and installs into the base interpreter's own site-packages. The tool directory stays empty and `probe_runtime` fails with `FileNotFoundError ... site-packages/_yaml` or `.../dkify`. Seen as an intermittent failure of `test_kill_helper_during_live_uv_install_then_reconstruct`, which on this machine also wrote `dkify` into Homebrew's site-packages.

## Change

In `helper_main`, after `check_environment` has accepted the existing nodes as an interrupted install, remove `<tool>/dkify` when it has no `pyvenv.cfg`, before the installer launches. Two core lines.

## Test

`test_recovery_clears_an_environment_uv_never_finished`: restores a real install in tmp, deletes `pyvenv.cfg`, `lib` and the launchers, then runs the recover path with the installer and probe stubbed and asserts the tree seen at launch has no cfg-less environment. No uv run over the skeleton, no kill timing, nothing outside tmp_path.
