# Example: `ci` as the first catalog harness

The customer-intelligence system is the heaviest pack and the one a
product will actually call, schedule, and share storage for. If the
catalog cannot represent `ci`, it cannot represent the others.

Canonical install unit: `templates/packs/ci` (dkify).  
Upstream name still in `config.example.yaml`: `dk-customer-intelligence`.

---

## What it is

A cited World Model of at-risk drugs: LOE cliffs, erosion, named
buyers, competitive threats, archetype-specific plays. Surfaces:
Metabase boards, per-drug HTML/PPTX decks, HubSpot sync, structured
JSON export.

Non-negotiable domain contract: **cited-or-GAP**. The catalog must
not provide a “just make the number up” command.

---

## Catalog projection (target)

| Command | kind | network | resumable | schedule |
|---|---|---|---|---|
| `ci.setup` | setup | none | no | manual |
| `ci.discover` | deterministic | allowlist | no | manual |
| `ci.run` | deterministic | none | yes | cron |
| `ci.acquire` | deterministic | allowlist | yes | manual |
| `ci.enrich` | agentic | allowlist | yes | none |
| `ci.materialize` | export | none | no | cron |
| `ci.target` | agentic+det mix | allowlist | no | none |
| `ci.deck` | agentic | allowlist | no | manual |
| `ci.export` | export | none | no | manual |
| `ci.gaps` | deterministic | none | no | manual |
| `ci.verify` | deterministic | none | no | manual |
| `ci.sync` | export | allowlist | no | manual |
| `ci.dashboard` | serve | none | no | manual |

`ci.target` is an end-to-end verb (`add` / `stage` / `promote`). Mark
`schedule: none` — it is an operator action, not a nightly job.

---

## Call paths after adaptation

**Skill (already works):**

```
/ci.run all
/ci.materialize
/ci.deck --top 5
```

**API (new):**

```http
POST /v1/runs
{ "schema": "dk.pack.run.v1", "pack": "ci", "command": "ci.run", "arguments": "all" }

POST /v1/runs
{ "schema": "dk.pack.run.v1", "pack": "ci", "command": "ci.run", "arguments": "--resume" }

POST /v1/runs
{ "schema": "dk.pack.run.v1", "pack": "ci", "command": "ci.materialize" }
```

**Schedule (new):**

```yaml
# .dk/schedules/nightly-ci-run.yaml
pack: ci
command: ci.run
arguments: "--resume"
cron: "0 2 * * *"
timezone: America/Chicago
```

```yaml
# .dk/schedules/nightly-ci-materialize.yaml
pack: ci
command: ci.materialize
cron: "0 3 * * *"
```

**Consume (exists, must become declared):**

`gtm.targets` → `dk_runtime.connectors.customer_intelligence.fetch`:

1. `GET {base}/companies`, `/targets` if `api.enabled`
2. else artifacts under `artifacts_dir`
3. `source` recorded honestly

After FR-016: `gtm.requires.consumes: [ci]` and `ci.read_model` as in
the addendum. `POST /v1/runs` for `gtm.targets` 412s if CI has no live
snapshot and no artifacts.

---

## Shared storage

```
dkify services up postgres
dkify services provision <project> ci
# DB role: <project>/ci
# Metabase: shared process, boards from ci.dashboard
# Fallback: .dk/packs/ci/data/ci.db
```

Live snapshot is append-only. Fixture runs must not become the
`read_model` `gtm` binds. Catalog `snapshot: live` is the envelope for
a rule `ci` already implements.

---

## Session meaning

Not a chat. Resume = `data/run/state.json` first non-✅ stage, plus
the snapshot id the ranking is pinned to (`config.yaml: project.snapshot`).

`GET /v1/runs/{id}` should surface that token as `session.resume` so a
caller can pass it back without knowing the file layout.

---

## Plugin export contents

```
ci/plugin.json
ci/mcp.json                 # hubspot placeholder or skipped
ci/skills/ci.run/SKILL.md
ci/skills/ci.enrich/SKILL.md
… one per commands/*.md
ci/pack.yaml
```

No `runtime/ci/*.py`, no `data/run`, no API keys, no deck PII beyond
what is already in the skill text (skills describe process, not the
universe).

---

## What would be a failed adaptation

- Wrapping `ci` as a HarnessRouter “custom harness” (instructions +
  MCP on Claude Code) and calling that the catalog.
- Standing up a permanent FastAPI inside the pack and making dkify
  special-case `localhost:8000`.
- Letting `gtm` keep an undeclared HTTP scrape while the catalog
  pretends `consumes` is complete.
- Scheduling `ci.enrich` nightly without `allow_agentic` (cost +
  fabrication risk).
