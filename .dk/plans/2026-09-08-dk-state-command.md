# Plan — `dk.state`: on-demand as-built state records, from a runnable config

**Date**: 2026-09-08
**Author**: Claude Opus 5
**Status**: Plan
**Scope**: Turn the ad-hoc harness that produced `dk-alchemy/state/` into a scaffolded
dkify command — a config-declared probe set, a common template family owned by dkify, and
a verification step that makes "nothing here is estimated" a check rather than a claim.

---

## 0. What I reviewed (facts, verified)

### The thing being generalised

dk-alchemy v2.0.533 (PR #1758, merged) added `state/` — a point-in-time record of the
platform's verified as-built state:

| File | Role |
|---|---|
| `state/platform-reference.html` | Self-contained, theme-aware; source for a published artifact |
| `state/platform-reference.md` | Grep-able canonical twin, same measurements |
| `state/README.md` | What `state/` is and why it is at the root, not under `docs/` |

It was produced by a hand-run sequence: measure the live system → re-verify the anchor →
read the *enforcing* artifacts rather than the documents describing them → diff claims
against reality → render two twins → land through the repo's own gates. Every figure
traced to a command or a file path. That sequence is the reusable asset; the document is
not.

**The four invariants that made it worth keeping** (each one was earned by a defect in the
session that produced it, not designed up front):

1. **Provenance or omit it.** Every figure came from a named command or file. Nothing
   estimated, nothing carried over from a previous run.
2. **Re-verify the anchor immediately before writing.** A checkpoint document with a stale
   checkpoint is the exact failure class the document warns about.
3. **Armed ≠ working.** Two subsystems were wired and verified reachable but had never
   completed a real run. The document names both as *armed but unproven* and lists them
   as roadmap items rather than describing them as working.
4. **Ship the known-stale ledger.** Eleven rows where a document claims something the repo
   does not do. A reference that lists only what works reproduces the failure it warns
   about.

Invariants 3 and 4 are the ones a generic "generate a status page" command would drop, and
they are the reason the document is trusted.

### dkify's mechanics (read, not assumed)

- **Adding a command needs no Python.** `src/dkify/commands.py:1-33` — the frontmatter
  *is* the declaration; `templates/commands/<name>.md` carries `name`, `summary`,
  `profiles`, and optionally `stage`/`writes`/`reads`. Adding a command is adding a file.
- **Reference bundles are auto-loaded.** `commands.py:REFERENCE_DIR` /
  `load_reference()` — `templates/commands/reference/<name>/*.md` installs to
  `.dk/commands/reference/<name>/`, one agent-neutral copy. It exists because
  `dk.debug` and `dk.stage` were 18KB and 15KB spines loaded in full on every invocation;
  both now ship a bundle, as does `dk.sweep`.
- **Shell scripts are globbed.** `scaffold/artifacts.py:120-140` — any `templates/scripts/*.sh`
  installs to `.dk/scripts/bash/`, `generated`, executable. No registration.
- **Config templates are a hardcoded pair.** `artifacts.py:166-170` —
  `("debug-e2e-config.template.json", "debug-sweep-config.template.json")`. A third needs
  a one-line edit here.
- **Document templates are a set literal.** `scaffold/init.py:76` `SCAFFOLD_TO_TEMPLATES`
  → installs to `.dk/templates/`, kind `generated`.
- **Pipelines are hardcoded to one file.** `pipeline/auto.py:35` `PIPELINE_REL =
  ".dk/pipelines/auto.yaml"`, and `artifacts.py:~225` seeds exactly that path. A second
  pipeline is not a config change; it is a code change. See § Non-goals.
- **Seven agent integrations** (`src/dkify/agents/`): claude, codex, cursor, gemini,
  goose, opencode, qwen. **This is the binding constraint on the design** — see § 1.3.
- **`dk.sweep` is the closest precedent** and the model to follow:
  `profiles: [full]`, a `.template.json` copied to a live `.json`, and a spine that
  *refuses to run* against unfilled placeholder values, printing exactly which fields are
  unset. Do the same rather than inventing a new config idiom.
- **No prior art**: zero hits for `as-built`, `state-config` or `dk.state` across
  `templates/`, `src/`, `docs/`.

---

## 1. Design

### 1.1 The split — what dkify owns vs what the project owns

The point of putting this in dkify is that the *shape* of a state record improves for
every project at once, while the *measurements* stay local.

**dkify owns (generated — refreshed by `dkify upgrade`):**
the section skeleton and their order, the four invariants above, the drift-ledger and
roadmap table formats, the HTML shell (theme tokens, sticky nav, `overflow-x` table
containers), the probe runner, and the verifier.

**The project owns (seeded — written once, then the project's):**
`.dk/state-config.json` — which probes to run, which anchor identifies the checkpoint,
what the sections are called in this project's vocabulary, the ledger rows, the roadmap
rows, and where the output lands.

### 1.2 Measurement is a script; narration is the agent

The single most important structural decision. The agent does not run `kubectl` and then
write a number into prose from memory — that is the step where a figure silently becomes
an estimate.

`state-probe.sh` reads the config, runs each declared probe, and writes
`state-measurements.json`:

```json
{
  "taken_at": "2026-09-08T11:42:07Z",
  "anchor": {"git_rev": "289d1aa9", "version": "2.0.532"},
  "probes": {
    "argocd_healthy": {
      "value": "97",
      "command": "kubectl -n argocd get applications ... | grep -c 'Synced *Healthy'",
      "exit": 0
    }
  }
}
```

The agent writes the draft with `{{m:argocd_healthy}}` placeholders in every table cell.
Render substitutes. **An unsubstituted placeholder is a hard failure**, and a placeholder
whose probe exited non-zero renders as `unavailable`, never as a plausible number.

This is what makes invariant 1 mechanical instead of aspirational. Prose stays free-form —
a checker that flags "ten sections" as an untraced figure would be noise, and pretending
otherwise would be exactly the kind of prose-enforcement `dk.tag` refuses to ship.

### 1.3 HTML always; publishing is optional and claude-only

The `Artifact` tool exists in Claude Code and nowhere else. A command that assumes it
breaks on goose, codex, gemini, qwen, cursor and opencode — six of the seven integrations.

So: `dk.state` **always** writes a self-contained HTML file and its markdown twin to disk.
`publish: "artifact" | "none"` in the config is an optional final step, attempted only
when the running agent has that capability, and its absence is reported as SKIP, never as
failure. Same posture as a `manual` tag leg: the gap stays visible instead of reading
green.

### 1.4 The ledger and the roadmap are runnable

The generalisation that makes this more than a report generator.

Each ledger row and each roadmap item carries a **check** — a shell command whose failure
is the reason the row exists:

```json
{"ledger": [
  {"claim": "CLAUDE.md says [SEGMN] is the only active tag",
   "source": "CLAUDE.md",
   "check": "test $(yq '.tags | length' .dk/tags.yaml) -eq 1"}
]}
```

```json
{"roadmap": [
  {"rank": 1, "item": "Promotion gate armed but unproven",
   "evidence": "promotion_events_total has no series",
   "done_when": "scripts/check_series.sh promotion_events_total"}
]}
```

On each run the probe script executes every check and records open/closed. A row whose
check now passes is reported as **closable** and the agent removes it. A roadmap item
whose `done_when` passes is reported as **done**.

The ledger therefore empties itself as the project is fixed, and neither table can quietly
become decorative — which is the failure mode of every hand-maintained "known issues"
list. `done_when` is an *observation*, never a status field a human ticks.

---

## 2. Work items

### 2.1 `templates/commands/dk.state.md` — the spine (no Python)

```yaml
---
name: dk.state
summary: "Measure the project's verified as-built state, render it as a self-contained HTML record and a markdown twin under state/, and map it forward — every figure traced to the command that produced it."
profiles: [dev, full]
writes: ["state/", "state-measurements.json"]
---
```

Spine carries: when to use it, the four invariants, config validation (refuse on
placeholder values, `dk.sweep` style, printing the unset fields), the five phases, and
pointers into the reference bundle. Target ≤ 200 lines — detail goes in the bundle.

Phases: **measure → verify anchor → draft → render → land**.

### 2.2 `templates/commands/reference/dk.state/` — the bundle

| File | Carries |
|---|---|
| `probes.md` | Probe schema, writing a probe that fails loudly, provenance rules, the measurements file contract |
| `sections.md` | The ten sections, what each must and must not claim, the *armed ≠ working* rule with the dk-alchemy worked example |
| `ledger.md` | Ledger + roadmap row schema, writing a `check` / `done_when`, when a row is closable |
| `render.md` | Placeholder substitution, HTML shell contract, theme tokens, the twin rule |
| `land.md` | Path-classifier / CI gotchas, version + changelog, branch/PR/merge, and the optional publish step |

### 2.3 `templates/state-config.template.json` — the declaration

Ships with placeholder values the spine refuses to run against. Sections: `output`
(dir, basenames, publish mode), `anchor` (the probes that identify the checkpoint —
required, and re-run before writing), `probes` (id → command, label, section), `ledger`,
`roadmap`, `land` (version_file, changelog, classifier ignore path, branch prefix).

**Needs a one-line edit** at `scaffold/artifacts.py:166` to add it to the config-template
tuple. Worth noting in the commit: that tuple is now three hardcoded names and wants to
become a glob — but changing it is a separate change, not smuggled into this one.

### 2.4 `templates/scripts/state-probe.sh` — the runner (auto-installed)

Reads `.dk/state-config.json`; runs anchor probes, then value probes, then every ledger
`check` and roadmap `done_when`; writes `state-measurements.json`. Never aborts on a probe
failure — records `exit` and renders `unavailable` downstream, because a partial
measurement set with honest gaps beats a run that dies on probe 4 of 30.

Provides `--anchor-only` for the re-verify phase.

### 2.5 `templates/scripts/state-verify.sh` — the gate (auto-installed)

Asserts, against a rendered pair:
1. No unsubstituted `{{m:...}}` remains in either output.
2. Every `{{m:id}}` the draft used exists in the measurements file.
3. HTML and markdown were rendered from the *same* `taken_at`.
4. The anchor in the document equals the anchor in the measurements file.
5. The document contains a known-stale section and a roadmap section (both may be empty —
   an empty ledger is a real state and a fine one; a *missing* ledger is the defect).

Exit non-zero with the specific failure. This is the piece that makes the whole thing
worth shipping: without it, `dk.state` is a prompt that asks nicely for rigour.

### 2.6 Scaffold templates — the common shape

- `templates/scaffold/state-reference-template.md` — the ten section headings, the
  *explicitly not claimed* block, the ledger and roadmap table headers, and the
  `_Last verified: <date> (<version>)._` footer.
- `templates/scaffold/state-shell.html` — theme-aware shell: complete light palette on
  bare `:root`, `@media (prefers-color-scheme: dark)` guarded as
  `:root:not([data-theme="light"])`, and `:root[data-theme="dark"]`; explicit `body`
  background from a token; `overflow-x: auto` on every wide-content container.
- `templates/scaffold/state-README.md` — the `state/` explainer, including why it is a
  top-level directory and not part of `docs/`.

All three need entries in `SCAFFOLD_TO_TEMPLATES` (`scaffold/init.py:76`).

### 2.7 dk-alchemy adopts it

The proof the generalisation holds: port the existing `state/` to a `.dk/state-config.json`
and regenerate. The regenerated document should differ from the merged one only in
formatting. If it differs in *content*, the config is missing a probe — that diff is the
acceptance test for § 2.3, and it is worth running before the templates are considered
done.

---

## 3. Acceptance

- [ ] `dkify init --profile dev` in a scratch repo installs `dk.state`, its bundle, both
      scripts, the three scaffold templates and `.dk/state-config.template.json`.
- [ ] Running `/dk.state` against the **unfilled** template refuses, and names every unset
      field — verified, not assumed.
- [ ] `state-probe.sh` on a config with one deliberately broken probe still writes a
      complete measurements file, marking that probe failed.
- [ ] `state-verify.sh` fails on: an unsubstituted placeholder; twins with mismatched
      `taken_at`; a document whose anchor differs from the measurements file. One negative
      fixture per case, checked in.
- [ ] dk-alchemy regenerates its merged `state/` from config with no content delta.
- [ ] Renders correctly in light and dark, with no external fetch beyond the font
      stylesheet.
- [ ] `dkify check` and `doctor` stay green; `dkify upgrade` on a project with an edited
      `.dk/state-config.json` does not clobber it (seeded semantics).

---

## 4. Non-goals, and why

- **No `.dk/pipelines/state.yaml`.** `pipeline/auto.py:35` hardcodes `auto.yaml`, so a
  second pipeline is a code change, and the phases here do not need one: the expensive
  part is a single script and the narration is one agent pass, so there is little to
  resume. Revisit if probe sets grow to minutes or acquire a soak-and-return shape.
- **No scheduling.** `dk.state` runs on demand. Putting it on a cron is a project's
  decision, and a state record generated by a machine nobody read is the same failure as
  a gate nobody watched.
- **No history/diffing between runs in v1.** Tempting and genuinely useful — "what moved
  since the last checkpoint" is the natural second feature — but it needs a stable
  measurements schema first. Ship v1, let one schema survive contact with two projects,
  then add `dk.state diff`.
- **No auto-publishing to any hosted surface.** Writing files is safe and reversible;
  publishing is outward-facing. Opt-in per run, and only where the agent supports it.

---

## 5. Open questions

1. **`state/` vs `.dk/state/`.** dk-alchemy chose a repo-root `state/` deliberately —
   generated HTML is banned from its `docs/`, and the record is a project deliverable
   rather than tooling exhaust. But a top-level directory is a bigger imposition on a
   project than a `.dk/` subdirectory. **Recommendation: default to `state/`, make it
   `output.dir` in config**, and say why in the README the scaffold ships.
2. **Does the ledger belong in config or in the document?** Config makes it runnable
   (§ 1.4) but splits the content across two files. Recommendation: config is the source
   of truth, the document is rendered from it — same relationship as probes to figures.
3. **Should `state-verify.sh` be wired into `dkify check`?** It only applies to projects
   that have a `state-config.json`, so it would need to self-skip. Probably yes, as a WARN
   rather than a failure, but not in the first change.
