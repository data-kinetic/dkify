# Data model: 675-release-image

No database. Two shared artefacts: the release record (a consumer contract) and the pinned inputs (in the tree).

## Release record — `dk.release-image.v1`

Written by `scripts/release_image.py record` as `image.json`; published in the 90-day `release-image-record` run artifact alongside notes; the same digest appears in the run summary. JSON Schema 2020-12 at `schemas/dk.release-image.v1.json` (`$id` `https://schemas.datakinetic.com/dkify/dk.release-image.v1.json`), checked by its own test with a hand-written validator for exactly the keywords it uses (main has no JSON Schema library; the same approach as `tests/unit/test_run_v3_contract.py`, and the same refusal of any keyword the validator does not implement). Keys are written sorted, two-space indented, with a trailing newline.

| Field | Type | Rule |
|---|---|---|
| `schema` | string | const `dk.release-image.v1` |
| `image` | string | const `ghcr.io/data-kinetic/dkify` |
| `version` | string | `^\d+\.\d+\.\d+$` |
| `tag` | string | `"v" + version` |
| `commit` | string | `^[0-9a-f]{40}$` |
| `digest` | string | `^sha256:[0-9a-f]{64}$` — the multi-platform index |
| `reference` | string | `image + "@" + digest` (what to pin) |
| `tags` | array of string | exactly `[tag, commit]` |
| `platforms` | array of `{platform, digest}` | exactly `linux/amd64` and `linux/arm64`, in that order; digests as above |
| `created` | string | date-time, UTC, the commit's time (= the `created` label) |
| `reproduced` | object `{builds, digest}` | `builds` ≥ 2; `digest` equals `digest` |
| `wheel` | string | `/dkify/dist/dkify-<version>-py3-none-any.whl` |
| `run` | string | URL of the workflow run that published it |
| `attestations` | object, optional | `provenance`: URL; `sbom`: object of platform → URL |

`additionalProperties: false` at the top level. A new field is a new schema version (`v2`), never an edit of v1.

### Example

```json
{
  "attestations": {
    "provenance": "https://github.com/data-kinetic/dkify/attestations/1234567",
    "sbom": {
      "linux/amd64": "https://github.com/data-kinetic/dkify/attestations/1234568",
      "linux/arm64": "https://github.com/data-kinetic/dkify/attestations/1234569"
    }
  },
  "commit": "0123456789abcdef0123456789abcdef01234567",
  "created": "2026-10-20T12:00:00Z",
  "digest": "sha256:<64 hex>",
  "image": "ghcr.io/data-kinetic/dkify",
  "platforms": [
    {"digest": "sha256:<64 hex>", "platform": "linux/amd64"},
    {"digest": "sha256:<64 hex>", "platform": "linux/arm64"}
  ],
  "reference": "ghcr.io/data-kinetic/dkify@sha256:<64 hex>",
  "reproduced": {"builds": 2, "digest": "sha256:<64 hex>"},
  "run": "https://github.com/data-kinetic/dkify/actions/runs/123",
  "schema": "dk.release-image.v1",
  "tag": "v3.9.0",
  "tags": ["v3.9.0", "0123456789abcdef0123456789abcdef01234567"],
  "version": "3.9.0",
  "wheel": "/dkify/dist/dkify-3.9.0-py3-none-any.whl"
}
```

## Release notes (`notes.md`)

Generated from the record, in this order: `# dkify X.Y.Z — image`; the pin as a code block (`ghcr.io/data-kinetic/dkify@sha256:…`); a table of platform → digest; how to run it (`docker run --rm ghcr.io/data-kinetic/dkify@sha256:… --version`), mount a repository, and install its wheel (`docker create` + `docker cp /dkify/dist/.` + `pip install`); how to verify (`gh attestation verify oci://…@sha256:… -R data-kinetic/dkify --source-ref refs/tags/vX.Y.Z`); links to the commit, the run, `image/README.md` and the CHANGELOG section. No secret, token or user data.

## Pinned inputs

| Input | Where it lives | Identifier |
|---|---|---|
| Dockerfile frontend | `image/Dockerfile` `# syntax=` | image `@sha256` |
| Base image | `image/Dockerfile` `ARG PYTHON_IMAGE` | tag `@sha256` |
| uv | `image/Dockerfile` `ARG UV_IMAGE` | version (= `.github/uv-version.toml`) `@sha256` |
| OS packages | `image/Dockerfile` `ARG DEBIAN_SNAPSHOT` | `YYYYMMDDTHHMMSSZ` (snapshot.debian.org) |
| Build backend | `image/build-constraints.txt` | `==` versions with `--hash` |
| Runtime deps | `uv.lock` | versions with hashes |
| BuildKit, binfmt | `image/builder.toml` | image `@sha256` |
| Actions | the three workflows | 40-hex commit + `# vX.Y.Z` |

State: a pinned input changes only by a commit that moves it; `image/README.md` says how to move each one and what to re-run.
