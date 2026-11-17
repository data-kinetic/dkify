# The CI runner pool lives in the monorepo now

The image, the slot loop, the network rules, the systemd template and the host install for the self-hosted
`trinity` pool are authored in one place: **`apps/build-runner/`** in the `dk` monorepo. This directory is a
pointer — nothing here builds or installs anything.

It used to carry a second copy of all of it, plus an `install.sh` that rebuilt the image on the host and a daily
timer that refreshed it from upstream `actions/runner`. That copy drifted: its `FROM` stopped being digest-pinned
and it lacked the monorepo's Node, `corepack` and `uv` steps, so the same gate could run on two different images
depending on which copy a host had.

- Start at `apps/build-runner/README.md`: the committed digest and slot count, the pin bump, and the host commands.
- A host runs a published digest only (`[PINIMG]`); no shipped file compiles an image or fetches a runner release.
