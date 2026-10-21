# Upgrade, installation and alignment

Existing behavior inspected while planning feature 821. Facts describe the baseline, not the proposed updater.

- install.sh clones the configured dkify ref (default main), stamps _build.json, force-installs through uv and invokes setup --sync-all. [src: install.sh @ 1ea45a5539023a11c795fddf99f7caea1d9c6e3c]
- Setup publishes central share and shim and purges known legacy machine paths; sync_registered enumerates projects.txt, skips scratch and current-task activity, and syncs without a durable fleet journal. [src: src/dkify/scaffold.py @ 1ea45a5539023a11c795fddf99f7caea1d9c6e3c]
- Sync protects ownership hashes and AGENTS managed blocks; Transaction rollback snapshots are in memory and normal sync can retain refused content without a nonzero final result. [src: src/dkify/scaffold.py @ 1ea45a5539023a11c795fddf99f7caea1d9c6e3c]
- central_current checks central VERSION against __version__; connection_root resolves a worktree's DK-OS connection to its main checkout. [src: src/dkify/paths.py @ 1ea45a5539023a11c795fddf99f7caea1d9c6e3c]
- Configuration layers include packaged, machine, server, project and local values; server locks are reapplied, extension tables are open and supported agent choices are claude, codex and omp. [src: src/dkify/config.py @ 1ea45a5539023a11c795fddf99f7caea1d9c6e3c]
- Doctor reports config, sync, registry, CI and agent/hook findings as level/what/fix events without stable diagnostic codes. [src: src/dkify/doctor.py @ 1ea45a5539023a11c795fddf99f7caea1d9c6e3c]
- A project constitution replaces inherited machine or packaged constitution; the owner-approved core budget is 17350 nonblank Python lines. [src: src/dkify/constitution.py, tests/acceptance/test_budgets.py @ 285844a6fba0177091b53c4d291ef9c83cf3455b]
