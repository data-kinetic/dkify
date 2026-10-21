# Intent authoring convention v1

Canonical location: `.dk/intents/NNN-descriptive-slug.md`. Positive decimal ID padded to at least three digits, starting at 001; lowercase kebab slug. Feature plans remain `.dk/specs/<feature>/plan.md`.

Frontmatter: `id` (quoted padded decimal matching filename), `title`, `version` (document revision, initially `1.0.0`), `created`, `updated` (ISO dates), `status` (`draft`, `ready`, `in-progress`, `complete`, `deferred`, `imported`), `owner`. Optional: `repository`, `baseline`, `feature`, `legacy_path`, `sources`. Imported notes retain the original dated filename as `created` and use `imported` unless completion is verified.

Check working-tree and known local/remote branch IDs; select highest +1 and never overwrite a file. Fetch current refs when available, report unavailable refs and recheck the target before merge. Resolve concurrent IDs by renumbering the unmerged intent, metadata and references. Published IDs stay stable. Runtime guards recognize filenames but do not allocate IDs or validate metadata.

Pass the brief explicitly to `/dk-auto .dk/intents/NNN-slug.md`; record source path and document version in feature memory. Planning creates a feature spec and its plan without moving/overwriting the intent. No new CLI, event or machine-readable schema. Legacy `.dk/plans/*.md` stays supported by the guard/task ownership filter; new authoring uses intents.
