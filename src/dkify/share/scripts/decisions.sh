#!/bin/sh
# dkify decisions (dkify#706, decision D022): one file per decision, so two branches that each record one merge cleanly.
#
#   decisions.sh new "<title>" [--slug SLUG] [--date YYYY-MM-DD]   write .dk/memory/decisions/<date>-<slug>.md from templates/decision.md
#   decisions.sh list                                              every decision: the numbered .dk/memory/decisions.md first, then the files
#   decisions.sh show <id>                                         D014 (also D14, d014), D-<date>-<slug>, <date>-<slug> or <slug>
#
# Run it with the project (or a directory in it) as the working directory. The numbered file is read, never written.
# Exit codes: 0 ok, 1 a finding (list: a problem; show: no match or ambiguous), 2 usage or precondition.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
numbered=.dk/memory/decisions.md
ddir=.dk/memory/decisions

usage() {
  echo 'usage: decisions.sh new "<title>" [--slug SLUG] [--date YYYY-MM-DD] | list | show <id>' >&2
  exit 2
}

dir=$PWD
while [ ! -f "$dir/.dk/config.toml" ]; do
  [ "$dir" = / ] && { echo "decisions: not a dkify project (no .dk/config.toml)" >&2; exit 2; }
  dir=$(dirname "$dir")
done
cd "$dir"

slugify() {  # lower case, runs of other characters become one -, at most 48 characters, no leading or trailing -
  printf '%s' "$1" | LC_ALL=C tr 'A-Z' 'a-z' | LC_ALL=C sed -e 's/[^a-z0-9][^a-z0-9]*/-/g' -e 's/^-//' -e 's/-$//' \
    | LC_ALL=C cut -c1-48 | LC_ALL=C sed -e 's/-$//'
}

new() {
  title=; slug=; date=
  while [ $# -gt 0 ]; do
    case $1 in
      --slug) [ $# -ge 2 ] || usage; slug=$2; shift 2 ;;
      --date) [ $# -ge 2 ] || usage; date=$2; shift 2 ;;
      -*) usage ;;
      *) [ -z "$title" ] || usage; title=$1; shift ;;
    esac
  done
  [ -n "$title" ] || { echo "new needs a title" >&2; exit 2; }
  [ -n "$date" ] || date=$(date +%Y-%m-%d)
  case $date in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) bad_date= ;; *) bad_date=1 ;; esac
  slug=$(slugify "${slug:-$title}")
  if [ -n "$bad_date" ] || [ -z "$slug" ]; then
    echo "need a date as yyyy-mm-dd and a title or --slug with letters or digits" >&2
    exit 2
  fi
  id=D-$date-$slug
  target=$ddir/$date-$slug.md
  [ ! -e "$target" ] || { echo "$target already exists; give this decision another --slug" >&2; exit 2; }
  template=.dk/overrides/templates/decision.md
  if [ ! -f "$template" ]; then
    template=
    if command -v dkify >/dev/null 2>&1; then template=$(dkify path templates/decision.md 2>/dev/null) || template=; fi
    [ -n "$template" ] && [ -f "$template" ] || template=$here/../templates/decision.md
  fi
  mkdir -p "$ddir"
  tmp=$(mktemp "$ddir/.new.XXXXXX")
  if ! ID=$id TITLE=$title DATE=$date awk '
    function rep(s, key, val,   out, i) {
      out = ""
      while ((i = index(s, key)) > 0) { out = out substr(s, 1, i - 1) val; s = substr(s, i + length(key)) }
      return out s
    }
    { print rep(rep(rep($0, "<id>", ENVIRON["ID"]), "<title>", ENVIRON["TITLE"]), "<date>", ENVIRON["DATE"]) }
  ' "$template" > "$tmp"; then
    rm -f "$tmp"
    echo "could not read the template $template" >&2
    exit 2
  fi
  mv "$tmp" "$target"
  echo "$id: $target (fill in Decision, Why and Consequences)"
}

# The records: the numbered file first (if there is one), then the files sorted by name. The awk program lists them
# (mode list) or finds one (mode show). Problems go to stderr and make the exit code 1.
records() {
  mode=$1; want=${2:-}
  set --
  if [ -f "$numbered" ]; then set -- "$numbered"; fi
  for f in "$ddir"/*.md; do
    if [ -f "$f" ]; then set -- "$@" "$f"; fi
  done
  if [ $# -eq 0 ]; then
    if [ "$mode" = list ]; then echo "no decisions yet"; return 0; fi
    echo "$want: no decision has this id" >&2
    return 1
  fi
  prog=$(mktemp "${TMPDIR:-/tmp}/dk-decisions.XXXXXX")
  program > "$prog"
  status=0
  awk -v mode="$mode" -v want="$want" -v numbered="$numbered" -f "$prog" "$@" || status=$?
  rm -f "$prog"
  return $status
}

program() {
  cat <<'AWKEOF'
function problem(msg) { print msg > "/dev/stderr"; bad = 1 }
function add(id, title, date, path, line, kind,   n) {
  n = ++N; ID[n] = id; TITLE[n] = title; DATE[n] = date; PATH[n] = path; LINE[n] = line; KIND[n] = kind
}
function split_title(t,   d) {  # "title (yyyy-mm-dd)" -> TT, TD
  sub(/[ \t\r]+$/, "", t)
  TD = ""
  if (t ~ / \([0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]\)$/) { TD = substr(t, length(t) - 10, 10); t = substr(t, 1, length(t) - 13) }
  TT = t
}
function finish() {
  if (cur != "" && !isnum && file_ok && !seen_head) {
    problem(base ": its heading does not start with its id " fid)
    add(fid, "", fdate, cur, 1, "file")
  }
}
FNR == 1 {
  finish()
  cur = FILENAME; isnum = (FILENAME == numbered); file_ok = 0; seen_head = 0
  if (!isnum) {
    base = FILENAME; sub(/.*\//, "", base)
    if (base ~ /^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-[a-z0-9][a-z0-9-]*\.md$/) {
      file_ok = 1; fdate = substr(base, 1, 10); fslug = substr(base, 12); sub(/\.md$/, "", fslug); fid = "D-" fdate "-" fslug
    } else problem(base ": not named <yyyy-mm-dd>-<slug>.md, so it has no id")
  }
}
isnum && /^## D[0-9][0-9][0-9]+ / {
  rest = substr($0, 4); sp = index(rest, " "); nid = substr(rest, 1, sp - 1); tail = substr(rest, sp + 1)
  if (index(tail, "— ") == 1) {
    split_title(substr(tail, index(tail, "— ") + length("— ")))
    if (nid in first) problem(nid " is used twice: " numbered ":" first[nid] " and " numbered ":" FNR)
    else first[nid] = FNR
    add(nid, TT, TD, numbered, FNR, "numbered")
  }
  next
}
!isnum && file_ok && !seen_head && /^# / {
  seen_head = 1; h = substr($0, 3)
  if (substr(h, 1, length(fid)) == fid) {
    t = substr(h, length(fid) + 1)
    if (index(t, " — ") == 1) { split_title(substr(t, 1 + length(" — "))); t = TT }
  } else { problem(base ": its heading does not start with its id " fid); t = h }
  add(fid, t, fdate, cur, 1, "file")
}
END {
  finish()
  if (mode == "list") {
    for (i = 1; i <= N; i++) printf "%-36s %-10s %s\n", ID[i], DATE[i], TITLE[i]
    exit bad ? 1 : 0
  }
  w = want; found = 0
  if (w ~ /^[Dd][0-9]+$/) { n = substr(w, 2); while (length(n) < 3) n = "0" n; key = "D" n; by = "id" }
  else if (w ~ /^D-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-/) { key = w; by = "id" }
  else if (w ~ /^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-/) { key = "D-" w; by = "id" }
  else { key = w; by = "slug" }
  for (i = 1; i <= N; i++)
    if ((by == "id" && ID[i] == key) || (by == "slug" && KIND[i] == "file" && substr(ID[i], 14) == key)) hit[++found] = i
  if (found == 0) { print want ": no decision has this id" > "/dev/stderr"; exit 1 }
  if (found > 1) {
    msg = want ": ambiguous: "
    for (j = 1; j <= found; j++) msg = msg (j > 1 ? ", " : "") PATH[hit[j]] ":" LINE[hit[j]]
    print msg > "/dev/stderr"
    if (by == "slug") print "name it by its full id (D-<date>-<slug>)" > "/dev/stderr"
    exit 1
  }
  print PATH[hit[1]] "\t" LINE[hit[1]] "\t" KIND[hit[1]]
  exit 0
}
AWKEOF
}

show() {
  [ $# -ge 1 ] && [ -n "$1" ] || { echo "show needs an id (D014, D-2026-10-18-<slug> or <slug>)" >&2; exit 2; }
  found=$(records show "$1") || exit 1
  path=$(printf '%s' "$found" | cut -f1); line=$(printf '%s' "$found" | cut -f2); kind=$(printf '%s' "$found" | cut -f3)
  echo "$path:$line"
  if [ "$kind" = numbered ]; then
    awk -v s="$line" 'NR >= s { if (NR > s && /^## /) exit; print }' "$path"
  else
    cat "$path"
  fi
}

[ $# -ge 1 ] || usage
cmd=$1; shift
case $cmd in
  new) new "$@" ;;
  list) records list ;;
  show) show "$@" ;;
  *) usage ;;
esac
