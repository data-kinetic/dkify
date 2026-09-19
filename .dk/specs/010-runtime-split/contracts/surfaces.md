# Contract — authoring surface vs execution image

Two artefacts, one source (D204). Neither is a copy of the other.

## Source of truth

`templates/commands/<name>.md` — frontmatter is the declaration
(`commands.py`). Everything below is rendered from it.

## Artefact A — the authoring surface

**Who reads it:** a human, and an agent CLI in an interactive session.
**Optimised for:** load time and legibility.

| Path | Class | Notes |
|---|---|---|
| `.dk/commands/<name>.md` | canonical | agent-neutral; what headless execution and `dk-auto` delegate to |
| `.dk/commands/reference/<name>/*.md` | canonical | progressive disclosure; already exists |
| `.claude/skills/<name>/SKILL.md` | rendered | pointer or copy per FR-111 |
| `.cursor/commands/<name>.md` | rendered | " |
| `.codex/prompts/<name>.md` | rendered | " |
| `.goose/recipes/<name>.yaml` | rendered | " |
| `CLAUDE.md` / `AGENTS.md` / `.goosehints` / … | generated block | duplication is deliberate (FR-112) |

**Measured 2026-09-19** (`~/hydrogen`): canonical bodies 101 KB; each agent
render ~102 KB; `dk-plan` alone is 4 copies / 29 KB. Always-on context is
5.5 KB of skill descriptions plus a 6 KB `CLAUDE.md` — about 3k tokens, and
**not** the problem.

**Budget (FR-110):** per-command canonical size ceiling; overflow goes to the
reference bundle. `commands.py` already records why the bundle exists —
`dk-debug` was 18 KB and `dk-stage` 15 KB, loaded in full on every invocation.

## Artefact B — the execution image

**Status: already built.** `deploy/dkify/Dockerfile`, produced on every push to
`main` by `.github/workflows/build-runner.yaml` and published to GHCR pinned by
the 40-char source sha (never a moving tag — DA-15).

It is deliberately two things at once, and the Dockerfile says why:

- a **runnable sealed CLI** (`ENTRYPOINT ["dkify"]`), and
- a **wheel depot** at `/dkify/dist/*.whl`, so a consumer host can `pip install`
  the exact pinned bits into *its own* venv.

That second role is the answer to the 123 MB question. `dkify tag check` shells
out to `make`/`mypy`/`pytest` against the consumer's tree and venv (`DK_VENV` is
a make knob, `.dk/make/common.mk:38`), so it cannot run against a host-built
venv from inside a container with a different Python layout. The image therefore
ships the wheel rather than an interpreter for the project to adopt — and the
build context excludes Git metadata, credentials, virtual environments and local
state outright.

It also asserts its own provenance at build time: the installed wheel's
`_build.json` sha must equal `DKIFY_SOURCE_SHA`, must equal the depot wheel's,
and must equal `/opt/dkify/runner-pin`.

**So this spec adds nothing here.** FR-109's only job is to confirm the
`DK_VENV` seam is not regressed by the Phase 3 surface work.

## The seam

Already present and load-bearing — reuse it, do not replace it:

```python
# pipeline/gates.py:113
venv = Path(environment.get("DK_VENV") or root / ".dk" / ".venv")
# pipeline/implement.py:365
gate_env["DK_VENV"] = str(venv)
```

`gates.py:85` records the reason it exists: a tool under `.dk/.venv` in a git
worktree (which has no venv) exits 127. A sandbox is the same shape of problem.

| Mode | `DK_VENV` |
|---|---|
| local | unset -> `.dk/.venv` |
| worktree (swarm) | set by `implement.py` to the project venv |
| headless image | set to `/opt/dk/venv` |

## What travels, and how

| Artefact | Transport | Committed |
|---|---|---|
| spec, plan, tasks, memory | git | yes |
| task execution state | ledger + `dk.result.v1` -> `work_items` (spec 009) | no |
| run transcript | `.dk/runs/` | no |
| telemetry projection | `dk.run.sync.v1` -> Carbon | no |

A headless run does **not** come home through git (D208). That is why
[009](../../009-config-state-authority/) Phase 5 is a prerequisite: without
write-through, a sandbox run and a committed checkbox disagree by default.
