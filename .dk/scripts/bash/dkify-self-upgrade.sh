#!/usr/bin/env bash
# dkify-self-upgrade — keep the ONE globally-installed dkify current with GitHub.
#
# Every repo on this machine except the dkify checkout itself resolves `dkify` from
# ~/.local/bin. That binary is a `uv tool install` of a LOCAL DIRECTORY, so it is only
# ever as current as that directory was at install time — and nothing records which
# commit it was built from.
#
# `dkify --version` cannot answer "am I current". It reads the version in pyproject.toml,
# which moves on a release, not on a commit; the binary sat at v2.0.1 across the whole
# credential-registry and mesh series. On 2026-09-10 the installed build was a full minor
# behind — no User-Agent pin, no secrets.py, and no `mesh migrate` command at all — while
# reporting a version that looked fine. So this checks CONTENT and COMMITS, never the
# version string.
#
# Two questions, both of which must be yes:
#
#   1. Is the checkout current with origin/main?     git rev-list HEAD..origin/main
#   2. Is the installed build current with it?       sha256 over the shared package files
#
# Safety: it will not pull over a dirty tree or a feature branch, because another
# session's uncommitted work is worth more than a version bump. In that case it reports
# and exits 0 — a blocked upgrade is a finding, not a failure.
#
# [NOLOG] prints no credential values. It touches no credential at all.
set -uo pipefail

DKIFY_REPO="${DKIFY_REPO:-$HOME/Code/dkify}"
STATE_DIR="${DK_STATE_DIR:-$HOME/.dk}"
LOG="${DKIFY_UPGRADE_LOG:-$STATE_DIR/upgrade.log}"
STAMP="$STATE_DIR/dkify-install.json"
CHECK_ONLY=0
QUIET=0

for arg in "$@"; do
  case "$arg" in
    --check)  CHECK_ONLY=1 ;;
    --quiet)  QUIET=1 ;;
    -h|--help)
      sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'
      echo; echo "usage: dkify-self-upgrade.sh [--check] [--quiet]"
      echo "  --check   report drift and exit non-zero if behind; change nothing"
      exit 0 ;;
  esac
done

mkdir -p "$STATE_DIR"
say()  { [ "$QUIET" = "1" ] || printf '  %s\n' "$*"; }
logit() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$LOG"; }

[ -d "$DKIFY_REPO/.git" ] || { say "no dkify checkout at $DKIFY_REPO"; logit "ABORT no-checkout"; exit 2; }

# ---- 1 · is the checkout current with GitHub? --------------------------------
git -C "$DKIFY_REPO" fetch -q origin 2>/dev/null
branch=$(git -C "$DKIFY_REPO" rev-parse --abbrev-ref HEAD 2>/dev/null)
dirty=$(git -C "$DKIFY_REPO" status --porcelain 2>/dev/null | grep -vc '^?? ')
behind=$(git -C "$DKIFY_REPO" rev-list --count HEAD..origin/main 2>/dev/null || echo 0)

say "checkout   $branch @ $(git -C "$DKIFY_REPO" rev-parse --short HEAD), behind origin/main by $behind"

pulled=0
if [ "${behind:-0}" -gt 0 ]; then
  if [ "$branch" != "main" ]; then
    say "NOT pulling: on '$branch', not main — another session may own this checkout"
    logit "SKIP branch=$branch behind=$behind"
  elif [ "${dirty:-0}" -gt 0 ]; then
    say "NOT pulling: $dirty uncommitted change(s) — refusing to touch someone's work"
    logit "SKIP dirty=$dirty behind=$behind"
  elif [ "$CHECK_ONLY" = "1" ]; then
    say "would pull $behind commit(s) (--check)"
  else
    git -C "$DKIFY_REPO" pull -q --ff-only origin main 2>/dev/null \
      && { pulled=1; say "pulled $behind commit(s)"; logit "PULL $behind"; } \
      || { say "pull failed (not a fast-forward)"; logit "FAIL pull"; }
  fi
fi

# ---- 2 · is the installed build current with the checkout? -------------------
# Compares the files the package actually ships, by content. The installed tree also
# carries bundled pack templates that have no counterpart under src/, so only the
# SHARED paths are compared — a count mismatch is normal and means nothing.
drift=$(python3 - "$DKIFY_REPO" <<'PY'
import hashlib, pathlib, subprocess, sys, json
repo = pathlib.Path(sys.argv[1])
src = repo / "src" / "dkify"
try:
    site = subprocess.run(
        [str(pathlib.Path.home() / ".local/share/uv/tools/dkify/bin/python"), "-c",
         "import dkify,os;print(os.path.dirname(dkify.__file__))"],
        capture_output=True, text=True, timeout=30).stdout.strip()
except Exception:
    site = ""
if not site or not src.is_dir():
    print("unknown"); raise SystemExit(0)
inst = pathlib.Path(site)
def rels(root):
    return {f.relative_to(root).as_posix() for f in root.rglob("*.py") if "__pycache__" not in f.parts}
shared = rels(src) & rels(inst)
missing = rels(src) - rels(inst)          # a file the install has never seen at all
differs = [r for r in shared if (src / r).read_bytes() != (inst / r).read_bytes()]
print("current" if not differs and not missing else f"drift:{len(differs)+len(missing)}")
PY
)

case "$drift" in
  current)
    say "installed   current with the checkout"
    [ "$pulled" = "1" ] && say "note: pulled, and the install already matched — nothing to rebuild" ;;
  unknown)
    say "installed   COULD NOT BE COMPARED (no uv tool install found)" ;;
  drift:*)
    n=${drift#drift:}
    if [ "$CHECK_ONLY" = "1" ]; then
      say "installed   BEHIND — $n file(s) differ from the checkout (--check, not upgrading)"
      logit "DRIFT $n check-only"
      exit 1
    fi
    say "installed   BEHIND — $n file(s) differ; reinstalling"
    if command -v uv >/dev/null 2>&1; then
      if uv tool install "$DKIFY_REPO" --force >/dev/null 2>&1; then
        say "reinstalled $(dkify --version 2>/dev/null | head -1)"
        logit "UPGRADE files=$n version=$(dkify --version 2>/dev/null | head -1)"
      else
        say "reinstall FAILED — run: uv tool install $DKIFY_REPO --force"
        logit "FAIL install"
        exit 1
      fi
    else
      say "uv not on PATH — cannot reinstall"
      logit "FAIL no-uv"
      exit 1
    fi ;;
esac

# ---- 3 · stamp what is actually installed, so the next run can be cheap ------
# Nothing else records the commit a build came from; uv's receipt stores only the
# directory. Without this, provenance dies with the shell that ran the install.
python3 - "$DKIFY_REPO" "$STAMP" <<'PY'
import json, pathlib, subprocess, sys
repo, stamp = sys.argv[1], pathlib.Path(sys.argv[2])
def sh(*a):
    try: return subprocess.run(a, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception: return ""
stamp.write_text(json.dumps({
    "source": repo,
    "commit": sh("git", "-C", repo, "rev-parse", "HEAD"),
    "commit_short": sh("git", "-C", repo, "rev-parse", "--short", "HEAD"),
    "branch": sh("git", "-C", repo, "rev-parse", "--abbrev-ref", "HEAD"),
    "version": sh(str(pathlib.Path.home() / ".local/bin/dkify"), "--version"),
    "installed_at": sh("date", "-u", "+%Y-%m-%dT%H:%M:%SZ"),
}, indent=2) + "\n")
PY
say "stamp       $STAMP"
logit "OK commit=$(git -C "$DKIFY_REPO" rev-parse --short HEAD) drift=$drift pulled=$pulled"
