# Task 16: remote MCP target contraction

1. Characterize the current remote `auth mcp` and `connect mcp` contracts with focused tests using a temporary HOME, fake credentials, and fake transport. Capture RED for the four-target catalog and retired-target rejection before production edits.
2. Keep `harnesses.py` as the remote MCP target catalog because project scaffold adapters do not preserve its global paths, credentials, transport, or printing behavior. Remove unsupported targets and their renderers, update CLI help and user documentation, and retain the two CLI interfaces.
3. Run the focused suite, inspect the diff and owned paths, and record exact RED/GREEN evidence and the deferred module retirement in the Task 16 report.

No staging, commits, generated-file edits, live configuration writes, or network calls.
