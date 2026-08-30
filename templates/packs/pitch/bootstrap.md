# .dk/packs/pitch — bootstrap

Read once before running any `pitch.*` command.

## What this is

A pitch / investor-materials harness. It reads the **gtm canonical ledger** (`.dk/packs/gtm/facts.json`) and
generates a fundraising **deck** (self-contained branded HTML, 16:9 → print-to-PDF, plus an editable
**PPTX** with native charts) and the **supporting documents** (exec summary, teaser, FAQ, board pack,
data-room index, team, term sheet). It computes **no numbers of its own** — change the model in
`.dk/packs/gtm`, re-run `/gtm.validate`, then regenerate here. Every figure traces to one ledger.

## First run

```bash
# 1. ensure the upstream feed exists (the gtm pack writes it)
python -m gtm validate              # → .dk/packs/gtm/facts.json

# 2. configure: copy config.example.yaml → config.yaml; set identity, narrative, brand, outputs.
#    Put brand tokens in design/<brand>.tokens.yaml (ships design/example.tokens.yaml).

# 3. generate everything, then gate
python -m pitch all
python -m pitch validate            # add --export to check external-send readiness
```

## Layout

```
.dk/packs/pitch/
├── config.yaml     # identity, qualitative narrative, brand, logo gate, output map — NO figures
├── design/         # <brand>.tokens.yaml — one source for both renderers
├── memory/         # principles, decisions, sources, lessons
├── processes/      # one .md per command
├── runtime/pitch/  # _ctx (dk_runtime glue), bridge (the ledger feed), deck, pitchkit (HTML),
│                   #   render_pptx (PPTX), docs (supporting materials), validate (the gate)
└── outputs/        # generated deck + documents (see config.outputs.practices)
```

## The contract

- **One ledger.** `bridge.py` is the only read of upstream truth (`.dk/packs/gtm/facts.json`). No builder
  recomputes or hardcodes a number.
- **One spec, two renderers.** `deck.build_spec()` feeds both the HTML and the PPTX — they can't diverge.
- **The gate.** `pitch validate` BLOCKs on a superseded figure, a missing canonical headline, or the
  wrong raise entity; the logo export gate BLOCKs an external send while customer permission is pending.
