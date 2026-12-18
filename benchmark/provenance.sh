#!/usr/bin/env bash
# Shared EXIT trap that writes one provenance manifest without hiding the run's status.

provenance_enable() {
  PROVENANCE_OUTPUT="$1"
  PROVENANCE_BENCHMARK="$2"
  PROVENANCE_DEFINITION="$3"
  PROVENANCE_STARTED_AT="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  trap provenance_finish EXIT
}

provenance_finish() {
  local runner_rc=$?
  local status="success"
  trap - EXIT
  if [[ ${runner_rc} -ne 0 ]]; then
    status="failure"
  fi
  if ! python3 "${SCRIPT_DIR}/provenance.py" \
      --output "${PROVENANCE_OUTPUT}" \
      --benchmark "${PROVENANCE_BENCHMARK}" \
      --definition "${PROVENANCE_DEFINITION}" \
      --metadata-file "${RESULTS_DIR}/meta.txt" \
      --openms-commit "${OPENMS_SHA:-}" \
      --benchmarking-repo "${SCRIPT_DIR}/.." \
      --started-at "${PROVENANCE_STARTED_AT}" \
      --status "${status}" \
      --exit-code "${runner_rc}" \
      --failure-message "${PROVENANCE_FAILURE_MESSAGE:-}" \
      "${PROVENANCE_ARGS[@]}"; then
    echo "ERROR: failed to write benchmark provenance manifest" >&2
    if [[ ${runner_rc} -eq 0 ]]; then
      runner_rc=2
    fi
  fi
  exit "${runner_rc}"
}
