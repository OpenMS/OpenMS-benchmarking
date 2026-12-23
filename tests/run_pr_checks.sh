#!/usr/bin/env bash
# Run the complete set of checks that .github/workflows/pr-checks.yml runs.
#
# The test lists are not copied here. They come from
# tests/validate_ci_test_coverage.py, the guard that compares the workflow
# with the tracked test files, through its --list-python / --list-shell
# modes. So this script runs exactly the configured CI entries: nested
# suites included, untracked files and documented exclusions left out.
#
# Usage: bash tests/run_pr_checks.sh
# Needs python3, bash, git and PyYAML. Some contract tests also need jq.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

GUARD="tests/validate_ci_test_coverage.py"
failed=0

run() {
  echo "== $*"
  if ! "$@"; then
    echo "FAILED: $*" >&2
    failed=$((failed + 1))
  fi
}

ci_test_list() {
  local flag="$1"
  local list
  if ! list="$(python3 "${GUARD}" "${flag}" | tr -d '\r')"; then
    echo "ERROR: ${GUARD} ${flag} failed; repair the CI test lists first" >&2
    exit 2
  fi
  printf '%s\n' "${list}"
}

shopt -s nullglob

echo "== Shell syntax (bash -n)"
for f in benchmark/*.sh tests/*.sh; do
  run bash -n "$f"
done

echo "== Benchmark definitions"
run python3 benchmark/validate_definitions.py

python_tests="$(ci_test_list --list-python)"
shell_tests="$(ci_test_list --list-shell)"

echo "== Python test suites"
while IFS= read -r f; do
  if [[ -n "${f}" ]]; then
    run python3 "${f}"
  fi
done <<< "${python_tests}"

echo "== Shell contract tests"
while IFS= read -r f; do
  if [[ -n "${f}" ]]; then
    run bash "${f}"
  fi
done <<< "${shell_tests}"

if [[ ${failed} -ne 0 ]]; then
  echo "RESULT: FAIL - ${failed} check(s) failed" >&2
  exit 1
fi
echo "RESULT: PASS - every PR check passed"
