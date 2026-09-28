# Spike 6: Jev transport (OpenRouter)

**Verdict: not run, because there is no key.** `OPENROUTER_API_KEY` is not set in this environment.

## Question

Does `dkify jev gate` reach the OpenRouter or systemone endpoint and reproduce the noul/choice outputs?

## Commands

```sh
env | grep -c OPENROUTER_API_KEY     # 0
cd s1; echo x >> src/app.py
dkify jev gate                        # [jev] mode unset
```

## Observed

- `jev: off (set [jev] mode = "shadow" or "enforce" to enable)`, exit 0.
- The off path is clean. The transport was not exercised.

## Design change

None yet. Re-run with a key:

```sh
[jev] mode = "shadow"
dkify jev gate
```

Record three things from that run:

- the HTTP status;
- the latency;
- whether the parsed noul/choice output matches the recorded fixtures.

Also check that the missing-key path in `shadow` mode exits 0 with a single `jev.error` event rather than a traceback. `nudge._openrouter` already does this, raising `GeneratorError("OPENROUTER_API_KEY is not set")`.
