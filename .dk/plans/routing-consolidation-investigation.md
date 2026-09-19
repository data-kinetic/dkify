# Investigation — is there a better way to do allocate/distribute?

**Date:** 2026-09-19 · **Against:** `main` @ `697bf60` · **Status:** findings only,
no spec proposed yet.

## A correction to open with

An earlier reading of this code called it "three routers with partial
coupling." That was wrong, and the correction matters because it changes what
is worth consolidating.

There is **one decision function**. `routing.py`'s `project_decision()`
(`dk.routing.v1`) has exactly three consumers — `pipeline/implement.py`,
`runtime/invoke.py`, and `templates/scaffold-distributor/src/dkd/router.py:258`.
Core and the vendored distributor already share it.

`distributor.py` (1,136 LOC) does not import `routing.py` because **it does not
route**. Its own docstring is explicit: "a thin Typer sub-app over the vendored
`dkd` runtime… reads/writes the `distributor:` block… forwards heavy operations
to the bootstrapped venv's `dkd` binary." Its three non-forwarding jobs are
bootstrap-on-demand, price staleness (`prices_age_days()`), and
`run --estimate`. That is a control surface, and it is a reasonable one.

The evidence layer is shared too: `dkd/score.py:40` walks up for
`.dk/dkify.sqlite`, the same store core reads.

So the architecture is more coherent than a first pass suggests. What follows is
the part that genuinely is not.

## Finding 1 — three decision stages, and two of them re-decide the first

```
dk-allocate    classify kind/complexity/risk against distributor.yaml >
               allocator.rules, first-match wins, write [model:alias] into
               tasks.md                                 (dkd/allocator.py, 242 LOC)
                     |
                     |  transport: markdown prose
                     v
dk-distribute  parse tasks.md -> task.model_marker      (dkd/tasks.py:21 _MODEL_RE)
               static = resolve(task, config, score_table)
                                                        (dkd/router.py:115 + score.py)
                     |
                     v
               if .dk/routing.yaml exists:
                   project_decision(..., task.model_marker,
                                    default_alias=static.alias)  -> overrides
                                                        (routing.py:328)
```

`dkd/router.py:247-264` is the whole story in fifteen lines: dkd resolves a
static route, then hands its own answer to the core router as a *default* and
takes whatever comes back.

A task's model is therefore decided at planning time, written into prose,
re-derived from prose, resolved statically, and then possibly overridden by an
evidence-based ranker. Three of those four steps exist because the one before it
could not be trusted to be the answer.

## Finding 2 — the marker is a decision stored in the definition file

`[model:alias]` in `tasks.md` is a **routing decision** living in the file that
owns what a task *is*. That is the authority split
[009](../specs/009-config-state-authority/) exists to fix, showing up in a
second place: definition in markdown, decisions belong in the store.

Consequences already visible in the code:

- `_MODEL_RE` is duplicated **verbatim** — `graph/build.py:31` and
  `dkd/tasks.py:21`. Two parsers of one marker, in two codebases.
- `dkd/tasks.py:98` has to raise "ambiguous routing — multiple `[model:...]`
  markers", a failure mode that exists only because the transport is prose.
- `dkd/tasks.py:88` strips backtick spans first so a docstring containing a
  literal `[model:...]` is not read as routing. Prose transport, prose problems.
- `allocator.py` must be idempotent and must never overwrite an existing marker,
  because the file is also hand-edited. A store row would not need that rule.

## Finding 3 — two rankers over one evidence store

| | Core | dkd |
|---|---|---|
| Rank candidates | `routing.py:169 select()` | `router.py:115 resolve()` + `_static_resolve()` |
| Build a leaderboard | `routing.py:270 _history()` | `score.py:73 build_table()` |
| Read evidence from | `.dk/dkify.sqlite` | `.dk/dkify.sqlite` (`score.py:40`) |
| Budget ceiling | `select(budget_usd=…)` | `budget.py` (142 LOC) |
| Escalation | promotion dict in `select()` | `escalation.py` (246 LOC) |

Same store, same question, two implementations. `resolve()` is the older one;
`project_decision()` postdates it, carries hashed evidence and a `shadow`
default, and is the one core uses directly.

## Finding 4 — the distributor carries its own venv

`.dk/distributor/.venv` (`distributor.py:85 venv_path`), bootstrapped on demand,
with the runtime vendored into `.dk/distributor/src`. This does not violate a
stated principle — the "one interpreter" rule is written about *packs* — but it
is a second interpreter and a vendored source copy inside a project tree, and it
is the reason `distributor.py` needs bootstrap-on-demand at all.

## What a better way would probably look like

Not proposed yet; recorded so the option is not lost.

1. **Delete the marker as a transport.** `allocate` stops rewriting `tasks.md`
   and instead writes its classification into the store as a routing
   *recommendation* keyed by `(feature, task_id)`. `tasks.md` keeps `[model:…]`
   as a human override only — an input, read once, like a hand-ticked checkbox
   in 009's model.
2. **One ranker.** `allocator.rules` becomes candidate *constraints* fed to
   `select()` rather than a pre-baked alias. `resolve()` / `build_table()` /
   `budget.py` / `escalation.py` collapse into `routing.py`, which already has
   shadow mode, hashed evidence and a reason string.
3. **Then reconsider the vendored runtime.** If dkd no longer owns ranking,
   scoring, budget or escalation, what remains is provider clients and the agent
   loop — which is a much smaller thing to vendor, and possibly not one that
   needs its own venv.

Estimated blast radius of (1)+(2): `dkd/{allocator,router,score,budget,
escalation}.py` (≈1,235 LOC) reduced to a thin adapter; `routing.py` grows;
`graph/build.py:31` keeps the only `_MODEL_RE`; `dk-allocate` and
`dk-distribute` command bodies change meaning but not shape.

**Sequencing:** after [009](../specs/009-config-state-authority/) Phase 5. Step 1
is the same write-through mechanism 009 builds for task state; doing it twice
would be the mistake.

**Now specified** as [012-one-routing-decision](../specs/012-one-routing-decision/),
D401–D409, with two additions this investigation did not have:

- The two `_MODEL_RE` copies **cannot** simply be merged. The scaffold does not declare
  dkify and defers every dkify import into a function body so the vendored runtime works
  standalone; sharing the pattern would turn a soft dependency into a hard one. They are
  pinned together by test (`tests/test_catalogue.py`) until D403 removes the second
  reader — containment, not a fix.
- `routing.py:134` mixes dashed catalog commands with the dotted internal `dk.review` in
  one membership test. It works only because `dk.review` is dotted everywhere; the moment
  anything normalizes ids on that path — which is what 010's A-INV proposes — every
  review is silently classified as not-complex. Recorded as D406, deliberately not
  renamed: `pipeline/reviewer.py:232` compares it against persisted ledger rows.

---

## Follow-ups opened by the 2026-09-19 model refresh — all four resolved

Kept for the record, because what they turned up was worse than what they were filed for.

**1. Prices — done, and the audit found real errors.** All ten OpenRouter-backed rows in
`templates/scaffold/prices.yaml` were re-verified against the live catalogue and stamped
`2026-09-19`. Two material findings on the way:

- `plan-premium` pointed at `anthropic/claude-opus-4.1`, priced in `prices.yaml` at
  5.00/25.00 per Mtok. The live rate is **15.00/75.00** — every plan estimate understated
  by 3x, and `run --estimate` reported it as confidently as a correct number. Repointed to
  `anthropic/claude-opus-5`, which is newer, has 5x the context, and actually costs the
  5/25 that was already written down.
- **Three ids had been retired by the provider and were not in the catalogue at all**:
  `anthropic/claude-4.6-sonnet-20260217`, `anthropic/claude-4.7-opus-20260416`,
  `x-ai/grok-4.1-fast`. A dispatch to any of them fails at the provider, after the agent
  invocation has been paid for. Now `anthropic/claude-sonnet-5`,
  `anthropic/claude-opus-5` and `x-ai/grok-4.3`.

The NVIDIA-hosted rows are untouched and still stamped `2026-04-30`. NVIDIA does not
expose unit prices via an API, so they cannot be verified the same way; `prices_age_days()`
already flags them as `~$est`.

**2. Drift detection — done, as `dkify distributor drift`.** `sync-models` stamps
`_meta.last_synced`, which answers "has anyone looked recently". This answers the question
after it: was what they wrote still true. Three kinds — an id the provider has retired, a
price that disagrees with the live rate, and a dated pin with a later sibling (the answer
to "pinning honours *never a moving tag* and also means nothing notices when `-0910`
appears"). The comparison is a pure function over a catalogue mapping
(`dkify.catalogue.compare`), so it is testable without network; only the command fetches.

Run against the pre-fix configuration it reports exactly the four problems above, and
against the fixed one it reports none.

**3. Existing projects missing the band — done, as `ensure_model_aliases`.** `init` writes
`.dk/models.yaml` only when missing and upgrade never rewrote it, so `bulk-mechanical`
reached new projects only; an existing project kept three tiers and a
`[model:bulk-mechanical]` marker would raise `UnknownAlias` — a hard failure, since
resolution never falls back to an agent default. Now appended on upgrade, append-only, and
never touching a row the project set by hand. Same posture and the same reasoning as
`ensure_gitignore`.

`LEGACY_CODEX_DEFAULTS` could not cover this: it translates a stale *value* at resolve
time, and a missing alias has no value to translate.

**4. Cursor slugs — resolved by deleting a false assurance.** `models.yaml` shipped a
header saying *"Model ids move. `dkify doctor` reports an alias its agent no longer
recognises."* **It never did.** `doctor.py` has no such check; its only alias-aware code
reads the distributor pool, which is a different thing. That is the third instance in this
repo of a documented capability with no reader, after `extensions.yml` hooks and
`attribution.md`.

The cursor ids still cannot be verified from here — `cursor-agent` is not installed, and an
agent-native id has no catalogue to ask. What changed is that the header no longer claims
otherwise: it now says what `distributor drift` does cover (every OpenRouter-backed id,
including the goose rows), and notes that the claude rows are capability aliases that float
and therefore do not rot, while the cursor rows are concrete ids that do.

---

## Original follow-up text, as filed


Recorded here rather than in a spec, because each is small and independent.

1. **`prices.yaml` has no rows for the new shipped defaults.** It carries
   NVIDIA-hosted `deepseek-pro` / `deepseek-flash` rows stamped
   `last_verified: 2026-04-30` — 142 days old, in a file whose own header says
   rows past 30 days are flagged `~$est`. The new goose defaults are OpenRouter
   slugs (`deepseek/deepseek-v4-pro-0813`, `deepseek/deepseek-v4.1-flash`,
   `deepseek/deepseek-v4-flash-0731[:batch]`), so `run --estimate` has nothing
   to price them with. Verified live rates, USD per 1M tokens:

   | slug | prompt | completion | ctx |
   |---|---|---|---|
   | `deepseek/deepseek-v4-pro-0813` | 0.578 | 1.734 | 1.05M |
   | `deepseek/deepseek-v4.1-flash` | 0.150 | 0.600 | 1.05M |
   | `deepseek/deepseek-v4-flash-0731:batch` | 0.110 | 0.330 | 1.05M |
   | `deepseek/deepseek-v4-flash-0731` | 0.040 | 0.080 | 1.31M |
   | `x-ai/grok-4.6` | 2.000 | 6.000 | 500K |
   | `x-ai/grok-4.3` | 1.250 | 2.500 | 1M |
   | `x-ai/grok-build-0.1` | 1.000 | 2.000 | 256K |

2. **`sync-models` should detect a newer pinned build.** Pinning to a dated
   slug (`-0813`, `-0731`) honours the "never a moving tag" convention, but
   nothing notices when `-0910` appears. `sync-models` already probes each
   provider's `/v1/models`; it should compare the pinned slug against the
   newest dated sibling and report drift, the same way `prices_age_days()`
   reports staleness. Without that, pinning silently becomes rotting.

3. **Existing projects will not receive the new tier.** `scaffold/init.py:432`
   writes `.dk/models.yaml` only when missing, and upgrades deliberately do not
   overwrite it. `LEGACY_CODEX_DEFAULTS` exists to translate specific shipped
   values on upgrade — the same mechanism is needed to add `bulk-mechanical`
   to a project that predates it, or the tier ships to new projects only.

4. **The cursor rows are unverified.** `grok-4.6` / `grok-4.3` /
   `grok-build-0.1` are OpenRouter's identifiers; cursor's own model list uses
   its own names and `cursor-agent` was not installed to check. `doctor`
   already reports an alias its agent no longer recognises, so this surfaces
   the first time someone runs it with cursor present — but it should be
   confirmed rather than discovered.
