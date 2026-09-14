# ARC storage traversal race [NOLOG]

Actual rc3 ARC attempt720fb730-83d6-474c-89c7-ee2356cea87f emitted verified,
then cancelled four seconds later. Its durable ARC result specifically reported
runtime/storage limit exceeded. Retained usage was107151360bytes/8109entries,
far below2GiB/job and100000entries;125942378496bytes remained free.

The watchdog treats every OSError from usage traversal as a resource failure.
os.walk invokes its error callback when a discovered descendant disappears before
scandir; raising that benign ENOENT cancels normal agents that churn temporary
directories. Exact installed rc3 reproduced3FileNotFoundErrors in22scans of an
isolated temporary tree. The live instant was not instrumented, so this race is a
strongly supported cause, not a captured live exception. Existing receipts remain.
