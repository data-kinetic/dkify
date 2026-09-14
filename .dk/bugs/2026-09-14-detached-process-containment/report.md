# Detached gate children survive local lease loss

Exact published rc5, native pinned runtime, real staging run30a06dc8-9ba6-4022-b53c-bbd26b001043 at sourcef502c602fc3bb14a3eb6a33d684ff135a67c05f1.
The initial renewal succeeded; later renewal acknowledgements were deliberately unavailable. The worker stopped its supervisor group at104.99 seconds, but two nested gate processes in a different session remained running beyond120-second expiry. Scoped manual SIGKILL contained them at127 seconds. Server expiry/stale-write fencing and fresh-process abandonment worked; whole-tree containment failed.

The process group assumption is invalid for agent tools that call setsid or double-fork. Both local watchdog and ARC stop_process killed one group and could leave detached descendants. A recursive process snapshot alone would also miss newly forked/reparented descendants and risk recycled PIDs.

Evidence: retained rc5-local-lease-loss.json, rc5-local-lease-loss-containment.json and rc5-local-lease-loss-recovery.json in the staging evidence cache. No published artifact was changed; this is a release blocker.
