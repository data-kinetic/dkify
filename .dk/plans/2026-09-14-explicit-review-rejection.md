# Explicit negative reviewer envelope

1. Preserve actual rc6 ARC Goose gate_failed envelope and compare trusted result/exit provenance.
2. Recognize only clean explicit gate_failed negative review with validated verdict; reject contradictory approval, timeout/error, absent/untrusted result.
3. Replay retained envelope through actual result parsing and implementation rollback, preserving unrelated work; test all failure guards before integration.
