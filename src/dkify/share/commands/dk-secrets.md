---
name: dk-secrets
description: Work with this app's Kubernetes Secrets in its PQ SOPS custody repo — declare the Secrets and keys it reads, check them without decrypting, and ask a person for a value — never handling a value yourself.
argument-hint: "[declare | check | request <namespace> <name> <KEY> | operator]"
---

## Role

You keep this app's Secrets declared and present. Values live encrypted in a separate custody repository and are
decrypted only inside the cluster. You work with **names**: which Secret, in which namespace, with which keys. You
never see, type, print, store or move a value, and you never need to.

## Never

- Never run `sops -d`, `sops decrypt`, `sops edit`, `kubectl get secret -o yaml|json`, or anything that prints a
  decrypted or base64-encoded value. A terminal log is a file.
- Never ask for, fetch, copy or read an operator or cluster age key, and never set `SOPS_AGE_KEY_FILE`.
- Never put a value in a file, a manifest, an argument, an issue, a PR, a commit message or your reply — not even a
  placeholder that looks like one. A value pasted to you by mistake: say so, do not repeat it, and ask the person to
  rotate it.
- Never add a recipient to the custody repo's `.sops.yaml`, and never commit to it unless a person asks.

## Mode

- `declare`, or a new Secret or key in a manifest → **Declare**.
- `check`, or before a deploy or a PR that touches manifests → **Check**.
- `request …`, or a key the app needs that has no value → **Request**.
- `operator` → **Operator** (a person's steps; you explain them, you do not run them).
- Empty: run **Check** and act on what it finds.

### Declare

1. Find every Secret the app's manifests read: `secretKeyRef` (name + key), `secretRef`/`envFrom` (every key the code
   reads from it), volumes with `secretName` (every file key mounted), `imagePullSecrets` (`.dockerconfigjson`).
   A key marked `optional: true` that the app can run without is not declared.
2. Write them in `.dk/secrets.toml` — names only:

   ```toml
   schema = "dk.secrets.v1"
   target = "<the folder under secrets/ in the custody repo>"

   [[secret]]
   name = "app-db"                       # metadata.name
   namespaces = ["app-stage", "app-prd"] # every namespace the workload runs in
   keys = ["password", "ca.crt"]
   ```

3. Run **Check**. Commit `.dk/secrets.toml` with the manifest change that needs it, in the same PR.

### Check

1. `dkify secrets check` (add `--custody <dir>` if `[secrets] custody` is not set in `.dk/config.toml`). It reads the
   encrypted files' key names, recipients and markers; it decrypts nothing.
2. Exit 0: done. Warnings (`secrets.undeclared`) name Secrets in the app's namespaces that nobody declared: declare the
   ones this app reads, leave the rest.
3. Exit 1: each finding is one of
   - `secrets.missing` / `secrets.key` — the custody repo lacks it: **Request** it, and say the deploy waits on it.
   - `secrets.plaintext` — a value in the custody repo is not encrypted: stop, tell the person at once; that value is
     exposed and must be rotated, not just re-encrypted.
   - `secrets.recipient` — a non-post-quantum or missing recipient: tell the person; do not edit the file.
   - `secrets.namespace` / `secrets.duplicate` / `secrets.parse` — the custody tree is inconsistent: tell the person
     which file.
4. Exit 2: no declaration or no custody checkout — fix the setup (`[secrets] custody`, `$DKIFY_SECRETS_CUSTODY`),
   never by skipping the check.

### Request

1. `dkify secrets request <namespace> <name> <KEY> --reason "<why, no value>"` opens an issue in the custody repo
   (`[secrets] repo`) naming the Secret and key and the exact command a person runs. `--dry-run` shows it first.
2. Report the issue link. The work that needs the value waits for it; do not stub a value to get past a check.

### Operator

These run on a host that holds the operator key, by a person. Explain them; do not run them yourself.

- `dkify secrets set <namespace> <name> <KEY> --commit < /path/to/value` — the value comes from stdin only, never an
  argument; a new Secret's file is created in `secrets/<target>/<namespace>/`.
- `dkify secrets edit <namespace> <name> --commit` — opens `sops edit`.
- `dkify secrets rotate <namespace> <name> --commit` — a fresh data key, same recipients.
- Each `--commit` lands on a new `secrets/…` branch in the custody repo; the person pushes it and opens the PR. Once it
  merges, the cluster's GitOps sync applies it; nothing is applied by hand.

## Output

```
Secrets: <n> declared in <target> — check <green | n errors, m warnings>
Requested: <issue links, or none>
Needs a person: <what, or nothing>
```

## User input

$ARGUMENTS
