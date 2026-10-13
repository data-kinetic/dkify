// dkify guards for OMP (oh-my-pi). `dkify sync` renders this file to .omp/extensions/dkify.ts;
// edit the source under .dk/overrides/hooks/omp-dkify.ts, never the render.
//
// All logic lives in the dkify CLI. This extension only translates OMP events into the
// Claude-shaped hook payload that `dkify hook <name>` reads on stdin, and maps the answer
// back: exit 2 blocks (stderr is the reason), exit 0 allows (a `systemMessage` on stdout is a
// warning for the person: the plan gate let an edit through without judging it). Written against OMP 18.4
// (extensions.md, shared-events.ts); names marked VERIFY are the ones most likely to move.
//
// Not a dkify project, or dkify not on PATH: every handler allows and says nothing.
// Shell writes are caught best-effort only (redirects, tee); CI (`dkify check`) is the backstop.

import { spawn } from "node:child_process";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

// The stable shim `dkify setup` writes, so an older dkify earlier on PATH never answers a hook.
const DKIFY_HOME = process.env.DKIFY_HOME || join(homedir(), ".dk");
const SHIM = join(DKIFY_HOME, "bin", "dkify");
const DKIFY_BIN = existsSync(SHIM) ? SHIM : "dkify";

// Resolved from the module file, not the cwd, so this is correct in worktrees and when OMP
// starts in a subdirectory: the render always lives at <repo>/.omp/extensions/dkify.ts.
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
// Where dkify renders skills: .claude/skills with Claude, else .agents/skills (render.skill_dirs_for).
const SKILLS_DIRS = [join(ROOT, ".claude", "skills"), join(ROOT, ".agents", "skills")];

type HookAnswer = { code: number; stdout: string; stderr: string };
let unjudgedSaid = ""; // the last "plan gate is not judging here" warning shown in this session
type Payload = Record<string, unknown>;
type HookSupport = "ok" | "absent" | "no-hook";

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
// A `cd`/`pushd` moves later targets; after one this cannot follow, relative targets are dropped.
// What never runs as shell (#673): a quote, a heredoc body, a `[[ ]]`/`(( ))` test (its `>` compares).
const INERT = /'[^']*'|"(?:[^"\\]|\\.)*"|\[\[[^\n;]*?\]\]|\(\([^\n;()]*\)\)/y;
const HEREDOC = /(?<!<)<<(?!<)-?[ \t]*(?:'([^'\n]*)'|"([^"\n]*)"|\\?([^\s;&|<>()'"]+))/y;
const at = (re: RegExp, s: string, i: number) => ((re.lastIndex = i), re.exec(s));

// `command` with its inert text blanked; a quoted plain path is unquoted, and text holding `$(`
// or a backtick stays (it runs). An unterminated quote or heredoc leaves the rest as shell.
export function shellCode(command: string): string {
  const out: string[] = [];
  let heredocs: [string, boolean][] = [];
  for (let i = 0; i < command.length; ) {
    const c = command[i], inert = at(INERT, command, i), here = at(HEREDOC, command, i);
    if (c === "\\" || !(inert || here || (c === "\n" && heredocs.length))) {
      out.push(c === "\\" ? command.slice(i, i + 2) : c);
      i += c === "\\" ? 2 : 1;
    } else if (inert) {
      const text = inert[0], inner = `'"`.includes(c) ? text.slice(1, -1) : "";
      const live = c !== "'" && (text.includes("$(") || text.includes("`"));
      out.push(live ? text : /^[\w./-]+$/.test(inner) ? inner : `'"`.includes(c) ? "''" : ":");
      i += text.length;
    } else if (here) { // its body starts on the next line
      heredocs.push([here[1] ?? here[2] ?? here[3], here[3] !== undefined]);
      out.push("<< ");
      i += here[0].length;
    } else {
      for (const [delim, expands] of heredocs) {
        const re = new RegExp(`^[ \\t]*${delim.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}[ \\t]*$`, "mg");
        re.lastIndex = i + 1;
        const end = re.exec(command);
        if (!end) break;
        const body = command.slice(i + 1, end.index);
        out.push(expands && (body.includes("$(") || body.includes("`")) ? "\n" + body : "");
        i = end.index + end[0].length;
      }
      out.push("\n");
      i += 1;
      heredocs = [];
    }
  }
  return out.join("");
}

export function shellTargets(command: string): string[] {
  const found: string[] = [];
  command = shellCode(command);
  const join = (dir: string, f: string) => (!dir || f.startsWith("/") ? f : `${dir.replace(/\/+$/, "")}/${f}`);
  let here: string | null = ""; // where a `cd` went: "" the session's cwd, null somewhere unknown
  for (const part of command.split(/&&|\|\||[;\n]/)) {
    const first = part.replace(/\(/g, " ").trim().split(/\s+/).filter(Boolean);
    if (first[0] === "cd" || first[0] === "pushd") {
      const to = first.length === 2 && here !== null && !/["'`$~]/.test(first[1]) ? first[1] : "-";
      here = to === "-" || here === null ? null : join(here, to);
      continue;
    }
    const got: string[] = [];
    for (const re of [REDIRECT, TEE]) {
      for (const m of part.matchAll(re)) got.push(m[1]);
    }
    for (const segment of part.split("|")) {
      const words = segment.trim().split(/\s+/).filter(Boolean);
      if (words.length < 2) continue;
      const [cmd, ...rest] = words;
      const inPlace = IN_PLACE.test(cmd) && rest.some((w) => /^-[a-zA-Z]*i/.test(w) || w.startsWith("--in-place"));
      if (inPlace || (COPIES.test(cmd) && rest.filter((w) => !w.startsWith("-")).length >= 2)) got.push(rest[rest.length - 1]);
      const dd = cmd === "dd" ? rest.find((w) => w.startsWith("of=")) : undefined;
      if (dd) got.push(dd.slice(3));
    }
    for (const f of got) {
      if (f && f !== "/dev/null" && !/["'`$]/.test(f) && (here !== null || f.startsWith("/"))) found.push(join(here ?? "", f));
    }
  }
  return found;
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

function spawnHook(name: string, payload: Payload, cwd: string): Promise<HookAnswer> {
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
      child = spawn(DKIFY_BIN, ["hook", name, "--agent", "omp"], { cwd, stdio: ["pipe", "pipe", "pipe"] });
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

let hookSupport: Promise<HookSupport> | undefined;

// Probed once per process: a real hook run outside any project, which touches nothing
// (hooks.run returns 0 whenever the cwd is not a dkify project) but still tells us whether
// `dkify hook` behaves. `dkify hook --help` is NOT a safe probe: dkify's `hook` fast path
// treats any second argv as a hook name, so `--help` exits 2 even on a hook-capable dkify.
function probeHookSupport(): Promise<HookSupport> {
  hookSupport ??= spawnHook("brief", { cwd: "/", hook_event_name: "SessionStart", source: "startup" }, "/").then(
    // Node reports a missing binary as ENOENT; Bun throws "Executable not found in $PATH".
    (answer): HookSupport =>
      answer.code === 0 ? "ok" : /ENOENT|Executable not found/.test(answer.stderr) ? "absent" : "no-hook",
  );
  return hookSupport;
}

let hookSupportWarned = false;

// Every handler below only cares whether the answer is "block" (exit 2); a dkify with no
// `hook` command also exits non-zero (a Typer/argparse usage error), and reading that as
// "block" refuses every edit forever and loops session_stop. Route every call through the
// probe first so a stale or missing dkify always allows, and say so once — the same "say it
// loudly once" pattern as drift() — instead of silently turning the guards off.
async function runHook(name: string, payload: Payload, cwd: string): Promise<HookAnswer> {
  const support = await probeHookSupport();
  if (support === "ok") return spawnHook(name, payload, cwd);
  if (support === "no-hook" && !hookSupportWarned) {
    hookSupportWarned = true;
    console.error("dkify: `dkify hook` did not answer like a hook (an old dkify earlier on PATH?) — dkify's " +
      "guards are NOT enforcing in this session. Run `dkify setup`, or upgrade dkify.");
  }
  return { code: -1, stdout: "", stderr: "" }; // "absent" keeps the existing not-installed contract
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

type SkillCommand = { name: string; description: string; dir: string };
type CommandContext = { ui?: { notify?(message: string, level: string): void } };

const SKILL_NAME = /^[a-z0-9][a-z0-9-]*$/;

// Frontmatter is plain `key: value` lines between the two "---" fences (the same shape
// dkify's own render.py writes: name, description, argument-hint). Good enough for the
// scalar fields read here; no yaml dependency for a handful of strings.
function parseFrontmatter(text: string): Record<string, string> {
  const fields: Record<string, string> = {};
  if (!text.startsWith("---\n")) return fields;
  const end = text.indexOf("\n---\n", 4);
  if (end < 0) return fields;
  for (const line of text.slice(4, end).split("\n")) {
    const m = /^([A-Za-z0-9_-]+):\s*(.*)$/.exec(line);
    if (m) fields[m[1]] = m[2].trim().replace(/^(["'])(.*)\1$/, "$2");
  }
  return fields;
}

function stripFrontmatter(text: string): string {
  if (!text.startsWith("---\n")) return text;
  const end = text.indexOf("\n---\n", 4);
  return end < 0 ? text : text.slice(end + 5);
}

// dkify renders its commands only as skills: .claude/skills/<name>/SKILL.md, or .agents/skills in
// a project without Claude (#549) — the only place they live (AGENTS.md tells users to run
// /dk-specify, …). OMP discovers them, but only as /skill:<name>, with no $ARGUMENTS expansion:
// that only applies to .claude/commands/*.md file commands, not skills. Register each skill as a
// real command so /dk-specify works, one level deep; a name in both dirs registers once, Claude's.
function claudeSkills(): SkillCommand[] {
  const skills: SkillCommand[] = [];
  for (const root of SKILLS_DIRS) {
    let entries;
    try {
      entries = readdirSync(root, { withFileTypes: true });
    } catch {
      continue; // no skills dir here: nothing to register from it
    }
    for (const entry of entries) {
      if (!entry.isDirectory()) continue;
      const dir = join(root, entry.name);
      let text: string;
      try {
        text = readFileSync(join(dir, "SKILL.md"), "utf8");
      } catch {
        continue; // no SKILL.md, or unreadable: skip it
      }
      const fields = parseFrontmatter(text);
      if (fields["user-invocable"] === "false") continue; // Claude hides these from the slash menu
      const name = fields.name || entry.name;
      if (!SKILL_NAME.test(name) || skills.some((s) => s.name === name)) continue;
      skills.push({ name, description: fields.description ?? "", dir });
    }
  }
  return skills;
}

// Expanded the way Claude Code expands a skill invocation: strip the frontmatter, replace
// every $ARGUMENTS with the trimmed input (a function replacer, so a literal $& or $1 in the
// user's own text is never read as a replacement pattern), and if the body never named the
// placeholder, append the arguments instead of dropping them.
function expandSkill(dir: string, args: string): string {
  const body = stripFrontmatter(readFileSync(join(dir, "SKILL.md"), "utf8"));
  const trimmed = args.trim();
  const hadPlaceholder = body.includes("$ARGUMENTS");
  let expanded = body.replace(/\$ARGUMENTS/g, () => trimmed);
  if (!hadPlaceholder && trimmed) expanded = expanded.replace(/\n*$/, "") + `\n\nARGUMENTS: ${trimmed}`;
  return `Base directory for this skill: ${dir}\n\n${expanded}`;
}

export default function dkify(pi: any) {
  // Commands must be registered during load: registerCommand is allowed there, unlike
  // actions such as sendMessage, which OMP refuses before the session is initialised.
  // Precedence: OMP publishes built-ins, then skill:*, then extension commands, then file
  // commands, so /dk-* can never hide a built-in, and /skill:dk-* keeps working alongside it.
  for (const skill of claudeSkills()) {
    pi.registerCommand(skill.name, {
      description: skill.description,
      handler: (args: string, ctx: CommandContext) => {
        let text: string;
        try {
          // Read again on every call, so a re-synced skill applies with no restart.
          text = expandSkill(skill.dir, args ?? "");
        } catch (err) {
          ctx.ui?.notify?.(`dkify: could not read the ${skill.name} skill: ${String(err)}`, "error");
          return;
        }
        // Idle: starts a turn. Streaming: queued as a steer, matching free-text Enter.
        pi.sendUserMessage(text);
      },
    });
  }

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
    if (answer.code === 0 && answer.stdout.trim()) {
      // Allowed, but the gate did not judge it (no branch to judge): the person is told, as on the
      // other agents. Once per message: this process is the session, and OMP sends no session id.
      try {
        const said = JSON.parse(answer.stdout)?.systemMessage;
        if (said && said !== unjudgedSaid) ctx.ui?.notify?.((unjudgedSaid = String(said)), "warning");
      } catch {
        // not JSON: nothing to show
      }
    }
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
  // as a hidden message for the first turn (deliverAs "nextTurn": seen by the model on turn one,
  // in a live OMP 18.6.1 run, #549).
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
