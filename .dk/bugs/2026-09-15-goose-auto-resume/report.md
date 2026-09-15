# Goose auto resume loses its input [NOLOG]

Beta report: specify creates a branch/feature stub but returns no_result; resume fails before provider startup with an empty headless prompt.

Confirmed source defects: the pipeline never persists its brief and the resume CLI supplies none. Canonical Goose calls rely on a scaffold-time prompt and reporting block; only dynamic internal calls receive an empty-argument fallback. Missing result files remain failures; the beta's first missing result has not been independently explained.

Plan:
1. Persist private local pipeline input before execution; restore on resume and allow explicit brief recovery for older records.
2. Supply canonical Goose calls with a nonempty recipe argument without replacing installed recipes; verify their existing result instructions reach the provider.
3. Test real Goose startup, interrupted/resumed input, legacy recovery, and preservation of uncertain feature work. Keep rc7 immutable; publish the fix for review before a new candidate.
