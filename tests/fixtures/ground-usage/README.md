# ground-usage fixture

Hand-made, structure only: it holds no real transcript text. Every text field is the canary string
`CANARY-TEXT-DO-NOT-LEAK`, so a test can prove that none of it reaches a record or the output.

One session, laid out as Claude Code keeps it under `$CLAUDE_CONFIG_DIR/projects/<cwd>/`:
a main transcript and one subagent file. The main file holds, in order: a headless prompt (09:00:00),
a message streamed twice (`m1`, counted once, by its last line), a `tool_result` user line (not a prompt),
a read, a sidechain line (not counted in the main file), the first `Write` of
`.dk/specs/001-demo/spec.md` (09:00:30, the end of the window) and a later message (not counted).
The subagent file holds one message inside the window and one after it.

`expected.json` is the hand-computed count: 3 main messages (100+50+30 prompt, 10+20+40 completion,
1000+1500+1800 cache read, 200+0+100 cache write) plus the subagent's first message (7, 3, 70, 0).
Thinking tokens are not split out in the fixture, so that bucket is null.
