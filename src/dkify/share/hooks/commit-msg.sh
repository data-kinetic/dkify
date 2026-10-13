#!/bin/sh
# dkify commit-msg: the ONE finalizer for .dk/memory/attribution.md (DKOSPLAT-61).
#
#   commit-msg.sh MSGFILE                  git's commit-msg hook: banned lines leave the trailer block,
#                                          every trailer line appears once, the rule's trailer ends the
#                                          message, banned phrases in the body are only warned about.
#                                          A message that already ends with the rule's trailer, in a
#                                          paragraph of its own, and has nothing to remove (a dkify 3.0
#                                          one) is left byte for byte.
#                                          Never blocks a commit; CI is the backstop.
#   commit-msg.sh --range A..B [--body F]  CI: exit 1 if any line of a commit message, or of the PR body F,
#                                          carries a banned phrase; exit 2 if the range does not resolve.
#                                          CI sets DKIFY_ATTRIBUTION_RULE to the base commit's rule file.
#
# `dkify sync` installs this file as .git/hooks/commit-msg when `attribution = "dkify"` and no hook
# manager (core.hooksPath, husky, lefthook) owns the hooks. CI runs it via `dkify path --packaged hooks/commit-msg.sh`.
# Banned phrases come from the rule's "Banned phrases" list (`…` in backticks), else the defaults below;
# each matches case-insensitively as a prefix that `...` or `…` ends. A phrase a `<placeholder>` ends means
# what it says: its prefix, then an AI or agent name. `Written by <any agent>` bans "Written by Claude" and
# never "written by hand".

RULE="${DKIFY_ATTRIBUTION_RULE:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.dk/memory/attribution.md}"

apply() { # $1 = fix | body, $2 = file; fix prints the message, body prints every line with a banned phrase
  awk -v mode="$1" -v rulefile="$RULE" '
    function prefix(p) { p = tolower(p); sub(/(\.\.\.|…|<).*/, "", p); sub(/[ \t]+$/, "", p); return p }
    function placeholder(p) { return p ~ /<[^<>@]*>[ \t]*$/ && !index(p, "...") && !index(p, "…") }  # not <an@address>
    function named(t, p, anywhere,  i) {  # is p, at the start or (anywhere) wherever it occurs, followed by a name?
      while (p != "" && (i = index(t, p)) && (anywhere || i == 1)) { t = substr(t, i + length(p)); if (t ~ who) return 1; if (!anywhere) return 0 }
      return 0 }
    function hit(l, anywhere,  i, t) { t = tolower(l); sub(/^[ \t]+/, "", t)
      for (i = 1; i <= nb; i++) if (ph[i] ? named(t, bans[i], anywhere) : (anywhere ? index(t, bans[i]) : index(t, bans[i]) == 1)) return 1
      for (i = 1; i <= nr; i++) if (t ~ rx[i]) return 1
      return 0 }
    function trailer(l) { return l ~ /^[A-Za-z][A-Za-z0-9-]*: / || l ~ /^\(cherry picked from / || (l in own) }
    BEGIN {
      while ((getline r < rulefile) > 0) {
        if (r ~ /^[ \t]*```/) { if (want == 1 && fence) want = 2; else if (want == 1) nt = 0; fence = !fence; continue }
        if (fence) { if (want == 1) { sub(/^[ \t]+/, "", r); tr[++nt] = r; if (r != "") own[r] = 1 }; continue }
        b = r; gsub(/\*\*/, "", b); sub(/^[ \t*-]+/, "", b)
        if (!want && tolower(b) ~ /^trailer/) want = 1
        if (r ~ /^[ \t]*#/) inbans = tolower(r) ~ /banned/
        else if (inbans && r ~ /^[ \t]*[-*]/ && split(r, q, "`") >= 3) { bans[++nb] = prefix(q[2]); ph[nb] = placeholder(q[2]) }
      }
      # Always on (#522), beside the rule list: AI credit in a co-author key of any spelling,
      # in Signed-off-by/Assisted-by, or as "generated|made|written… with|by|using <AI>" anywhere.
      # A human co-author or "written by hand" is not AI credit and passes.
      ai = "(claude|anthropic|chatgpt|gpt-?[0-9o]|openai|gemini|bard|qwen|codex|copilot|cursor|devin|aider|" \
           "codeium|windsurf|tabnine|deepseek|grok|llm|an? ai([^a-z]|$)|ai (assistant|agent|model|tool))"
      # What may stand between the verb of a credit and the name: markup ([link], `code`, **bold**, quotes), "the",
      # "the help of", the vendor. Both the always-on rule and a placeholder phrase use it, so "written by hand"
      # and "generated with `make`" pass either way.
      mk = "[`*_\"\047([]*"
      name = mk "(the[ \t]+)?(help of[ \t]+)?" mk "((github|google|microsoft)[ \t]+)?"
      rx[++nr] = "^[^a-z]*co[-_ ]?authored[-_ ]?by[ \t]*:.*" ai
      rx[++nr] = "(signed[-_ ]?off[-_ ]?by|assisted[-_ ]?by|generated[-_ ]?by)[ \t]*:.*" ai
      rx[++nr] = "(generated|made|written|created|produced|authored|coded|built|drafted)[- \t]+(with|by|using|via)[ \t]+" \
                 name ai
      rx[++nr] = "\360\237\244\226"  # the robot emoji of tool footers
      # What may follow a placeholder phrase: the name as above, also after a colon, and a bare "AI".
      who = "^([ \t]*:[ \t]*|[ \t]+)" name "(" ai "|ai([^a-z]|$))"
    }
    { m[++n] = $0 }
    END {
      if (mode == "body") { for (i = 1; i <= n; i++) if (hit(m[i], 1)) print m[i]; exit }
      while (n && m[n] ~ /^[ \t]*$/) n--
      intact = nt && n > nt && m[n - nt] ~ /^[ \t]*$/; for (i = 1; intact && i <= nt; i++) if (m[n - nt + i] != tr[i]) intact = 0
      for (cut = n; cut > 1 && (m[cut] ~ /^[ \t]*$/ || trailer(m[cut])); cut--) ;
      for (i = cut + 1; i <= n; i++) {                 # the trailer block
        if (m[i] ~ /^[ \t]*$/) continue
        if (seen[m[i]]++) { changed = 1; continue }
        if (m[i] in own) continue
        if (hit(m[i], 0)) { print "dkify commit-msg: removed `" m[i] "` (banned by .dk/memory/attribution.md)" > "/dev/stderr"; changed = 1; continue }
        kept[++nk] = m[i]
      }
      for (i = 1; i <= cut; i++) {                     # the body: own trailer copies go (a squash), the rest stays
        if (m[i] in own) { changed = 1; continue }
        if (i > 1 && hit(m[i], 1)) print "dkify commit-msg: the body quotes a banned phrase: " m[i] > "/dev/stderr"
        if (m[i] ~ /^[ \t]*$/ && (!o || out[o] ~ /^[ \t]*$/)) continue
        out[++o] = m[i]
      }
      if (intact && !changed) exit 3                   # already final: it ends with the trailer and nothing goes
      while (o && out[o] ~ /^[ \t]*$/) o--
      for (i = 1; i <= o; i++) print out[i]
      last = nt; while (last > 1 && tr[last - 1] != "") last--   # loose trailers (Run-Id:) open its last paragraph
      for (i = 1; i <= nt; i++) { if (i == 1 || tr[i] == "") print ""; if (i == last) for (k = 1; k <= nk; k++) print kept[k]; if (tr[i] != "") print tr[i] }
      if (!nt && nk) { print ""; for (k = 1; k <= nk; k++) print kept[k] }
    }' "$2"
}

if [ "$1" = "--range" ]; then
  [ -f "$RULE" ] || { echo "dkify attribution: $RULE is missing" >&2; exit 2; }
  commits=$(git rev-list "$2" 2>/dev/null) || { echo "dkify attribution: range $2 does not resolve; fetch the base first (actions/checkout fetch-depth: 0)" >&2; exit 2; }
  tmp=$(mktemp) && trap 'rm -f "$tmp"' EXIT && : > "$tmp.out"
  fold=$(dirname "$0")/attribution_fold.py  # look-alike/invisible characters (#522), when python3 is here
  fold() { if [ -f "$fold" ] && command -v python3 >/dev/null 2>&1; then python3 "$fold"; else cat; fi; }
  for c in $commits; do
    git log -1 --format=%B "$c" | fold > "$tmp"
    apply body "$tmp" | sed "s|^|$c: banned by .dk/memory/attribution.md: |" >> "$tmp.out"  # anywhere in the message
  done
  [ "$3" = "--body" ] && fold < "$4" > "$tmp" && apply body "$tmp" | sed "s|^|PR body: banned by .dk/memory/attribution.md: |" >> "$tmp.out"
  cat "$tmp.out"; test ! -s "$tmp.out"; status=$?; rm -f "$tmp.out"; exit $status
fi
[ -f "$RULE" ] && [ -f "$1" ] || exit 0
if apply fix "$1" > "$1.dkify"; then mv "$1.dkify" "$1"; else rm -f "$1.dkify"; fi  # 3: already final
exit 0
