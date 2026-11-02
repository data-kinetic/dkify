# Upgrade, installation and identity

What is true of installation and movement between builds after the 3.20 clean break. The reviewed plan/apply/resume/
rollback engine that used to live here is gone; `UPGRADING.md` is the human route.

- `install.sh` force-installs the chosen ref (`uv tool install --force`) and then runs noninteractive `setup --sync-all`; it never went through the retired upgrade engine and needs no change. [src: install.sh @ cec806b]
- An installation's identity is `src/dkify/_build.json`, written by `install.sh` with `sha`, `ref` and `repository`; `build_receipt()` returns `None` for an unstamped checkout and `{}` for an invalid stamp. [src: src/dkify/__init__.py::build_receipt @ cec806b]
- `dkify upgrade` takes `--check`, `--ref` and `--path` only: no flag targets the stamped source, `--ref` overrides the ref, `--path` replaces the source; an unknown ref, a missing path or an unstamped installation exits 2 and changes nothing. [src: src/dkify/upgrade.py::register @ cec806b]
- An apply runs `uv tool install --force --quiet --python 3.14` for the target and then the newly installed binary's `setup --sync-all`; dkify itself writes no installation file. [src: src/dkify/upgrade.py::run @ cec806b]
- A repository ref resolves through `git ls-remote` on `refs/tags/<ref>` then `refs/heads/<ref>`, so a tag wins over a branch of the same name; a full commit is used as given. [src: src/dkify/upgrade.py::remote_commit @ cec806b]
- The share-byte helpers — `_content_digest`, `share_digest`, `legacy_share_receipt`, `UPSTREAM` — are owned by the module that publishes the share. [src: src/dkify/scaffold.py @ cec806b]
- Central-share freshness compares `VERSION` and, when a stamp exists, the build receipt's commit and repository too. [src: src/dkify/paths.py::central_current @ cec806b]
- `dkify --help`, usage and errors flush their message inside the command, so a reader that left ends the process by SIGPIPE like every other command instead of exiting 0. [src: src/dkify/cli.py::Parser @ cec806b]
- One canonical body per command in `share/commands/<name>.md` renders to the Claude Code, Codex and OMP skill trees; `dk-upgrade` now teaches the reinstall and hands off to `dk-memory-audit`, which stays recommendation-only. [src: src/dkify/share/commands/dk-upgrade.md @ cec806b]
- The hook shim `~/.dk/bin/dkify` is one `exec <tool venv python> -m dkify` line written by setup, so every registered repo's hooks run the one machine install. [src: src/dkify/scaffold.py @ cec806b]
