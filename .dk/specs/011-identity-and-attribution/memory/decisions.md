# Decisions — 011-identity-and-attribution

| ID | Decision | Status |
|---|---|---|
| D301 | `.dk/memory/attribution.md` becomes the **single source** for commit identity and trailer, parsed at runtime. Its own promise — "edit freely, changes take effect immediately" — becomes true. | locked |
| D302 | One mechanism, not three. `--author=` on the commit is the mechanism; `GIT_AUTHOR_*`/`GIT_COMMITTER_*` env and `git config user.*` writes are reduced to the cases that genuinely need a committer identity in a detached checkout, and they read the same source. | locked |
| D303 | The 17 hardcoded literals collapse to **one** resolver: `dkify.attribution.identity(project_root)` and `.trailer(project_root)`. A packaged default keeps behaviour identical when the file is absent or malformed. | locked |
| D304 | **Every** agent adapter surfaces the attribution rule, not just opencode. The generated context block names it, so an agent reading only `CLAUDE.md` / `AGENTS.md` / `.goosehints` still learns the rule. | locked |
| D305 | Banned phrases are **enforced, not requested**. A commit or PR body produced through dkify is checked; a banned trailer is stripped with a warning naming the source. Prose alone is a guideline, and `/dk-tag` already refuses to pretend otherwise. | locked |
| D306 | The human's global git config is never modified. Distinctness of bot commits is the whole point of D301's rationale. | locked |
| D307 | Identity is not credentials. This spec never reads, writes or relocates a token. `gh`/keychain wiring is documented as a doctor check, not automated. | locked |
| D308 | `dkify doctor` reports the credential split: whether `gh` is authenticated, whether git can actually reach `origin`, and whether the two agree. "Logged in" and "can push" are different questions and must be asked separately. | locked |
