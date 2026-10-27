import subprocess, sys, yaml, pathlib
T, ws, bin_dir, runner = map(pathlib.Path, sys.argv[1:5])
d = yaml.safe_load(T.read_text())
step = next(s for s in d["jobs"]["check"]["steps"] if s.get("name") == "Install dkify (pinned, hash-checked)")
env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(runner), "RUNNER_TEMP": str(runner),
       "GITHUB_PATH": str(runner / "path"), "DKIFY_COMMIT": d["jobs"]["check"]["env"]["DKIFY_COMMIT"], **step["env"]}
r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=ws, env=env, capture_output=True, text=True)
print("exit", r.returncode); print(r.stdout[-600:]); print(r.stderr[-600:])
added = (runner / "path").read_text().strip()
print("GITHUB_PATH", added)
print(subprocess.run([f"{added}/dkify", "--version"], capture_output=True, text=True).stdout.strip())
print("source moved out of the workspace:", not (ws / ".dkify-src").exists(), (runner / "dkify-src").is_dir())
