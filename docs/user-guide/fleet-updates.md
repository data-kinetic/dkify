# Fleet updates and repository proposals

`dkify fleet upgrade` uses an explicitly accepted `dk.release-baseline.v1` manifest.
It no longer installs a developer checkout or pulls Git. `--repo` only selects the
repository whose `fleet.baseline_manifest` configuration is read. A manifest can also
be selected with `--manifest` or `DK_RELEASE_BASELINE`.

The baseline must pass the existing certification and compatibility checks and contain:

```json
{"artifacts":{"dkify_wheel":{"url":"https://releases.example/dkify-2.1.0-py3-none-any.whl","sha256":"sha256:<64 lowercase hex characters>"}}}
```

The wheel must carry `dkify/_build.json` with the same source SHA and version as the
accepted baseline. A local wheel path is supported for offline delivery; use absolute
paths in scheduled manifests. Acceptance is explicit configuration of this manifest,
not discovery of the newest Git commit. Release publishers must attach the actual
wheel digest after building; a candidate baseline cannot authorize installation.

```bash
dkify fleet upgrade --manifest /absolute/path/accepted.json --check
dkify fleet upgrade --manifest /absolute/path/accepted.json
dkify fleet rollback
```

Update downloads and verifies the wheel, creates a separate environment at a permanent
path, installs preserved extras, checks dependency consistency and package provenance,
and runs command/conformance checks before atomically switching the managed launcher
at `~/.local/bin/dkify`. `runtime` is the first-install default; repeated `--extra`
options explicitly replace the selection. Previous environments remain available for
rollback. Failures before activation retain the active binary. A process using the
managed fleet session holds a shared installation lease, so promotion defers while
managed work or another update is active. Unmanaged processes are not inventoried.

State and environments live under `~/.local/share/dkify/update`; `DKIFY_UPDATE_HOME`
overrides that directory. Check PATH order if another executable shadows
`~/.local/bin/dkify`. Repository contents are never upgraded by the global updater.

Scheduling is opt-in, per user, and daily with a randomized delay on systemd:

```bash
dkify fleet schedule --manifest /absolute/path/accepted.json
dkify fleet schedule --manifest /absolute/path/accepted.json --enable
dkify fleet schedule --manifest /absolute/path/accepted.json --disable
```

The first command previews the systemd user units or macOS LaunchAgent without writing
or enabling anything. The explicit enable/disable forms use the platform service
manager. No schedule is installed by `init` or repository `upgrade`.

`dkify upgrades scan /path/to/repo ... --json` emits a read-only proposal for every
repository, including installed packs, all artifact classifications, dropped commands,
and the full `upgrade --check --diff --packs` verdict covering runtime/configuration
and rehoming checks. `--core-only` narrows coverage explicitly. Exit codes are 0 current,
1 proposal available, 2 incomplete/error. Apply a reviewed proposal separately with
`dkify upgrade --packs` in its repository; user edits retain normal ownership rules.

Fleet watch and stability default to the current repository. Configure a portable
roster or pass repeated `--repo name=path[=owner/repo]` options:

```yaml
fleet:
  repos:
    - carbon=../data-kinetic-carbon-monorepo=data-kinetic/data-kinetic-carbon-monorepo
    - dkify=../dkify=data-kinetic/dkify
```

Relative paths resolve from the current repository. Git worktrees are recognized.
Repository probes run with bounded concurrency, timeouts and observation timestamps;
a failed probe is unconfirmed rather than current. Watch suppresses unchanged active
findings, but reports changed evidence or recurrence after recovery. Its historic
first-seen ledger remains available.

Release operators can prepare the installation artifact after the existing build
provenance stamping and wheel build have completed:

```bash
dkify fleet prepare-artifact --manifest /releases/certified-baseline.json \
  --wheel /releases/dkify-2.1.0-py3-none-any.whl \
  --url https://releases.example/dkify-2.1.0-py3-none-any.whl \
  --output /releases/accepted-with-wheel.json
```

This verifies the wheel marker against the already certified baseline and computes
its actual SHA-256. It preserves every acceptance record; it does not certify a
candidate. The output must not already exist. Publish that exact wheel and enriched
manifest through the release system, then explicitly configure its accepted URL.
The helper does not publish or replace the accepted release by itself.
