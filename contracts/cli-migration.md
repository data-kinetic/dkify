# Core credentials and the `dk` compatibility command

[NOLOG] The Python `dkify` package provides `dk` as a compatibility entry point.
`dk login`, `dk logout`, and `dk whoami` map to `dkify auth login`, `auth logout`,
and `auth status`. Auth, mesh, fleet, feature, telemetry, store, graph, conductor,
and check are core surfaces. `dk --help` lists the supported commands.

Remote platform provisioning, promotion, previews, data/LLM management, labels,
and plugin management remain deferred. In particular, legacy platform `dk init`
is not local `dkify init`. A deferred invocation exits with migration guidance.

## Credential storage

Default credentials use an available OS keyring. The file at
`~/.dk/credentials.json` contains only a keyring locator; the complete credential
record is held together so access, refresh, OTLP and imported legacy material
remain consistent. When no usable keyring is available, the store visibly falls
back to an atomically replaced mode-0600 file. `dkify auth status` is local and
reports storage provenance. `--check` requests a remote health check.

`DK_CREDENTIAL_STORE=auto|keyring|file` selects storage. An explicit
`DK_CREDENTIALS` path defaults to secure-file storage. An existing keyring marker
never becomes an empty file when its backend is locked or unavailable.

Profiles bind credentials to organization and API destination. Environment
credentials apply only to `DK_PROFILE` (default `default`). Queued network work
retains its explicit profile, organization, and destination. A mismatching
credential cannot retarget it. Browser PKCE, refresh and remote revocation retain
the existing Clerk OAuth flow.

## TypeScript dk-cli migration

This migration is distinct from Python scaffold migration (`dkify migrate --from
tumeke-tools`; historical Python `--from dk-cli` remains an alias).

```sh
dkify auth migrate --from typescript-dk-cli --org org_example --dry-run
dkify auth migrate --from typescript-dk-cli --org org_example --profile legacy-dk-cli
```

The source defaults to `~/.dk/config.yaml`; `--source-file` overrides it. The
format was verified against `data-kinetic/dk-cli` revision
`8b2585d9bbcc70c6c66b81137c4245333fc60181` (`src/dk-cli/src/lib/config.ts`,
`auth.ts`, `api-client.ts`). Both `auth.api_key` and `auth.token`, refresh material,
Doppler token, unknown settings and source digest are preserved. API-key
precedence follows that CLI. The source file is unchanged, and unrelated Python
profiles are retained. Conflicting destination profiles refuse an overwrite.
Replay reports `already-present` only when the requested organization, stored
profile and every preserved legacy setting still match the source. A changed
profile token, destination or Doppler value remains a conflict, including in a
dry run; a matching source digest alone does not establish a completed migration.

`github_org` is not a Carbon organization ID: the operator supplies the latter.
Imported platform tokens remain bound to their original `api_url`; legacy
`dk_clerk_*` and `/dk/v1/auth/refresh` material are not reinterpreted as Clerk
OAuth. Sign in to a separate Carbon profile for Carbon operations. Logout removes
imported auth material from the new store while preserving Doppler/settings and
the original source file.
