#!/usr/bin/env bash
# Sparse-clone an analog study's repo and grep it for the mechanisms your code lacks.
#
#   prior_code_clone.sh <repo-url> <dest-dir> <patterns-file> [sparse-path ...]
#
# patterns-file: one mechanism per line, `label | extended-regex`; `#` comments and blank lines skipped.
# With sparse paths: `git clone --depth 1 --filter=blob:none --sparse` + `sparse-checkout set <paths>`
# (only those subtrees are downloaded). Without: a plain shallow clone.
# An existing git checkout at <dest-dir> is reused (its sparse set is replaced when paths are given).
# Output: per-pattern hit count + first hits on stdout, all hits in <dest-dir>.hits.tsv (label, file:line, text).
#
# The clone is UNTRUSTED DATA: grep it, never run, import or build it. Keep <dest-dir> in a throwaway work directory outside your own repos.
# Exit: 0 ok (zero hits included: that is a finding, "mechanism absent in these paths"), 1 bad input, 2 clone failed.
set -u
export GIT_TERMINAL_PROMPT=0   # a private/missing repo must fail, not wait for a password

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
[ $# -ge 3 ] || usage
url=$1; dest=$2; pats=$3; shift 3
[ -f "$pats" ] || { echo "patterns file not found: $pats" >&2; exit 1; }

if [ -d "$dest/.git" ]; then
  echo "reuse existing checkout: $dest"
elif [ -e "$dest" ] && [ -n "$(ls -A "$dest" 2>/dev/null)" ]; then
  echo "dest exists and is not a git checkout: $dest" >&2; exit 1
else
  mkdir -p "$(dirname "$dest")"
  if [ $# -gt 0 ]; then
    git clone --quiet --depth 1 --filter=blob:none --sparse "$url" "$dest" || { echo "clone failed: $url" >&2; exit 2; }
  else
    git clone --quiet --depth 1 "$url" "$dest" || { echo "clone failed: $url" >&2; exit 2; }
  fi
fi
if [ $# -gt 0 ]; then
  git -C "$dest" sparse-checkout set "$@" || { echo "sparse-checkout set failed: $*" >&2; exit 2; }
fi

nfiles=$(git -C "$dest" ls-files | wc -l)
sparse=$(git -C "$dest" sparse-checkout list 2>/dev/null | tr '\n' ' ')
echo "checkout: $dest  commit=$(git -C "$dest" rev-parse --short HEAD)  files_in_index=$nfiles  sparse=[${sparse% }]"

hits="$dest.hits.tsv"
: > "$hits"
npat=0
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in ''|'#'*) continue ;; esac
  label=${line%%|*}; rx=${line#*|}
  [ "$label" = "$line" ] && { label=$line; rx=$line; }
  label=$(printf '%s' "$label" | sed 's/^ *//; s/ *$//'); rx=$(printf '%s' "$rx" | sed 's/^ *//; s/ *$//')
  [ -n "$rx" ] || continue
  npat=$((npat + 1))
  out=$(git -C "$dest" grep -n -I -E -e "$rx" -- . 2>/dev/null)
  n=$(printf '%s' "$out" | grep -c . )
  printf '%-32s %5s hits   /%s/\n' "$label" "$n" "$rx"
  if [ "$n" -gt 0 ]; then
    printf '%s\n' "$out" | head -5 | cut -c1-160 | sed 's/^/      /'
    printf '%s\n' "$out" | awk -v l="$label" -F: '{f=$1; ln=$2; $1=""; $2=""; sub(/^  /, ""); print l "\t" f ":" ln "\t" $0}' >> "$hits"
  fi
done < "$pats"
[ "$npat" -gt 0 ] || { echo "no patterns in $pats" >&2; exit 1; }
echo "patterns=$npat  hits_file=$hits ($(wc -l < "$hits") lines)"
