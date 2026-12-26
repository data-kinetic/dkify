// Bug 2: dkify's commands live only as .claude/skills/*/SKILL.md; OMP's claude provider
// discovers them but only as /skill:<name>, with no $ARGUMENTS expansion. This exercises the
// extension's own registration: each skill becomes /<name>, expanded the way Claude Code
// expands a file command. Run under bun by tests/unit/test_omp_extension.py.
import { cpSync, mkdirSync, mkdtempSync, realpathSync, rmSync, unlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const SOURCE = join(HERE, "..", "..", "..", "src", "dkify", "share", "hooks", "omp-dkify.ts");

let bad = 0;
let cases = 0;

function fail(msg: string): void {
  bad++;
  console.log("FAIL", msg);
}

function pass(): void {
  cases++;
}

type CommandSpec = { description: string; handler: (args: string, ctx: unknown) => unknown };

// A fake `pi`: records every pi.registerCommand(name, spec) and every pi.sendUserMessage(text),
// the way OMP's real host would drive a slash command.
function fakePi() {
  const commands = new Map<string, CommandSpec>();
  const sent: string[] = [];
  return {
    commands,
    sent,
    registerCommand(name: string, spec: CommandSpec) {
      commands.set(name, spec);
    },
    on() {},
    sendMessage() {},
    sendUserMessage(text: string) {
      sent.push(text);
    },
  };
}

// A copy of the rendered template at <root>/.omp/extensions/dkify.ts, so SKILLS_DIR (resolved
// from the module file, not the cwd) lands on <root>/.claude/skills — exactly like a real
// project or worktree.
//
// realpath: the extension finds SKILLS_DIR from import.meta.url, which bun reports with
// symlinks resolved. macOS's default TMPDIR lives under /var -> /private/var (and /tmp ->
// /private/tmp), so an unresolved root never matched the "Base directory" the extension
// printed, and this test failed on every Mac (DKOSPLAT-100). Compare against the same path.
function makeWorkspace(withSkills: boolean): string {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "dkify-skills-")));
  mkdirSync(join(root, ".omp", "extensions"), { recursive: true });
  cpSync(SOURCE, join(root, ".omp", "extensions", "dkify.ts"));
  if (withSkills) {
    const skills = join(root, ".claude", "skills");
    mkdirSync(join(skills, "a"), { recursive: true });
    writeFileSync(
      join(skills, "a", "SKILL.md"),
      "---\nname: a\ndescription: Skill A\n---\n# Skill A\n\n## User input\n\n$ARGUMENTS\n",
    );
    mkdirSync(join(skills, "b"), { recursive: true });
    writeFileSync(
      join(skills, "b", "SKILL.md"),
      "---\nname: b\ndescription: Skill B\n---\n# Skill B\n\nNo placeholder here.\n",
    );
    mkdirSync(join(skills, "c"), { recursive: true });
    writeFileSync(
      join(skills, "c", "SKILL.md"),
      "---\nname: c\ndescription: Skill C\nuser-invocable: false\n---\n# Skill C\n",
    );
    mkdirSync(join(skills, "Bad Name"), { recursive: true });
    writeFileSync(join(skills, "Bad Name", "SKILL.md"), "---\ndescription: Bad\n---\nbody\n");
    mkdirSync(join(skills, "d"), { recursive: true }); // no SKILL.md at all
  }
  return root;
}

async function importWorkspace(root: string): Promise<{ default: (pi: unknown) => void }> {
  return import(pathToFileURL(join(root, ".omp", "extensions", "dkify.ts")).href);
}

async function registersOnlyValidUserInvocableSkills(): Promise<void> {
  const root = makeWorkspace(true);
  try {
    const mod = await importWorkspace(root);
    const pi = fakePi();
    mod.default(pi);

    const names = [...pi.commands.keys()].sort();
    JSON.stringify(names) === JSON.stringify(["a", "b"])
      ? pass()
      : fail("expected only a and b registered (c: user-invocable:false, Bad Name/d: invalid), got " + names);
    pi.commands.get("a")?.description === "Skill A" ? pass() : fail("a: description mismatch");
    pi.commands.get("b")?.description === "Skill B" ? pass() : fail("b: description mismatch");

    // a, with "  x $& y  ": $& is user text, never a replacement pattern; no $ARGUMENTS or
    // frontmatter left; the base-directory prefix names this skill's own directory. Four
    // checks, four messages: one combined check used to report any of them as "$& expansion".
    pi.commands.get("a")!.handler("  x $& y  ", { ui: { notify() {} } });
    const bodyA = pi.sent.at(-1)!;
    bodyA.includes("x $& y") ? pass() : fail("a: $& was read as a replacement pattern: " + JSON.stringify(bodyA));
    !bodyA.includes("$ARGUMENTS") ? pass() : fail("a: $ARGUMENTS left in the body: " + JSON.stringify(bodyA));
    !bodyA.includes("---\n") ? pass() : fail("a: frontmatter left in the body: " + JSON.stringify(bodyA));
    const baseA = `Base directory for this skill: ${join(root, ".claude", "skills", "a")}`;
    bodyA.startsWith(baseA)
      ? pass()
      : fail(`a: base-directory prefix mismatch: expected ${JSON.stringify(baseA)}, got ${JSON.stringify(bodyA.split("\n")[0])}`);

    // a, with "": the placeholder becomes an empty string, not "undefined" or left in place.
    pi.commands.get("a")!.handler("", { ui: { notify() {} } });
    const bodyAEmpty = pi.sent.at(-1)!;
    !bodyAEmpty.includes("$ARGUMENTS") && bodyAEmpty.includes("## User input\n\n\n")
      ? pass()
      : fail("a: empty-argument expansion mismatch: " + JSON.stringify(bodyAEmpty));

    // b, with "z": no placeholder in the body, so Claude Code's fallback appends it.
    pi.commands.get("b")!.handler("z", { ui: { notify() {} } });
    const bodyBz = pi.sent.at(-1)!;
    bodyBz.trimEnd().endsWith("ARGUMENTS: z") ? pass() : fail("b: append-arguments mismatch: " + bodyBz);

    // b, with "": nothing is appended when there is nothing to append.
    pi.commands.get("b")!.handler("", { ui: { notify() {} } });
    const bodyBEmpty = pi.sent.at(-1)!;
    !bodyBEmpty.includes("ARGUMENTS:") ? pass() : fail("b: unexpected append with no arguments: " + bodyBEmpty);

    // A read failure (skill re-synced away underneath us) notifies and sends nothing.
    unlinkSync(join(root, ".claude", "skills", "b", "SKILL.md"));
    const notified: [string, string][] = [];
    const sentBefore = pi.sent.length;
    pi.commands.get("b")!.handler("z", { ui: { notify: (msg: string, level: string) => notified.push([msg, level]) } });
    notified.length === 1 && notified[0][1] === "error"
      ? pass()
      : fail("b: expected one error notification after delete, got " + JSON.stringify(notified));
    pi.sent.length === sentBefore ? pass() : fail("b: expected nothing sent after a read failure");
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

async function noSkillsDirRegistersNothing(): Promise<void> {
  const root = makeWorkspace(false);
  try {
    const mod = await importWorkspace(root);
    const pi = fakePi();
    mod.default(pi);
    pi.commands.size === 0 ? pass() : fail("expected no commands with no .claude/skills, got " + [...pi.commands.keys()]);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

// #549: an OMP-only project renders to .agents/skills; those register too, and a name in both
// dirs registers once, from .claude/skills.
async function agentsSkillsRegisterToo(): Promise<void> {
  const root = makeWorkspace(true);
  try {
    for (const [name, desc] of [["e", "Skill E"], ["a", "Agents A"]]) {
      mkdirSync(join(root, ".agents", "skills", name), { recursive: true });
      writeFileSync(join(root, ".agents", "skills", name, "SKILL.md"), `---\nname: ${name}\ndescription: ${desc}\n---\nbody\n`);
    }
    const mod = await importWorkspace(root);
    const pi = fakePi();
    mod.default(pi);
    JSON.stringify([...pi.commands.keys()].sort()) === JSON.stringify(["a", "b", "e"])
      ? pass() : fail("expected a, b, e, got " + [...pi.commands.keys()]);
    pi.commands.get("a")?.description === "Skill A" ? pass() : fail("a: .claude/skills should win over .agents/skills");
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

// Beside another agent OMP's own text lives in .omp/skills, and it wins over both other dirs.
async function ompSkillsWin(): Promise<void> {
  const root = makeWorkspace(true);
  try {
    mkdirSync(join(root, ".omp", "skills", "a"), { recursive: true });
    writeFileSync(join(root, ".omp", "skills", "a", "SKILL.md"), "---\nname: a\ndescription: OMP A\n---\nbody\n");
    const mod = await importWorkspace(root);
    const pi = fakePi();
    mod.default(pi);
    JSON.stringify([...pi.commands.keys()].sort()) === JSON.stringify(["a", "b"])
      ? pass() : fail("expected a, b, got " + [...pi.commands.keys()]);
    pi.commands.get("a")?.description === "OMP A" ? pass() : fail("a: .omp/skills should win over .claude/skills");
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

await registersOnlyValidUserInvocableSkills();
await agentsSkillsRegisterToo();
await ompSkillsWin();
await noSkillsDirRegistersNothing();
console.log(bad ? bad + " failing" : "all " + cases + " ok");
