# setup-runtime.sh: resolve the interpreter locally (active venv → repo venv → uv → PATH)

**Date**: 2026-09-20
**Repo**: dkify (the change lands here; rendered copies follow via `dkify upgrade`)
**Ask**: "i prefer that py tries to use a venv or uv on pwd rather than going somewhere else."

## The problem

`templates/scripts/setup-runtime.sh` picks the interpreter the shared venv is *built from*
by walking `PATH`:

```bash
for candidate in "${PYTHON:-}" python3.13 python3.12 python3.11 python3; do
```

Three consequences:

1. **It reaches off the project.** On a Mac that resolves to whatever Homebrew last linked
   into `/opt/homebrew/bin` — a global, shared, silently-moving target. A `brew upgrade
   python` between two runs rebuilds the venv against a different minor.
2. **It ignores a venv the caller already has.** `$VIRTUAL_ENV` and a repo-root `.venv/` are
   both invisible to it.
3. **It ignores `uv`, which is how dkify itself is installed.** `install.sh` already
   *requires* uv and says so at length — "uv is already how dkify is installed (`uv tool
   install`), and it will fetch a managed interpreter when the host has none. Require it and
   let it answer." The bootstrap script never got that memo, so on a host with no suitable
   `python3.N` on PATH it fails where uv would have succeeded.

Verified on this machine: `uv python find '>=3.11'` returns a uv-managed CPython 3.13,
while PATH's `python3` is Homebrew 3.14.7.

## Not changing: the venv path

`.dk/.venv` stays. It is asserted in two places —
`tests/test_make_scaffold.py::test_setup_runtime_names_the_path_dk_venv_names` (both
`.dk/.venv` in the script and `DK_VENV    ?= .dk/.venv` in `common.mk`) and
`tests/test_template_paths.py`, which rejects any venv interpreter not prefixed `.dk/` and
forbids any template other than this one from building an environment. `.dk/.venv` is
already under the working directory; the complaint is about which *base* interpreter is
chosen, not where the venv lands. `DK_VENV` remains the one knob.

## Change 1 — interpreter resolution order

| # | Source | Why here |
|---|---|---|
| 1 | `$PYTHON` | explicit caller override; unchanged, still *reported* when rejected |
| 2 | `$VIRTUAL_ENV/bin/python` | a venv the caller has already activated is the one they meant |
| 3 | `$REPO_ROOT/.venv/bin/python` | a project-local venv, on pwd |
| 4 | `uv python find '>=3.11'` | uv's managed interpreter; fetches one when the host has none |
| 5 | `python3.13 / python3.12 / python3.11 / python3` | today's behaviour, demoted to last resort |

Every candidate still passes `_usable` (the `>= 3.$PY_FLOOR_MINOR` floor), so a stale local
venv below the floor is skipped rather than adopted. The "no Python found" error message is
updated to name the new list — an error that lies about what it tried is worse than no error.

## Change 2 — build and fill with uv when it is present

- create: `uv venv --python "$PYTHON_BIN" "$VENV"`, else `"$PYTHON_BIN" -m venv "$VENV"`
- install: one `_pip()` helper — `uv pip install --quiet --python "$PY"` when uv is on PATH,
  else `"$PY" -m pip install --quiet`. `--python "$PY"` is explicit so uv cannot install into
  an unrelated venv that happens to be active.
- skip `pip install --upgrade pip` under uv: a uv-built venv has no `pip` in it by design.

Same venv, same path, same contents. Nothing downstream — `gates.yaml`, `gate-changed.sh`,
`common.mk` — can tell which builder ran.

Every existing guard is kept: the version floor, the explicit-`$PYTHON` rejection report, the
"venv already present but too old" check, the unconditional `ruff mypy pytest` install
(#57.1), and the closing "are the gate tools really on the venv's PATH" assertion.

## Change 3 — tests

In `tests/test_make_scaffold.py`, beside the existing three:

- `bash -n` still passes (already covered; must stay green)
- the resolution order is the documented one — `VIRTUAL_ENV` and `uv python find` both
  appear, and both appear *before* the `python3.13` PATH fallback
- `uv venv` and `uv pip install --python` appear, each behind a `command -v uv` guard, so a
  uv-less host still has a path through
- `.dk/.venv` and `DK_VENV    ?= .dk/.venv` unchanged (the existing assertion)

Then: full `pytest` for the repo, and a real end-to-end run of the rendered script in
`/Users/nick/Code/stryker-apac` — which currently reports `DK016 gates resolve their tools
through .dk/.venv, which does not exist` — until `dkify doctor` stops reporting it.

## Open, not in this plan

`make common`. The original phrasing was "dk make common", and there is no such target —
`setup-runtime.sh` is invoked by hand, and `dkify doctor` is the only thing that tells you to.
A one-line `common:` target in `templates/scaffold-make/common.mk` would make "install the
shared runtime" a documented verb. It is not needed for the interpreter change and is not
built here unless you want it.
