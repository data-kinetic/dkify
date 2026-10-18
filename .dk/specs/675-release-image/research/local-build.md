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
