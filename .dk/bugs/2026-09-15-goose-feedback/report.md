# Goose execution feedback investigation [NOLOG]

Issues #122, #123, #124, #127, #133 reviewed with their current bodies/comments.
Recipe activity re-invoked its own slash command. The adapter assumed obsolete Goose
CLI behavior and rewrote machine config with an Anthropic credential regardless of
provider. Runs lacked resolved model metadata. `agents plan` printed a fresh run ID,
although current Ledger path methods themselves are pure; no current directory
mutation reproduced.

Plan: replace recursive activities; resolve explicit project/alias and active native
provider/model without credential copying; preserve native session pointers and
structured usage; verify preview filesystem purity and real pinned Goose startup.

Goose v1.50.0 actual `run --help` confirms provider/model and JSON flags. Upstream
`config/providers.rs` establishes env > structured config > legacy flat settings.
`config/paths.rs` establishes GOOSE_PATH_ROOT and platform paths. JSON output has
messages + metadata (input/output tokens, cost); it has no session ID. Therefore
store the unique requested native session name, not a fabricated session ID.
