import { shellTargets } from "../../../src/dkify/share/hooks/omp-dkify.ts";
const cases: [string, string[]][] = [
  ["echo hi > out.txt", ["out.txt"]], ["cat a >> b.log", ["b.log"]], ["make &> build.log", ["build.log"]],
  ["x >| f.txt", ["f.txt"]], ["cmd 2> err.txt", ["err.txt"]], ["cmd 2>&1 | tee -a run.log", ["run.log"]],
  ["sed -i '' 's/a/b/' src/app.py", ["src/app.py"]], ["perl -pi -e 's/x/y/' lib.pl", ["lib.pl"]],
  ["cp template.py src/new.py && git add .", ["src/new.py"]], ["mv -f old.py new.py", ["new.py"]],
  ["dd if=/dev/zero of=disk.img bs=1", ["disk.img"]], ["ls -la; echo > /dev/null", []], ["grep foo src", []],
  ["cd .dk/specs/003-x && cat > memory/context.md", [".dk/specs/003-x/memory/context.md"]],
  ["(cd sub; cd deeper && echo x > out.txt)", ["sub/deeper/out.txt"]], ["cd /abs && echo > f.txt", ["/abs/f.txt"]],
  ["cd \"$DIR\" && echo x > rel.txt; echo y > /tmp/abs.txt", ["/tmp/abs.txt"]], ["cd ~ && touch a > b", []],
  ["python3 - <<'EOF'\nPython >=3.11\nEOF", []],
  ["cat > src/x.py <<'EOF'\nPython >=3.11\nEOF", ["src/x.py"]],
  ["cat <<EOF > src/y.py\na > b\nEOF\necho hi > after.txt", ["src/y.py", "after.txt", "b"]], // unquoted: not inert
  ["cat > a.md <<A; cat > b.md <<-\"B\"\nx > no1\nA\n\tx > no2\n\tB\necho > c.txt", ["a.md", "b.md", "c.txt", "no1"]],
  ["echo \"Python >=3.11\"", []],
  ["echo 'a > b | tee no' > real.txt", ["real.txt"]],
  ["echo \"x\" > \"src/q.py\"", ["src/q.py"]],
  ["cd \"sub\" && echo > f.txt", ["sub/f.txt"]],
  ["[[ a > b ]] && echo x > w.txt", ["w.txt", "b"]],
  ["(( a > 3 )) && echo > v.txt", ["v.txt", "3"]],
  ["x=$((1<<2)); echo > u.txt", ["u.txt"]],
  ["cat <<< 'x > y' > h.txt", ["h.txt"]],
  ["cat <<EOF\n$(echo x > src/sub.py)\nEOF", ["src/sub.py"]],
  ["cat <<'EOF'\n$(echo x > no.py)\nEOF", []],
  ["echo \"$(date > d.txt)\"", ["d.txt"]],
  ["cat <<EOF\nnever ends > x\n", ["x"]],
  ["echo 'unterminated > z", ["z"]],
  ["echo \\\" > esc.txt", ["esc.txt"]],
  ["git commit -m \"$(cat <<'EOF'\nfix: a > b, it's done\nEOF\n)\"", []],
  ["bash -c 'cd sub && echo > f.txt'; echo > g.txt", ["sub/f.txt", "g.txt"]],
  ["echo \"$(cd /tmp)\" > f.txt", ["f.txt"]],
  // 027: a gh jq filter or Go template is data for gh, like --body; a redirect after it still writes
  ["gh issue view 1 --jq '.body | capture(\"> (?<q>x)\")'", []],
  ["gh api x -q '.a > 1 | .b'", []],
  ["gh pr list --template '{{.n}} > y {{.m}}'", []],
  ["gh api x --jq '.a' > out.json", ["out.json"]],
  ["git log -q 'a > b c'", ["b"]],
  // shell_targets.json (#673's adversarial review) holds what bash itself did with each command
  ...(await Bun.file(new URL("./shell_targets.json", import.meta.url)).json()).map(
    (row: { command: string; targets: string[] }) => [row.command, row.targets] as [string, string[]]),
];
let bad = 0;
for (const [cmd, want] of cases) {
  const got = shellTargets(cmd);
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) { bad++; console.log("FAIL", cmd, "got", got, "want", want); }
}
// #673: one pass whatever the input; each adversarial pattern at 240 KB in under 1 s x slack, growing linearly
const ADVERSARIAL = ["echo 1111", "cd a && ", "[[ $(( \"$(<<E '", "`\"$(", "[[ ", "$((", "cat <<A\n", "cat <<D\nx\nD\n", "find . -exec ",
  "echo 'x' | sh;", "\"${", "'a'\\''", "echo \"$(bash -c 'x > \"$(cat <<E\n)\"')\" | sh; ", "cat <<E |\nx\nE\nsh\n", "f() { cp a b; }; ",
  "echo \"$(cat <<'E'\nit's (x\nE\n)\"; ", "echo \"$(", "\"$((", "x=$(case a in a) :;; esac); ", "cat <<-'E'\n\tE \n"];
// Wall-clock budgets run only under `pytest -m timing` (DKIFY_TIMING=1), serially, as every other
// timing check in this repo does: a loaded parallel worker cannot fail a budget.
for (const unit of process.env.DKIFY_TIMING === "1" ? ADVERSARIAL : []) {
  const text = unit.repeat(Math.ceil(240_000 / unit.length)).slice(0, 240_000);
  const slack = Number(process.env.DKIFY_BUDGET_SLACK || "1");  // CI's shared runners: 2.0
  const once = (t: string) => { const s = performance.now(); shellTargets(t); return performance.now() - s; };
  const time = (t: string) => Math.min(once(t), once(t), once(t));  // best of 3: one GC pause or busy neighbour is no regression
  const small = time(text.slice(0, 30_000)), ms = time(text);
  if (ms >= 1000 * slack) { bad++; console.log("FAIL slow", JSON.stringify(unit), ms.toFixed(0), "ms"); }
  if (ms > 16 * Math.max(small, 5)) { bad++; console.log("FAIL super-linear", JSON.stringify(unit), small.toFixed(0), "->", ms.toFixed(0), "ms"); }
}
console.log(bad ? bad + " failing" : "all " + cases.length + " ok");
