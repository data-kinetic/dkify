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
// Where dkify renders skills: .omp/skills beside another agent, else .agents/skills (render.skill_dirs_for). An older
// render has only .claude/skills.
const SKILLS_DIRS = [join(ROOT, ".omp", "skills"), join(ROOT, ".claude", "skills"), join(ROOT, ".agents", "skills")];

type HookAnswer = { code: number; stdout: string; stderr: string };
let unjudgedSaid = ""; // the last "plan gate is not judging here" warning shown in this session
type Payload = Record<string, unknown>;
type HookSupport = "ok" | "absent" | "no-hook";

// dkify's rendered hooks get `context.HOOK_TIMEOUT_S` (30 s) from every other agent. A tag's
// `command` check runs inside tag-gate and can take tens of seconds; at 15 s OMP killed the hook
// and its gate result was dropped.
const HOOK_TIMEOUT_MS = 30_000;
// OMP's file-writing tools. VERIFY: "ast_edit" is the tool name in 18.4 (tools/ast-edit.ts).
// Names that are not tools in a given OMP version simply never match.
const EDIT_TOOLS = new Set(["edit", "write", "ast_edit", "apply_patch", "multi_edit", "replace", "notebook_edit"]);
// Claude's names for the same tools, so `dkify hook` sees one payload shape everywhere.
const CLAUDE_NAME: Record<string, string> = {
  edit: "Edit", write: "Write", ast_edit: "Edit", apply_patch: "Edit", multi_edit: "MultiEdit",
  replace: "Edit", notebook_edit: "NotebookEdit", bash: "Bash",
};
// Shell writes, the same rules as hooks.shell_targets (one test table holds both): `> f`, `>> f`,
// `>| f`, `&> f`, `N> f`, `tee f…`, `sed|perl -i … f`, `cp|mv|install|ln … f`, `dd of=f`; a `cd`
// moves later targets, and one this cannot follow drops relative ones. Two readers, and what either
// finds is a target (#673): legacyTargets reads words and fails closed (a `>` in any text counts);
// shellCode() reads as bash does, so it also sees `-c` scripts, `$(…)`, what is fed or piped to a
// shell, wrappers (`sudo -u x`) and `find -exec`. The legacy reader is spared only text shellCode()
// found to be data for a command known to read it (DATA: `cat`, `echo`, `python3`, a `git commit
// -m` message…) and not piped on to anything else. Best effort: CI (`dkify check`) is the backstop.
const LEGACY_REDIRECT = /(?:^|[^0-9&>])(?:&>>?|>\||>>?)\s*([^\s;&|<>()]+)/g;
const LEGACY_TEE = /\btee\s+(?:-a\s+)?([^\s;&|<>()]+)/g;
const REDIRECT = /(?<![&>\d])\d*(?:&>>?|>\||>>?(?:&(?![\d-]))?)\s*([^\s;&|<>()]+)/g;
const REDIR_WORD = /(?:(?<=\s)|^)\d*[<>]+[&|]?\s*[^\s<>]*/g;
const IN_PLACE = /^(?:sed|perl|gsed)$/;
const COPIES = /^(?:cp|mv|install|ln)$/;
const WS = " \\t\\n\\r\\f\\v";
const RUN = new RegExp(`[^${WS}\\\\#'"$\`<>()\\[\\];&|]+`, "y");
const SPECIAL = new Set(" \t\n\r\f\v\\#'\"$`<>()[];&|");
const DQ_RUN = /[^"\\$`]+/y;
const BODY_RUN = /[^"\\$`\n]+/y;
const TEXT_RUN = /[^\\()'"`$]+/y;
const PLAIN = /^[\w./=+,:@%-]+$/;
const ANSI = /\$'(?:[^'\\]|\\[\s\S])*'/y;
const HEREDOC = new RegExp(`<<-?[ \\t]*((?:[^${WS};&|<>()'"\\\\]|\\\\[^\\n]|'[^'\\n]*'|"(?:[^"\\\\\\n]|\\\\[^\\n])*")+)`, "y");
const UNQUOTE = /\\([\s\S])|'([^']*)'|"((?:[^"\\]|\\[\s\S])*)"/g;
const WORD = /[^ \t\r\n;&|()<>'"\\$]+|\$/y;
const WRAP = "env|command|builtin|nice|exec|nohup|timeout|sudo|doas|xargs|stdbuf|unbuffer|ionice|caffeinate";
const PIPE_SH = new RegExp(`[ \\t]*(?:(?:${WRAP}|-\\S*)[ \\t]+)*(?:[\\w./-]*/)?(?:ba|z|da|k)?sh(?![\\w.-])`, "y");
const KEYWORDS = new Set(["if", "then", "elif", "else", "while", "until", "do", "time", "!", "{", "function"]);
const SKIP = new RegExp(`^(?:-[\\s\\S]*|[A-Za-z_]\\w*=[\\s\\S]*|[\\d.]+[smhd]?|${WRAP})$`);
const OPT_VALUE: Record<string, string> = { sudo: "ugCD", doas: "u", timeout: "sk", env: "uCS", xargs: "InLPdE", nice: "n", ionice: "cn", stdbuf: "ioe" };
const DATA_RE = "cat|echo|printf|[ef]?grep|rg|jq|python[\\d.]*|node|ruby|perl|:|true|wc|sort|head|tail";
const DATA = new RegExp(`^(?:${DATA_RE})$`);
const DATA_PIPE = new RegExp(`^(?:${DATA_RE}|tee|less|more|uniq|cut|tr)$`); // may read a data command's output
const MSG = new Set(["-m", "--message", "-b", "--body", "-t", "--title"]); // `git commit -m`, `gh pr create --body`
const GH_DATA = new Set(["--jq", "-q", "--template"]); // `gh … --jq '<filter>'`: a jq filter or Go template gh reads, never code
const MAY_WRITE = /[>`$\\]|\b(?:tee|cp|mv|install|ln|dd|g?sed|perl|su|sh|bash|zsh|dash|ksh|eval)\b/; // else no target
const HINT = /[>\x01]|\b(?:cd|pushd|tee|cp|mv|install|ln|dd|g?sed|perl)\b/; // else a part writes nothing
const SHELLS = new Set(["sh", "bash", "zsh", "dash", "ksh", "su"]);
const FIND_EXEC = new Set(["-exec", "-execdir", "-ok", "-okdir"]);
const STOPS = new Set(["", " ", "\t", "\r", "\n", ";", "&", "|", ")", "<", ">"]);
type Code = [string, Code[], [number, number][]?];
type Rec = { spans: [number, number][]; v: boolean | null | Rec }; // v: a Rec once its output went into that command
type Cmd = { head: string; c: boolean; here: boolean; last: string; wrap: string }; // the command word, a `-c` seen, a here-string next…
const at = (re: RegExp, s: string, i: number) => ((re.lastIndex = i), re.exec(s));
const base = (w: string) => w.split("/").pop() ?? "";
const fresh = (): Cmd => ({ head: "", c: false, here: false, last: "", wrap: "" });
// as Python's Path joins: `.` and empty segments go
const joinPath = (dir: string, f: string) => (!dir || f.startsWith("/") ? f
  : `${dir}/${f}`.split("/").filter((p, k) => p !== "." && (p !== "" || k === 0)).join("/") || ".");

function skipped(word: string, last: string, wrap: string): boolean { // a keyword, wrapper, option or option value (`sudo -u x`)
  return KEYWORDS.has(word) || SKIP.test(word) || (last.length === 2 && last[0] === "-" && (OPT_VALUE[wrap] ?? "").includes(last[1]));
}

function command(words: string[]): string[] { // past keywords, wrappers (`env`, `sudo -u x`…) and their options
  let k = 0, wrap = "";
  while (k < words.length && skipped(words[k], k ? words[k - 1] : "", wrap)) {
    if (words[k] in OPT_VALUE) wrap = words[k];
    k++;
  }
  return words.slice(k);
}

function unquote(t: string): string { // one quoted piece of a word, as the command sees it
  if (t.startsWith("'")) return t.slice(1, -1);
  if (t.startsWith("$'")) return t.slice(2, -1).replace(/\\([^\n])/g, (_, g: string) => (g === "n" ? "\n" : g));
  if (t.startsWith('"')) return t.slice(1, -1).replace(/\\([\\"$`\n])/g, "$1");
  return t.startsWith("\\") ? t.slice(1).replace(/\n/g, "") : t;
}

const memo = new Map<string, Code>(); // a script read again (piped on, `-c` inside `$(…)`) is read once
export function shellCode(s: string, depth = 0): Code {
  if (depth > 8) return [s, [], []];
  const key = depth + "\0" + s;
  const known = memo.get(key);
  if (known) return known;
  const ok: Record<string, boolean> = { "'": true, '"': true, "$'": true, "((": true, "[[": true, "<<": true };
  // data: a data reader's '…' or "…" literal text, or a quoted-delimiter heredoc body, and none if any of s
  // lexed ambiguously (an unclosed construct, `$((` that is no arithmetic, `case` inside `$(…)`)
  const data: [number, number][] = [];
  let held = false, closeAt = -1, bad = false, pairs: Map<number, number> | null = null, docsKept = 0; // one test or arithmetic open at a time; the next `]]`
  let budget = 2 * s.length + 4096; // asText reads at most this much in all; past it, nothing is inert (-2)
  const asText = (j: number, q: string): number => { // where bash 3.2 ends the `$(` (q ")") or `…` opened before j: it
    const stack = [q], begin = j, stop = Math.min(s.length, j + budget); // matches them as text, blind to heredocs
    while (j < stop) { // (-1: never, a syntax error, so none of it runs)
      const run = at(TEXT_RUN, s, j);
      if (run) { j = Math.min(j + run[0].length, stop); continue; }
      const c = s[j], top = stack[stack.length - 1];
      if (c === "\\") j += 1;
      else if (c === top) {
        stack.pop();
        if (!stack.length) return j;
      } else if (top === ")" && (c === "(" || c === "'")) {
        if (c === "(") stack.push(")");
        else j = s.indexOf("'", j + 1) < 0 ? s.length : s.indexOf("'", j + 1);
      } else if ((top !== "`" && (c === '"' || c === "`")) || (top === '"' && s.startsWith("$(", j))) {
        stack.push(c === "$" ? ")" : c);
        if (c === "$") j += 1;
      }
      j += 1;
    }
    budget -= j - begin;
    return j >= s.length ? -1 : -2;
  };
  const arith = (j: number): boolean => { // `$((` at j is arithmetic: its inner `(` closes just before its outer (else `$(` + `(`)
    if (!pairs) {
      pairs = new Map();
      const stack: number[] = [];
      for (const m of s.matchAll(/[()]/g)) {
        if (m[0] === "(") stack.push(m.index);
        else if (stack.length) pairs.set(stack.pop() as number, m.index);
      }
    }
    const inner = pairs.get(j + 2), yes = inner !== undefined && pairs.get(j + 1) === inner + 1;
    bad = bad || !yes;
    return yes;
  };
  const testCloses = (i: number) => { // a `]]` after i: one search per `]]`, none once there is none
    if (closeAt < i) { closeAt = s.indexOf("]]", i); ok["[["] = closeAt >= 0; }
    return ok["[["];
  };
  const docEnd = (j: number, delim: string, tabs: boolean): [number, number] | null => { // its terminator line from j, as bash
    while (ok["<<"]) { // matches it: the line exactly, but for leading tabs after `<<-`
      let e = s.indexOf("\n", j);
      if (e < 0) e = s.length;
      if ((tabs ? s.slice(j, e).replace(/^\t+/, "") : s.slice(j, e)) === delim) return [j, e];
      ok["<<"] = e < s.length;
      j = e + 1;
    }
    return null;
  };
  // A "…" from j, or a heredoc body up to stop: [end, plain, subs, its literal spans].
  const dq = (j: number, depth: number, sink: boolean | Rec, stop?: number): [number, boolean, Code[], [number, number][]] => {
    const subs: Code[] = [], lits: [number, number][] = [], start = j, end = stop ?? s.length;
    let plain = true;
    while (j < end && (stop !== undefined || s[j] !== '"')) {
      if (depth < 32 && (s[j] === "`" || (s.startsWith("$(", j) && !(s.startsWith("$((", j) && arith(j))))) {
        const [code, inner, k] = scan(j + 1 + (s[j] === "$" ? 1 : 0), s[j] === "$" ? ")" : "`", depth + 1, sink);
        subs.push([code, inner]);
        plain = false;
        j = k;
        if (j >= s.length && stop === undefined) return [-2, false, subs, lits]; // ran off the end inside it: no rescan
      } else {
        const run = at(stop === undefined ? DQ_RUN : BODY_RUN, s, j);
        if (run) {
          const k = Math.min(j + run[0].length, end);
          plain = plain && PLAIN.test(s.slice(j, k));
          lits.push([j, k]);
          j = k;
        } else {
          plain = false;
          j += s.startsWith("$((", j) ? 3 : s[j] === "\\" ? 2 : 1;
        }
      }
    }
    return [stop === undefined && j >= s.length ? -1 : j + 1, plain && j > start, subs, lits];
  };
  const whole = (i: number, depth: number): [number, string] | null => { // the word at i unquoted (`'a'\''b'` is a'b)
    const parts: string[] = [];
    while (i < s.length && !" \t\r\n;&|()<>`".includes(s[i])) {
      let j: number, m: RegExpExecArray | null;
      if (s[i] === "'") j = s.indexOf("'", i + 1) + 1;
      else if (s.startsWith("$'", i)) j = (m = at(ANSI, s, i)) ? i + m[0].length : 0;
      else if (s[i] === '"') j = Math.max(dq(i + 1, depth, false)[0], 0);
      else j = s[i] === "\\" ? i + 2 : i + (at(WORD, s, i)?.[0].length ?? 1);
      if (!j) return null;
      parts.push(unquote(s.slice(i, j)));
      i = j;
    }
    return [i, parts.join("")];
  };
  // Code from i to `close`; sink: its output is harmless (true), or is the command `sink` is the
  // record of (inside its `$(…)`), whose own fate then decides its data's.
  const scan = (i: number, close: string, depth: number, sink: boolean | Rec): [string, Code[], number] => {
    const out: string[] = [], subs: Code[] = [];
    let docs: [string, boolean, boolean, Rec | null, boolean][] = [], cands: string[] = [];
    let word = "", cmd = true, nest = 0, mode = "", ar = 0, piped = false;
    let cases = 0; // `case`s open here: a `)` at their level ends a pattern, it closes nothing
    const start = i, kept = docsKept;
    let w: Cmd = fresh(), cur: Rec = { spans: [], v: null }, pend: Rec[] = [];
    let mark: [number, number, number, number, string, boolean, number, Cmd, string[], string] | null = null;
    const ended = (word: string) => { // a word is done: which command this is, and is a `-c` script next
      if (!word) return;
      if (!w.head && (word === "case" || word === "esac")) {
        cases = Math.max(cases + (word === "case" ? 1 : -1), 0);
        bad = bad || close === ")"; // bash 3.2 ends `$(…)` at a pattern's `)`, zsh does not
      }
      if (SHELLS.has(w.head) && /^-[a-zA-Z]*c[a-zA-Z]*$/.test(word)) w.c = true;
      else if (FIND_EXEC.has(word) || word === "{") { w.head = ""; w.c = false; }
      else if (!w.head && !skipped(word, w.last, w.wrap)) w.head = base(word);
      else if (!w.head && word in OPT_VALUE) w.wrap = word;
      w.last = word;
      w.here = false;
      piped = false;
    };
    const isData = () => DATA.test(w.head) || ((w.head === "git" || w.head === "gh") && MSG.has(w.last))
      || (w.head === "gh" && GH_DATA.has(w.last)); // what it is handed is data it reads
    const keep = (spans: [number, number][], rec: Rec) => { // spans of data for rec: spared if rec stays data to the end
      while (typeof rec.v === "object" && rec.v !== null) rec = rec.v; // its output went into another command: that one decides
      if (rec.v !== false) (rec.v ? data : rec.spans).push(...spans);
    };
    const finish = (pipe: boolean) => { // a command ends; a stage that is no data reader makes all before it code
      if (!DATA_PIPE.test(w.head)) for (const r of pend) { r.v = false; r.spans = []; }
      pend.push(cur);
      if (!pipe) {
        for (const r of pend) if (r.v === null) { const spans = r.spans; r.v = sink; r.spans = []; keep(spans, r); }
        pend = [];
      }
      cur = { spans: [], v: null };
    };
    for (;;) {
      const end = i >= s.length;
      if (mark && (end || (mode === "[[" && ";\n".includes(s[i])) || (mode === "((" && s[i] === ")" && ar === 2 && s[i + 1] !== ")"))) {
        let nOut: number, nSubs: number, nData: number, kind: string, saved: Cmd; // not a test or arithmetic after all: read it again
        [i, nOut, nSubs, nData, word, cmd, nest, saved, cands, kind] = mark;
        out.length = nOut;
        subs.length = nSubs;
        data.length = nData;
        ok[kind] = false;
        mode = "";
        mark = null;
        held = false;
        w = saved;
        continue;
      }
      const c = end ? "" : s[i];
      if (end || (close && c === close && !nest && !mode && !(cases && c === ")"))) {
        ended(word);
        finish(false);
        bad = bad || docs.length > 0 || nest !== 0 || (end && !!close); // unclosed: nothing is inert
        if (close && docsKept > kept) bad = bad || ![-1, i].includes(asText(start, close)); // a quoted heredoc's body inside: only if bash 3.2 agrees where this ends
        return [out.join(""), subs, i + (end ? 0 : 1)];
      }
      if (word.length >= 512) word = word.slice(-256); // a word's tail names its command: keep it short
      const kind = s.startsWith("$'", i) ? "$'" : c === "'" || c === '"' ? c : "";
      let m: RegExpExecArray | null;
      if (!SPECIAL.has(c)) { // most of a command: plain word text
        const t = (at(RUN, s, i) as RegExpExecArray)[0];
        out.push(t);
        word += t;
        i += t.length;
      } else if (c === "\\") {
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
      } else if (kind) {
        const script = w.c || w.head === "eval" || (w.here && SHELLS.has(w.head));
        let got: [number, string] | null = null;
        if (!word && script && (got = whole(i, depth))) {
          subs.push(MAY_WRITE.test(got[1]) ? shellCode(got[1], depth + 1) : ["", []]);
          out.push("\x01''");
          word = "''";
          i = got[0];
          continue;
        }
        const want = !word && (w.here || w.head === "echo" || w.head === "printf"); // read as a script if piped to a shell
        let j = 0, plain = false, inner: Code[] = [], lits: [number, number][] = [];
        if (kind !== '"' || !ok[kind]) {
          j = !ok[kind] ? 0 : kind === "'" ? s.indexOf("'", i + 1) + 1 : (m = at(ANSI, s, i)) ? i + m[0].length : 0;
          lits = j ? [[i, j]] : [];
        } else {
          [j, plain, inner, lits] = dq(i + 1, depth, isData() && cur);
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
        // a data reader's '…' and the literal text of its "…" are inert: inside quotes `>` redirects nothing,
        // and a "…" string's $(…) and `…` are already sub-scripts (a commit message's `<n> gives`, 2026-10-20)
        keep((kind === "'" || kind === '"') && isData() && !w.here ? lits : [], cur);
        if (want && STOPS.has(s.slice(j, j + 1))) cands.push(kind === '"' ? lits.map(([a, b]) => s.slice(a, b)).join("") : unquote(s.slice(i, j)));
        else if (want && (got = whole(i, depth))) cands.push(got[1]); // `$(…)` in it runs here; a shell gets its output
        const text = s.slice(i + 1 + (kind === "$'" ? 1 : 0), j - 1);
        if (kind !== '"') { plain = PLAIN.test(text); inner = []; }
        out.push("\x01".repeat(inner.length) + (plain ? text : "''"));
        subs.push(...inner);
        word += plain ? text : "''";
        i = j;
      } else if (!held && ok["(("] && (s.startsWith("$((", i) || (cmd && !word && s.startsWith("((", i)))) {
        mark = [i, out.length, subs.length, data.length, word, cmd, nest, { ...w }, [...cands], "(("];
        mode = "((";
        ar = 2;
        held = true;
        out.push(s.slice(i, i + 2 + (c === "$" ? 1 : 0)));
        word += "$";
        i += 2 + (c === "$" ? 1 : 0);
      } else if (depth < 32 && (c === "`" || s.startsWith("$(", i))) {
        const [code, inner, k] = scan(i + 1 + (c === "$" ? 1 : 0), c === "$" ? ")" : "`", depth + 1, isData() && cur);
        subs.push([code, inner]);
        out.push("\x01");
        word += "\x01";
        i = k;
      } else if (cmd && !word && !held && ok["[["] && s.startsWith("[[", i) && " \t\n".includes(s.slice(i + 2, i + 3)) && testCloses(i)) {
        mark = [i, out.length, subs.length, data.length, word, cmd, nest, { ...w }, [...cands], "[["];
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
        out.push(c);
        ar += c === "(" ? 1 : -1;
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
        docs.push([delim, delim === raw, SHELLS.has(w.head) && !w.c, isData() ? cur : null, m[0][2] === "-"]);
        out.push(" ");
        word = "";
        i += m[0].length;
      } else if (";&|()\n".includes(c) && !(c === "&" && ("<>".includes(s.slice(i - 1, i) || "x") || s[i + 1] === ">"))) {
        if (c === "\n" && docs.length) { // the heredoc bodies start here: a script when fed to a shell, else data
          const fed: Code[] = [], ends: [number, number][] = [];
          for (const d of docs) {
            const found = docEnd(ends.length ? ends[ends.length - 1][1] + 1 : i + 1, d[0], d[4]);
            if (!found) break;
            ends.push(found);
          }
          if (piped && ends.length && at(PIPE_SH, s, ends[ends.length - 1][1] + 1)) for (const d of docs) d[2] = true; // `cat <<EOF |`, body, `sh`
          for (let k = 0; k < ends.length; k++) {
            const [, live, script, owner] = docs[k], found = ends[k];
            if (script) {
              if (MAY_WRITE.test(s.slice(i + 1, found[0]))) fed.push(shellCode(s.slice(i + 1, found[0]), depth + 1));
            } else {
              const [, , inner, lits] = live ? dq(i + 1, depth, owner ?? false, found[0]) : [0, false, [], [[i + 1, found[0]]] as [number, number][]];
              fed.push(...inner);
              keep(owner && !live ? lits : [], owner ?? cur); // a quoted delimiter's body only
              if (owner && !live) docsKept++;
            }
            i = found[1];
          }
          out.push(";" + "\x01".repeat(fed.length));
          subs.push(...fed);
          docs = [];
        }
        const pipe = c === "|" && !(s.slice(i - 1, i) + s.slice(i + 1, i + 2)).includes("|");
        if (pipe && at(PIPE_SH, s, i + 1)) {
          for (const d of docs) d[2] = true; // `… | sh`: what goes in is a script
          const fed = cands.filter((t) => MAY_WRITE.test(t)).map((t) => shellCode(t, depth + 1));
          out.push(";" + "\x01".repeat(fed.length) + ";");
          subs.push(...fed);
        }
        ended(word);
        const wasPiped = piped;
        if (!mode && c !== "(" && !(c === "&" && s.slice(i - 1, i) === "|") && !(c === "\n" && wasPiped)) finish(pipe);
        out.push(c);
        nest += (c === "(" ? 1 : 0) - (c === ")" && !(cases && !nest) ? 1 : 0);
        bad = bad || nest < 0;
        piped = pipe || (wasPiped && c === "\n");
        cmd = c !== ")";
        word = "";
        cands = [];
        w = fresh();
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
  const [code, subs] = scan(0, "", depth, true);
  const result: Code = [code, subs, bad || !Object.values(ok).every(Boolean) ? [] : data];
  if (memo.size > 512) memo.clear();
  memo.set(key, result);
  return result;
}

function splitUnquoted(command: string): string[] { // #919: a `;` inside a quote is not a statement boundary
  const parts: string[] = [];
  let buf = "";
  let quote = "";
  for (let i = 0; i < command.length; i++) {
    const c = command[i];
    if (quote) {
      buf += c;
      if (c === "\\" && quote === '"' && i + 1 < command.length) buf += command[++i];
      else if (c === quote) quote = "";
      continue;
    }
    if (c === "'" || c === '"') { quote = c; buf += c; continue; }
    if (command.startsWith("&&", i) || command.startsWith("||", i)) { parts.push(buf); buf = ""; i++; continue; }
    if (c === ";" || c === "\n") { parts.push(buf); buf = ""; continue; }
    buf += c;
  }
  parts.push(buf);
  return parts;
}

function legacyTargets(command: string): string[] { // the 3.8.0 word reader, the floor: it fails closed
  const found: string[] = [];
  let here: string | null = "";
  for (const part of splitUnquoted(command)) {
    const first = part.replace(/\(/g, " ").trim().split(/\s+/).filter(Boolean);
    if (first[0] === "cd" || first[0] === "pushd") {
      const to = first.length === 2 && here !== null && !/["'`$~]/.test(first[1]) ? first[1] : "-";
      here = to === "-" || here === null || here.length > 4096 ? null : joinPath(here, to);
      continue;
    }
    const got: string[] = [];
    for (const re of [LEGACY_REDIRECT, LEGACY_TEE]) for (const m of part.matchAll(re)) got.push(m[1]);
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
      if (f && f !== "/dev/null" && !/["'`$]/.test(f) && (here !== null || f.startsWith("/"))) found.push(joinPath(here ?? "", f));
    }
  }
  return found;
}

function lexedTargets(code: string, subs: Code[], here: string | null): string[] { // here: where a `cd` went (null: unknown)
  const found: string[] = [];
  let next = 0;
  const split = (t: string) => t.replace(/[()]/g, " ").trim().split(/\s+/).filter(Boolean);
  for (let part of code.split(/&&|\|\||[;\n]|(?<![<>&])&(?![>&])/)) {
    if (!HINT.test(part)) continue;
    for (const _ of part.matchAll(/\x01/g)) { // a sub-script runs where it stands; its `cd` stays inside
      const sub = subs[next++] ?? ["", []];
      found.push(...lexedTargets(sub[0], sub[1], here));
    }
    part = part.replace(/\x01/g, "''");
    const first = command(split(part));
    if (first[0] === "cd" || first[0] === "pushd") {
      const to = first.length === 2 && here !== null && !/["'`$~]/.test(first[1]) ? first[1] : "-";
      here = to === "-" || here === null || here.length > 4096 ? null : joinPath(here, to); // no deeper than a path can be
      continue;
    }
    const got: string[] = [];
    for (const m of part.matchAll(REDIRECT)) got.push(m[1]);
    for (const segment of part.replace(REDIR_WORD, " ").split("|")) { // its words, redirections out
      const runs: string[][] = [[]]; // each command in it: after `(`, `)`, `{`, `}` (functions, `case`) or a `find -exec`
      for (const w of segment.replace(/[()]/g, " $& ").trim().split(/\s+/).filter(Boolean)) {
        if (FIND_EXEC.has(w) || ["(", ")", "{", "}"].includes(w)) runs.push(FIND_EXEC.has(w) ? [w] : []);
        else runs[runs.length - 1].push(w);
      }
      for (let words of runs) {
        const run = words.length > 0 && FIND_EXEC.has(words[0]);
        words = command(run ? words.slice(1) : words);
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
      if (f && f !== "/dev/null" && !/["'`$]/.test(f) && (here !== null || f.startsWith("/"))) found.push(joinPath(here ?? "", f));
    }
  }
  return found;
}

// What a shell command writes: the lexer's targets, and the legacy reader's over the command with
// only the data spans blanked.
export function shellTargets(command_: string): string[] {
  const [code, subs, spans = []] = shellCode(command_);
  const text: string[] = [];
  let pos = 0;
  for (const [a, b] of [...spans].sort((x, y) => x[0] - y[0] || x[1] - y[1])) {
    if (b > pos) {
      text.push(command_.slice(pos, Math.max(a, pos)), command_.slice(Math.max(a, pos), b).replace(/[^\n]/g, " "));
      pos = b;
    }
  }
  return [...new Set([...lexedTargets(code, subs, ""), ...legacyTargets(text.join("") + command_.slice(pos))])];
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

// dkify renders its commands only as skills: .omp/skills/<name>/SKILL.md, or .agents/skills in
// a project with no other agent (#549) — the only place they live (AGENTS.md tells users to run
// /dk-specify, …). OMP discovers them, but only as /skill:<name>, with no $ARGUMENTS expansion:
// that only applies to .claude/commands/*.md file commands, not skills. Register each skill as a
// real command so /dk-specify works, one level deep; a name in two dirs registers once, the first's.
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

// OMP's shutdown event carries no session id; the manager does. Stop already carries `session_id`.
function sessionId(ctx: any, event?: any): string | undefined {
  const id = event?.session_id ?? event?.sessionId ?? ctx?.sessionManager?.getSessionId?.();
  return typeof id === "string" && id ? id : undefined;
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

  // SessionEnd → dkify-ops, as the other agents' SessionEnd hooks do. OMP gives shutdown handlers a
  // 2 s budget, so this is one short-lived process and a failure never delays the exit.
  pi.on("session_shutdown", async (event: any, ctx: any) => {
    await runHook("session-end", {
      cwd: ctx.cwd,
      hook_event_name: "SessionEnd",
      session_id: sessionId(ctx, event),
      session_name: ctx.sessionManager?.getSessionName?.(),
    }, ctx.cwd);
  });

  // UserPromptSubmit → claim `.dk/runs/nudge.auto` for THIS session when /dk-build starts. OMP runs
  // `input` before command interpretation, so the raw `/dk-build …` text is still here. dkify's
  // `hook prompt` decides what to claim; every other prompt exits immediately.
  pi.on("input", async (event: any, ctx: any) => {
    const text = String(event?.text ?? event?.content ?? event?.prompt ?? "");
    if (!/^\s*\/dk-build\b/.test(text)) return;
    await runHook("prompt", {
      cwd: ctx.cwd,
      hook_event_name: "UserPromptSubmit",
      prompt: text,
      session_id: sessionId(ctx, event),
    }, ctx.cwd);
    return; // never alter the submitted text
  });
}
