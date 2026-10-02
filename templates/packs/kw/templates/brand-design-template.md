---
version: [SEMVER e.g. 0.1.0-alpha]
name: [BRAND] — Document Brand
colors:
  primary: "[#HEX]"
  secondary: "[#HEX]"
  accent: "[#HEX]"
  neutral: "[#HEX]"
  ink: "[#HEX]"
  surface: "[#HEX]"
typography:
  h1:
    fontFamily: [FONT]
    fontSize: [SIZE e.g. 2.5rem]
  h2:
    fontFamily: [FONT]
    fontSize: [SIZE]
  body:
    fontFamily: [FONT]
    fontSize: 1rem
  mono:
    fontFamily: [MONO FONT]
    fontSize: 0.95rem
rounded:
  sm: [PX]
  md: [PX]
  lg: [PX]
spacing:
  2: [PX]
  4: [PX]
  6: [PX]
  8: [PX]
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

# [BRAND] — Document Brand

**[ORG NAME] · confidential · [draft / confirmed]**

> Visual system for this brand's document tracks. Built by `/kw-design` from this
> template. Tokens drive `export-design.sh`. Mark draft vs confirmed.
> Sections below MUST follow the canonical order (lint rule `section-order`).

## Overview

[One-paragraph identity statement — the feeling and the constraints.]

## Colors

- **Primary `{colors.primary}`** — [name + where it's used].
- **Accent `{colors.accent}`** — [the single emphasis color; one per page].
- **Neutral `{colors.neutral}` / Ink `{colors.ink}` / Surface `{colors.surface}`**.

## Typography

- **H1 `{typography.h1.fontSize}` / H2 `{typography.h2.fontSize}`** in [font].
- **Body** `{typography.body.fontSize}`; **Mono** for figures and IDs.

## Layout

[Column width, spacing rhythm using `{spacing.4}`, print margins.]

## Elevation & Depth

[Flat vs shadowed; how hierarchy is carried.]

## Shapes

[Corner radii using `{rounded.sm}` / `{rounded.md}`; table corner style.]

## Components

- **Cover** — [spec]. **Callout** — [spec]. **Table** — [spec].

## Do's and Don'ts

- **Do** [rule]. **Don't** [rule].
- **Open item:** [anything pending sign-off].
