# Local build evidence: 675-release-image

Machine: macOS, Docker Desktop (server 28.5.1), `docker buildx` v0.29.1-desktop.1 (>= 0.13).

## T001 - what the gates and bounded builds need (2026-10-18)

- buildx client v0.29.1 satisfies the >= 0.13 requirement.
- A `docker-container` builder from `moby/buildkit:v0.33.1@sha256:cec9f139...` (research.md R10) was created with
  `--driver-opt cpuset-cpus=0-1`, bootstrapped (BuildKit v0.33.1, platforms linux/amd64 and linux/arm64 listed) and
  removed by its exact name (`dkify-675-t001-75580`); `docker buildx ls` shows none left.
- The pytest gate runs at 2 workers: `PYTEST_XDIST_AUTO_NUM_WORKERS=2 dkify task verify <T>`.
- Shared machine: every build runs inside `verify-slot`; builders, containers and images carry the `dkify-675-` prefix
  and are removed by exact name; no prune; nothing that quits or restarts Docker Desktop.

## T008 - the definition and the script, for real (2026-10-18, commit 8bd24749046c, version 3.8.1)

Run through `verify-slot`, builders `dkify-675-<pid>-<n>` with `cpuset-cpus=0-1`, images `dkify-675:arm64|amd64`;
all removed by exact name afterwards (0 builders and 0 images left). Host: arm64 Mac, so amd64 is emulated.

| Proof | Result | Time |
|---|---|---|
| `verify-reproducible --platform linux/arm64 --cpuset 0-1` (two cacheless builds, two fresh builders) | equal: `sha256:857bfcb09ef31cba9f9977dfe46d59daeb5f97f753da1107ff211cde6486ed27` | 73 s for both |
| `build --load` + `smoke`, linux/arm64 | 6 of 6 checks ok (version, help, user, init-default-user, init-any-uid, wheel-depot); loaded image `sha256:9c168cc7...` | 33 s |
| `build --load` + `smoke`, linux/amd64 (emulated) | 6 of 6 checks ok; loaded image `sha256:f8a52b5a...` | 48 s |

`dkify --version` in the image printed `dkify 3.8.1 (8bd24749046c)`; `/dkify/dist/` held exactly
`dkify-3.8.1-py3-none-any.whl` whose `_build.json` sha is the commit. Log:
`~/.local/share/dk-chief-of-staff/runs/dkify-675-proof1.log`.
