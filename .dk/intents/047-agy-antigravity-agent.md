---
id: "047"
title: "Antigravity is a render target beside Claude, Codex and OMP"
kind: "feature"
status: "ready"
owner: "Nick King"
created: "2026-11-15"
updated: "2026-11-15"
version: "1.0.0"
appetite: "one PR"
features: []
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: a Google Antigravity session reads dkify's rules, skills and hooks from the repo

## Outcome

A project whose config says `agents = ["agy"]` renders three Antigravity surfaces from the same sources every other
agent reads: `.agents/skills/<name>/SKILL.md` shared with Codex, `.agents/rules/dkify.md` pointing at `AGENTS.md`, and
`.agents/hooks.json` calling `dkify hook`. `dkify doctor` names a missing `agy` binary, and `dkify init --agents agy`
no longer refuses the name.

## Users and situation

When someone opens a dkify repo in Antigravity, they want the same plan gate, tag gate and skills their Claude and
Codex sessions get, without a hand-maintained copy that drifts on the next `dkify sync`.

## Current state (verified)

- `config.CHOICES["agents"]` accepts only claude, codex and omp, so a config naming agy is refused (`src/dkify/config.py`).
- `render.AGENTS` and `skill_dirs_for` know three agents; `.agents/skills` is written only when codex or omp is
  configured, and only Codex gets the `$dk-<name>` invocation (`src/dkify/render.py`).
- `doctor.AGENT_BINARIES` has no agy row, so a missing binary is never reported (`src/dkify/doctor.py`).
- The plan's agent table names Antigravity's paths and asks that they be verified against its own docs
  (`common/plan/hub-target-plan.md`); the parked row agrees (`common/parked-items.md`).
- That reading is hooks in `.agents/hooks.json` matching `PreToolUse`/`PostToolUse`, rules at `.agents/rules/<tag>.md`,
  skills at `.agents/skills/<name>/SKILL.md` (`[src: docs.rs/crate/agent-config/0.3.0/source/docs/agents/antigravity.md]`).
- No Antigravity fixture, render or doctor test exists (`rg -n "agy|antigravity" src tests`).

## Workstreams

### W1. Render Antigravity's rules, skills and hooks (P1)

- **Problem:** an Antigravity session has no plan gate, no tag gate and no dkify skills: the config name is refused
  before anything renders, so the repo's rules live only in `AGENTS.md`, which this integration does not include.
- **Do:** add `agy` to `config.CHOICES["agents"]`, the defaults comment, `render.AGENTS`, `doctor.AGENT_BINARIES`, the
  init/hook help text and the `AGENTS.md` enforcement rows; render `.agents/skills` for agy with the Codex
  `$dk-<name>` flavour; render `.agents/rules/dkify.md` and `.agents/hooks.json` from two new minimal sources under
  `src/dkify/share/hooks/`, overridable per project like the Codex rules and OMP extension.
- **Don't:** no `dk.agent-target.v1` catalog (plan item 005), no Gemini CLI, Cursor, Copilot or OpenCode targets, no
  edit to `docs/dkify.md` (the workflow executor lane owns it), no change to the `dk.incident.v2` agent vocabulary.
- **Done when:** the new tests pass — config accepts agy; an agy-only render produces the three surfaces and no
  `.claude/`; doctor warns when `agy` is not on PATH — and `dkify intent check 047` is clean.
- **Risk:** medium: the hooks file's event names come from a third party's reading. A wrong name means a hook that
  never fires, with no runtime error; CI `dkify check` stays the backstop and the assumption is stated in the file.

## Constraints

- Antigravity's own docs were not reachable: the hook shape is a recorded assumption, never proven; the rules file
  says which part is unverified.
- One skills directory, one flavour: `.agents/skills` is shared with Codex, so Antigravity takes `$dk-<name>` (the
  agent table leaves the syntax open), stated in the render docstring and the docs.
- Only project files are written; global `~/.gemini/` surfaces stay the machine owner's.

## Out of scope

- Global Antigravity surfaces (`~/.gemini/antigravity/skills/`, `~/.gemini/config/hooks.json`).
- Antigravity workflows, and a live smoke run in Antigravity itself.

## Known answers

- Does Antigravity use Codex's hook event names? Unverified; the template uses `PreToolUse`, `PostToolUse` and `Stop`
  with `{"hooks": [{"type": "command", …}]}` and no matcher, so every tool call reaches `dkify hook` and the gate
  itself decides.
- Which invocation flavour? Codex's `$dk-<name>`, because the directory is shared and the table names no syntax.

## Verification

The new render, config and doctor tests plus `dkify intent check 047`; CI runs the full suite and `dkify check`.
