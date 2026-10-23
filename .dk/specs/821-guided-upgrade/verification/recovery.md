# T002 — isolated uv recovery feasibility

Measured 2026-10-21. This is a maintainer experiment, not an installed updater or authorization to replace a real installation. It provides evidence for FR-004 / SC-004 at the declared helper boundaries only.

## Reproduce

```sh
uv run python scripts/upgrade_recovery_spike.py
uv run pytest tests/unit/test_upgrade_spikes.py -q
```

The script prints JSON evidence and removes its private temporary tree at exit. Tests run the actual uv experiment again; no download is needed. The script is outside the packaged runtime and its implementation must not become a hidden production upgrade engine.

## Environment and installation

- Platform: `macOS-26.5.1-arm64-arm-64bit-Mach-O`.
- Python: `3.14.7`.
- uv: `uv 0.12.6 (7938ca5d5 2026-08-25 aarch64-apple-darwin)`.

The test installs `dkify-upgrade-probe` 1.0.0 (source marker `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa`) and replaces it with 2.0.0 (`bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb`). Both depend on `dkify-probe-dependency==1.0.0`, which must import and report `retained-1` for verification to pass. These synthetic, stdlib-built local wheels are experiment inputs, not published artifacts.

Before replacement, uv reconstructs the old tool and stages the candidate in separate tool/bin roots with distinct empty caches. Every uv invocation uses offline mode, no index, no config, no interpreter download, an explicit already-installed interpreter and retained local dependency artifacts. Recovery uses another fresh cache. The experiment never renames or copies a virtual environment for activation.

The helper runs from this checkout's stable Python environment outside the synthetic tool environment, and calls children through `proc.run`. HOME, DKIFY_HOME, UV_TOOL_DIR, UV_TOOL_BIN_DIR, UV_CACHE_DIR, XDG config/data/cache, temporary directories and agent configuration roots are private. Environment construction excludes inherited provider credentials, PYTHONPATH and package-index settings. Each invocation creates a new private tree; worker mode refuses roots without the experiment marker.

## Observed interruption results

Every SIGKILL case starts from a newly installed and verified old tool. The helper records write-ahead progress with temp/replace plus file/directory fsync. A fresh helper reads that journal and reconstructs the old executable offline; successful recovery verifies executable identity, imported dependency and both synthetic share/shim before-images. The `*_unrecorded` cases kill after the mutation but before its subsequent journal update.

| Scenario | Helper exit | Recovery outcome | Evidence |
|---|---:|---|---|
| `before_install` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `install_unrecorded` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `after_install` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `before_share` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `share_unrecorded` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `after_share` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `shim_unrecorded` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `after_shim` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `before_commit` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `after_commit` | -9 | recovered | old executable identity/dependency and both before-images verified |
| `install_failure` | 1 | recovered | old executable identity/dependency and both before-images verified |
| `artifact_missing` | -9 | recovery-required | recovery artifact missing or changed: dkify_upgrade_probe-1.0.0-py3-none-any.whl |
| `artifact_corrupt` | -9 | recovery-required | recovery artifact missing or changed: dkify_upgrade_probe-1.0.0-py3-none-any.whl |
| `subsequent_edit` | -9 | conflict | subsequent edit: share |

The rejected candidate wheel produced a nonzero uv install result and the prior executable still ran with its expected identity and dependency. This tests one failure class behind install.sh's existing unchanged-install assertion; it does **not** establish that assertion for termination, disk exhaustion or failures inside uv's mutation phase.

Missing/corrupt old artifacts produce recovery-required before any reinstall. An edit after activation produces conflict before any recovery mutation, and the edited bytes remain intact. Unit controls additionally inject ENOSPC at atomic journal replacement, installation failure and failed executable verification: the previous journal survives ENOSPC, and neither failed recovery condition claims success or restores share/shim prematurely. A repeated verified recovery is idempotent in the fixture.

## Supported inference and remaining gates

The measured uv/helper mechanism can replace a dependency-bearing synthetic tool and reconstruct it offline from retained artifacts after the declared process-boundary interruptions on this platform. This is sufficient to continue designing a supported-installation bootstrap; it is **not** a completed dkify recovery implementation.

Not proved here:

- An actual kill **during** uv's internal uninstall/install mutation; no internal atomicity guarantee is claimed.
- Machine power loss, arbitrary filesystem/fsync behavior, full-disk behavior inside uv, binary/interpreter removal or a concurrent installer/editor. The experiment is sequential and has no production lock protocol.
- A real dkify installation, its exact PyYAML dependency closure, old source receipts, CLI identity checks, central-share publication, real hook shims or post-upgrade doctor results. The share/shim here are synthetic byte surfaces.
- Git/ref authentication, same-version source upgrades, migrations, hook trust or compatibility-aware multi-repository rollback.
- Linux/Windows, other Python/uv versions, pip/editable installs, missing provenance, or unavailable recovery inputs.

T011 must retain exact dkify and dependency inputs, prove reconstruction and candidate validation using the actual supported installation path, and test interruption/failure during replacement before claiming that support. A stable helper and required interpreter must remain runnable outside the replaced environment. Unknown installations remain preview/manual. T004 still owns the installation support and core-allocation decision; this experiment changes neither policy nor runtime behavior.
