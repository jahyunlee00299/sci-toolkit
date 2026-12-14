#!/usr/bin/env bash
# Run every manuscript-pipeline script that exposes --self-test.
#
# Discovery is automatic, not a hardcoded list: a hand-maintained inventory of what
# is tested drifts from what IS tested. So: grep for the flag, then RUN it.
#
# An exit code alone is not the verdict either: a --self-test that returns 0 without
# asserting anything looks identical to a passing suite, so this counts assertions
# and FAILS a script that produced none.
#
# Usage: bash scripts/tests/run_all_selftests.sh
# Exit:  0 all suites passed with >0 assertions | 1 otherwise
set -u
cd "$(dirname "$0")/.." || exit 2

PY_BIN="${PY:-$(command -v python3 || command -v python)}"
[ -z "$PY_BIN" ] && { echo "FATAL: no python interpreter" >&2; exit 2; }

fail=0
total_assert=0
n_with=0
without=""

for f in *.py; do
    name="${f%.py}"
    if ! grep -q -- "--self-test" "$f" 2>/dev/null; then
        without="$without $name"
        continue
    fi
    n_with=$((n_with + 1))
    out=$(PYTHONUTF8=1 "$PY_BIN" "$f" --self-test 2>&1); rc=$?
    # assertion formats in use: "PASS name" | "  [PASS] name" | "  PASS  name"
    n_pass=$(printf '%s' "$out" | grep -ocE '(^|[[:space:]])\[?PASS\]?([[:space:]]|$)')
    total_assert=$((total_assert + n_pass))

    if [ "$rc" -ne 0 ]; then
        printf '  FAIL  %-32s exit=%s\n' "$name" "$rc"; fail=$((fail + 1))
        printf '%s\n' "$out" | tail -6 | sed 's/^/          /'
    elif [ "$n_pass" -eq 0 ]; then
        printf '  FAIL  %-32s exit=0 but ZERO assertions (dead --self-test?)\n' "$name"
        fail=$((fail + 1))
    else
        printf '  PASS  %-32s %s assertion(s)\n' "$name" "$n_pass"
    fi
done

echo
[ -n "$without" ] && echo "  (no --self-test:$without)"
echo
if [ "$fail" -eq 0 ]; then
    echo "ALL SUITES PASS  ($total_assert assertions across $n_with scripts)"
else
    echo "$fail SUITE(S) FAILED  ($total_assert assertions across $n_with scripts)"
fi
exit $([ "$fail" -eq 0 ] && echo 0 || echo 1)
