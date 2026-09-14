# Owned attempt process containment

1. Preserve the exact rc5 failure: the delegated supervisor stopped at105s but nested gate sessions survived120s expiry; manual scoped cleanup followed.
2. Add one Linux subreaper guard per delegated attempt. Keep ownership anchored until all descendants are killed/reaped; use pidfds and confirmed parent identity, never UID-wide selection. Watchdog loss and server cancellation use this boundary.
3. Verify actual detached nested processes, orphan adoption, sibling isolation, watchdog EOF/deadline and normal phase completion; run local/ARC tests and a source-only live diagnostic before another immutable release.

Authorized by the release acceptance plan and parent task; preserve rc5 artifacts unchanged.
