# Baseline (T001)

origin/main f87126ed, 2026-10-26.

- `src/dkify` non-blank Python lines: 18397 (CORE_LINES 20000).
- Rendered `dk-plan` body (`render.for_agent`): claude 4534 bytes, codex 4534 bytes; raw file 4534 bytes; the command-body cap is 9216 bytes.
- `pytest tests/unit/test_ground_guidance.py tests/unit/test_skill_lint.py -q`: passed.
- Step 2 on this head:

> 2. If the spec still has `[NEEDS CLARIFICATION]` markers or `Pending` clarifications that change scope, security or UX, stop and name them: run `/dk-clarify` first. Minor ones: plan around them and list them as risks.

- Rules on this head:

> - Every technology choice has a rationale and the alternatives it beat.
> - The data model covers every entity in the spec; the contracts cover every interaction in the stories.
> - Plan the simplest thing that meets the spec. No speculative layers, flags or abstractions.
> - Never change `spec.md` here, except to note a contradiction you found — then tell the user.
