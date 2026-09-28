# Quickstart — working on 016 (marketplaces and plugins)

For a developer new to this feature. It covers building and testing the feature in the dkify
repo, then trying it end to end against the fixture marketplaces. Read [plan.md](plan.md) first
for the stage you're on.

## 1. Prerequisites

- Python 3.11+, `uv`, `git` ≥ 2.30 (`git ls-remote`, shallow fetch by SHA).
- Spec 015 merged on `main` (plan, "Dependency gate"). Check with
  `git log --oneline main | grep -i 'app harness'`, then read S0's recorded signatures in
  plan.md.
- `gh` is optional. It is needed only to try the **real** private source by hand, never for
  tests.

```bash
git switch main && git pull
git switch -c feat/016-s1-formats          # one branch per stage, from main
uv sync --extra dev                         # or reuse .dk/.venv
.dk/.venv/bin/pytest -q                     # baseline must be green before you start
```

## 2. Where things go

| You are changing | File |
|---|---|
| a file format (index, plugin, lock, hash) | `src/dkify/marketplace/{index,plugin,lock,hashing}.py` |
| anything that runs git | `src/dkify/marketplace/git.py` (only this module spawns git) |
| install/update/remove | `src/dkify/marketplace/install.py`, CLI in `src/dkify/plugin_cli.py` |
| an outbound sender | the sender's module, calling `dkify.marketplace.leak.Provenance.classify` |
| a JSON schema | the Python source above, then `python -m dkify.schemas` (never edit `schemas/*.json`) |

## 3. Tests

```bash
.dk/.venv/bin/pytest -q tests/test_marketplace_formats.py        # S1
.dk/.venv/bin/pytest -q tests/test_marketplace_git.py            # S2
.dk/.venv/bin/pytest -q tests/test_plugin_lifecycle.py tests/test_plugin_offline_check.py
.dk/.venv/bin/pytest -q tests/test_leak_rule.py tests/test_no_token_anywhere.py
.dk/.venv/bin/pytest -q tests/test_marketplace_validate.py tests/test_connectors_retired.py
.dk/.venv/bin/python -m dkify.schemas --check                    # drift gate (SC-010)
```

Fixture marketplaces are plain trees under `tests/fixtures/marketplaces/`. The
`marketplace_factory` fixture replays each `history.yaml` into a real git repo with tags. To
add a release to a fixture, append a step to its `history.yaml`. Never commit a `.git`
directory.

Tests set `DKIFY_CACHE_DIR` to a temporary path. If a test touches `~/.cache/dkify`, it has a
bug.

## 4. Try it by hand against the public fixture

```bash
# Build a throwaway public marketplace from the fixture
python -m tests.marketplace_fixtures build public /tmp/mk-public
# Scaffold a project and point it at the fixture
mkdir /tmp/demo && cd /tmp/demo && git init -q
DKIFY=$OLDPWD/.dk/.venv/bin/dkify          # the repo's dkify, not one on PATH
$DKIFY init demo --ai claude --no-git --no-interactive
```

Add the source. This is the one-line change SC-006 describes:

```yaml
# .dk/config.yaml
marketplace:
  sources:
    - data-kinetic/dkify-marketplace-private
    - /tmp/mk-public
```

```bash
export DKIFY_CACHE_DIR=/tmp/dk-cache
$DKIFY plugin add echo --source /tmp/mk-public
$DKIFY upgrade --check                 # → Up to date.
cat .dk/dkify.lock
ls .claude/skills/echo.*/
$DKIFY plugin update echo              # after appending a release to the fixture
$DKIFY plugin remove echo
```

## 5. Try it against the real private source (maintainers only)

```bash
gh auth login                          # your own credentials; dkify stores nothing
dkify plugin add hubspot
dkify upgrade --check
```

Without access, the command must fail with
`needs read access to data-kinetic/dkify-marketplace-private; run \`gh auth login\``, and
`git status` must show nothing changed.

## 6. Rules that reviewers will check

- No token in `argv`, logs, errors, the lock, the manifest, rendered files or refusals
  (`[NOLOG]`). Raise source errors `from None`.
- `upgrade --check` with an unchanged lock makes no git call.
- A new outbound path goes into `leak.INVENTORY_IN` or `INVENTORY_NA`. The inventory test fails
  until it does.
- Never touch `.claude/settings.json` marketplace keys.
- Frozen contracts `dk.execution.v2`, `dk.run.sync.v2` and `dk.routing.v1` stay byte-identical.
