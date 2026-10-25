#!/bin/bash
# #758: a fresh project presents "no tags" as normal, while `dkify check` fails closed on it.
# Usage: repro-758.sh <empty scratch dir> <dkify checkout with .venv>
set -u
R=$1; WT=$2
mkdir -p "$R/dkhome" "$R/home" "$R/repo"
export DKIFY_HOME=$R/dkhome HOME=$R/home
DK=$WT/.venv/bin/dkify
cd "$R/repo"
git init -q -b main . && git config user.email t@example.com && git config user.name t
echo "# t" > README.md && git add . && git commit -qm init
$DK setup >/dev/null 2>&1
echo "== init"; $DK init --agents claude 2>&1 | tail -2
echo "== AGENTS.md principle-tag section"; sed -n '/### Principle tags/,/^### /p' AGENTS.md | head -4
echo "== session brief (hook) mentions of tags"; $DK hook brief --agent claude </dev/null 2>/dev/null | grep -i -n "tag" || echo "(none)"
echo "== doctor"; $DK doctor > doctor.out 2>&1; echo "exit=$?"; grep -i tag doctor.out || echo "(doctor says nothing about tags)"
echo "== check"; $DK check > check.out 2>&1; echo "exit=$?"; cat check.out
echo "== check.require_tags"; $DK config get check.require_tags 2>&1
echo "== a tag present but inactive"; $DK tag add NSHLL >/dev/null 2>&1; $DK config set tags.NSHLL.active false >/dev/null 2>&1; $DK sync >/dev/null 2>&1
sed -n '/### Principle tags/,/^### /p' AGENTS.md | head -5
$DK check > check2.out 2>&1; echo "check exit=$?"; grep tags check2.out
