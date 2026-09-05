# `/dk.debug` — error handling

## Error Handling

- **Config generation fails**: If introspection cannot determine a required field, write the config with placeholder values and ask the user to fill in the missing fields before proceeding
- **Chrome DevTools connection lost**: `list_pages` to reconnect. If fails, ask user to restart browser and `--resume`.
- **GitHub CLI not authenticated**: `gh auth status`. If not logged in, instruct `! gh auth login`.
- **Auth sign-in changes**: `take_snapshot` to inspect DOM, adapt selectors dynamically.
- **Rate limits**: Pause 60s and retry on `gh issue create` rate limits.
- **Service unreachable**: Mark as unhealthy, skip routes for that service, file a bug issue for the outage.

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

