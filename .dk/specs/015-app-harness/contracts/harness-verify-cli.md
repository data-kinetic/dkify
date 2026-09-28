# API Contract: `dkify harness verify [NAME]`

## Purpose

Verify is one CI command that proves a harness and its renders are coherent (US-3). It writes nothing (FR-023).

## Endpoints

### `dkify harness verify [NAME] [--json]`

- `NAME` omitted verifies every discovered harness, plus every `app:<x>` owner in the manifest whose `harness/<x>/harness.yaml` is gone. For a vanished owner only check (c) applies, and every one of its rows fails as a would-be prune or a kept orphan.
- `--json` prints one document, `{"schema": "dk.harness-verify.v1", "harnesses": [VerifyReport...]}`, for machines. This is a local report only, not a wire contract. It is not exported to `schemas/`.

Checks for each harness. Every failing check is reported, and verify never stops at the first failure.

| ID | Check | `n/a` when |
|---|---|---|
| a | The schema and FR-003 to FR-008: grammar, reserved names, paths, description, and collisions against the manifest and the planned core and pack paths | never |
| b | `requires.dkify` contains the running version | (a) failed to parse `requires` |
| c | For every expected render and every `app:<name>` row, `refresh.classify` returns `UPTODATE`. Every other status fails (clarification Q1), and so do orphans. | (a) failed |
| d | Every CLI command a skill names appears in the `--describe --json` output (the Q4 token matcher) | there is no `cli` block |
| e | No render contains a CI-skip token (FR-025) | never. Every render on disk under `app:<name>` is scanned. |

Exit codes (FR-026):

| Code | Meaning |
|---|---|
| 0 | Every check is `pass` or `n/a`. |
| 1 | Any check has status `fail`. |
| 2 | Usage error: `NAME` is not a harness and not a vanished `app:` owner, the directory is not a dkify project (`.dk/` is absent), the manifest is corrupt or from the future, or `.dk/config.yaml:ai` names no supported agent. |
| 3 | Not verify's own code: the global version-pin guard refused before verify ran, because the installed dkify is not the version `.dk/config.yaml` pins. It prints the `uvx dkify@<pin>` command to run instead. CI that runs verify should run the pinned dkify (the authoring guide, T026, says so). |

Human output has one line per check (`✓ a schema`, `✗ d cli: skill onboard names "catalog lnt" — not in --describe`) and a closing line of the form `dataset: 1 of 5 checks failed`.

### How a skill names a command (check d, clarification Q4)

1. Tokenize the whole body, frontmatter excluded, on whitespace, after stripping the surrounding backticks and quotes `` ` " ' `` from each token.
2. An invocation is `cli.command` appearing as consecutive tokens.
3. The word run is the tokens that follow the invocation and match `^[a-z][a-z0-9-]*$`, up to the first token that does not match.
4. If the word run is empty, nothing is named. Otherwise the named command is the longest described `name` whose words are a prefix of the word run. If no described command is a prefix, the check fails with `skill <verb>: "<word run>"`.

## Invariants

- Verify creates, modifies and deletes no file. The test asserts that the tree is byte-identical before and after.
- Verify starts no process other than the CLI's `--describe` call.

## Tags

`[ZVAL]` `[NOLOG]` `[TESTE]`
