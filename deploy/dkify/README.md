# Build the exact runner revision

Commit the reviewed changes first. Stamping validates the actual Git HEAD, rejects
tracked changes and untracked build inputs, and records a digest of the packaged
source and build instructions. The Docker build verifies that digest before
building the wheel. Git metadata, credentials, virtual environments and local
state do not enter the build context.

From a clean checkout, including a linked Git worktree:

```sh
runner_sha=$(git rev-parse HEAD)
python3 scripts/stamp-build.py --sha "$runner_sha"
docker build -f deploy/dkify/Dockerfile \
  --build-arg DKIFY_SOURCE_SHA="$runner_sha" \
  -t "dkify-runner:$runner_sha" .
```

An exact Git archive can also be used. The verified marker must come from the
same clean checkout; an arbitrary archive cannot mint its own provenance:

```sh
runner_context=$(mktemp -d)
git archive --format=tar "$runner_sha" | tar -x -C "$runner_context"
cp src/dkify/_build.json "$runner_context/src/dkify/_build.json"
docker build -f "$runner_context/deploy/dkify/Dockerfile" \
  --build-arg DKIFY_SOURCE_SHA="$runner_sha" \
  -t "dkify-runner:$runner_sha" "$runner_context"
```

The Dockerfile checks the installed version, source marker, wheel depot and
`/opt/dkify/runner-pin`, as well as the required Git and Make executables. Pull
requests build and scan without registry credentials or publishing permissions.
After a successful main build and critical-vulnerability scan, a separate job
publishes the same scanned image under the full main SHA; it does not rebuild it.
