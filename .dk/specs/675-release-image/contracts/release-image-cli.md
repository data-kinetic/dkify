# Contract: `scripts/release_image.py` — the one build entry point

Both workflows and every local rebuild call this script; nothing else runs `docker buildx build` for the release image (FR-013). Stdlib only, Python ≥ 3.12 (the runner's `python3`), no import of `dkify`. It shells out to `git`, `docker` (with buildx ≥ 0.13) and, for `github-release`, `gh`.

```
python3 scripts/release_image.py <command> [options]
```

## Output and exit codes

- Progress goes to **stderr**. The result is **one JSON object on stdout**.
- When `GITHUB_OUTPUT` is set, `context`, `build`, `verify-reproducible`, `publish` and `platforms` also append each top-level scalar result field as `key=value` lines (platform digests as `amd64=…`, `arm64=…`).
- Exit codes follow the repository's: **0** ok; **1** a finding or failure (a build failed, digests differ, a smoke check failed, a tag would move, a release record disagrees); **2** usage or precondition (not a tag, version mismatch, commit not on `main`, no image definition at the commit, `docker`/`git`/`gh` missing). The message on stderr names the reason. A child's non-zero exit is never swallowed.

## Shared rules

- **Build context**: `git archive <commit>` extracted into a fresh temp dir, removed on exit. Untracked and ignored files never reach a build. `image/Dockerfile` and `image/Dockerfile.dockerignore` come from that tree, so a tag is built with its own definition.
- **Pins** for the builder and the emulator are read from `image/builder.toml` **in the archived tree** (`buildkit = "…@sha256:…"`, `binfmt = "…@sha256:…"`), never from constants in the script, so a newer script rebuilds an old tag with the old tag's pins.
- **Builders** are `docker-container` builders created from the pinned BuildKit image. A builder named with `--builder NAME` (or kept by `verify-reproducible --keep-builder NAME`) belongs to the caller: it is created if absent, reused if present, and removed only by `cleanup --builder NAME`. A builder a command creates for itself is named `dkify-image-<pid>-<n>` and removed by that exact name when the command exits, on success or failure. Nothing is matched by pattern (shared machines). `--cpuset CPUS` adds `--driver-opt cpuset-cpus=CPUS` (local politeness; CI does not pass it).
- **Every build** runs `docker buildx build --builder <b> --platform <p> -f image/Dockerfile --provenance=false --sbom=false` with `SOURCE_DATE_EPOCH=<commit time>` in the environment and as `--build-arg`, `--build-arg DKIFY_SOURCE_SHA=<commit>`, `DKIFY_REF=<tag or commit>`, `DKIFY_VERSION=<version>`, `DKIFY_CREATED=<ISO-8601 UTC of the commit time>`, `--metadata-file <tmp>` and an exporter with `oci-mediatypes=true,rewrite-timestamp=true` on every `oci` and `image` output. The reproducibility check builds with `oci` and the release pushes with `image`, so their manifests must match byte for byte. BuildKit v0.33.1 writes OCI media types from both (2026-10-16: the same two-platform build gave index `sha256:8c1da592f838…` from `type=oci`, `type=image` and `type=image,oci-mediatypes=true`). The option is explicit anyway, so a BuildKit move that changes a default cannot split the two digests. A multi-platform build adds `--annotation "index:org.opencontainers.image.description=<description>"`; a single-platform build adds none. The digest is `containerimage.digest` from the metadata file.

## Commands

### `context [--release] [--ref REF] [--commit REV]`

Resolves what a build of `REV` (default `HEAD`) is. `REF` defaults to `$GITHUB_REF`, else the tag pointing at `REV` if exactly one `v*` does, else `REV`.

Result: `{"image": "ghcr.io/data-kinetic/dkify", "version": "X.Y.Z", "commit": "<40-hex>", "epoch": <int>, "created": "YYYY-MM-DDTHH:MM:SSZ", "ref": "<ref>", "tag": "vX.Y.Z" | null, "buildkit": "…", "binfmt": "…"}`. `version` is `[project].version` of `pyproject.toml` at `REV` (read with `tomllib`).

With `--release`, exit 2 unless all hold, naming the first that does not:
1. `REF` is `refs/tags/vX.Y.Z` (or `vX.Y.Z`) with X.Y.Z three integers;
2. the tag's commit is `REV`;
3. X.Y.Z equals `version`;
4. `REV` is an ancestor of `origin/main` (present after `actions/checkout` with `fetch-depth: 0`; locally, `git fetch origin main` first). A missing `origin/main` is exit 2 naming it, never a pass;
5. `image/Dockerfile` exists at `REV` ("v3.8.1 and earlier have no image definition").

### `build --platform P[,P…] (--load NAME | --oci PATH | --push-by-digest) [--commit REV] [--ref REF] [--builder NAME] [--no-cache] [--cpuset CPUS]`

One build. `--load NAME` (one platform only, else exit 2) loads the image into the local Docker store as `NAME`. `--oci PATH` writes an OCI layout tarball. `--push-by-digest` pushes `ghcr.io/data-kinetic/dkify` untagged (`push-by-digest=true,name-canonical=true`); it needs a prior `docker login ghcr.io`. Result: `{"digest": "sha256:…", "platforms": [...], "output": "load|oci|push"}`.

### `verify-reproducible --platform P[,P…] [--commit REV] [--ref REF] [--keep-builder NAME] [--cpuset CPUS]`

Two `--no-cache --oci` builds, each in its own fresh builder. Result: `{"digest": "sha256:…", "digests": ["sha256:…", "sha256:…"], "equal": true}`. Exit 1 when the two differ, naming both digests. The first builder is always removed; the second is kept as `NAME` with `--keep-builder` (so later steps reuse its cache), else removed.

### `smoke --image REF --platform P --version X.Y.Z --commit SHA`

Runs, in order, each as its own `docker run --rm --platform P` (no shell pipelines; each check's exit status is its own):

| Check | Passes when |
|---|---|
| `version` | `REF --version` prints exactly `dkify X.Y.Z (<SHA[:12]>)` and exits 0 |
| `help` | `REF` with no command exits 0 and prints dkify's usage |
| `user` | the default user is not uid 0 |
| `init-default-user` | in a fresh repo under `/tmp` inside the container (`git init`, an empty commit with a fixed identity), `dkify init . --agents claude` then `dkify sync --check` both exit 0 (`sh -eu -c`) |
| `init-any-uid` | the same with `--user 1001:1001` |
| `wheel-depot` | `/dkify/dist/` holds exactly one file, `dkify-X.Y.Z-py3-none-any.whl`, and its `dkify/_build.json` has `"sha": "<SHA>"` |

Result: `{"image": REF, "platform": P, "checks": [{"name": …, "ok": true|false, "detail": …}]}`. Exit 1 if any check fails; every check runs, and the message names each failed one.

### `publish --expect DIGEST --tag T [--tag T…] [--commit REV] [--builder NAME]`

1. For each `T`, resolve `ghcr.io/data-kinetic/dkify:T` (`docker buildx imagetools inspect`). Any `T` at another digest → exit 1, nothing pushed ("vX.Y.Z already points at sha256:…; a release tag never moves"). All present at `DIGEST` → result `{"digest": DIGEST, "pushed": false, "tags": [...]}`, exit 0.
2. Otherwise `build --push-by-digest` (both platforms, same builder). Pushed digest ≠ `DIGEST` → exit 1; no tag is touched.
3. `docker buildx imagetools create --tag <image>:T … <image>@DIGEST` (a single-source carbon copy, no new index), then re-resolve every `T`; any ≠ `DIGEST` → exit 1.

Result: `{"digest": DIGEST, "pushed": true, "tags": [...]}`.

### `platforms --image IMAGE@DIGEST`

Reads the index (`imagetools inspect --raw`) and returns `{"linux/amd64": "sha256:…", "linux/arm64": "sha256:…"}`, ignoring attestation manifests (`vnd.docker.reference.type`). Exit 1 if either platform is missing or another platform is present.

### `record --tag vX.Y.Z --commit SHA --digest D --platform linux/amd64=D1 --platform linux/arm64=D2 --created ISO --reproduced Da,Db --run-url URL [--provenance URL] [--sbom linux/amd64=URL --sbom linux/arm64=URL] --out image.json --notes notes.md [--summary PATH]`

Writes the `dk.release-image.v1` record (`data-model.md`) to `--out` and the release notes to `--notes`, each via write-temp-then-rename; appends the notes to `--summary` (the job summary) when given. Exit 2 if an input is malformed (a digest that is not `sha256:` + 64 hex, a commit that is not 40 hex, a tag that is not `v` + version). The record is validated against `schemas/dk.release-image.v1.json`'s required fields before it is written.

### `github-release --record image.json --notes notes.md`

The tag's GitHub Release (via `gh`): absent → `gh release create <tag> --verify-tag --title "dkify X.Y.Z" --notes-file notes.md image.json`; present with an `image.json` naming the same digest → nothing (exit 0); present with one naming another digest → exit 1; present without `image.json` → `gh release upload <tag> image.json` and `gh release edit <tag> --notes-file notes.md`. It never uploads any other file.

### `reproduce --tag vX.Y.Z [--expect DIGEST] [--cpuset CPUS]`

For a person with Docker: resolves the expected digest (`--expect`, else the registry's `vX.Y.Z`), builds the tag's commit once with no cache for both platforms (OCI, fresh builder, removed after), compares. Exit 0 equal, 1 different (both printed), 2 unresolved tag or digest.

### `cleanup --builder NAME`

Removes the builder `NAME` by exact name; exit 0 when it does not exist.
