# Codex final-message overwrite

The DK-ops dev pilot wrote a structured blocked result, then Codex's `-o` final-message writer replaced `result.json` with prose. The runtime consequently recorded `no_result`; implement rolled back work whose intended result was blocked. Original pilot evidence is retained without rewriting its terminal record.

Plan: (1) separate final-message capture from the authoritative report; (2) reproduce Codex's two writes with a real subprocess and verify blocked work survives without a tick; (3) run adapter/implement regressions and package a clean isolated fix.
