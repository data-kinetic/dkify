# Changelog: 003-plugin-exec-json

- 2026-10-10: spec written from the finding of dk-harnesses' end-to-end test (dkify takes `--json` after `--`; the plugin's envelope is unreachable through `plugin exec`). Reproduced on `main` (`d7a6205b`).
- 2026-10-10: clarified from the code and `plugin exec --help` (two answers, in `spec.md`); plan and one task written.
- 2026-10-10: T001 (`270a995e`) landed through `dkify task verify`. Its test was run first against the unchanged `cli.main`: 2 of 5 cases failed (a `--json` after `--`, alone and with dkify's own before it); the other three (dkify's flag before `--`, nothing after `--`, no `--`) passed before and after. SC-003: dk-harnesses' end-to-end test of the plane plugin passes with this branch's dkify (4 passed), and `dkify plugin exec plane -- stage-ref --json` prints the `dk.cli-result.v1` envelope.
