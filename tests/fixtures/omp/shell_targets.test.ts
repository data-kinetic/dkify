import { shellTargets } from "../../../src/dkify/share/hooks/omp-dkify.ts";
const cases: [string, string[]][] = [
  ["echo hi > out.txt", ["out.txt"]], ["cat a >> b.log", ["b.log"]], ["make &> build.log", ["build.log"]],
  ["x >| f.txt", ["f.txt"]], ["cmd 2> err.txt", []], ["cmd 2>&1 | tee -a run.log", ["run.log"]],
  ["sed -i '' 's/a/b/' src/app.py", ["src/app.py"]], ["perl -pi -e 's/x/y/' lib.pl", ["lib.pl"]],
  ["cp template.py src/new.py && git add .", ["src/new.py"]], ["mv -f old.py new.py", ["new.py"]],
  ["dd if=/dev/zero of=disk.img bs=1", ["disk.img"]], ["ls -la; echo > /dev/null", []], ["grep foo src", []],
  ["cd .dk/specs/003-x && cat > memory/context.md", [".dk/specs/003-x/memory/context.md"]],
  ["(cd sub; cd deeper && echo x > out.txt)", ["sub/deeper/out.txt"]], ["cd /abs && echo > f.txt", ["/abs/f.txt"]],
  ["cd \"$DIR\" && echo x > rel.txt; echo y > /tmp/abs.txt", ["/tmp/abs.txt"]], ["cd ~ && touch a > b", []],
];
let bad = 0;
for (const [cmd, want] of cases) {
  const got = shellTargets(cmd);
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) { bad++; console.log("FAIL", cmd, "got", got, "want", want); }
}
console.log(bad ? bad + " failing" : "all " + cases.length + " ok");
