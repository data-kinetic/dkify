#!/bin/bash
# Planning trial of 831's install recipe against f87126ed (git archive in $1), python 3.14 from $2.
set -euo pipefail
SRC="$1"; PY="$2"; OUT="$(dirname "$SRC")"
DKIFY_COMMIT=f87126edc81f9fc31cc3d2fceb76e8b1929f1d22
cd "$SRC"
[ -f containers/dkify/build-constraints.txt ] || { echo "::error title=dkify::no build constraints"; exit 1; }
printf '{"sha": "%s", "ref": "%s"}\n' "$DKIFY_COMMIT" "$DKIFY_COMMIT" > src/dkify/_build.json
export UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1
uv build --quiet --wheel --python "$PY" --out-dir "$OUT/dist" --build-constraint containers/dkify/build-constraints.txt --require-hashes
uv export --quiet --frozen --no-dev --no-emit-project --format requirements-txt -o "$OUT/dist/requirements.txt"
"$PY" -m venv "$OUT/venv"
"$OUT/venv/bin/pip" install --quiet --disable-pip-version-check --no-deps --require-hashes -r "$OUT/dist/requirements.txt"
"$OUT/venv/bin/pip" install --quiet --disable-pip-version-check --no-deps --no-index "$OUT"/dist/dkify-*.whl
"$OUT/venv/bin/pip" check
"$OUT/venv/bin/dkify" --version
"$OUT/venv/bin/python" -c 'import dkify; print(dkify.build_sha())'
cat "$OUT/dist/requirements.txt" | grep -v '^\s*#' | grep -E '^[a-z]' 
