# Principle Tags

> One tag per constraint. If you can't write a test for it, it's not a tag — it's a guideline.
> Tags are enforced at CI. Guidelines go in the constitution.

## Active Tags

*Tags activated for this project. Violation is a build failure, not a warning.*

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[NOLOG]` | No secrets, tokens, or credentials in logs/transcripts/payloads | `tests/test_telemetry_projection.py::test_whitelist_real_run_record`; ledger `redact()` tests |
| `[IMMUT]` | Audit/event logs are append-only, never modified | `tests/test_telemetry_exporter.py::test_sent_journal_is_append_only` |
| `[BRKR]` | Circuit breaker / resilience wrapper on all external egress | `tests/test_telemetry_exporter.py::test_exhausted_retries_dead_letter_with_one_log_line` (outbox backoff → dead/) |
| `[ZVAL]` | All outbound documents validated with schema before egress | `tests/test_telemetry_schema.py::test_validate_payload_matches_jsonschema` |
| `[AUDIT]` | All state mutations emit an audit event | `tests/test_telemetry_exporter.py::test_delivery_appends_journal` (sent.jsonl per export) |
| `[VERSN]` | All API/data contracts versioned | `tests/test_schemas.py` drift gate (dk.pack/run/mesh.v1) |
| `[PRIVY]` | Telemetry payloads are a total whitelist projection — no hostname, username, absolute path, transcript, diff, file content, gate tail, reviewer text; remote only as hash | `tests/test_telemetry_projection.py::test_whitelist_real_run_record` (real record w/ client path + credential-shaped string) |
| `[DETCH]` | Network egress is always out-of-process — a hung endpoint can never delay a command beyond the spawn | `tests/test_telemetry_exporter.py::test_hung_endpoint_delays_only_the_spawn`; `test_kill_switch_zero_side_effects` |
| `[IDMPT]` | All write operations are idempotent — no task executed twice, no duplicate blocker rows, no empty commits | `tests/test_implement_engine.py::test_resume_rerun_skips_landed_tasks`; `test_blockers_append_is_idempotent_by_identifier`; `test_deferred_task_with_no_diff_makes_no_commit` |
| `[TESTE]` | All public interfaces have tests — every pipeline change ships with its unit tests | `tests/test_implement_engine.py` (FR-015 suite: deferred-with-diff commits, blockers.md preservation, empty-done rejection, resume land-skip) |

*Tag activation recorded in `.dk/memory/decisions.md` (D008).*

> **Distributor preset**: when `.dk/distributor.yaml` exists, copy these rows into the table above to enable CI-enforced multi-model dispatch constraints. Each one already has a referenced test in `.dk/distributor/tests/`.
>
> ```
> | `[TYPED]` | Strict typing — no `Any` escape hatches in dkd.* | mypy --strict on .dk/distributor/src/ |
> | `[NOLOG]` | No API keys, secrets, or PII in logs/transcripts | tests/test_safety.py |
> | `[DRYBK]` | --dry-run mandatory on dkd run | tests/test_loop_with_mock.py::test_dry_run_makes_no_writes |
> | `[TESTE]` | Every public function in dkd.* has a test | coverage gate ≥85% |
> | `[NOPSH]` | Dispatcher source MUST NOT call `git push` | tests/test_safety.py::test_no_git_push_in_source |
> | `[NOMDL]` | Commit subject/body MUST NOT contain LLM model names | tests/test_commit.py::test_no_model_names_leak |
> | `[FAMLY]` | Reviewer's family:* MUST differ from implementer's | tests/test_reviewer.py::test_family_separation_enforced |
> | `[CHEAP]` | setup/test routes start on a `cheap`-tagged alias; every escalation chain only climbs in price and stays on one provider | tests/test_default_routes_are_cost_first.py |
> | `[ATTRB]` | Commits use Dkify identity + canonical trailer | tests/test_commit.py::test_author_and_trailer_pinned |
> ```

## Available Tags

*Universal starter tags. Activate what applies to your project.*

### Code Quality

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[TYPED]` | Strict typing — no `any` or equivalent escape hatches | Type checker strict mode |
| `[NOLOG]` | No secrets, tokens, or credentials in logs | Grep log statements for key patterns |
| `[DRYBK]` | Dry-run mode required on destructive actions | Test: `dryRun: true` no-ops |

### Security & Compliance

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[NCMPL]` | No PII/PHI in client storage (localStorage, sessionStorage) | Grep for storage access in src/ |
| `[AUDIT]` | All state mutations emit an audit event | Test: assert audit call on every write |
| `[RBAC]`  | Every endpoint has explicit role/permission assertion | Middleware test: unauthenticated → 401 |
| `[VERSN]` | All API contracts versioned | Routes must include `/v{n}/` prefix |
| `[HIPAA]` | No ePHI outside encrypted, access-controlled storage | Audit log check; storage class validation |

### Architecture

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[SEGMN]` | All data access scoped to tenant/org/user segment | Queries must include scope parameter |
| `[BRKR]`  | Circuit breaker on all external service calls | Wrapper required; raw fetch/axios banned |
| `[STRM]`  | LLM/streaming responses — no blocking await on bodies | No `await response.json()` on stream |
| `[ZVAL]`  | All API inputs validated with schema (Zod, etc.) | No raw `req.body` access without parse |
| `[IMMUT]` | Audit/event logs are append-only, never modified | Write test: attempt delete → must reject |

### Frontend

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[NOHYD]` | No SSR/client hydration mismatch | `useEffect`-gated renders; Playwright check |
| `[LATBK]` | Interaction response < 200ms before streaming starts | Lighthouse CI budget + timing test |
| `[A11Y]`  | WCAG 2.1 AA compliance on all interactive elements | axe-core integration test |
| `[CNTXT]` | Components must not break React context chain | Integration test: render in full provider tree |

### Infrastructure

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[GITOP]` | All infra changes via GitOps — no manual apply | ArgoCD sync required; manual kubectl → alert |
| `[SECRT]` | No secrets in manifests — secrets manager only | Grep for hardcoded keys in YAML → fail |
| `[PKI]`   | All internal TLS via CA — no self-signed certs | cert-manager issuer annotation required |

## Usage

Annotate code, tests, and commits with active tags:

```
// File headers
// [TYPED][AUDIT][SEGMN]
// UserService — handles user CRUD with org scoping

// Test names
describe('[AUDIT][SEGMN] UserService', () => {
  it('[AUDIT] emits event on user creation', () => { ... })
  it('[SEGMN] rejects cross-org access', () => { ... })
})

// Commit messages
feat(users): add org-scoped user service [TYPED][AUDIT][SEGMN]
fix(auth): remove localStorage token cache [NCMPL]
```

## Adding New Tags

1. Name it — 3-6 chars, UPPERCASE, self-describing
2. Define it — one sentence, unambiguous
3. Write the CI check first — enforcement before usage
4. Add to Active Tags above
5. Run `dkify context refresh` to propagate

<!-- dk:generated:begin — edited by dkify; your notes outside this block are preserved -->

# Principle Tags

Generated from `.dk/tags.yaml`. Edit that file — this one is rewritten. `dkify tag check` runs what these rows claim.

## Active Tags

| Tag | Principle | Enforcement | Severity |
|-----|-----------|-------------|----------|
| `[NOLOG]` | No secrets, tokens, or credentials in logs | grep: absent | error |
| `[FROZN]` | Frozen wire contracts stay byte-identical | git diff --quiet v3.0.0rc2 -- schemas/dk.execution.v2.json schemas/dk.run.sync.v2.json schemas/dk.run.v2.json schemas/dk.routing.v1.json | error |

## Available Tags

| Tag | Principle |
|-----|-----------|
| `[NOLEAK]` | Private-source content never reaches an outbound destination |
| `[TYPED]` | Strict typing — no escape hatches |
| `[TESTD]` | Every behaviour change carries a test |
| `[NOTODO]` | No TODO or FIXME left in shipped source |
| `[NOHRN]` | dkify never writes under an app's harness/ directory |

## Efficiency budgets

What the harness spends, rather than how the code looks. `hard` is refused at the point of spending; `scored` is measured afterwards from the run transcript.

| Budget | Constraint | Enforcement |
|--------|------------|-------------|
| `[SPEND]` | usd_per_run: 5.0, usd_per_feature: 50.0, usd_per_day: 200.0 | hard |
| `[MDLFL]` | docs {'max_tier': 'cheap'}, test {'max_tier': 'mid'}, setup {'max_tier': 'mid'}, code {'min_tier': 'mid', 'max_tier': 'premium'}, review {'min_tier': 'mid'} | hard |
| `[PARLL]` | max_workers: 4, max_worktrees: 4 | hard |
| `[CTXBG]` | max_files_read_per_task: 25 | scored |
| `[REREAD]` |  | scored |

<!-- dk:generated:end -->
