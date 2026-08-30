---
version: 0.1.0-alpha
name: Primary — Document Brand (example)
colors:
  primary: "#1A2B4A"
  secondary: "#5B6B8C"
  accent: "#C8702D"
  neutral: "#F6F7F9"
  ink: "#11151C"
  surface: "#FFFFFF"
typography:
  h1:
    fontFamily: Public Sans
    fontSize: 2.5rem
  h2:
    fontFamily: Public Sans
    fontSize: 1.75rem
  body:
    fontFamily: Public Sans
    fontSize: 1rem
  mono:
    fontFamily: IBM Plex Mono
    fontSize: 0.95rem
rounded:
  sm: 4px
  md: 8px
  lg: 16px
spacing:
  2: 8px
  4: 16px
  6: 24px
  8: 32px
components:
  cover:
    background: primary
    color: surface
  callout:
    background: neutral
    border: accent
  table:
    header: primary
    stripe: neutral
---

# Primary — Document Brand

**Example Org · confidential · draft (example brand)**

> The visual system for this corpus's document tracks — overviews, snapshots,
> rosters, summaries, and reports. Tokens above drive `export-design.sh`
> (CSS / styled HTML). **This is a neutral example palette shipped with the
> pack — replace it with your own confirmed brand.** See *Open item* under Do's
> and Don'ts. Tracks pick this brand via `config.yaml: tracks[].brand: primary`.

## Overview

One restrained, document-first identity: dark authority, a single warm accent
for emphasis, generous neutral space. The goal is a reader-ready, print-clean
look the most demanding reader can take in without friction — not a marketing
site. Every output that gets rendered (HTML/PDF) should inherit these tokens
rather than re-style ad hoc.

## Colors

- **Primary `{colors.primary}`** — deep navy. Headings, table headers, the
  cover. The voice of authority; used sparingly at large sizes.
- **Secondary `{colors.secondary}`** — muted slate for sub-labels and metadata.
- **Accent `{colors.accent}`** — warm clay. The *sole* driver for emphasis:
  links, callout borders, the one figure on a page that must be seen. Never two
  accents per page.
- **Neutral `{colors.neutral}`** — page rests and table stripes.
- **Ink `{colors.ink}` / Surface `{colors.surface}`** — body text and page.

## Typography

- **H1 `{typography.h1.fontSize}` / H2 `{typography.h2.fontSize}`** in Public
  Sans — a humanist sans that reads as document-neutral, not techy.
- **Body** at `{typography.body.fontSize}`, line-height ~1.55 for dense tables.
- **Mono** (IBM Plex Mono) for figures, counts, and IDs so columns of numbers
  align.

## Layout

A single measured column (~52rem) with `{spacing.4}` rhythm. Tables span full
width; nothing competes with the numbers. Margins stay wide for print.

## Elevation & Depth

Flat. No drop shadows in print documents. Hierarchy comes from type scale,
color, and the accent — not from depth. On-screen callouts may use the neutral
fill only.

## Shapes

Soft, not rounded-for-its-own-sake: `{rounded.sm}` on callouts and chips,
`{rounded.md}` on cards. Tables stay square-cornered for a ledger feel.

## Components

- **Cover** — primary background, surface text; org + track + "confidential".
- **Callout** — neutral fill, accent left border; for the one figure or caveat
  that must not be missed (e.g. a flagged discrepancy).
- **Table** — primary header row, neutral zebra stripes, mono numerics.

## Do's and Don'ts

- **Do** keep one accent per page. **Don't** introduce a second highlight color.
- **Do** label provisional vs final in the document chrome, per the harness
  principles. **Don't** rely on color alone to carry that distinction.
- **Open item:** these tokens are an *example draft*. Replace with your
  confirmed brand values (hex, fonts), then re-run `/kw.design`. To add a second
  brand, copy this file to `design/brands/<name>.DESIGN.md` and register it in
  `config.yaml: design.brands`.
