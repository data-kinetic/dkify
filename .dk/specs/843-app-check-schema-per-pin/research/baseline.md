# Baseline — 843-app-check-schema-per-pin (main aac4d8c5, 2026-10-27)

- `src/dkify` non-blank Python lines: **18,542** (`CORE_LINES = 20000`; plan estimate +22).
- `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_app_check.py tests/unit/test_licensing.py`: **50 passed**.
- Reproduction on main (scratch project outside the repo, `valid/dk-os-v1.1.toml` as `.dk/app.toml`, no `.dk/platform/`, `dkify app check`):
  - pinned `platform-v1.1.0`: `schema  /database/needs/0/role_identifiers: is not allowed here`, `app check: 1 finding(s); pin-published not checked (no release index)`, **exit 1** (false refusal, #871).
  - same bytes, tag `platform-v9.9.9`: the same finding, **exit 1** (a false schema finding where exit 2 is wanted).
- Hashes: the corpus file `releases/platform-v1.1.0/dkav3.app.v1.schema.json` is sha256 `2c9be4e5957d…`; the corpus `releases.json` lists `b36fbcc8ea06…` for the v1.1.0 schema asset and its text is the stub `{"title":"planted platform-v1.1.0"}`. The two differ, so the corpus index cannot supply a real v1.1.0 schema; the `--releases` tests build their own index from the real file.
- Packaging: `[tool.hatch.build.targets.wheel] packages = ["src/dkify"]` ships all of `share/`; no test lists the contracts directory. `test_licensing.py` pins the REUSE grant paths exactly and the v1.0.0 hash; the grant must name the new file.
