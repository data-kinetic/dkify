# Goose independent review drops the dynamic body

Installed rc3 local execution completed the shared staging task and passed its
unittest gate. Its independent Goose review then failed immediately because
`.goose/recipes/dk.review.yaml` did not exist. Carbon retained the work and accepted
a terminal `reviewer_unavailable` result.

`dk.review` is an internal call, not a catalog command. The pipeline supplies an
explicit body with task context and a verdict payload schema. Goose ignored that
body and always selected an installed recipe. Adding a static fixture recipe would
hide the adapter defect and discard the actual supplied review context.
