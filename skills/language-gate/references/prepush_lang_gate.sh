#!/bin/sh
# prepush_lang_gate.sh -- optional git pre-push step for the language-gate skill.
#
# Runs lang_gate.py on the text files the push touches and blocks the push on CRITICAL only
# (foreign script: Han, Kana, Cyrillic ..., reported with the script name). Spelling and
# spacing findings are printed but never block a push; fix them with
# `lang_gate.py fix --apply` before committing.
#
# Install (from the repository root):
#   cp skills/language-gate/references/prepush_lang_gate.sh .git/hooks/pre-push
#   chmod +x .git/hooks/pre-push
# If the repository already has a pre-push hook, rename it and call both from a small wrapper
# that passes the same stdin (the ref list) to each.
# CI / manual: LANG_GATE_RANGE=origin/main..HEAD sh prepush_lang_gate.sh origin
#
# Env: LANG_GATE_PY (default "python"), LANG_GATE_CLI (default: skills/language-gate/scripts/
#      lang_gate.py under the repository root), LANG_GATE_RANGE (rev range; otherwise the
#      pre-push stdin is read).
PY="${LANG_GATE_PY:-python}"
ROOT="$(git rev-parse --show-toplevel)"
CLI="${LANG_GATE_CLI:-$ROOT/skills/language-gate/scripts/lang_gate.py}"
remote="${1:-origin}"
z=0000000000000000000000000000000000000000

if [ ! -f "$CLI" ]; then
  echo "lang-gate: NOT RUN ($CLI missing) -- not a pass" >&2
  exit 0
fi

list=$(mktemp)
if [ -n "$LANG_GATE_RANGE" ]; then
  git log --name-only --format= $LANG_GATE_RANGE >> "$list"
else
  while read local_ref local_sha remote_ref remote_sha; do
    [ "$local_sha" = "$z" ] && continue
    if [ "$remote_sha" = "$z" ]; then
      git log --name-only --format= "$local_sha" --not --remotes="$remote" >> "$list"
    else
      git log --name-only --format= "$remote_sha..$local_sha" >> "$list"
    fi
  done
fi

files=$(sort -u "$list" | grep -E '\.(md|py|json|txt|html?|tsv|toml|ya?ml|sh)$' |
        while read -r f; do [ -f "$ROOT/$f" ] && printf '%s\n' "$ROOT/$f"; done)
rm -f "$list"
[ -n "$files" ] || exit 0

IFS='
'
# shellcheck disable=SC2086
set -- $files
"$PY" "$CLI" check --fail-on critical "$@"
code=$?
if [ $code -ne 0 ] && [ $code -ne 2 ]; then
  echo "lang-gate: push blocked -- foreign script in the files above (Korean/English only)." >&2
  exit 1
fi
exit 0
