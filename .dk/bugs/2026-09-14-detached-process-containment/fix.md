# Dedicated attempt ownership guard

A dedicated Linux subreaper owns each local/ARC attempt. It adopts detached orphans, kills direct children through verified pidfds, reaps them, and repeats until no owned child remains. This avoids UID-wide selection, PID reuse and ancestry-loss races. It also drains on normal phase completion.

Local acknowledged-renewal pipe EOF/deadline and SIGTERM trigger draining. ARC sets parent-death SIGTERM and verifies the original controller PID to cover the startup race. The owner marker and watchdog descriptor are removed before the task starts. Controllers never SIGKILL the ownership boundary or release capacity before it drains. Uninterruptible kernel tasks can delay confirmation; the guard remains responsible instead of pretending termination succeeded.

Delegated readiness fails closed when Linux subreaper/pidfd support is unavailable. Standalone execution is unchanged. Real-process regressions cover separate sessions, double-fork orphans, controller death, deadline/EOF, ordinary completion and survival of an unrelated same-UID process. Source-only staging diagnostics remain distinct from immutable-artifact acceptance.

The controller's flock descriptor is inherited by the guard and never passed to the task. Controllers close their own descriptor without explicitly unlocking the shared open-file description. A real delayed-drain/controller-death regression proves restart exclusion, including a simulated cleanup syscall failure. Terminal publication also waits for stdout EOF and an empty validated protocol buffer; retained unvalidated terminals are abandoned on restart instead of replayed.
