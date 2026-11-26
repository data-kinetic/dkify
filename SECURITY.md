# Security policy

dkify is a local developer tool: it scaffolds files in your repository, runs the project's gates as child processes,
and stores its state under `.dk/` and `~/.dk/`. It does not run a hosted service. The optional integrations (DK-OS,
marketplaces, OpenRouter nudges, connectors) are separate services with their own policies and are off unless you
configure them.

## Supported versions

Security fixes land on `main` and in the next tagged release on the current `3.25` line. Older tags are not
maintained. `dkify --version` prints the version and build commit; include both in a report.

## Reporting a vulnerability

Use GitHub's **private vulnerability reporting** for this repository: open the **Security** tab, choose
**Advisories**, then **Report a vulnerability**. Do not open a public issue for a suspected vulnerability.

Include:

- the dkify version and build commit (`dkify --version`);
- the affected command or skill;
- a minimal reproduction, and the impact you observed or expect;
- the platform and Python/agent versions;
- any relevant log excerpt, with credentials and private project data removed.

Never include API keys, tokens, private keys, customer data or a full transcript in a report. If a secret may have
been exposed, rotate it first and say that you did, without pasting the value.

Maintainers will use the private advisory to acknowledge the report, ask for anything missing, and coordinate a fix
and disclosure. Please keep the report private until an advisory is published.

## Scope

In scope: the `dkify` CLI, its installer, the packaged skills/templates/hooks, and the optional container definition
in this repository.

Out of scope: vulnerabilities in an agent client, Git, uv, Python, PyYAML, a marketplace plugin or harness, a
connector's service, or a hosted integration. Report those to their maintainers. A configuration that weakens a
project's own gates is a project decision, not a dkify vulnerability; report it to that project.

## If you find a leaked credential

If a token or key appears in the repository, a log, an event file or a draft feedback report, do not copy it into an
issue. Rotate it, then report the location through the private advisory route above.
