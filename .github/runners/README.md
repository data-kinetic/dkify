# Self-hosted CI runners (trinity)

GitHub-hosted runners give this org only about two concurrent jobs, so most matrix jobs wait until
they are cancelled. These files run a small pool of our own runners on trinity. Each job gets a
fresh container that is thrown away afterwards: a just-in-time runner, registered for one job.

| File | What it does |
|---|---|
| `Dockerfile` | the official `actions-runner` image plus git, CA certificates and `gh` (checksum-verified), pinned by version |
| `dk-runner.sh` | one slot: get a jit config from the GitHub API, run the job's container, clean up, repeat |
| `dk-runner-net.sh` | the `dk-runners` Docker network, limited to the internet only (see Safety) |
| `dk-runner@.service` | systemd template, one unit per slot, pinned to its own cores |
| `dk-runner-update.sh` + `.timer` | daily: rebuild the image when `actions/runner` releases (used from the next job; no restart) |
| `install.sh` | install, update (re-run it) or `--uninstall` on trinity |

## Set up

1. **Create the token.** An org owner creates a fine-grained PAT, with the resource owner set to
   `data-kinetic` and the organization permission **Self-hosted runners: read and write**, and
   nothing else. Store it in Doppler as `GH_RUNNER_TOKEN`, or put it in the env file.
2. **Restrict the runner group** (org settings → Actions → Runner groups → Default). Allow only
   `data-kinetic/dkify`, or put the runners in their own group and set `RUNNER_GROUP_ID`.
3. **Install on trinity:**
   ```bash
   ssh trinity
   git clone --depth 1 https://github.com/data-kinetic/dkify /opt/dkify-src   # or scp this folder
   cd /opt/dkify-src/.github/runners && ./install.sh             # writes /etc/dk-runner/env, stops
   $EDITOR /etc/dk-runner/env                                    # token source
   ./install.sh --slots 4
   ```
4. **Switch CI over:** repo settings → Secrets and variables → Actions → Variables, set
   `CI_RUNNER` to `trinity`. To go back to GitHub's runners, delete the variable. No code change
   either way.

## Operate

- **Logs:** `journalctl -fu 'dk-runner@*'`. Runners: org settings → Actions → Runners (`trinity-*`).
- **Runner version:** automatic. `dk-runner-update.timer` rebuilds the image within a day of each
  `actions/runner` release (GitHub stops sending jobs to a runner about 30 days behind). The
  `Dockerfile`'s `RUNNER_VERSION` is only the floor for a fresh install.
- **Change the scripts or the slot count:** re-run `./install.sh [--slots N]` while CI is idle (a
  restart cancels running jobs).
- **Health:** `.github/workflows/runner-heartbeat.yml` runs hourly while `CI_RUNNER=trinity`. If no
  trinity runner picks up its ping within 15 minutes, it opens (or comments on) an issue, and it
  closes that issue once a ping gets through again.
- **Size:** each slot owns 3 cores (pinned, so `pytest -n auto` runs 3 workers) and 8 GB
  (`RUNNER_CPUS`, `RUNNER_MEMORY`). Four slots use cores 0–11 at most, and only while jobs run.
  Cores 12–15 stay free for Mission Graph and the host. The job's workspace and `/tmp` are RAM
  disks (`RUNNER_TMPFS`, 4 GB cap each, used only as filled): on the overlay filesystem the
  suite was about 4× slower with three jobs running.

## A dedicated slot

A slot can carry its own labels instead of `RUNNER_LABELS`: add `RUNNER_LABELS_<n>=<label>` to
`/etc/dk-runner/env` and restart that slot (`systemctl restart dk-runner@<n>`) while it is idle. The
repo must also be in the runner group (org settings → Actions → Runner groups) and select the label
with `CI_RUNNER`. dk-alchemy-v3 had slot 4 as `trinity-dkav3` on 2026-10-20, then moved to a GitHub
4-core larger runner (three pinned cores were slower for its render-heavy suite); slot 4 is shared again.

## Safety

These runners execute code from pull requests, Copilot's cloud agent included. So:

- **One job per container.** Nothing carries over between jobs: no cache, no credentials, no
  workspace.
- **No Docker socket and no host mounts.** Containers run with `no-new-privileges` and a pids limit.
- **Internet only.** The `dk-runners` network drops traffic to trinity itself, to every other
  container (Mission Graph's postgres), and to private, link-local and tailnet (100.64.0.0/10)
  ranges.
- **The PAT can only register runners.** It is read from Doppler or a root-only file, and the
  per-job jit config is passed by environment, never on a command line.

Jobs that need Docker (for example `build-runner`) keep `runs-on: ubuntu-latest`. Only `ci.yml`
reads `CI_RUNNER`.
