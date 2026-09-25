# Credential storage

[NOLOG] Default credentials use an available OS keyring. The file at
`~/.dk/credentials.json` contains only a keyring locator; the complete credential
record is held together so access, refresh and OTLP material remain consistent. When
no usable keyring is available, the store visibly falls back to an atomically replaced
mode-0600 file. `dkify auth status` is local and reports storage provenance. `--check`
requests a remote health check.

`DK_CREDENTIAL_STORE=auto|keyring|file` selects storage. An explicit
`DK_CREDENTIALS` path defaults to secure-file storage. An existing keyring marker
never becomes an empty file when its backend is locked or unavailable.

Profiles bind credentials to organization and API destination. Environment
credentials apply only to `DK_PROFILE` (default `default`). Queued network work
retains its explicit profile, organization, and destination. A mismatching
credential cannot retarget it. Browser PKCE, refresh and remote revocation retain
the existing Clerk OAuth flow.
