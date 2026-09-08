# Installing dkify

`dkify` is a Python CLI. It installs as an isolated tool, and every project it scaffolds
is detached from the install — the templates ship inside the wheel, so you can move or
delete this checkout afterwards.

## The short version

```bash
# from a clone
git clone https://github.com/data-kinetic/dkify && cd dkify && ./install.sh

# or piped, which needs no clone
curl -fsSL -H "Authorization: Bearer $(gh auth token)" \
  https://raw.githubusercontent.com/data-kinetic/dkify/main/install.sh | bash
```

Both end at the same place. `install.sh` prefers `uv`, falls back to `pipx`, then to
`pip` with a warning that pip is not isolated.

## Why the piped form needs a header

`data-kinetic/dkify` is an **internal** repository. An anonymous request to
`raw.githubusercontent.com` returns **404**, not 401 — which reads as "no such
repository" and sends people looking for a typo rather than at their credentials.

The `Authorization` header above is what makes it a 200. `gh api` works too:

```bash
gh api repos/data-kinetic/dkify/contents/install.sh \
  -H "Accept: application/vnd.github.raw" | bash
```

## What the script decides for you

**Where to install from.** If `install.sh` sits next to dkify's own `pyproject.toml`, it
installs that working tree. Piped, there is no checkout, so it installs from git.

> The test is the presence of `pyproject.toml`, not `$0`, because `${BASH_SOURCE[0]}` is
> *unbound* when the script is piped — and under `set -u` that aborted on line 4 before
> anything ran. That is what stopped the piped form working at all.

**Which transport.** In order:

| | |
|---|---|
| `DKIFY_GIT_URL` | if you set it, it wins |
| https via `gh auth token` | whoever is installing almost certainly has `gh` set up, and it needs no ssh key |
| ssh | `git+ssh://git@github.com/data-kinetic/dkify@main` |

The token is interpolated into the clone URL and never echoed.

## Pinning a version

```bash
DKIFY_REF=v2.0.0 curl -fsSL -H "Authorization: Bearer $(gh auth token)" \
  https://raw.githubusercontent.com/data-kinetic/dkify/main/install.sh | bash
```

`DKIFY_REPO` points at a fork; `DKIFY_REF` at a tag, branch, or sha.

## Verifying

```bash
dkify --version
dkify agents list      # which agent CLIs are installed, and what each can do
```

`install.sh` warns if another `dkify` shadows the one it just installed — a stale
`pip install -e .` in a pyenv or conda environment wins on PATH, and you would silently
keep running a different build.

## Requirements

- **Python 3.11+.** 3.10 is end-of-life in October 2026, and `dkify.agents.codex` reads
  TOML at import, which is stdlib from 3.11.
- **git**, for feature branches and worktrees.
- At least one agent CLI, if you want to run commands rather than only emit them. See
  [agents.md](../tech/agents.md).

## Uninstalling

```bash
uv tool uninstall dkify     # or: pipx uninstall dkify
```

Nothing in a scaffolded project depends on the install staying present, except the
commands that shell out to `dkify` itself.
