# Contract: the tag catalog, major 1

Owner: dkify. Consumers: every dkify project; first adopters dk-os 020 T030 and dk-alchemy-v3 006 T021.
Status: planned for 3.11.0. Nothing here is released until 3.11.0 is tagged.

## 1. Data format (packaged `share/data/tags.toml`)

One file, read only from the dkify build (`tags.catalog()`), cached once per process. An entry is the existing tag
table plus two keys:

```toml
[tags.TYPED]
major = 1                                   # required for every entry; a meaning change is a new major
title = "…"
severity = "error"                          # the default; a reference may change it
params = ["typecheck", "no_any"]            # required consumer parameters (names: [a-z][a-z0-9_]{0,31})
fix = "…"
enforce = [
  { command = "{{typecheck}}", message = "…" },
  { command = "{{no_any}}", message = "…" },
]
```

- A second major of an id ships as `[tags."TYPED@2"]` beside `[tags.TYPED]`. None ships in 3.11.
- `{{name}}` is a placeholder; single braces never are. Substitution applies to `command`, `file_exists`, every
  scope glob and every `proven_by` item, never to `grep`, `unique` or `paths_exist` patterns or to messages.
  A list parameter named alone as a list item (`["{{tests}}"]`) is spliced; anywhere else a list is refused.
- Built-ins: `{{python}}` is the running dkify's interpreter (`sys.executable`), `{{dkify_data}}` the packaged
  `share/data` directory. Packaged parsers run as `{{python}} -I {{dkify_data}}/checks/<name>.py`.
- An unknown placeholder, a declared parameter the entry never uses, or a parameter value of the wrong type
  (string where the placeholder is a list item, or the reverse) is refused at load.

Fixtures: `share/data/tag-tests/<ID>/{control,violation}/`, and for a parameterised entry one
`share/data/tag-tests/<ID>/params.toml` that both fixtures use (stand-in commands that exercise the wiring; the
fixture tree, not the parameters, decides control vs violation). Prefer non-Python fixtures: every `.py` under
`src/dkify` counts against `CORE_LINES`. All fixture text is synthetic.

## 2. Consumer syntax and resolution

```toml
[tags.TYPED]
use = "dk/TYPED@1"
params = { typecheck = "pnpm -s run typecheck", no_any = "pnpm -s exec biome lint --only=suspicious/noExplicitAny ." }
severity = "error"                 # optional
scope = { include = ["apps/**"] }  # optional; replaces the entry's default scope
also = [{ command = "…", proven_by = ["test/x.test.ts"] }]   # optional; appended, never replacing

[tags.SECRT]
override = "manifests: Doppler only, no kind: Secret"   # a local rule under a catalog id, with its reason
title = "…"
enforce = [{ grep = "…" }]
```

| Case | Result |
|---|---|
| `use` matches `^dk/([A-Z][A-Z0-9_]{1,15})@([1-9][0-9]*)$`, id = table key, entry exists at that major, all params given, only `params`/`scope`/`severity`/`active`/`fix`/`also` beside it | resolved: the entry's body, the allowed consumer keys, `also` rules appended to `enforce`; validated like any tag |
| `use` with `enforce` or `title` | refused: "`[ID]` uses dk/ID@1: its rules and title are the catalog's; add rules with `also`, or replace them with `override`" |
| `use` names an id ≠ the table key | refused (no aliases) |
| unknown id or major | refused; a hyphenated id names the underscore form (`dk/PLATFORM-PIN@1` → `PLATFORM_PIN`) |
| a declared param missing | refused, naming every missing param and the `--param` form that supplies it |
| `override` with an empty reason, or `override` together with `use` | refused |
| `override` with a reason | local rules run; listed as `overrides dk/<ID>@<major>: <reason>` |
| no `use`, no `override`, id is a catalog id | collision: a warning (3.11, N1 pending) printed by `tag list`, `tag check` and `dkify check`, never by the per-edit hook; the local rules run as today |
| no `use`, id not in the catalog | a local tag, exactly as in 3.10 |

`proven_by` (a list of repository-relative test file paths) is accepted on any `command` rule: in an entry, in
`also`, or in a plain local tag. Its semantics are in `proof-envelope.md`.

## 3. The 27 entries

Seeds are the definitions each entry starts from, at the commits read on 2026-10-23: dk-os `47e52c02`,
dk-alchemy-v3 `9cf16ad0`, dk-web-v3 `08c63e85`, a second site repository `829843a3`, dk-harnesses `4f7f18e3`,
dk-alchemy `22a309d9`, dk-data `09bd1029` (each repository's `.dk/config.toml`), dkify `75c944f1`
(`share/data/tags.toml`). Titles, messages and fixes in the shipped entries are written neutrally: no repository,
product, host or person name. "Default scope" is the entry's own; a reference's `scope` replaces it.

| ID@1 | Meaning at @1 (title) | Severity | Params | Check | Default scope | Seed and delta | Status |
|---|---|---|---|---|---|---|---|
| NOLOG | No secret, token, password or auth value is passed to a log, print or console call | error | — | grep | include `**/*.py`, `**/*.js`, `**/*.ts`, `**/*.tsx`, `**/*.go`; exclude `**/tests/**`, `**/*.test.*`, `**/*_test.*` | dk-os NOLOG regex (same text in dk-alchemy, dk-harnesses, dk-data); replaces dkify's narrower shipped regex. PII variants add theirs via `also` | default |
| SECRT | No hard-coded credential shape (private key block, cloud key, provider token, JWT) in a file | error | — | grep | none (whole tree) | dkify shipped SECRT, unchanged (shapes from `share/data/secret-patterns.json`). dk-os adds its manifest rule via `also`; NOSECRET stays local | default |
| NOENV | Secret env files (`.env`, `.env.local`, `.env.*.local`) are never tracked | error | — | grep `\S` (a non-empty line) | include `**/.env`, `**/.env.local`, `**/.env.*.local` | dk-data NOENVCOMMIT (`git ls-files .env .env.local` is empty). Delta: a grep over non-ignored files (tracked, or untracked and not ignored) so a self-test fixture, which is never `git add`ed, can fail; also covers nested and `.env.*.local` files. An ignored local `.env` passes (the control proves it) | **Philipp** (seed) |
| GITOP | CI and scripts never write to a cluster; GitOps is the only writer | error | — | grep `\b(kubectl|helm)\s+(apply|create|replace|patch|edit|delete|install|upgrade|rollout|scale|set|annotate|label)\b` | include `.github/**`, `scripts/**`, `Makefile` | dk-alchemy-v3 GITOP verb list (a superset of dk-os's); scope = dk-os's ∪ dk-alchemy-v3's. dk-harnesses keeps its lint script via override | **dkav3 lead** pending (default theirs) |
| NOTODO | No TODO, FIXME or XXX marker in shipped source | warn | — | grep `\b(TODO|FIXME|XXX)\b` | include `src/**`; exclude `**/tests/**` | identical in dk-os, a second site repository, dk-harnesses, dk-alchemy, dk-data | default |
| TOKENS | Styling uses design tokens: no raw hex or `rgb()`/`rgba()` colour literal outside the token sources | error | — | grep ×2 (`#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b`; `\brgba?\s*\(`) | include `src/**/*.ts`, `src/**/*.tsx`, `src/**/*.js`, `src/**/*.jsx` | dk-web-v3 TOKENS (a superset of a second site repository's); token sources are excluded by the consumer's scope | default |
| NSHLL | No shell-string execution (`shell=True`, `child_process.exec`/`execSync`) | error | — | grep ×2 | per rule, as shipped | dkify shipped NSHLL, unchanged | default |
| NODUP | Generic checkers come from the pinned dkify, never vendored: no dkify directory in the tree, no `sys.path` hack to a local copy | error | — | command `! git ls-files --cached --others --exclude-standard \| grep -E '(^\|/)dkify/'` + grep `sys\.path\.(insert\|append)\(.*dkify` | include `src/**`, `scripts/**`, `tests/**` | dk-alchemy-v3 NODUP, unchanged. a second site repository ("one site identity") and dk-web-v3 ("one function per job") keep theirs via override | name: **Philipp** (kept); meaning: **dkav3 lead** pending |
| ACTPIN | Third-party actions are pinned by a 40-hex commit | error | — | grep `uses:\s*(?!\./\|docker://)[^@\s]+@(?![0-9a-f]{40}\b)\S+` | include `.github/**/*.yml`, `.github/**/*.yaml` | dk-os ACTPN, renamed. dkify's own shipped workflow templates are pinned in this feature (US5) | default (Nick approved, scopes included) |
| FROMDIGEST | Every Dockerfile `FROM` names a `@sha256:` digest, except `scratch` and a stage declared earlier in the same file with `AS <name>`; an `ARG`-substituted image fails | error | — | command `{{python}} -I {{dkify_data}}/checks/fromdigest.py` (packaged parser) | none (the parser lists Dockerfiles itself) | dk-os FROMD (`scripts/ci/tag-fromd.mjs`), ported. Delta: lists files with `git ls-files --cached --others --exclude-standard` (the seed lists tracked files only) so fixtures and new files count; exit 2 when git cannot list | default |
| IMGTAG | Manifests never run an untagged or `:latest` image; a kustomize `newTag: latest` is refused | error | — | grep ×2 (dk-os IMGTG's two patterns) | include `k8s/**/*.yaml`, `k8s/**/*.yml`, `.gitops/**/*.yaml`, `.gitops/**/*.yml` | dk-os IMGTG, renamed, unchanged | default |
| PRRUNNER | No workflow names a `self-hosted` runner label; `runs-on: ${{ … }}` expressions are not judged | error | — | grep `(?m)^(?!\s*#).*\bself-hosted\b` | include `.github/workflows/*.yml`, `.github/workflows/*.yaml` | dk-os PRRUN, renamed, unchanged | @1 default; runner policy: **Nick** pending |
| CLUSTERDNS | No hard-coded platform service address (`*.infra.svc.cluster.local`); the app's own service DNS is allowed | error | — | grep `\.infra\.svc\.cluster\.local` | include `k8s/**`, `.gitops/**`, `.github/workflows/**` | dk-os CLDNS, renamed, unchanged | default |
| VERSN | Every public API path in the OpenAPI JSON document is versioned (`/v<N>/…`); `/healthz` and `/readyz` excepted; a spec that is not JSON fails (exit 2) | error | `spec` | command `{{python}} -I {{dkify_data}}/checks/openapi_versioned.py {{spec}}` (packaged parser) | none | dk-os VERSN. Deltas: any `/v<N>/` major (the seed accepts `/v1/` only); a missing spec file FAILs (the seed's `[ ! -f … ] \|\|` passed on absence: absence never becomes success). dk-harnesses' VERSN (schema versioning) is an override | default (Nick: VERSN distinct from VERLOG) |
| VERLOG | `CHANGELOG.md` has a `## Unreleased` heading and `VERSION` is one `MAJOR.MINOR.PATCH` line | error | — | grep must-present ×2, scoped to `CHANGELOG.md` and `VERSION` | per rule | dk-alchemy-v3 VERLOG's two checks, as greps (its manual half stays its own) | **dkav3 lead** pending (default theirs) |
| ENVSEP | A non-production deployment never writes to production services, proven by the project's test | error | `run`, `tests` | command `{{run}}`, `proven_by = ["{{tests}}"]` | none | dk-web-v3 and a second site repository ENVSEP (two of three live meanings). dk-alchemy-v3's "staging is an overlay, not a branch" stays local via override | **Philipp** (decided) |
| GATENEG | Every gate ships a planted failing fixture and its selftest passes before the real check | error | `selftest`, `fixtures` | command `{{selftest}}` + `file_exists = "{{fixtures}}"` | none | dk-alchemy-v3 and a second site repository GATENEG | default |
| TYPED | The strict typecheck passes and no explicit any/Any escape hatch is used | error | `typecheck`, `no_any` | command `{{typecheck}}` + command `{{no_any}}` | none | #759 governing correction; dk-os, dk-web-v3, dk-harnesses. Retires dkify's shipped Python return-annotation grep (`warn`); existing copies become local tags (collision → `use` or override) | **Philipp** (decided) |
| IMMUT | Append-only ledger and audit records are never updated or deleted | error | — | grep | as shipped | dkify shipped IMMUT, unchanged; behavioural proof via `also` with `proven_by` | default |
| IDMPT | Mutating handlers carry an idempotency key or an `ON CONFLICT` clause | error | — | grep must-present | include `**/handlers/**` (as shipped) | dkify shipped IDMPT, unchanged. A project without `**/handlers/**` must set scope, or the must-present rule FAILs | default |
| ZVAL | Route handlers validate input with a schema before use | error | — | grep must-present | as shipped | dkify shipped ZVAL, unchanged; behavioural proof via `also` | default |
| AUDIT | Every privileged action writes an append-only audit event | error | `run`, `tests` | command `{{run}}`, `proven_by = ["{{tests}}"]` | none | dk-os AUDIT. dk-harnesses (manual) → override | default |
| RBAC | Every reachable API route declares the scope it requires | error | `run`, `tests` | command `{{run}}`, `proven_by = ["{{tests}}"]` | none | dk-os RBAC. dk-harnesses (broader, manual) → override | default |
| A11Y | Interactive UI meets WCAG 2.1 AA | error | `run`, `tests` | command `{{run}}`, `proven_by = ["{{tests}}"]` | none | dk-os, dk-web-v3, a second site repository, dk-harnesses agree on the meaning | default |
| ARGOPROJ | Argo applications never use `project: default` or `CreateNamespace=true` | error | — | grep | include `k8s/**`, `.gitops/**` | dk-os ARGOP, renamed, unchanged | default |
| MEMHY | Memory and context files tell the truth: within budget, no resolved blocker, no repeated heading, no dangling path | error | — | as shipped | as shipped | dkify shipped; `major = 1` added, nothing else | carried over |
| PLATFORM_PIN | The app's platform pin names a published dk-alchemy-v3 release and matches its SHA256SUMS | error | — | as shipped | as shipped | dkify shipped; `major = 1` added. The historical `dk/PLATFORM-PIN@1` maps here | decided (#759) |

A `tests` parameter may be an empty list: the rule then has no proof to reuse and always runs `{{run}}`.

**Local only, never in the catalog:** NOKEY and SEGMN (decided); dk-os's FAILC, RCPT, GENCL, PRESN, MANIF,
HUMAN, NORET, PLNBD, ATTRB, STORD; dk-alchemy-v3's PROOF, SIGOBS and OPAUTH.

## 4. Fixture rules per entry

| Entry kind | Control (exit 0) | Violation (exit 1) |
|---|---|---|
| grep `absent` | in-scope files without the pattern, plus an out-of-scope file with it | one in-scope file with it |
| grep `present` | one in-scope file with it | in-scope files, none with it |
| packaged parser | inputs the parser accepts, including each named exception (FROMDIGEST: `scratch`, an earlier `AS` stage) | one input it refuses (FROMDIGEST: a tag-only `FROM`) |
| param entry | stand-in params from `params.toml`; the tree satisfies them | the same params; the tree does not |
| `proven_by` entry | the declared test file exists; `{{run}}` stand-in exits 0 | the declared test file exists; `{{run}}` stand-in exits non-zero |

Pitfalls: NOENV's fixtures hold `.env` files that this repository ignores; a `share/data/tag-tests/NOENV/.gitignore`
(outside the copied fixture trees) re-includes them, and their content is `EXAMPLE=placeholder`. ACTPIN's and
PRRUNNER's fixtures are workflow YAML under `share/data`, never under `.github/`, and contain no `setup-uv` step.
SECRT's credential shapes stay as already shipped.
