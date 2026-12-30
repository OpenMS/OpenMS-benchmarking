#!/usr/bin/env bash
# run_openswath_benchmark.sh - DIA benchmark for the OpenMS OpenSwathWorkflow.
#
# Purpose: benchmark the OpenSwath/DIA workflow, complementing the DDA smoke
# benchmark and the PXD028735/ProteoBench benchmark.
#
# Environment variables:
#   OPENMS_BIN     directory with the built TOPP binaries (build/bin)   [required]
#   OPENMS_SHA     OpenMS commit SHA that produced the binaries         [recorded]
#   RESULTS_DIR    where results are written                            [default ./results]
#   FIXTURES_DIR   directory with the OpenSwath fixtures                [default ./fixtures]
#
# Results (RESULTS_DIR/):
#   openswath.json     machine-readable metrics
#   provenance-openswath_dia.json  versioned run provenance manifest
#   summary.txt        human-readable summary
#   stages.tsv         raw per-stage metrics
#   logs/              full stdout/stderr of every stage
#   *.featureXML      pipeline outputs
#   *.chrom.mzML       extracted chromatograms
#   *.json             QC metrics
set -euo pipefail

# --- configuration -----------------------------------------------------------

OPENMS_BIN="${OPENMS_BIN:-}"
OPENMS_SHA="${OPENMS_SHA:-unknown}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RESULTS_DIR="${RESULTS_DIR:-${SCRIPT_DIR}/../results}"
FIXTURES_DIR="${FIXTURES_DIR:-${SCRIPT_DIR}/fixtures}"

if [[ -z "${OPENMS_BIN}" ]]; then
  echo "ERROR: OPENMS_BIN must be set" >&2
  exit 2
fi

rm -rf "${RESULTS_DIR}"
mkdir -p "${RESULTS_DIR}/logs"

PROVENANCE_ARGS=(
  --dataset-id "openms-openswathworkflow-1"
  --dataset-file "spectra=${FIXTURES_DIR}/OpenSwathWorkflow_1_input.mzML"
  --dataset-file "library=${FIXTURES_DIR}/OpenSwathWorkflow_1_input.TraML"
  --dataset-file "retention_time=${FIXTURES_DIR}/OpenSwathWorkflow_1_input.trafoXML"
  --parameter "expected_features=6"
  --parameter "runtime_source=${PROVENANCE_RUNTIME_SOURCE:-}"
  --parameter "package_filename=${PROVENANCE_PACKAGE_FILENAME:-}"
  --parameter "package_sha256=${PROVENANCE_PACKAGE_SHA256:-}"
  --parameter "package_archive_dir=${PROVENANCE_PACKAGE_ARCHIVE_DIR:-}"
  --parameter "package_date=${PROVENANCE_PACKAGE_DATE:-}"
)
# shellcheck source=benchmark/provenance.sh
source "${SCRIPT_DIR}/provenance.sh"
provenance_enable "${RESULTS_DIR}/provenance-openswath_dia.json" "openswath_dia" \
  "${SCRIPT_DIR}/definitions/openswath.json"

# --- helpers -----------------------------------------------------------------

log() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "${RESULTS_DIR}/summary.txt"; }

# to_seconds "H:MM:SS" | "M:SS" | "S.xx" -> seconds (float)
to_seconds() {
  awk -v s="$1" 'BEGIN {
    n = split(s, a, ":")
    if (n == 3) printf "%.2f", a[1]*3600 + a[2]*60 + a[3]
    else if (n == 2) printf "%.2f", a[1]*60 + a[2]
    else printf "%.2f", s + 0
  }'
}

# append one row to stages.tsv
record_stage() {
  local name="$1" required="$2" rc="$3" wall_s="$4" cpu_s="$5" peak_kb="$6" status="$7" reason="$8"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "${name}" "${required}" "${rc}" "${wall_s}" "${cpu_s}" "${peak_kb}" "${status}" "${reason}" \
    >> "${RESULTS_DIR}/stages.tsv"
}

# run_stage <name> <required:true|false> <cmd...>
#   required stages must exit 0; optional stages that fail are recorded as
#   "skipped".
run_stage() {
  local name="$1" required="$2"
  shift 2
  local logfile="${RESULTS_DIR}/logs/${name}.log"
  local wall_s cpu_s peak_kb rc time_out

  echo ">>> $*" > "${logfile}"

  if command -v /usr/bin/time >/dev/null 2>&1 && [[ -x /usr/bin/time ]]; then
    time_out="$(mktemp)"
    if /usr/bin/time -v -o "${time_out}" "$@" >> "${logfile}" 2>&1; then
      rc=0
    else
      rc=$?
    fi
    wall_s="$(grep 'Elapsed (wall clock) time' "${time_out}" | sed -E 's/.*: //' | xargs)"
    wall_s="$(to_seconds "${wall_s:-0}")"
    cpu_user="$(grep 'User time' "${time_out}" | sed -E 's/.*: //' | xargs)"
    cpu_sys="$(grep 'System time' "${time_out}" | sed -E 's/.*: //' | xargs)"
    cpu_s="$(awk -v u="${cpu_user:-0}" -v s="${cpu_sys:-0}" 'BEGIN { printf "%.2f", u + s }')"
    peak_kb="$(grep 'Maximum resident set size' "${time_out}" | sed -E 's/.*: //' | xargs)"
    peak_kb="${peak_kb:-0}"
    rm -f "${time_out}"
  else
    # no GNU time on the runner: fall back to coarse timing, no RSS
    local t0 t1
    t0="$(date +%s.%N)"
    if "$@" >> "${logfile}" 2>&1; then
      rc=0
    else
      rc=$?
    fi
    t1="$(date +%s.%N)"
    wall_s="$(awk -v a="$t0" -v b="$t1" 'BEGIN { printf "%.2f", b - a }')"
    cpu_s="0.00"
    peak_kb="0"
  fi

  local status reason
  if [[ ${rc} -eq 0 ]]; then
    status="pass"
    reason=""
    log "  [PASS] ${name} (${wall_s}s wall, ${cpu_s}s cpu, ${peak_kb} KB peak)"
  elif [[ "${required}" == "true" ]]; then
    status="fail"
    reason="required stage failed (see logs/${name}.log)"
    record_stage "${name}" "${required}" "${rc}" "${wall_s}" "${cpu_s}" "${peak_kb}" "${status}" "${reason}"
    log "  [FAIL] ${name} (exit ${rc}) - required stage failed, see logs/${name}.log"
    exit 1
  else
    status="skipped"
    reason="optional stage failed (exit ${rc})"
    log "  [SKIP] ${name} (exit ${rc}) - optional stage, ${reason}"
  fi
  record_stage "${name}" "${required}" "${rc}" "${wall_s}" "${cpu_s}" "${peak_kb}" "${status}" "${reason}"
}

# Print why openswath.json did not pass, without changing the exit status.
# Best effort: a missing interpreter, a missing file or malformed JSON must not
# replace the benchmark failure with a diagnostic error.
report_openswath_failure() {
  python3 "${SCRIPT_DIR}/openswath_diagnostics.py" "${RESULTS_DIR}/openswath.json" 2>&1 \
    | while IFS= read -r line; do log "  ${line}"; done
}

# --- checks ------------------------------------------------------------------

echo "=== OpenMS benchmark: OpenSwath DIA ===" | tee "${RESULTS_DIR}/summary.txt"
log "openms_sha:   ${OPENMS_SHA}"
log "results:      ${RESULTS_DIR}"

# Check required tool
if [[ -x "${OPENMS_BIN}/OpenSwathWorkflow" ]]; then
  log "  [OK] OpenSwathWorkflow: ${OPENMS_BIN}/OpenSwathWorkflow"
else
  log "  [FAIL] OpenSwathWorkflow not found in ${OPENMS_BIN}"
  exit 2
fi

# --- versions ----------------------------------------------------------------

{
  echo "openms_sha=${OPENMS_SHA}"
  version="$("${OPENMS_BIN}/OpenSwathWorkflow" -help 2>&1 | sed -n 's/^[[:space:]]*Version:[[:space:]]*//p' | head -n 1 || true)"
  echo "openswath_version=${version:-unknown}"
} > "${RESULTS_DIR}/meta.txt"
log "versions recorded in meta.txt"

# --- stages ------------------------------------------------------------------

: > "${RESULTS_DIR}/stages.tsv"

# Stage 1: Run OpenSwathWorkflow
run_stage "openswath_workflow" true \
  "${OPENMS_BIN}/OpenSwathWorkflow" \
  -in "${FIXTURES_DIR}/OpenSwathWorkflow_1_input.mzML" \
  -tr "${FIXTURES_DIR}/OpenSwathWorkflow_1_input.TraML" \
  -Calibration:rt_norm "${FIXTURES_DIR}/OpenSwathWorkflow_1_input.trafoXML" \
  -out_chrom "${RESULTS_DIR}/output.chrom.mzML" \
  -out_features "${RESULTS_DIR}/output.featureXML" \
  -out_qc "${RESULTS_DIR}/output.json"

# --- machine-readable results ------------------------------------------------

verdict="pass"
while IFS=$'\t' read -r name required _rc _wall _cpu _peak status _reason; do
  if [[ "${required}" == "true" && "${status}" != "pass" ]]; then
    verdict="fail"
  fi
done < "${RESULTS_DIR}/stages.tsv"

export RESULTS_DIR
export FIXTURES_DIR
export SCRIPT_DIR
python3 - <<'PY'
import csv, json, os, sys
import xml.etree.ElementTree as ET

results_dir = os.environ["RESULTS_DIR"]
# The TraML <-> featureXML join lives in openswath_metrics.py so it can be unit
# tested, mirroring how run_prose_benchmark.sh imports prose_metrics. The
# feature counting below stays here, in the runner.
sys.path.insert(0, os.environ["SCRIPT_DIR"])
import openswath_metrics as om

# Read meta
meta = {}
with open(os.path.join(results_dir, "meta.txt"), encoding="utf-8", errors="replace") as fh:
    for line in fh:
        if "=" in line:
            k, _, v = line.partition("=")
            meta[k.strip()] = v.strip()

# Read stages
stages = []
with open(os.path.join(results_dir, "stages.tsv"), encoding="utf-8") as fh:
    for row in csv.reader(fh, delimiter="\t"):
        if not row:
            continue
        name, required, rc, wall, cpu, peak, status, reason = (row + [""] * 8)[:8]
        stages.append({
            "name": name,
            "required": required == "true",
            "exit_code": int(rc),
            "wall_time_s": float(wall),
            "cpu_time_s": float(cpu),
            "peak_rss_kb": int(peak),
            "status": status,
            "reason": reason,
        })

# Parse featureXML to extract correctness metrics
feature_count = 0
overall_qualities = []
intensities = []
featurexml_path = os.path.join(results_dir, "output.featureXML")
if os.path.exists(featurexml_path):
    tree = ET.parse(featurexml_path)
    root = tree.getroot()
    # Count top-level features
    feature_list = root.find("featureList")
    if feature_list is not None:
        features = feature_list.findall("feature")
        feature_count = len(features)
        for feat in features:
            oq = feat.find("overallquality")
            if oq is not None and oq.text:
                try:
                    overall_qualities.append(float(oq.text))
                except ValueError:
                    pass
            intensity = feat.find("intensity")
            if intensity is not None and intensity.text:
                try:
                    intensities.append(float(intensity.text))
                except ValueError:
                    pass

# Parse QC JSON
qc_metrics = {}
qc_path = os.path.join(results_dir, "output.json")
if os.path.exists(qc_path):
    with open(qc_path, encoding="utf-8") as fh:
        qc_metrics = json.load(fh)

# Join the picked features against the TraML library to count the peptides,
# precursor m/z values and proteins the run actually reached. A precursor here
# is the (isolation m/z, charge) window, NOT upstream's peptideRef-keyed
# transition group, so isobaric peptides share one precursor -- see
# openswath_metrics.py. These are library-level
# identifications derived through the library mapping -- NOT PSMs and NOT FDR:
# OpenSwathWorkflow emits no idXML/mzTab and its featureXML carries no
# PeptideIdentification/ProteinIdentification/IdentificationConfidence, so
# spectrum-level counts do not exist here and are not invented. A library that
# cannot be parsed, or a feature referencing an unknown transition, fails the
# benchmark loudly instead of reporting a partial count.
traml_path = os.path.join(os.environ["FIXTURES_DIR"], "OpenSwathWorkflow_1_input.TraML")
library_counts = {}
library_error = ""
try:
    library_counts = om.count_identifications(om.parse_traml(traml_path), featurexml_path)
except om.OpenSwathMetricsError as exc:
    library_error = str(exc)

# Fail closed on the QUALITY of the join, not just on its absence: a positional
# or mixed assignment (assignment_evidence != "anchor") has no canonical
# precursor anchor tying features to library peptides, so its counts are
# unvalidated and must never become a passing benchmark. count_identifications
# already raises for that case; this guard keeps the invariant even if the call
# above is ever relaxed, so the JSON verdict cannot disagree with the policy.
evidence = library_counts.get("assignment_evidence")
if not library_error and evidence not in ("anchor", "none"):
    library_error = (
        "library assignment is unvalidated (assignment_evidence=%r); "
        "positional or mixed joins cannot pass the benchmark" % (evidence,))

# The reference run must also produce the expected number of picked features. A
# workflow that exits 0 but picks none (or a different count) is an incomplete
# result, not a passing benchmark - otherwise an empty output would pass on an
# "none" evidence stamp, which is the one remaining way to a pass with nothing
# validated. This is a completeness gate, separate from the library join.
EXPECTED_FEATURES = 6
features_match = feature_count == EXPECTED_FEATURES
feature_count_error = ""
if not features_match:
    feature_count_error = (
        "featureXML contains %d top-level feature(s), but the reference run is "
        "expected to produce %d; the output is incomplete"
        % (feature_count, EXPECTED_FEATURES))

required_ok = all(s["status"] == "pass" for s in stages if s["required"])
verdict = ("pass" if required_ok and not library_error
           and not feature_count_error else "fail")

correctness = {
    "expected_features": EXPECTED_FEATURES,
    "actual_features": feature_count,
    "features_match": features_match,
    "overall_quality_sum": round(sum(overall_qualities), 6) if overall_qualities else 0,
    "total_intensity": round(sum(intensities), 2) if intensities else 0,
    "qc_charge_distribution": qc_metrics.get("ChargeDistributionMS1", []),
}
# Library counts are appended, never substituted: the feature-count contract
# above is unchanged, so every previously recorded raw field keeps its meaning.
correctness.update(library_counts)
if library_error:
    correctness["library_error"] = library_error
if feature_count_error:
    correctness["feature_count_error"] = feature_count_error

report = {
    "schema": "openms-benchmarking/report/v1",
    "source": "openms",
    "benchmark": "openswath_dia",
    "milestone": 2,
    "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
    "run_at": __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "openms_sha": meta.get("openms_sha", ""),
    "cache": "none",
    "dataset": "OpenSwathWorkflow_1 (DIA, 7 peptides, 5 SWATH windows)",
    "stages": stages,
    "verdict": verdict,
    "correctness": correctness,
    "tool_versions": {k: v for k, v in meta.items() if k.endswith("_version")},
}

with open(os.path.join(results_dir, "openswath.json"), "w", encoding="utf-8", newline="\n") as fh:
    json.dump(report, fh, indent=2)
    fh.write("\n")
PY

# --- summary -----------------------------------------------------------------

# The stage verdict above cannot see a library-join failure: the join runs
# inside the Python block, which writes its own verdict into openswath.json.
# Read that verdict back so summary.txt and the exit status cannot claim
# success while the machine-readable result says fail (same pattern, and same
# reason, as run_prose_benchmark.sh).
if python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1], encoding="utf-8"))["verdict"] == "pass" else 1)' "${RESULTS_DIR}/openswath.json" 2>/dev/null; then
  : # openswath.json verdict already combines stage + library-join outcomes
else
  verdict="fail"
  log "benchmark correctness validation failed - see library_error / feature_count_error in openswath.json"
  if ! report_openswath_failure; then
    log "  (openswath diagnostics unavailable - see openswath.json)"
  fi
fi

log ""
log "Verdict: ${verdict}"
log "Machine-readable results: ${RESULTS_DIR}/openswath.json"

if [ "${verdict}" == "fail" ]; then
  log "Done with failures - see logs/ and openswath.json."
  exit 1
fi

log "Done."
