# OpenHands Software Agent SDK — research notes for dkify v3

Researched 2026-09-28. Sources: docs.openhands.dev/sdk (all pages pulled as raw `.md` via
https://docs.openhands.dev/llms.txt), github.com/OpenHands/software-agent-sdk, PyPI JSON API, and an
installed copy (openhands-* 1.49.6, Python 3.12, throwaway venv under `lazarus/ohsdk/`). Anything I
did not see in docs or source is marked **unverified**. Raw doc copies: `lazarus/ohsdk/docs/*.md`.

## 0. Package facts (verified)

| package | ver | role | wheel | own deps |
|---|---|---|---|---|
| openhands-sdk | 1.49.6 | Agent, Conversation, LLM, events, hooks, skills, critic, security, ACPAgent, LocalWorkspace | 885 KB | litellm, fastmcp 3, pydantic, agent-client-protocol, lmnr (Laminar tracing), tree-sitter(-bash), pillow, fakeredis[lua], httpx, websockets, tenacity, joserfc |
| openhands-tools | 1.49.6 | terminal (libtmux), file_editor, apply_patch, glob, grep, task_tracker, browser_use, task/delegate/workflow (sub-agents), ask_oracle, tom_consult | 197 KB | browser-use, libtmux, tom-swe, … |
| openhands-workspace | 1.49.6 | DockerWorkspace, APIRemoteWorkspace, cloud, apptainer, k8s agent-sandbox | 37 KB | depends on openhands-agent-server |
| openhands-agent-server | 1.49.6 | FastAPI+uvicorn REST/WebSocket server, sqlite/alembic, docker SDK, openai | 333 KB | |

- License: MIT (repo LICENSE, GitHub API `spdx_id: MIT`); PyPI metadata has no license field.
- `requires_python >=3.12` for all four (dkify's floor is 3.11 — a hard mismatch for an in-core dependency).
- 98 releases since 1.0.0a1 on 2025-10-14; 1.49.2→1.49.6 between 2026-09-17 and 2026-09-25 — near-daily
  patch cadence, minor bumps weekly. Semver-ish but deprecations land fast (e.g. `acp_env` removed in 1.29).
- Repo: ~1.18k stars, ~515 open issues+PRs, pushed today. Examples: `examples/01_standalone_sdk` (59 scripts),
  `02_remote_agent_server`, `03_github_workflows`, `05_skills_and_plugins`.
- Measured: `openhands-sdk` alone = 138 packages, **295 MB** venv; all four = 198 packages, **518 MB**
  (litellm 86 MB, googleapiclient 102 MB, grpc 40 MB, botocore 25 MB). Cold `import openhands.sdk` ≈10 s
  (bytecode compile), warm ≈2.0–2.4 s; `litellm` alone ≈1.6 s. Prints a banner to **stderr** on import
  (`OPENHANDS_SUPPRESS_BANNER=1`).

## 1. Architecture

- **LLM** — LiteLLM-backed (`provider/model` naming; Chat Completions + Responses API), so Anthropic, OpenAI,
  OpenRouter (`openrouter/...`), Bedrock, Vertex, NVIDIA NIM, litellm_proxy all work. Retries, streaming
  (`stream_callbacks`, token callbacks), reasoning traces (Anthropic extended thinking, OpenAI encrypted
  reasoning). `usage_id` names each LLM for cost attribution. `LLMProfileStore` persists named profiles
  (`.openhands/profiles`); `LLMRegistry`. `LLM.subscription_login(vendor="openai")` uses a ChatGPT Plus/Pro
  subscription for Codex models (OAuth, cached in `~/.openhands/auth/`). https://docs.openhands.dev/sdk/arch/llm.md,
  https://docs.openhands.dev/sdk/guides/llm-subscriptions.md
- **Agent** — stateless reasoning-action loop over tools (`Agent(llm, tools=[Tool(name=...)], agent_context, condenser, critic, mcp_config, security_analyzer)`); `get_default_agent(llm)` preset; `OpenHandsAgentSettings.create_agent()` for serializable config. Parallel tool calls within a turn supported. https://docs.openhands.dev/sdk/arch/agent.md
- **Conversation** — owns state + event log; `LocalConversation` or `RemoteConversation` chosen by workspace type. Verified signature includes `workspace, persistence_dir, conversation_id, callbacks, token_callbacks, stream_callbacks, hook_config, max_iteration_per_run=500, stuck_detection, visualizer, secrets, delete_on_close=True, tags, max_budget_per_run, …`. Methods: `send_message, run, arun, pause, interrupt, fork, ask_agent, switch_llm, switch_profile, switch_acp_model, execute_tool, condense, set_confirmation_policy, set_security_analyzer, conversation_stats`.
- **Tools** — Action/Observation Pydantic schema pattern; built-ins listed above; custom tools; client-defined tools; structured output schemas on tools. https://docs.openhands.dev/sdk/arch/tool-system.md
- **MCP** — `mcp_config` (Claude-style `{"mcpServers": {...}}`) via fastmcp; stdio/HTTP, OAuth. https://docs.openhands.dev/sdk/guides/mcp.md
- **Skills** — `load_project_skills(work_dir)` reads (verified in source) `AGENTS.md`/`agent.md`, `CLAUDE.md`, `GEMINI.md`, `.cursorrules` at work dir and git root (always-on repo context), nested `AGENTS.md` as path rules, and `.agents/skills/`, `.openhands/skills/`, `.openhands/microagents/` (legacy). Supports AgentSkills `SKILL.md` progressive disclosure (`invoke_skill()`), keyword/task/path triggers. **Does not scan `.claude/skills/` or `.claude/commands/`** (grep of source). Plugins follow the Claude Code plugin layout (`.claude-plugin/` manifest dirs accepted; skills/hooks/agents/commands/MCP). File-based sub-agents: `.agents/agents/*.md` / `.openhands/agents/*.md` with frontmatter (`name, description, tools, model, skills, hooks, permission_mode, max_iteration_per_run, mcp_servers`) — near-identical to Claude Code subagent files. https://docs.openhands.dev/sdk/arch/skill.md, https://docs.openhands.dev/sdk/guides/skill.md, https://docs.openhands.dev/sdk/guides/agent-file-based.md, https://docs.openhands.dev/sdk/guides/plugins.md
- **Condensers** — `LLMSummarizingCondenser`, `PipelineCondenser`, `NoOpCondenser`. https://docs.openhands.dev/sdk/arch/condenser.md
- **Security** — `ConfirmationPolicy` (`AlwaysConfirm`, `NeverConfirm`, `ConfirmRisky`) + `LLMSecurityAnalyzer` (LOW/MEDIUM/HIGH/UNKNOWN risk per action), defense-in-depth example, optional `toolshield` extra. https://docs.openhands.dev/sdk/guides/security.md
- **Events** — immutable Pydantic events (`MessageEvent, ActionEvent, ObservationEvent, AgentErrorEvent, ConversationStateUpdateEvent, HookExecutionEvent, …`), JSON-serializable, delivered to `callbacks`; `visualizer=None` disables Rich terminal output. OpenTelemetry tracing (Laminar, Honeycomb, any OTLP). https://docs.openhands.dev/sdk/arch/events.md
- **Persistence/resume** — `persistence_dir` + `conversation_id` → `base_state.json` + `events/event-NNNNN-*.json`; reconstruct with same id to resume. Pause/resume, fork. https://docs.openhands.dev/sdk/guides/convo-persistence.md
- **Metrics** — per-LLM `metrics.accumulated_cost`, `token_usages`, `response_latencies`; `conversation_stats.get_combined_metrics()`; `max_budget_per_run`. https://docs.openhands.dev/sdk/guides/metrics.md
- **Stuck detector** (loops/repeats), **Goal loop**, **Critic** — see §6.

## 2. Workspaces

- `LocalWorkspace` (or a plain path string): subprocess on host, no isolation. `workspace.execute_command()` → `CommandResult{stdout, stderr, exit_code, timeout, duration}` — usable directly for dkify's deterministic gates.
- `RemoteWorkspace` → agent-server over HTTP/WS. Concrete: `DockerWorkspace(server_image="ghcr.io/openhands/agent-server:latest-python")`, `DockerDevWorkspace` (custom base image), `APIRemoteWorkspace` (OpenHands Runtime API), OpenHands Cloud workspace, Apptainer, k8s agent-sandbox, deferred-init warm pools.
- Agent-server (`python -m openhands.agent_server`): FastAPI, `X-Session-API-Key` auth (`OH_SESSION_API_KEYS_n`), `OH_SECRET_KEY` encrypts stored secrets. Routes (from source): `/api/conversations` (create/search/count/runtime), `/api/conversations/{id}/events`, WS `/sockets/events/{id}` (prefix unverified), `/api/bash/*`, `/api/file/upload`, `/api/git/{changes,diff,commits}`, `/api/profiles`, `/api/meta-profiles`, `/api/plugins`, `/api/hooks`, `/health`, `/ready`, plus an OpenAI-compatible Chat Completions/Responses gateway. Conversation-create request has **`worktree: bool`** — "create a dedicated git worktree for this conversation under `/tmp/conversation-worktrees/<id>/<project>`" (source: `sdk/conversation/request.py`). TypeScript client exists. https://docs.openhands.dev/sdk/arch/agent-server.md, https://docs.openhands.dev/sdk/guides/agent-server/overview.md
- Relevance to DK-OS hosted runner: this is a ready-made sandboxed worker with a REST/WS contract, event streaming and persistence. It overlaps with dkify's `python -m dkify.execution` worker + pinned image; DK-OS could place agent-server pods instead of a bespoke worker.

## 3. Multi-agent

- `TaskToolSet` — parent delegates to sub-agents that run **synchronously** and return results; `DelegateAction` (`spawn`/`delegate` with ids→tasks) in `openhands.tools.delegate`; `WorkflowToolSet` — the LLM writes an `async def main(wf)` script using `wf.run_agent / map_agents(max_concurrency≤64) / reduce_agent / pipeline` for parallel fan-out (docs call it an MVP that executes generated Python in-process). Sub-agents inherit `parent.state.workspace.working_dir` (source: `tools/task/manager.py`, `tools/delegate/impl.py`) — **they share one directory; no per-sub-agent worktree**.
- Concurrency outside the LLM: documented pattern is N `Conversation`s run via `loop.run_in_executor` + `asyncio.gather`, or `conversation.arun()`. https://docs.openhands.dev/sdk/guides/convo-async.md. Each conversation takes its own `workspace=` path, so a dkify-owned orchestrator can create `git worktree add` per task and hand each conversation that dir. No built-in DAG/wave scheduler, merge-back, or conflict handling (none found in docs or source) — dkify still owns that.
- Remote: agent-server `worktree=true` per conversation gives isolation server-side.

## 4. LLM routing / lanes

- `RouterLLM` base (`select_llm(messages) -> key`), built-in `MultimodalRouter`, `random` impl. https://docs.openhands.dev/sdk/guides/llm-routing.md
- `FallbackStrategy(fallback_llms=[profile names])` — **transient errors only** (rate limit/timeout/connection), per-call. Not quality escalation. https://docs.openhands.dev/sdk/guides/llm-fallback.md
- `conversation.switch_profile(name)` / `switch_llm` mid-conversation (example 44); `route_task_to_model` tool + `MetaProfile{classifier_model, classes:[{description, model}]}` — a cheap classifier LLM picks a profile (example 59). That is essentially "Jev" + lanes, built in.
- File-based sub-agents carry `model: <profile>` → per-agent lane.
- One-rung escalation on gate failure: not built in; implement as `if gate red: conversation.switch_profile(next_lane); send_message(failure_report); run()` (straightforward with verified API).

## 5. Driving Claude Code / Codex (ACP)

- `ACPAgent(acp_command=[...])` spawns an Agent Client Protocol server over stdio JSON-RPC; the server owns its LLM, tools, context; OpenHands just sends messages, collects events, and captures usage/cost into `LLM.metrics`. Pinned install catalog (source `sdk/settings/acp_install_catalog.py`): `claude-code` (`@agentclientprotocol/claude-agent-acp` 0.63.0), `codex` (`@agentclientprotocol/codex-acp` 1.10.0), `gemini-cli`, `kimi-code`, `pi`, `opencode`. Works with RemoteConversation/Docker too. https://docs.openhands.dev/sdk/guides/agent-acp.md
- Limits with ACPAgent: no OpenHands `tools`, `mcp_config`, `condenser`, or `critic`; skills are prompt-injected only; path rules not injected; **permission requests auto-approved**. Hooks: SDK-level hooks around ACP tool calls **unverified** (ACP server executes tools itself) — rely on Claude Code's / Codex's own hooks instead.
- Auth/billing: ACPAgent picks ChatGPT subscription (`~/.codex/auth.json`) for codex-acp when present — so Codex subscription is usable. For Claude: claude-agent-acp uses the Claude Agent SDK; reports say it requires `ANTHROPIC_API_KEY` and does not accept Pro/Max OAuth (https://github.com/openclaw/openclaw/issues/53456, unverified by me). Anthropic's "Agent SDK monthly credit for Claude plans" (effective 2026-06-15) was **paused** per https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan — policy in flux; treat Claude-subscription billing through OpenHands as unverified/not relied upon.
- Native `Agent` = OpenHands' own loop calling LLM APIs directly via LiteLLM → API-key (or OpenRouter) billing; ChatGPT subscription via `subscription_login`.

## 6. Hooks, gates, critic/judge

- Hooks mirror the **Claude Code hook contract**: `PreToolUse`, `PostToolUse`, `UserPromptSubmit`, `Stop`, `SessionStart`, `SessionEnd`; exit 0 = proceed (stdout JSON `decision/reason/additionalContext/continue`), exit 2 = block (Stop: prevents finishing); types `command` | `prompt` (one LLM call) | `agent` (sub-agent). `HookConfig.from_dict({"hooks": {...}})` accepts Claude-style JSON. https://docs.openhands.dev/sdk/guides/hooks.md → dkify's existing hook scripts are largely portable.
- A `Stop` command hook running lint/type/test and exiting 2 on red = "cannot finish until gates are green", in-loop.
- `run_goal(conversation, objective, judge_llm, max_iterations=10) -> GoalOutcome{status: complete|capped, iterations, verdict{score, complete, missing}}` — LLM-as-judge audits transcript for evidence. https://docs.openhands.dev/sdk/guides/convo-goal.md
- Critic: `CriticBase` with impls `agent_finished`, `empty_patch`, `pass_critic`, `APIBasedCritic` (OpenHands-hosted critic model; auto-configured only with OpenHands LLM proxy) + `IterativeRefinementConfig(success_threshold, max_iterations)`. Experimental. https://docs.openhands.dev/sdk/guides/critic.md
- `ask_oracle` tool: consult a second LLM profile for advice.

## 7. Maturity summary

MIT; Python ≥3.12; v1.49.x; ~1 year old, near-daily releases; heavy (295–518 MB, ~2 s warm import);
pulls litellm (large, releases constantly — a supply-chain surface worth pinning), lmnr, browser-use (tools pkg). Fast-moving API with deprecations inside
minor versions → pin exact versions.

## 8. Recommendation (see report for condensed version)

- **dkify core (3.11+, tiny)**: skills/commands, hooks, graph/waves, gate runner, worktree create/merge/rollback,
  lanes table, event schema (`dk.run.*` JSONL). No OpenHands import.
- **`dkify-agents` (optional extra, py≥3.12)**: headless executor on OpenHands SDK — one `Conversation` per task in a
  dkify-created worktree; `Agent` (API/OpenRouter via LiteLLM) or `ACPAgent` (claude-code / codex backends);
  lanes → `LLMProfileStore` profiles; escalation via `switch_profile`; Jev → `MetaProfile` classifier or a single
  cheap `LLM.completion`; judge → `run_goal` or a prompt `Stop` hook; gates → `workspace.execute_command` +
  `Stop` hook; events → callbacks re-emitted as dkify JSONL (`visualizer=None`). Replaces the 2k-line loop and the
  OpenRouter dispatcher.
- **`dkify-ops` (DK-OS)**: run the agent-server image as the hosted worker (REST/WS, `worktree=true`, persistence,
  session keys); DK-OS dispatches `POST /api/conversations`, subscribes to the WS event stream, maps to `dk.run.sync.v2`.
- **Stay native**: interactive `/dk-swarm`/`/dk-implement` inside Claude Code/Codex should use their own subagents
  + worktrees (subscription billing, user's hooks/skills, no extra runtime).
