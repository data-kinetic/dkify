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
// Output redirection: `> f`, `>> f`, `>| f`, `&> f`, `&>> f`, `N> f`, `>& f` (not `2>&1`); `tee` and the rest are read from the words.
const REDIRECT = /(?<![&>\d])\d*(?:&>>?|>\||>>?(?:&(?![\d-]))?)\s*([^\s;&|<>()]+)/g;
// Commands whose LAST argument is the file they write: in-place editors and copies.
const IN_PLACE = /^(?:sed|perl|gsed)$/;
const COPIES = /^(?:cp|mv|install|ln)$/;

// Shell writes this can see. Still best effort (a script can write anything): CI is the
// backstop, and a missed write is a gap in the guard, never a false block.
// A `cd`/`pushd` moves later targets; after one this cannot follow, relative targets are dropped.
// #673: shellCode() reads the command once, left to right, as bash would, so what never runs is
// not taken for a write: quotes, comments, heredoc bodies, `<`/`>` in a `[[ ]]` test or `(( ))`.
// What runs is kept as sub-scripts, read where they stand: `$(…)` and backticks (in double quotes
// and heredoc bodies too), `sh -c`/`eval` scripts, and what is piped or fed into a shell. A quote,
// heredoc, test or arithmetic that does not close is read as shell. Mirrors hooks.shell_code.
const WS = " \\t\\n\\r\\f\\v";
const RUN = new RegExp(`[^${WS}\\\\#'"$\`<>()\\[\\];&|]+`, "y");
const REDIR_WORD = /(?:(?<=\s)|^)\d*[<>]+[&|]?\s*[^\s<>]*/g;
const DQ_RUN = /[^"\\$`]+/y;
const PLAIN = /^[\w./=+,:@%-]+$/;
const ANSI = /\$'(?:[^'\\]|\\[\s\S])*'/y;
const HEREDOC = new RegExp(`<<-?[ \\t]*((?:[^${WS};&|<>()'"\\\\]|\\\\[^\\n]|'[^'\\n]*'|"(?:[^"\\\\\\n]|\\\\[^\\n])*")+)`, "y");
const UNQUOTE = /\\([\s\S])|'([^']*)'|"((?:[^"\\]|\\[\s\S])*)"/g;
const WORD = /[^ \t\r\n;&|()<>'"\\$]+|\$/y;
const PIPE_SH = /[ \t]*(?:[\w./-]*\/)?(?:ba|z|da|k)?sh(?![\w.-])/y;
const KEYWORDS = new Set(["if", "then", "elif", "else", "while", "until", "do", "time", "!", "{"]);
const SKIP = /^(?:-[\s\S]*|[A-Za-z_]\w*=[\s\S]*|[\d.]+[smhd]?|env|command|builtin|nice|exec|nohup|timeout|sudo|xargs)$/;
const MAY_WRITE = /[>`$\\]|\b(?:tee|cp|mv|install|ln|dd|g?sed|perl|sh|bash|zsh|dash|ksh|eval)\b/; // else no target
const SHELLS = new Set(["sh", "bash", "zsh", "dash", "ksh"]);
const FIND_EXEC = new Set(["-exec", "-execdir", "-ok", "-okdir"]);
type Code = [string, Code[]];
type Cmd = { head: string; c: boolean; here: boolean }; // the command word, a `-c` seen, a here-string next
const at = (re: RegExp, s: string, i: number) => ((re.lastIndex = i), re.exec(s));
const base = (w: string) => w.split("/").pop() ?? "";

function command(words: string[]): string[] { // past keywords, wrappers (`env`, `sudo`…) and their options
  let k = 0;
  while (k < words.length && (KEYWORDS.has(words[k]) || SKIP.test(words[k]))) k++;
  return words.slice(k);
}

function unquote(t: string): string { // one quoted piece of a word, as the command sees it
  if (t.startsWith("'")) return t.slice(1, -1);
  if (t.startsWith("$'")) return t.slice(2, -1).replace(/\\([^\n])/g, (_, g: string) => (g === "n" ? "\n" : g));
  if (t.startsWith('"')) return t.slice(1, -1).replace(/\\([\\"$`\n])/g, "$1");
  return t.startsWith("\\") ? t.slice(1).replace(/\n/g, "") : t;
}

export function shellCode(s: string, depth = 0): Code {
  if (depth > 8) return [s, []];
  const ok: Record<string, boolean> = { "'": true, '"': true, "$'": true, "((": true, "[[": true, "<<": true };
  let held = false, closeAt = -1; // one test or arithmetic open at a time (a rewind is one rescan); the next `]]`
  const testCloses = (i: number) => { // a `]]` after i: one search per `]]`, none once there is none
    if (closeAt < i) { closeAt = s.indexOf("]]", i); ok["[["] = closeAt >= 0; }
    return ok["[["];
  };
  const docEnd = (j: number, delim: string): [number, number] | null => { // the heredoc's terminator line from j
    while (ok["<<"]) {
      let e = s.indexOf("\n", j);
      if (e < 0) e = s.length;
      if (s.slice(j, e).replace(/^[ \t]+|[ \t]+$/g, "") === delim) return [j, e];
      ok["<<"] = e < s.length;
      j = e + 1;
    }
    return null;
  };
  const dq = (j: number, depth: number, stop?: number): [number, boolean, Code[]] => { // "…" from j, or a body to stop
    const subs: Code[] = [], start = j, end = stop ?? s.length;
    let plain = true;
    while (j < end && (stop !== undefined || s[j] !== '"')) {
      if (depth < 32 && (s[j] === "`" || (s.startsWith("$(", j) && !s.startsWith("$((", j)))) {
        const [code, inner, k] = scan(j + 1 + (s[j] === "$" ? 1 : 0), s[j] === "$" ? ")" : "`", depth + 1);
        subs.push([code, inner]);
        plain = false;
        j = k;
        if (j >= s.length && stop === undefined) return [-2, false, subs]; // ran off the end inside it: no rescan
      } else {
        const run = at(DQ_RUN, s, j);
        if (run) {
          const k = Math.min(j + run[0].length, end);
          plain = plain && PLAIN.test(s.slice(j, k));
          j = k;
        } else {
          plain = false;
          j += s.startsWith("$((", j) ? 3 : s[j] === "\\" ? 2 : 1;
        }
      }
    }
    return [stop === undefined && j >= s.length ? -1 : j + 1, plain && j > start, subs];
  };
  const whole = (i: number, depth: number): [number, string] | null => { // the word at i unquoted (`'a'\''b'` is a'b)
    const parts: string[] = [];
    while (i < s.length && !" \t\r\n;&|()<>".includes(s[i])) {
      let j: number, m: RegExpExecArray | null;
      if (s[i] === "'") j = s.indexOf("'", i + 1) + 1;
      else if (s.startsWith("$'", i)) j = (m = at(ANSI, s, i)) ? i + m[0].length : 0;
      else if (s[i] === '"') j = Math.max(dq(i + 1, depth)[0], 0);
      else j = s[i] === "\\" ? i + 2 : i + (at(WORD, s, i)?.[0].length ?? 1);
      if (!j) return null;
      parts.push(unquote(s.slice(i, j)));
      i = j;
    }
    return [i, parts.join("")];
  };
  const scan = (i: number, close: string, depth: number): [string, Code[], number] => {
    const out: string[] = [], subs: Code[] = [];
    let docs: [string, boolean, boolean][] = [], cands: string[] = [];
    let word = "", cmd = true, nest = 0, mode = "", ar = 0;
    let w: Cmd = { head: "", c: false, here: false };
    let mark: [number, number, number, string, boolean, number, Cmd, string[], string] | null = null;
    const ended = (word: string) => { // a word is done: which command this is, and is a `-c` script next
      if (!word) return;
      if (SHELLS.has(w.head) && /^-[a-zA-Z]*c[a-zA-Z]*$/.test(word)) w.c = true;
      else if (FIND_EXEC.has(word)) { w.head = ""; w.c = false; }
      else if (!w.head && !KEYWORDS.has(word) && !SKIP.test(word)) w.head = base(word);
      w.here = false;
    };
    for (;;) {
      const end = i >= s.length;
      if (mark && (end || (mode === "[[" && ";\n".includes(s[i])) || (mode === "((" && s[i] === ")" && ar === 2 && s[i + 1] !== ")"))) {
        let nOut: number, nSubs: number, kind: string, saved: Cmd; // not a test or arithmetic after all: read it again as shell
        [i, nOut, nSubs, word, cmd, nest, saved, cands, kind] = mark;
        out.length = nOut;
        subs.length = nSubs;
        ok[kind] = false;
        mode = "";
        mark = null;
        held = false;
        w = saved;
        continue;
      }
      if (end) return [out.join(""), subs, i];
      const c = s[i];
      if (word.length >= 512) word = word.slice(-256); // a word's tail names its command: keep it short
      if (close && c === close && !nest && !mode) return [out.join(""), subs, i + 1];
      const kind = s.startsWith("$'", i) ? "$'" : c === "'" || c === '"' ? c : "";
      let m: RegExpExecArray | null;
      if (c === "\\") {
        let t = s.slice(i + 1, i + 2);
        t = t === "\n" ? "" : " \t;&|()<>".includes(t) ? "''" : t; // a metacharacter escaped is a word
        out.push(t);
        word += t;
        i += 2;
      } else if (c === "#" && !word && !mode) {
        const e = s.indexOf("\n", i);
        i = e < 0 ? s.length : e;
      } else if (mode && (c === "<" || c === ">")) {
        out.push(" ");
        i += 1;
      } else if (c === "\n" && docs.length) {
        const fed: Code[] = [];
        for (const [delim, live, script] of docs) {
          const found = docEnd(i + 1, delim);
          if (!found) break;
          if (script) { if (MAY_WRITE.test(s.slice(i + 1, found[0]))) fed.push(shellCode(s.slice(i + 1, found[0]), depth + 1)); }
          else if (live) fed.push(...dq(i + 1, depth, found[0])[2]);
          i = found[1];
        }
        out.push(";" + "\x01".repeat(fed.length) + "\n");
        subs.push(...fed);
        docs = [];
        cands = [];
        cmd = true;
        word = "";
        w = { head: "", c: false, here: false };
        i += 1;
      } else if (kind) {
        const script = w.c || w.head === "eval" || (w.here && SHELLS.has(w.head));
        let got: [number, string] | null = null;
        if (!word && (script || w.here || w.head === "echo" || w.head === "printf") && (got = whole(i, depth))) {
          if (script) {
            subs.push(MAY_WRITE.test(got[1]) ? shellCode(got[1], depth + 1) : ["", []]);
            out.push("\x01''");
            word = "''";
            i = got[0];
            continue;
          }
          cands.push(got[1]); // read as a script if it is piped into a shell
        }
        let j = 0, plain = false, inner: Code[] = [];
        if (!ok[kind]) j = 0;
        else if (kind === "'") j = s.indexOf("'", i + 1) + 1;
        else if (kind === "$'") j = (m = at(ANSI, s, i)) ? i + m[0].length : 0;
        else {
          [j, plain, inner] = dq(i + 1, depth);
          if (j === -2) {
            out.push("\x01".repeat(inner.length));
            subs.push(...inner);
            i = s.length;
            continue;
          }
          j = Math.max(j, 0);
        }
        if (!j) {
          ok[kind] = false;
          out.push(c);
          word += c;
          i += 1;
          continue;
        }
        const text = s.slice(i + 1 + (kind === "$'" ? 1 : 0), j - 1);
        if (kind !== '"') { plain = PLAIN.test(text); inner = []; }
        out.push("\x01".repeat(inner.length) + (plain ? text : "''"));
        subs.push(...inner);
        word += plain ? text : "''";
        i = j;
      } else if (!held && ok["(("] && (s.startsWith("$((", i) || (cmd && !word && s.startsWith("((", i)))) {
        mark = [i, out.length, subs.length, word, cmd, nest, { ...w }, [...cands], "(("];
        mode = "((";
        ar = 2;
        held = true;
        out.push(s.slice(i, i + 2 + (c === "$" ? 1 : 0)));
        word += "$";
        i += 2 + (c === "$" ? 1 : 0);
      } else if (depth < 32 && (c === "`" || s.startsWith("$(", i))) {
        const [code, inner, k] = scan(i + 1 + (c === "$" ? 1 : 0), c === "$" ? ")" : "`", depth + 1);
        subs.push([code, inner]);
        out.push("\x01");
        word += "\x01";
        i = k;
      } else if (cmd && !word && !held && ok["[["] && s.startsWith("[[", i) && " \t\n".includes(s.slice(i + 2, i + 3)) && testCloses(i)) {
        mark = [i, out.length, subs.length, word, cmd, nest, { ...w }, [...cands], "[["];
        mode = "[[";
        held = true;
        out.push("[[");
        i += 2;
      } else if ((mode === "[[" && !word && s.startsWith("]]", i)) || (mode === "((" && ar === 2 && s.startsWith("))", i))) {
        mode = "";
        mark = null;
        word = "]]";
        held = false;
        out.push(s.slice(i, i + 2));
        i += 2;
      } else if (mode === "((" && (c === "(" || c === ")")) {
        ar += c === "(" ? 1 : -1;
        out.push(c);
        i += 1;
      } else if (s.startsWith("<<<", i)) {
        ended(word);
        out.push("<<<");
        word = "";
        i += 3;
        w.here = true;
      } else if (s.startsWith("<<", i) && (m = at(HEREDOC, s, i))) {
        ended(word);
        const raw = m[1];
        const delim = raw.replace(UNQUOTE, (_, a?: string, b?: string, d?: string) => a || b || (d ?? "").replace(/\\([\\"$`])/g, "$1"));
        docs.push([delim, delim === raw, SHELLS.has(w.head) && !w.c]); // a body fed to a shell is a script
        out.push(" ");
        word = "";
        i += m[0].length;
      } else if (";&|()\n".includes(c)) {
        if (c === "|" && !(s.slice(i - 1, i) + s.slice(i + 1, i + 2)).includes("|") && at(PIPE_SH, s, i + 1)) {
          docs = docs.map(([d, live]) => [d, live, true]); // `… | sh`: what goes in is a script
          const fed = cands.filter((t) => MAY_WRITE.test(t)).map((t) => shellCode(t, depth + 1));
          out.push(";" + "\x01".repeat(fed.length) + ";");
          subs.push(...fed);
        }
        out.push(c);
        nest += (c === "(" ? 1 : 0) - (c === ")" ? 1 : 0);
        cmd = c !== ")";
        word = "";
        cands = [];
        w = { head: "", c: false, here: false };
        i += 1;
      } else if (c === " " || c === "\t" || c === "\r") {
        ended(word);
        cmd = cmd && (!word || KEYWORDS.has(word));
        out.push(c);
        word = "";
        i += 1;
      } else {
        const t = (m = at(RUN, s, i)) ? m[0] : c;
        out.push(t);
        word += t;
        i += t.length;
      }
    }
  };
  const [code, subs] = scan(0, "", depth);
  return [code, subs];
}

export function shellTargets(command_: string, parsed?: Code, here: string | null = ""): string[] {
  const found: string[] = []; // here: where a `cd` went: "" the session's cwd, null somewhere unknown
  const [code, subs] = parsed ?? shellCode(command_);
  let next = 0;
  // as Python's Path joins: `.` and empty segments go
  const join = (dir: string, f: string) => (!dir || f.startsWith("/") ? f
    : `${dir}/${f}`.split("/").filter((p, k) => p !== "." && (p !== "" || k === 0)).join("/") || ".");
  const split = (t: string) => t.replace(/[()]/g, " ").trim().split(/\s+/).filter(Boolean);
  for (let part of code.split(/&&|\|\||[;\n]/)) {
    for (const _ of part.matchAll(/\x01/g)) found.push(...shellTargets("", subs[next++] ?? ["", []], here)); // a sub-script runs where it stands
    part = part.replace(/\x01/g, "''");
    const first = command(split(part));
    if (first[0] === "cd" || first[0] === "pushd") {
      const to = first.length === 2 && here !== null && !/["'`$~]/.test(first[1]) ? first[1] : "-";
      here = to === "-" || here === null || here.length > 4096 ? null : join(here, to); // no deeper than a path can be
      continue;
    }
    const got: string[] = [];
    for (const m of part.matchAll(REDIRECT)) got.push(m[1]);
    for (const segment of part.replace(REDIR_WORD, " ").split("|")) { // its words, redirections out
      const runs: string[][] = [[]]; // the command, and each one a `find -exec` in it runs
      for (const w of split(segment)) {
        if (FIND_EXEC.has(w)) runs.push([]);
        runs[runs.length - 1].push(w);
      }
      for (let words of runs) {
        const run = words.length > 0 && FIND_EXEC.has(words[0]);
        words = command(run ? words.slice(1) : words).filter((w) => w !== "{" && w !== "}");
        if (run) {
          const stop = words.findIndex((w) => w === "''" || w === ";" || w === "+");
          if (stop >= 0) words = words.slice(0, stop);
        }
        if (words.length < 2) continue;
        const [cmd, rest] = [base(words[0]), words.slice(1)];
        const inPlace = IN_PLACE.test(cmd) && rest.some((w) => /^-[a-zA-Z]*i/.test(w) || w.startsWith("--in-place"));
        if (inPlace || (COPIES.test(cmd) && rest.filter((w) => !w.startsWith("-")).length >= 2)) got.push(rest[rest.length - 1]);
        if (cmd === "tee") got.push(...rest.filter((w) => !w.startsWith("-")));
        const dd = cmd === "dd" ? rest.find((w) => w.startsWith("of=")) : undefined;
        if (dd) got.push(dd.slice(3));
      }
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
