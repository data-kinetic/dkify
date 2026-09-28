// dkify guards for OMP (oh-my-pi). `dkify sync` renders this file to .omp/extensions/dkify.ts;
// edit the source under .dk/overrides/hooks/omp-dkify.ts, never the render.
//
// All logic lives in the dkify CLI. This extension only translates OMP events into the
// Claude-shaped hook payload that `dkify hook <name>` reads on stdin, and maps the answer
// back: exit 2 blocks (stderr is the reason), exit 0 allows. Written against OMP 18.4
// (extensions.md, shared-events.ts); names marked VERIFY are the ones most likely to move.
//
// Not a dkify project, or dkify not on PATH: every handler allows and says nothing.
// Shell writes are caught best-effort only (redirects, tee); CI (`dkify check`) is the backstop.

import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

// The stable shim `dkify setup` writes, so an older dkify earlier on PATH never answers a hook.
const DKIFY_HOME = process.env.DKIFY_HOME || join(homedir(), ".dk");
const SHIM = join(DKIFY_HOME, "bin", "dkify");
const DKIFY_BIN = existsSync(SHIM) ? SHIM : "dkify";

type HookAnswer = { code: number; stdout: string; stderr: string };
type Payload = Record<string, unknown>;

const HOOK_TIMEOUT_MS = 15_000;
// OMP's file-writing tools. VERIFY: "ast_edit" is the tool name in 18.4 (tools/ast-edit.ts).
// Names that are not tools in a given OMP version simply never match.
const EDIT_TOOLS = new Set(["edit", "write", "ast_edit", "apply_patch", "multi_edit", "replace", "notebook_edit"]);
// Claude's names for the same tools, so `dkify hook` sees one payload shape everywhere.
const CLAUDE_NAME: Record<string, string> = {
  edit: "Edit", write: "Write", ast_edit: "Edit", apply_patch: "Edit", multi_edit: "MultiEdit",
  replace: "Edit", notebook_edit: "NotebookEdit", bash: "Bash",
};
// Output redirection: `> f`, `>> f`, `>| f`, `&> f`, `&>> f` (not `2> f` or `2>&1`), and `tee [-a] f`.
const REDIRECT = /(?:^|[^0-9&>])(?:&>>?|>\||>>?)\s*([^\s;&|<>()]+)/g;
const TEE = /\btee\s+(?:-a\s+)?([^\s;&|<>()]+)/g;
// Commands whose LAST argument is the file they write: in-place editors and copies.
const IN_PLACE = /^(?:sed|perl|gsed)$/;
const COPIES = /^(?:cp|mv|install|ln)$/;

// Shell writes this can see. Still best effort (a script can write anything): CI is the
// backstop, and a missed write is a gap in the guard, never a false block.
export function shellTargets(command: string): string[] {
  const found: string[] = [];
  for (const re of [REDIRECT, TEE]) {
    for (const m of command.matchAll(re)) found.push(m[1]);
  }
  for (const segment of command.split(/&&|\|\||[;|\n]/)) {
    const words = segment.trim().split(/\s+/).filter(Boolean);
    if (words.length < 2) continue;
    const [cmd, ...rest] = words;
    const inPlace = IN_PLACE.test(cmd) && rest.some((w) => /^-[a-zA-Z]*i/.test(w) || w.startsWith("--in-place"));
    if (inPlace || (COPIES.test(cmd) && rest.filter((w) => !w.startsWith("-")).length >= 2)) found.push(rest[rest.length - 1]);
    const dd = cmd === "dd" ? rest.find((w) => w.startsWith("of=")) : undefined;
    if (dd) found.push(dd.slice(3));
  }
  return found.filter((f) => f && f !== "/dev/null" && !/["'`$]/.test(f));
}

let driftWarned = false;
// OMP's extension API is young. If an event stops carrying the fields this reads, say so
// loudly once instead of silently letting every edit through.
function drift(what: string): void {
  if (driftWarned) return;
  driftWarned = true;
  console.error(`dkify: ${what} — OMP's extension API has changed, so dkify's plan-gate is NOT enforcing ` +
    "in this session. Run `dkify doctor`, and report it (CI still checks every PR).");
}

function runHook(name: string, payload: Payload, cwd: string): Promise<HookAnswer> {
  return new Promise((resolve) => {
    let settled = false;
    const done = (answer: HookAnswer) => {
      if (!settled) {
        settled = true;
        resolve(answer);
      }
    };
    let child;
    try {
      child = spawn(DKIFY_BIN, ["hook", name], { cwd, stdio: ["pipe", "pipe", "pipe"] });
    } catch (err) {
      done({ code: -1, stdout: "", stderr: String(err) });
      return;
    }
    let stdout = "";
    let stderr = "";
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
      done({ code: -1, stdout, stderr: `dkify hook ${name} timed out` });
    }, HOOK_TIMEOUT_MS);
    child.stdout.on("data", (chunk: Buffer) => (stdout += chunk.toString()));
    child.stderr.on("data", (chunk: Buffer) => (stderr += chunk.toString()));
    child.on("error", (err: Error) => {
      clearTimeout(timer);
      done({ code: -1, stdout, stderr: String(err) }); // ENOENT: dkify not installed
    });
    child.on("close", (code: number | null) => {
      clearTimeout(timer);
      done({ code: code ?? -1, stdout, stderr });
    });
    child.stdin.on("error", () => {}); // the hook may exit before reading stdin
    child.stdin.end(JSON.stringify(payload));
  });
}

function asList(value: unknown): string[] {
  if (typeof value === "string" && value) return [value];
  if (Array.isArray(value)) return value.filter((v): v is string => typeof v === "string" && v.length > 0);
  return [];
}

// Files a tool call would write. OMP normalises edit input so `path` / `paths` are present
// for every edit mode (shared-events.ts, ToolCallEventResult docs).
function targets(toolName: string, input: Record<string, unknown>): string[] {
  if (EDIT_TOOLS.has(toolName)) {
    return [...asList(input.path), ...asList(input.paths), ...asList(input.file_path)];
  }
  if (toolName === "bash" && typeof input.command === "string") return shellTargets(input.command);
  return [];
}

function payloadFor(cwd: string, event: string, toolName: string, files: string[], input: Record<string, unknown>): Payload {
  // every target in ONE hook call: one process per tool call, not per file
  const toolInput: Record<string, unknown> = files.length ? { file_path: files[0], paths: files } : {};
  if (typeof input.input === "string") toolInput.input = input.input; // apply_patch text: the hook reads its file headers
  return { cwd, hook_event_name: event, tool_name: CLAUDE_NAME[toolName] ?? toolName, tool_input: toolInput };
}

export default function dkify(pi: any) {
  // PreToolUse → plan-gate. Exit 2 blocks the call; stderr is the reason the model sees.
  pi.on("tool_call", async (event: any, ctx: any) => {
    if (typeof event?.toolName !== "string" || typeof ctx?.cwd !== "string") {
      drift("tool_call carries no toolName/cwd");
      return;
    }
    const toolName: string = event.toolName;
    if (!EDIT_TOOLS.has(toolName) && toolName !== "bash") return;
    const input = (event.input ?? {}) as Record<string, unknown>;
    const files = targets(toolName, input);
    if (!files.length && typeof input.input !== "string") {
      if (EDIT_TOOLS.has(toolName)) drift(`${toolName} call names no path`);
      return;
    }
    const answer = await runHook("plan-gate", payloadFor(ctx.cwd, "PreToolUse", toolName, files, input), ctx.cwd);
    if (answer.code === 2) return { block: true, reason: answer.stderr.trim() || "blocked by dkify plan-gate" };
    return;
  });

  // PostToolUse → tag-gate. A violation is appended to the tool result so the model fixes it.
  pi.on("tool_result", async (event: any, ctx: any) => {
    if (!EDIT_TOOLS.has(event.toolName) || event.isError) return;
    const input = (event.input ?? {}) as Record<string, unknown>;
    const files = targets(event.toolName, input);
    const answer = await runHook("tag-gate", payloadFor(ctx.cwd, "PostToolUse", event.toolName, files, input), ctx.cwd);
    if (answer.code !== 2 || !answer.stderr.trim()) return;
    return { content: [...(event.content ?? []), { type: "text", text: answer.stderr.trim() }] };
  });

  // SessionStart → brief. OMP has no additionalContext return here, so the brief is queued
  // as a hidden message for the first turn. VERIFY: deliverAs "nextTurn" semantics.
  pi.on("session_start", async (_event: any, ctx: any) => {
    const answer = await runHook("brief", { cwd: ctx.cwd, hook_event_name: "SessionStart", source: "startup" }, ctx.cwd);
    if (answer.code !== 0 || !answer.stdout.trim()) return;
    let text = "";
    try {
      text = JSON.parse(answer.stdout)?.hookSpecificOutput?.additionalContext ?? "";
    } catch {
      text = answer.stdout.trim();
    }
    if (text) {
      pi.sendMessage({ customType: "dkify-brief", content: text, display: false, attribution: "agent" }, { deliverAs: "nextTurn" });
    }
  });

  // Stop → the nudge seam. A block keeps the main session going with the reason as its next
  // instruction. Main session only: OMP never fires this for task subagents.
  pi.on("session_stop", async (event: any, ctx: any) => {
    const payload = {
      cwd: ctx.cwd,
      hook_event_name: "Stop",
      session_id: event.session_id,
      stop_hook_active: Boolean(event.stop_hook_active),
    };
    const answer = await runHook("stop", payload, ctx.cwd);
    if (answer.code === 2) {
      return { decision: "block", reason: answer.stderr.trim() || "dkify: work is not finished" };
    }
    if (answer.code === 0 && answer.stdout.trim()) {
      try {
        const out = JSON.parse(answer.stdout);
        if (out?.decision === "block" && out.reason) return { decision: "block", reason: String(out.reason) };
      } catch {
        // not JSON: nothing to act on
      }
    }
    return;
  });
}
