#!/usr/bin/env bash
# Run the complete set of checks that .github/workflows/pr-checks.yml runs.
#
# Why this cannot drift from CI:
#   - tests/validate_ci_test_coverage.py fails when a tracked test file is not
#     listed in the workflow (or carries no documented exclusion),
#   - this script runs every tracked test file in the same scope.
# Together they mean "runs here" equals "runs in CI", and a new test file
# cannot be forgotten in either place.
#
# Usage: bash tests/run_pr_checks.sh
# Needs python3, bash and git. Some contract tests also need jq.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

failed=0

run() {
  echo "== $*"
  if ! "$@"; then
    echo "FAILED: $*" >&2
    failed=$((failed + 1))
  fi
}

shopt -s nullglob

echo "== Shell syntax (bash -n)"
for f in benchmark/*.sh tests/*.sh; do
  run bash -n "$f"
done

run python3 benchmark/validate_definitions.py
run python3 tests/validate_ci_test_coverage.py

echo "== Python test suites"
for f in benchmark/test_*.py benchmark/report/test_*.py; do
  run python3 "$f"
done

echo "== Shell contract tests"
for f in benchmark/test_*.sh tests/test_*.sh; do
  run bash "$f"
done

if [[ ${failed} -ne 0 ]]; then
  echo "RESULT: FAIL - ${failed} check(s) failed" >&2
  exit 1
fi
echo "RESULT: PASS - every PR check passed"
