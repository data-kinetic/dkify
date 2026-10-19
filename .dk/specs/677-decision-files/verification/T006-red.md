# T006 red run

Unchanged code. `uv run pytest --runxfail tests/unit/test_skill_lint.py -p no:xdist`: 5 fail, the rest pass. Both new lints are marked `xfail(strict=True)` until T013: the by-hand lint names every offending line (dk-build.md:47, dk-constitution.md:13/44/58, dk-plan.md:13/30/46, dk-stage.md:43), and the four bodies that record decisions do not contain `sh "$(dkify path --packaged scripts/decisions.sh)" new`. The planted-violation test (`test_the_by_hand_lint_catches_what_it_claims`) is unmarked: it holds today, proving the pattern catches the shipped wording and passes the new one. Failure lines:

```
E       AssertionError: say `scripts/decisions.sh new`, never a D-number or the numbered file: ['commands/dk-build.md:47', 'commands/dk-constitution.md:13', 'commands/dk-constitution.md:44', 'commands/dk-constitution.md:58', 'commands/dk-plan.md:13', 'commands/dk-plan.md:30', 'commands/dk-plan.md:46', 'commands/dk-stage.md:43']
FAILED tests/unit/test_skill_lint.py::test_no_body_numbers_decisions_by_hand
FAILED tests/unit/test_skill_lint.py::test_the_bodies_that_record_decisions_run_the_script[dk-plan]
FAILED tests/unit/test_skill_lint.py::test_the_bodies_that_record_decisions_run_the_script[dk-constitution]
FAILED tests/unit/test_skill_lint.py::test_the_bodies_that_record_decisions_run_the_script[dk-stage]
FAILED tests/unit/test_skill_lint.py::test_the_bodies_that_record_decisions_run_the_script[dk-build]
```
