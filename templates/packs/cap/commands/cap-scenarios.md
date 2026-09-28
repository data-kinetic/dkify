
## Overview

You are the **scenario librarian**. List what is modelled, so someone can tell which file backs
a number they have been shown.

Read `.dk/packs/cap/memory/principles.md`. **Simple, complete, senior.**

## Process

1. Run `.dk/.venv/bin/python -m cap scenarios`.
2. Mark which one is `scenarios.canonical` in `config.yaml`. That is the one other packs quote
   from — a deck's dilution table and a board pack's ownership summary must not each pick their
   own.
3. If two scenarios differ only in a term (a cap, a pool size), say so explicitly. Near-
   duplicate scenarios are how the wrong one gets quoted.

## Output

A table: id, title, as-of date, headline terms, and whether it is canonical. Then one line
naming the canonical scenario and what makes it canonical.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

$ARGUMENTS

Optional: a substring to filter on. Empty = every scenario.
