// Bug 1: an old dkify with no `hook` command exits 2 (a usage error), and that must never
// read as "the gate said block". Run under bun by tests/unit/test_omp_extension.py.
import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const MODULE = "../../../src/dkify/share/hooks/omp-dkify.ts";

let bad = 0;
let cases = 0;

function fail(msg: string): void {
  bad++;
  console.log("FAIL", msg);
}

function pass(): void {
  cases++;
}

// A fake `pi`: records every pi.on(event, handler) so the test can call the handler the way
// OMP would — (event, ctx) => result | undefined — without a real OMP host.
function fakePi() {
  const handlers = new Map<string, (event: unknown, ctx: unknown) => unknown>();
  return {
    handlers,
    on(event: string, handler: (event: unknown, ctx: unknown) => unknown) {
      handlers.set(event, handler);
    },
    registerCommand() {},
    sendMessage() {},
    sendUserMessage() {},
  };
}

function shimHome(script: string): string {
  const home = mkdtempSync(join(tmpdir(), "dkify-hook-"));
  mkdirSync(join(home, "bin"), { recursive: true });
  const bin = join(home, "bin", "dkify");
  writeFileSync(bin, script);
  chmodSync(bin, 0o755);
  return home;
}

// The probe is cached per module instance, so every case re-imports with a cache-busting
// query string.
function freshModule(): Promise<{ default: (pi: unknown) => void }> {
  return import(`${MODULE}?${Date.now()}-${Math.random()}`);
}

function captureErrors(): { errors: string[]; restore: () => void } {
  const errors: string[] = [];
  const orig = console.error;
  console.error = (...args: unknown[]) => errors.push(args.map(String).join(" "));
  return { errors, restore: () => (console.error = orig) };
}

async function oldDkifyNeverBlocks(): Promise<void> {
  // Every `hook <name>` call is a Typer/argparse-style usage error: exit 2, usage text on
  // stderr. This must allow, not block — and it must warn exactly once across two calls.
  const home = shimHome(
    "#!/bin/sh\n" +
      'if [ "$1" = "hook" ]; then\n' +
      '  echo "Usage: dkify [OPTIONS] COMMAND [ARGS]..." 1>&2\n' +
      "  echo \"Try dkify --help for help.\" 1>&2\n" +
      "  exit 2\n" +
      "fi\n" +
      "exit 0\n",
  );
  process.env.DKIFY_HOME = home;
  const cap = captureErrors();
  try {
    const mod = await freshModule();
    const pi = fakePi();
    mod.default(pi);
    const toolCall = pi.handlers.get("tool_call")!;
    const r1 = await toolCall({ toolName: "edit", input: { path: "x" } }, { cwd: home });
    const r2 = await toolCall({ toolName: "edit", input: { path: "x" } }, { cwd: home });
    r1 === undefined ? pass() : fail("old dkify: first call blocked: " + JSON.stringify(r1));
    r2 === undefined ? pass() : fail("old dkify: second call blocked: " + JSON.stringify(r2));
    cap.errors.length === 1 ? pass() : fail("old dkify: expected exactly one warning, got " + cap.errors.length);
  } finally {
    cap.restore();
    rmSync(home, { recursive: true, force: true });
  }
}

async function realBlockStillBlocks(): Promise<void> {
  // The probe (a real out-of-project hook run) succeeds; the gate itself still exits 2.
  const home = shimHome(
    "#!/bin/sh\n" +
      'if [ "$1" = "hook" ] && [ "$2" = "plan-gate" ]; then\n' +
      '  echo "blocked: write plan.md first" 1>&2\n' +
      "  exit 2\n" +
      "fi\n" +
      "exit 0\n",
  );
  process.env.DKIFY_HOME = home;
  try {
    const mod = await freshModule();
    const pi = fakePi();
    mod.default(pi);
    const toolCall = pi.handlers.get("tool_call")!;
    const r = (await toolCall({ toolName: "edit", input: { path: "x" } }, { cwd: home })) as
      | { block: boolean; reason: string }
      | undefined;
    r && r.block === true && r.reason === "blocked: write plan.md first"
      ? pass()
      : fail("real block: expected block=true reason, got " + JSON.stringify(r));
  } finally {
    rmSync(home, { recursive: true, force: true });
  }
}

async function unjudgedEditIsAllowedAndThePersonIsTold(): Promise<void> {
  // Exit 0 with a `systemMessage` on stdout: the plan gate could not judge the edit. It is not a
  // block, and the message reaches the person through ctx.ui.notify as a warning.
  const said = "dkify plan-gate is not judging code edits here: HEAD is on no branch";
  const home = shimHome(
    "#!/bin/sh\n" +
      'if [ "$1" = "hook" ] && [ "$2" = "plan-gate" ]; then\n' +
      `  echo '${JSON.stringify({ systemMessage: said })}'\n` +
      "fi\n" +
      "exit 0\n",
  );
  process.env.DKIFY_HOME = home;
  try {
    const mod = await freshModule();
    const pi = fakePi();
    mod.default(pi);
    const toolCall = pi.handlers.get("tool_call")!;
    const notified: [string, string][] = [];
    const ui = { notify: (message: string, level: string) => notified.push([message, level]) };
    const r = await toolCall({ toolName: "edit", input: { path: "x" } }, { cwd: home, ui });
    const again = await toolCall({ toolName: "edit", input: { path: "y" } }, { cwd: home, ui });
    r === undefined && again === undefined ? pass() : fail("unjudged: blocked: " + JSON.stringify([r, again]));
    notified.length === 1 && notified[0][0] === said && notified[0][1] === "warning"
      ? pass()
      : fail("unjudged: expected one warning with the gate's message for two edits, got " + JSON.stringify(notified));
    const headless = await toolCall({ toolName: "edit", input: { path: "x" } }, { cwd: home });
    headless === undefined ? pass() : fail("unjudged, no ui: blocked: " + JSON.stringify(headless));
  } finally {
    rmSync(home, { recursive: true, force: true });
  }
}

async function noDkifyIsSilent(): Promise<void> {
  const home = mkdtempSync(join(tmpdir(), "dkify-hook-empty-"));
  process.env.DKIFY_HOME = home; // no bin/dkify shim
  const savedPath = process.env.PATH;
  process.env.PATH = "/nonexistent-dkify-bin";
  const cap = captureErrors();
  try {
    const mod = await freshModule();
    const pi = fakePi();
    mod.default(pi);
    const toolCall = pi.handlers.get("tool_call")!;
    const r = await toolCall({ toolName: "edit", input: { path: "x" } }, { cwd: home });
    r === undefined ? pass() : fail("no dkify: blocked: " + JSON.stringify(r));
    cap.errors.length === 0 ? pass() : fail("no dkify: expected silence, got " + cap.errors.length + " warnings");
  } finally {
    cap.restore();
    process.env.PATH = savedPath;
    rmSync(home, { recursive: true, force: true });
  }
}

async function realDkifyAllowsWithNoWarning(): Promise<void> {
  // A real, hook-capable dkify (this repo's own, on PATH) never warns and never blocks a
  // project-less call.
  const real = typeof Bun !== "undefined" ? Bun.which("dkify") : null;
  if (!real) return; // dkify not installed on this machine's PATH: skip, do not fail
  const home = mkdtempSync(join(tmpdir(), "dkify-hook-real-"));
  process.env.DKIFY_HOME = home; // no shim: falls back to the real dkify on PATH
  const cap = captureErrors();
  try {
    const mod = await freshModule();
    const pi = fakePi();
    mod.default(pi);
    const toolCall = pi.handlers.get("tool_call")!;
    const r = await toolCall({ toolName: "edit", input: { path: join(home, "x.md") } }, { cwd: home });
    r === undefined ? pass() : fail("real dkify: blocked with no project: " + JSON.stringify(r));
    cap.errors.length === 0 ? pass() : fail("real dkify: expected no warning, got " + cap.errors.length);
  } finally {
    cap.restore();
    rmSync(home, { recursive: true, force: true });
  }
}

await oldDkifyNeverBlocks();
await realBlockStillBlocks();
await unjudgedEditIsAllowedAndThePersonIsTold();
await noDkifyIsSilent();
await realDkifyAllowsWithNoWarning();
console.log(bad ? bad + " failing" : "all " + cases + " ok");
