# Self-hosted CI runners

By default, `.github/workflows/ci.yml` runs on GitHub-hosted `ubuntu-latest` runners. To route runs
to a self-hosted runner pool, set the `CI_RUNNER` repository variable to your runner label; unset or
delete `CI_RUNNER` to fall back to `ubuntu-latest`.

Runner images and host setup are maintained outside this package (in `apps/build-runner/` in the
source monorepo) so the public repository carries no host-specific deployment scripts or mutable
image builds.
