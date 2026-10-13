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
  ["cat <<EOF > src/y.py\na > b\nEOF\necho hi > after.txt", ["src/y.py", "after.txt"]],
  ["cat > a.md <<A; cat > b.md <<-\"B\"\nx > no1\nA\n\tx > no2\n\tB\necho > c.txt", ["a.md", "b.md", "c.txt"]],
  ["echo \"Python >=3.11\"", []],
  ["echo 'a > b | tee no' > real.txt", ["real.txt"]],
  ["echo \"x\" > \"src/q.py\"", ["src/q.py"]],
  ["cd \"sub\" && echo > f.txt", ["sub/f.txt"]],
  ["[[ a > b ]] && echo x > w.txt", ["w.txt"]],
  ["(( a > 3 )) && echo > v.txt", ["v.txt"]],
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
console.log(bad ? bad + " failing" : "all " + cases.length + " ok");
