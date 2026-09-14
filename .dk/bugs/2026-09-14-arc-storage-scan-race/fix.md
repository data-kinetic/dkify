# Fix and validation [NOLOG]

Ignore only ENOENT for a discovered descendant that disappears before traversal.
A missing root, permission failure, or other I/O error still fails closed. No
budget, admission, cancellation, or credential policy changes.

16 ARC resource/admission/process tests pass, including deterministic deletion
before scandir, stable-file accounting and byte-limit enforcement, missing root,
EACCES and EIO. A separate3000-scan live filesystem churn reproduction raises zero
errors after the change. Installed-artifact and live ARC retry remain required.
