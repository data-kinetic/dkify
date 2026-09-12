# Standalone package and upgrade pilot

Approved as part of the DK-ops / Carbon pilot. [NOLOG]

1. Reproduce bare upgrade dropping installed pack command surfaces, then scope reconciliation to owners whose complete plan was built; preserve unavailable pack templates.
2. Add regression coverage for bare/check/pack-aware upgrade and profile pruning. Run targeted upgrade tests.
3. Build and install a wheel into an isolated environment. Verify scaffold, local mesh/fleet and execution-support commands without Carbon credentials, using a network-denial guard. Report boundaries rather than claiming live provider execution.

## Evidence

- Reproduced deletion on main: bare upgrade removed `.claude/skills/cf.close/SKILL.md` from a newly initialized CF scaffold.
- Reconciliation now considers only owners whose artifact plans were supplied. Regression covers Claude, Codex and Goose surfaces, bare/check/pack-aware upgrade, and unavailable pack templates.
- Built a distributable wheel and installed it into `/var/tmp/dkify-standalone-installed`, separately from editable source. Fresh-HOME smoke stripped Carbon, Clerk, Doppler and telemetry environment references and denied Python socket operations. Scaffold plus CF install, both upgrade modes, local mesh init/publish/read and offline fleet inspection succeeded with zero socket attempts. Graph/implement command entrypoints loaded.
- This smoke proves standalone packaging and local coordination, not a real agent refinement/execution cycle. The DK-ops task pilot supplies that separate evidence.
- Upgrade regressions: 53 passed. Fresh scaffold `git check-ignore` matches SQLite and both WAL/SHM sidecars.
