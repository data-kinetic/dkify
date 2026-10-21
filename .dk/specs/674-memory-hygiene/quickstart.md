# Quickstart: check 674-memory-hygiene by hand

From the dkify checkout (this branch), with this checkout's dkify (`uv run --frozen dkify`, never the `dkify` on
PATH, which is 3.7.2):

```bash
alias dk='uv run --frozen dkify'
tmp=$(mktemp -d) && git -C "$tmp" init -q && mkdir "$tmp/.dk" && printf 'agents = ["claude"]\n' > "$tmp/.dk/config.toml"
cd "$tmp"

dk tag list                      # [MEMHY] available  Memory and context files tell the truth …  (`dkify tag add MEMHY`)
dk tag add MEMHY                 # added [MEMHY] to .dk/config.toml
dk tag add MEMHY; echo $?        # 2: already exists
dk tag list                      # [MEMHY] error active  max_lines,max_lines,grep,unique,paths_exist …

F=<dkify checkout>/tests/fixtures/memory-hygiene
dk tag check --tag MEMHY --root "$F/violation"; echo $?   # 1 — five FAIL rows, each planted file:line named
dk tag check --tag MEMHY --root "$F/control";   echo $?   # 0 — PASS or SKIP rows, no FAIL
dk tag check --tag MEMHY --root "$F/violation" --format github   # ::error file=…,line=…,title=[MEMHY]::…
dk tag check --changed --root "$F/control"; echo $?       # 2: the two are exclusive
```

Edit-time (Claude Code, in a project with the tag and the hooks rendered by `dk sync`): mark a blocker
`**Status**: Resolved` in a feature's `memory/blockers.md` — the edit is answered with
`dkify tag-gate: … [MEMHY] .dk/specs/…/memory/blockers.md:<n> a resolved blocker is still in blockers.md …`; move the
entry to `memory/archive/blockers-resolved.md` and the next edit passes.

dkify's own tree:

```bash
cd <dkify checkout> && uv run pytest -n 2 tests/acceptance/test_memory_hygiene.py tests/unit/test_tags.py
uv run pytest tests/acceptance/test_budgets.py::test_core_line_budget   # still ≤ 13,500
```
