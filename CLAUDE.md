# dkify

**This repo is the tool, not a project built with it.**

`dkify` is a CLI that scaffolds `.dk/` into *other* repositories and renders a
command surface for each configured agent. The `.dk/` directory here is dogfooding
— dkify running against itself — so a change to `templates/commands/*.md` or
`src/dkify/scaffold/` changes what every downstream project receives, and a change
to this repo's own `.dk/specs/` is just this repo's spec work.

Read `.dk/specs/009-config-state-authority`, `010-runtime-split`,
`011-identity-and-attribution` and `012-one-routing-decision` before touching
config, the executor, commit attribution or routing. They are research kits, not
implemented work; 009 blocks 010 and 012.

Python 3.11+, `uv`. Tests: `.dk/.venv/bin/pytest -q`. The installer and the build
stamp both resolve their interpreter through uv rather than the system `python3`.

## Where this repo sits

Three repositories, three different jobs. All three contain a `.dk/` directory and
the same generated command block below, which makes them look interchangeable to an
agent. They are not.

```
  dkify  ──scaffolds──▶  a project (hydrogen, carbon, …)  ──reports to──▶  carbon
  the tool               the work happens here                             the control plane
                         agents run /dk-* commands                         (optional)
```

| repo | what it is | an agent here changes | never |
|---|---|---|---|
| **dkify** | the CLI. `dkify init` writes `.dk/` into another repo and renders a command surface for each configured agent | the scaffold, the CLI, the command templates, `.dk/specs/*` | treat its own `.dk/` as a user project — it is dogfooding |
| **a dkify project** | a repo that dkify scaffolded. `hydrogen` is one; `carbon` is also one | feature work, specs, and `.dk/` files it owns | hand-edit a generated file — `dkify upgrade` rewrites it |
| **carbon** | the control plane. NestJS API + Next.js app. Ingests run telemetry, serves the run and work-item surfaces | `apps/`, `packages/`, the Prisma schema | assume it is only a dkify project because it has a `.dk/` |

### Generated vs yours

`.dk/manifest.json` records every generated file with its hash. Anything listed
there is rewritten by `dkify upgrade`; anything else is yours. In these context
files the boundary is literal: content inside the `dk:generated` markers is
replaced, content outside is preserved — which is why this section lives up here.

### Connected, or not

A project reaches carbon only if it has been authenticated:

- `dkify auth status` — shows org, api base, subject, and where the token is stored
  (`~/.dk/credentials.json`, mode 0600, or the OS keyring)
- `DK_API_BASE` overrides the endpoint (default `https://api.datakinetic.com`);
  `DK_ORG_ID` and `DK_PROFILE` override org and profile
- The hosted mesh and enrollment speak DK-OS, which supersedes carbon as the control
  plane (#372): `{api_base}/v1/mesh/*` and `/v1/projects`, `/v1/fleet/*`, with the
  org as an `X-DKOS-Org: <slug>` header rather than `/orgs/:orgId/` in the path. The
  slug is not the Clerk org id. `dkify mesh init --mode on-http` stores it as
  `mesh.org_slug`, and `DK_ORG_SLUG` overrides it.
  `fixtures/contracts/dkos-mesh-client/v1.json` pins the client's wire. Operational
  run sync (`dkify runs sync`) posts `dk.run.sync.v2` to `/v1/run-sync` the same way
  (#480); `fixtures/contracts/dkos-run-sync/v1.json` pins it.
- **Not connected is the normal state.** Every `/dk-*` command works offline; the
  mesh and distributor ship off. Nothing here requires a control plane.

What carbon receives is a scrubbed projection, never source or prompts:
`POST /orgs/:orgId/harness/runs` is *telemetry ingest* — `dk.run.v1` records and
scorecards. It is **not** the execution path. Execution is
`POST /orgs/:orgId/runs/dispatch` plus a placement provider, and the worker that
actually runs a command is `python -m dkify.execution` inside a pinned image.
Confusing those two is a documented trap; see `contracts/vocabulary.md` in the
pack-harness-catalog spec.

<!-- dk:generated:begin — edited by dkify; your notes outside this block are preserved -->
@AGENTS.md

dkify's project context is `AGENTS.md`, imported above — one file for every agent.
<!-- dk:generated:end -->
