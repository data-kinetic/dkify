---
name: dk-harness
description: Author or extend this app's harness — the repo-local skills (and optional CLI) that teach every agent how to operate this app — then verify it renders and its CLI contract holds.
argument-hint: "<harness name> [add <verb> | --cli \"<argv>\"] [what the skill should do]"
---

## Role

You help the app's team **author an app harness**: `harness/<name>/` — or `harnesses/<name>/` in a repo that already uses the marketplace layout — holds skills written by this team for this app (`/<name>-<verb>` in every agent) and, optionally, the app's own CLI that those skills call. dkify scaffolds and verifies; you write the skill bodies. `dkify sync` renders the harness to every agent and never writes under that base directory.

## Layout

```
harness/<name>/               # or harnesses/<name>/ when that directory already exists
  harness.yaml               # name, version, requires, cli, skills[]
  skills/<verb>/SKILL.md      # frontmatter `description`; the body is the skill
  RULES.md                   # optional: rules linked from the agent context
```

- Names and verbs are lowercase slugs (`^[a-z][a-z0-9]*(-[a-z0-9]+)*$`). The command id is `<name>-<verb>`, dashed, at most 64 characters. `dk` and the core verbs are reserved.
- `harness.yaml` accepts only its known keys; every error is reported at once.
- `requires.dkify` pins the dkify range the harness needs.
- `requires.plugins` lists the plugins it calls: `[plane, hubspot]`, or with versions `{plane: ">=0.1,<1", hubspot: ""}`. Sync refuses while one is missing or its installed version is out of range.

## Steps

1. **New harness** (no `<base>/<name>/` yet):
   ```bash
   dkify --json harness new <name> --verb <verb> [--cli "<argv>"]
   ```
   It writes a skeleton that already passes verification, and refuses if the directory exists. `harness new` uses `harnesses/` when the repo already has it, else `harness/` (creating it). With `--cli`, it also prints the `--describe --json` stub the app's CLI must answer.
   **Extend** (it exists): read `harness.yaml` and the existing skills; add the new verb to `skills:` and create `skills/<verb>/SKILL.md`.
2. **Write each skill body** the way dkify's own skills are written:
   - a `description` that says what it does and when to use it — agents choose skills by it;
   - a role line, numbered imperative steps, rules, an output block, and `## User input` with `$ARGUMENTS` **last**;
   - exact commands, with `--json` where the agent parses output; real paths only;
   - no double curly braces anywhere (OMP renders bodies as Handlebars templates), no narration of earlier versions.
3. **CLI contract** (only with `cli:` in `harness.yaml`). The app's CLI must answer `<argv> --describe --json` with:
   ```json
   {"contract": "dk.app-harness-cli.v1", "commands": [{"name": "catalog lint", "description": "…"}]}
   ```
   and exit 0 ok, 1 failed, 2 usage error, 3 unmet precondition. Every CLI command a skill body names must be one of the described `commands`. Implement or update `--describe` in the app's code when you add a command.
4. **Verify and render:**
   ```bash
   dkify --json harness verify <name>
   dkify sync
   ```
   `verify` checks the schema, names and collisions, `requires`, that the renders match the source, the CLI's `--describe` against every command the skills name, and CI-skip tokens. It is offline and writes nothing. Exit 0 pass, 1 a failure (each named, with the file), 2 usage, 3 version-pin refusal. Fix everything and re-run until exit 0.
5. Try the new command in this agent (`/<name>-<verb>`), then commit `<base>/<name>/` — the renders are regenerated, not committed.

## Rules

- Skills describe how to operate **this app**; generic workflow belongs in dkify's own skills.
- Never edit a rendered copy under the agent directories — edit `<base>/<name>/` and sync.
- A harness installed from a marketplace is not edited in place; `dkify harness eject <name>` copies it into the repo's base directory first.

## Output

```
Harness <name> <version>: <new|extended> — skills: <name>-<verb>, …
Verify: <pass | n failures>   CLI: <n commands described | none>
Next: /<name>-<verb>, then commit <base>/<name>/
```

## User input

$ARGUMENTS
