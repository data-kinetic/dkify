# Example: creating a new domain harness

A new harness is a pack. If you need a new service, a new venv, or a
new HTTP framework, stop.

Existing packs: do not use this file alone. Follow
[principles.md](../principles.md) and [migration.md](../migration.md)
so refactors match new packs.

---

## 1. Pick a slug

- `[a-z][a-z0-9-]{1,31}`
- Directory name **equals** `pack.yaml:slug`
- Commands **must** start with `<slug>.`

Do not name it `harness` or `uhp-*`.

---

## 2. Copy the tree

```
templates/packs/<slug>/
  pack.yaml
  bootstrap.md
  config.example.yaml
  memory/principles.md
  memory/decisions.md
  memory/sources.md
  memory/lessons.md
  commands/<slug>.setup.md
  commands/<slug>.run.md
  commands/<slug>.verify.md
  commands/<slug>.publish.md
  processes/setup.md
  processes/run.md
  processes/verify.md
  processes/publish.md
  runtime/<slug>/
    __init__.py
    __main__.py          # verb table only
  data/.gitkeep
  outputs/.gitkeep
```

`$ARGUMENTS` goes at the **end** of every command md (prefix cache).

---

## 3. Fill `pack.yaml` including addendum

Minimum five jobs (names may vary):

| Job | kind | schedule |
|---|---|---|
| setup | setup | manual |
| core | deterministic | cron or manual |
| gate | deterministic | manual |
| publish | export | cron |
| egress | export or serve | manual |

Declare `requires` honestly. Empty lists, not omitted lies.

If another pack will read you, declare `read_model` **before** they
add `consumes: [<slug>]`.

If you need HubSpot/Gmail, `consumes` is not the right field — use
`requires.mcp` and the `connectors` pack. Do not add a private
subprocess client.

---

## 4. Runtime rules

- `python -m <slug> <verb>` matches the command verb
- Import `dk_runtime`; do not copy connectors
- One interpreter: project `.dk/.venv`
- DB: `DK_PG_*` / `~/.dk/services/services.yaml` / pack env / SQLite
- Deterministic verbs: `network: none` or an allowlist you enforce
- Agentic verbs: degrade to GAP / explicit failure without keys
- Capabilities and catalogs live in YAML (`ci` pattern)

---

## 5. Appear in the catalog

No registration table. `available_packs()` picks you up when
`pack.yaml` validates.

Install: `dkify pack add <slug>`.  
Until installed: `installed: false`, not runnable.

---

## 6. Prove the contract

From the project root, after the adaptation exists:

```
GET  /v1/catalog/<slug>                    # commands match pack.yaml
POST /v1/runs  { pack, command: setup }
POST /v1/runs  { pack, command: run }
POST /v1/runs  { pack, command: verify }
POST /v1/runs  { pack, command: publish }
GET  /v1/packs/<slug>/plugin               # secret scan clean
```

If another pack consumes you:

```
POST /v1/runs { pack: <other>, command: <their verb> }
# 412 until publish has succeeded
```

---

## 7. Standalone repo (optional)

A GitHub repo may be the place you develop (as `dk-customer-intelligence`
is for `ci`). The **install unit** is still the pack directory that
lands in `templates/packs/<slug>` or is copied into `.dk/packs/<slug>`.

Export path: repo → pack tree → dkify templates.  
Not: repo → private FastAPI → undocumented ports.

---

## Anti-patterns

| Do not | Do |
|---|---|
| `docker-compose.yml` in the pack | `requires.services` + `dkify services` |
| `runtime/.venv` | `.dk/.venv` |
| Hand-written `plugin.json` | export from pack.yaml |
| `app.py` Flask on :8000 as the API | `/v1/runs` |
| Import another pack’s internals | `read_model` |
| Command `run` without a slug prefix | `foo.run` |
| Schedule agentic nightly by default | `schedule: none` + `allow_agentic` |
