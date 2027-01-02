#!/usr/bin/env bash
# test_runners.sh - end-to-end contract tests for the three benchmark runners.
#
# Runs benchmark/run_smoke_benchmark.sh, benchmark/run_openswath_benchmark.sh,
# and benchmark/run_prose_benchmark.sh against temporary stub executables and
# minimal synthetic fixtures (no OpenMS build, search engines, ONNX models, or
# network access; no repository files modified).
#
# Assertions target the RAW runner JSON files (top-level `verdict` and
# `stages`, not normalized v2 `metrics.verdict` / `performance.stages`).
# Required-stage failures verify exit 1, the `fail` row in stages.tsv, and that
# later stages do not run; they deliberately leave failure-JSON presence
# unasserted because a separate issue tracks writing result JSON on failure.
#
# Run:  bash tests/test_runners.sh
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${HERE}/.." && pwd)"
SMOKE_RUNNER="${REPO_ROOT}/benchmark/run_smoke_benchmark.sh"
OPENSWATH_RUNNER="${REPO_ROOT}/benchmark/run_openswath_benchmark.sh"
PROSE_RUNNER="${REPO_ROOT}/benchmark/run_prose_benchmark.sh"

for r in "${SMOKE_RUNNER}" "${OPENSWATH_RUNNER}" "${PROSE_RUNNER}"; do
  [[ -f "${r}" ]] || { echo "ERROR: runner not found: ${r}" >&2; exit 2; }
done

TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT

# Shim `python3` when missing or broken (e.g. Windows Store alias in Git Bash).
if ! python3 -c 'import sys' >/dev/null 2>&1; then
  real_python="$(command -v python || true)"
  [[ -n "${real_python}" ]] || { echo "ERROR: no usable Python 3 found" >&2; exit 2; }
  mkdir -p "${TMP}/pybin"
  printf '#!/usr/bin/env bash\nexec %q "$@"\n' "${real_python}" > "${TMP}/pybin/python3"
  chmod +x "${TMP}/pybin/python3"
  export PATH="${TMP}/pybin:${PATH}"
fi

# Native win32 Python cannot read POSIX /tmp paths passed via env vars.
WORK_ROOT="${TMP}"
REPO_ROOT_PY="${REPO_ROOT}"
if [[ "$(python3 -c 'import sys; print(sys.platform)')" == "win32" ]] && command -v cygpath >/dev/null 2>&1; then
  WORK_ROOT="$(cygpath -m "${TMP}")"
  REPO_ROOT_PY="$(cygpath -m "${REPO_ROOT}")"
fi

# --- assertions --------------------------------------------------------------
passed=0
failed=0
RUN_RC=0

pass_check() { passed=$((passed + 1)); echo "OK:   $1"; }
fail_check() { failed=$((failed + 1)); echo "FAIL: $1 - $2" >&2; }

assert_eq() {
  if [[ "$3" == "$2" ]]; then pass_check "$1"
  else fail_check "$1" "expected '$2', got '$3'"; fi
}
assert_file_exists() {
  if [[ -f "$2" ]]; then pass_check "$1"
  else fail_check "$1" "missing file: $2"; fi
}
assert_file_not_exists() {
  if [[ ! -e "$2" ]]; then pass_check "$1"
  else fail_check "$1" "unexpected file exists: $2"; fi
}
assert_contains() {
  if [[ -f "$3" ]] && grep -Fq -- "$2" "$3"; then pass_check "$1"
  else fail_check "$1" "expected '$2' in $3"; fi
}

# Sentinel preserves trailing blank lines and distinguishes missing final LF.
assert_lines() {
  local label="$1" file="$2" expected actual
  shift 2
  [[ -f "${file}" ]] || { fail_check "${label}" "missing log file: ${file}"; return; }
  expected="$(printf '%s\n' "$@" "END_SENTINEL")"
  actual="$(tr -d '\r' < "${file}"; printf 'END_SENTINEL')"
  if [[ "${actual}" == "${expected}" ]]; then pass_check "${label}"
  else
    fail_check "${label}" "expected [$(printf '%s' "${expected%END_SENTINEL}" | tr '\n' ',')], got [$(printf '%s' "${actual%END_SENTINEL}" | tr '\n' ',')]"
  fi
}

assert_stage_row() {
  local label="$1" tsv="$2" stage="$3" req="$4" rc="$5" status="$6" n
  [[ -f "${tsv}" ]] || { fail_check "${label}" "missing stages.tsv: ${tsv}"; return; }
  n="$(awk -F'\t' -v s="${stage}" -v r="${req}" -v c="${rc}" -v st="${status}" \
    'NF == 8 && $1 == s && $2 == r && $3 == c && $7 == st { n++ } END { print n + 0 }' "${tsv}")"
  if [[ "${n}" -eq 1 ]]; then pass_check "${label}"
  else fail_check "${label}" "expected 1 8-col row (${stage}, req=${req}, rc=${rc}, status=${status}), found ${n}"; fi
}

assert_stage_count() {
  local label="$1" tsv="$2" expected="$3" n
  [[ -f "${tsv}" ]] || { fail_check "${label}" "missing stages.tsv: ${tsv}"; return; }
  n="$(awk 'END { print NR + 0 }' "${tsv}")"
  if [[ "${n}" -eq "${expected}" ]]; then pass_check "${label}"
  else fail_check "${label}" "expected ${expected} row(s) in stages.tsv, found ${n}"; fi
}

assert_stage_absent() {
  local label="$1" tsv="$2" stage="$3" n
  [[ -f "${tsv}" ]] || { fail_check "${label}" "missing stages.tsv: ${tsv}"; return; }
  n="$(awk -F'\t' -v s="${stage}" '$1 == s { n++ } END { print n + 0 }' "${tsv}")"
  if [[ "${n}" -eq 0 ]]; then pass_check "${label}"
  else fail_check "${label}" "expected stage '${stage}' absent, found ${n} row(s)"; fi
}

assert_fallback_stages() {
  local label="$1" tsv="$2" expected="$3" ok
  [[ -f "${tsv}" ]] || { fail_check "${label}" "missing stages.tsv: ${tsv}"; return; }
  ok="$(awk -F'\t' -v e="${expected}" '
    NF != 8 || $4 !~ /^[0-9]+\.[0-9]{2}$/ || $5 != "0.00" || $6 != "0" { bad++ }
    END { print (NR == e && bad == 0) ? 1 : 0 }
  ' "${tsv}")"
  if [[ "${ok}" -eq 1 ]]; then pass_check "${label}"
  else fail_check "${label}" "expected ${expected} fallback row(s) (wall=N.NN, cpu=0.00, peak_kb=0), got: $(tr -s '\t\n' ' ' < "${tsv}" | cut -c1-200)"; fi
}

assert_fallback_json() {
  local label="$1" json_path="$2" msg
  if msg="$(python3 - "${json_path}" <<'PY' 2>&1
import json, math, sys
data = json.loads(open(sys.argv[1], encoding="utf-8").read())
stages = data.get("stages")
assert isinstance(stages, list) and stages, f"expected non-empty stages list, got {stages!r}"
for s in stages:
    w, c, r = s.get("wall_time_s"), s.get("cpu_time_s"), s.get("peak_rss_kb")
    assert type(w) is float and math.isfinite(w) and w >= 0.0, f"{s.get('name')}.wall_time_s={w!r}"
    assert type(c) is float and c == 0.0, f"{s.get('name')}.cpu_time_s={c!r}"
    assert type(r) is int and r == 0, f"{s.get('name')}.peak_rss_kb={r!r}"
for name, arm in (data.get("arms") or {}).items():
    mb = arm.get("peak_rss_mb")
    assert type(mb) is float and mb == 0.0, f"arms.{name}.peak_rss_mb={mb!r}"
PY
  )"; then pass_check "${label}"
  else fail_check "${label}" "${msg}"; fi
}

assert_xml_well_formed() {
  local label="$1" path="$2" expected_root="$3" msg
  if msg="$(python3 -c '
import sys, xml.etree.ElementTree as ET
root = ET.parse(sys.argv[1]).getroot()
local = root.tag.split("}", 1)[1] if root.tag.startswith("{") else root.tag
assert local == sys.argv[2], f"expected root <{sys.argv[2]}>, got <{local}>"
' "${path}" "${expected_root}" 2>&1)"; then pass_check "${label}"
  else fail_check "${label}" "${msg}"; fi
}

# Validate UTF-8, LF-only + trailing newline, strict JSON (no NaN/Infinity),
# exact types (distinguishing bool from int), and raw runner schema fields.
assert_json_contract() {
  local label="$1" json_path="$2" mode="$3" msg
  if msg="$(python3 - "${json_path}" "${mode}" <<'PY' 2>&1
import json, math, re, sys

path, mode = sys.argv[1], sys.argv[2]
raw = open(path, "rb").read()
assert b"\r" not in raw, "JSON contains CR byte(s)"
assert raw.endswith(b"\n"), "JSON missing trailing newline"
data = json.loads(
    raw.decode("utf-8"),
    parse_constant=lambda t: (_ for _ in ()).throw(AssertionError(f"non-standard constant {t!r}")),
)
assert isinstance(data, dict), f"expected top-level object, got {type(data).__name__}"

def check_exact(mapping, expected, label="root"):
    for key, exp in expected.items():
        val = mapping.get(key)
        assert type(val) is type(exp) and val == exp, (
            f"{label}.{key}: expected {exp!r} ({type(exp).__name__}), got {val!r} ({type(val).__name__})"
        )
        if isinstance(exp, float):
            assert math.isfinite(val), f"{label}.{key}: non-finite float {val!r}"

def check_nonempty_str(mapping, keys, label="root"):
    for key in keys:
        val = mapping.get(key)
        assert type(val) is str and val, f"{label}.{key}: expected non-empty str, got {val!r}"

def check_nonneg(val, kind, label):
    assert type(val) is kind and (kind is int or math.isfinite(val)) and val >= 0, (
        f"{label}: expected non-negative {kind.__name__}, got {val!r}"
    )

def check_utc(val):
    assert type(val) is str and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", val), f"bad run_at: {val!r}"

def check_tool_versions(expected):
    tv = data.get("tool_versions")
    assert isinstance(tv, dict) and set(tv) == set(expected), f"tool_versions keys mismatch: {tv!r}"
    check_exact(tv, expected, "tool_versions")

def check_stages(specs):
    stages = data.get("stages")
    assert isinstance(stages, list), f"stages: expected list, got {type(stages).__name__}"
    assert all(isinstance(s, dict) for s in stages), "stages entries must be objects"
    assert [s.get("name") for s in stages] == [x[0] for x in specs], f"stage order mismatch: {stages!r}"
    req_keys = {"name", "required", "exit_code", "wall_time_s", "cpu_time_s", "peak_rss_kb", "status", "reason"}
    for s, (name, req, rc, status) in zip(stages, specs):
        assert set(s) == req_keys, f"stage {name!r} keys mismatch: {sorted(s)}"
        check_exact(s, {"name": name, "required": req, "exit_code": rc, "status": status}, f"stage[{name}]")
        check_nonneg(s["wall_time_s"], float, f"stage[{name}].wall_time_s")
        check_nonneg(s["cpu_time_s"], float, f"stage[{name}].cpu_time_s")
        check_nonneg(s["peak_rss_kb"], int, f"stage[{name}].peak_rss_kb")
        if status == "pass":
            check_exact(s, {"reason": ""}, f"stage[{name}]")
        else:
            check_nonempty_str(s, ("reason",), f"stage[{name}]")

if mode in ("smoke_pass", "smoke_percolator_skip"):
    check_exact(data, {"benchmark": "smoke", "milestone": 1, "openms_sha": "stubsha123", "use_ms2rescore": "false", "verdict": "pass"})
    check_nonempty_str(data, ("ms2rescore_note",))
    check_tool_versions({
        "FileConverter_version": "stub-1.0.0", "CometAdapter_version": "stub-1.0.0",
        "DecoyDatabase_version": "stub-1.0.0", "PercolatorAdapter_version": "stub-1.0.0",
        "comet_engine_version": 'Comet version "stub-1.0.0"',
        "percolator_engine_version": "Percolator version stub-1.0.0",
    })
    perc_spec = ("percolator", False, 0, "pass") if mode == "smoke_pass" else ("percolator", False, 3, "skipped")
    check_stages([("decoy_database", True, 0, "pass"), ("comet", True, 0, "pass"), perc_spec])
    skipped = data.get("skipped_optional")
    assert isinstance(skipped, list) and skipped == ([] if mode == "smoke_pass" else ["percolator"]), skipped

elif mode == "openswath_pass":
    check_exact(data, {
        "schema": "openms-benchmarking/report/v1", "source": "openms", "benchmark": "openswath_dia",
        "milestone": 2, "openms_sha": "stubsha123", "cache": "none", "verdict": "pass",
    })
    check_nonempty_str(data, ("run_id", "dataset"))
    check_utc(data.get("run_at"))
    check_stages([("openswath_workflow", True, 0, "pass")])
    check_tool_versions({"openswath_version": "stub-1.0.0"})
    c = data.get("correctness")
    assert isinstance(c, dict), "missing correctness"
    check_exact(c, {
        "expected_features": 6, "actual_features": 6, "features_match": True,
        "overall_quality_sum": 6.0, "total_intensity": 600.0,
        "library_peptides": 1, "library_peptides_identifiable": 1, "library_peptides_orphan": 0,
        "library_precursor_mz": 6, "library_transitions": 6, "library_transitions_total": 6,
        "library_compound_transitions": 0, "identified_peptides": 1, "identified_precursor_mz": 6,
        "identified_proteins": 1, "transitions_used": 6, "library_coverage": 1.0,
        "assignment_evidence": "anchor", "features_without_anchor": 0, "ambiguous_hit_features": 0,
    }, "correctness")
    qc = c.get("qc_charge_distribution")
    assert (isinstance(qc, list) and len(qc) == 1 and isinstance(qc[0], list) and len(qc[0]) == 2
            and type(qc[0][0]) is int and type(qc[0][1]) is int and qc == [[2, 6]]), f"bad qc: {qc!r}"
    assert "library_error" not in c and "feature_count_error" not in c, c

elif mode == "prose_pass":
    check_exact(data, {"schema": "openms-benchmarking/report/v2", "benchmark": "prose_peptdeep", "openms_sha": "stubsha123", "verdict": "pass"})
    check_nonempty_str(data, ("run_id",))
    check_utc(data.get("run_at"))
    check_stages([("prose_baseline", True, 0, "pass"), ("prose_peptdeep", True, 0, "pass")])
    check_tool_versions({"prose_version": "stub-1.0.0"})
    cfg = data.get("configuration")
    expected_cfg = {"input", "fasta", "entrapment_prefix", "peptdeep_ms2_model",
                    "peptdeep_rt_model", "peptdeep_instrument", "threads", "prose_extra_search_args"}
    assert isinstance(cfg, dict) and set(cfg) == expected_cfg, f"configuration mismatch: {cfg!r}"
    check_nonempty_str(cfg, ("input", "fasta", "peptdeep_ms2_model", "peptdeep_rt_model"), "configuration")
    check_exact(cfg, {"entrapment_prefix": "ENTRAPMENT_", "peptdeep_instrument": "QE", "threads": "2", "prose_extra_search_args": ""}, "configuration")
    arms = data.get("arms")
    assert isinstance(arms, dict) and set(arms) == {"baseline", "peptdeep"}, f"bad arms: {arms!r}"
    for name, exp_total, exp_tgt in (("baseline", 3, 1), ("peptdeep", 4, 2)):
        arm = arms[name]
        assert isinstance(arm, dict) and "error" not in arm, (name, arm)
        check_exact(arm, {
            "q_threshold": 0.01, "psms_total": exp_total,
            "target_psms_at_1pct_fdr": exp_tgt, "target_peptides_at_1pct_fdr": exp_tgt,
            "entrapment_psms_at_1pct_fdr": 1, "entrapment_peptides_at_1pct_fdr": 1,
        }, f"arms.{name}")
        check_nonneg(arm.get("wall_time_s"), float, f"arms.{name}.wall_time_s")
        check_nonneg(arm.get("peak_rss_mb"), float, f"arms.{name}.peak_rss_mb")
    assert "peptdeep_features_missing" not in arms["baseline"]
    assert isinstance(arms["peptdeep"].get("peptdeep_features_missing"), list) and arms["peptdeep"]["peptdeep_features_missing"] == []
else:
    raise AssertionError(f"unknown validation mode: {mode}")
PY
  )"; then pass_check "${label}"
  else fail_check "${label}" "${msg}"; fi
}

# --- reusable stub and fixture helper block ----------------------------------
# All fake executables delegate to one `stub_dispatch` script so CLI checks,
# version probes, call logging, and STUB_FAIL_* injection live in one place.
setup_stubs() {
  local dir="$1"
  mkdir -p "${dir}/openms_bin" "${dir}/engines_dir/Comet" "${dir}/engines_dir/Percolator" "${dir}/fixtures"
  : > "${dir}/calls.log"

  printf '>sp|TARGET1|STUB_TARGET\nPEPTIDEK\n' > "${dir}/fixtures/smoke_input.fasta"
  printf 'stub smoke mzML\n' > "${dir}/fixtures/smoke_input.mzML"
  printf 'stub openswath mzML\n' > "${dir}/fixtures/OpenSwathWorkflow_1_input.mzML"
  printf 'stub openswath trafoXML\n' > "${dir}/fixtures/OpenSwathWorkflow_1_input.trafoXML"
  printf 'stub prose mzML\n' > "${dir}/fixtures/prose_input.mzML"
  printf '>TARGET1\nPEPTIDEA\n>ENTRAPMENT_1\nPEPTIDEB\n' > "${dir}/fixtures/prose_entrapment.fasta"

  # Minimal TraML: 1 protein, 1 peptide (canonical precursor "0"), 6 transitions (0..5).
  {
    printf '<?xml version="1.0" encoding="UTF-8"?>\n<TraML version="1.0.0" xmlns="http://psi.hupo.org/ms/traml">\n'
    printf '  <ProteinList><Protein id="ProtA"><cvParam cvRef="MS" accession="MS:1000885" name="protein accession" value="ACC_A"/></Protein></ProteinList>\n'
    printf '  <CompoundList><Peptide id="PepA" sequence="PEPTIDEA"><cvParam cvRef="MS" accession="MS:1000041" name="charge state" value="2"/><ProteinRef ref="ProtA"/></Peptide></CompoundList>\n'
    printf '  <TransitionList>\n'
    for i in 0 1 2 3 4 5; do
      printf '    <Transition id="t%s" peptideRef="PepA"><Precursor><cvParam cvRef="MS" accession="MS:1000827" name="isolation window target m/z" value="40%s.5"/></Precursor><Product/></Transition>\n' "${i}" "${i}"
    done
    printf '  </TransitionList>\n</TraML>\n'
  } > "${dir}/fixtures/OpenSwathWorkflow_1_input.TraML"

  cat > "${dir}/stub_dispatch" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
tool="$1"; shift

need_val() { [[ "$2" -ge 2 ]] || { echo "missing value for $1" >&2; exit 2; }; }
log_call() { if [[ -n "${STUB_CALL_LOG:-}" ]]; then echo "$1" >> "${STUB_CALL_LOG}"; fi; }
maybe_fail() { if [[ -n "${1:-}" ]]; then echo "stub ${tool} forced failure" >&2; exit "$1"; fi; }
check_help() { if [[ $# -eq 1 && "$1" == "-help" ]]; then echo "Version: stub-1.0.0"; exit 0; fi; }

emit_prose_hit() {
  local idx="$1" seq="$2" q="$3" ref="$4" td="$5" pd="$6"
  printf '    <PeptideIdentification score_type="q-value" higher_score_better="false" spectrum_reference="spectrum=%s">\n' "${idx}"
  printf '      <PeptideHit score="%s" sequence="%s" charge="2" protein_refs="%s">\n' "${q}" "${seq}" "${ref}"
  printf '        <UserParam type="string" name="target_decoy" value="%s"/>\n' "${td}"
  printf '        <UserParam type="float" name="percolator_q_value" value="%s"/>\n' "${q}"
  if [[ "${pd}" -eq 1 ]]; then
    for feat in ms2_cosine ms2_spectral_angle ms2_pearson ms2_frac_pred_found rt_abs_error; do
      printf '        <UserParam type="float" name="%s" value="0.5"/>\n' "${feat}"
    done
  fi
  printf '      </PeptideHit>\n    </PeptideIdentification>\n'
}

case "${tool}" in
  comet.exe)
    [[ $# -eq 1 && "$1" == "-v" ]] || { echo "unexpected comet invocation: $*" >&2; exit 2; }
    echo 'Comet version "stub-1.0.0"' ;;
  percolator)
    [[ $# -eq 1 && "$1" == "--version" ]] || { echo "unexpected percolator invocation: $*" >&2; exit 2; }
    echo "Percolator version stub-1.0.0" ;;
  FileConverter)
    check_help "$@"
    log_call FileConverter
    echo "unexpected FileConverter invocation: $*" >&2; exit 2 ;;
  DecoyDatabase)
    check_help "$@"; log_call DecoyDatabase
    in_f="" out_f=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        -in) need_val "$1" "$#"; in_f="$2"; shift 2 ;;
        -out) need_val "$1" "$#"; out_f="$2"; shift 2 ;;
        *) echo "unexpected DecoyDatabase arg: $1" >&2; exit 2 ;;
      esac
    done
    [[ -f "${in_f}" && -n "${out_f}" ]] || { echo "invalid DecoyDatabase args" >&2; exit 2; }
    maybe_fail "${STUB_FAIL_DECOY_DATABASE:-}"
    { cat "${in_f}"; printf '>DECOY_TARGET1\nKEDITPEP\n'; } > "${out_f}" ;;
  CometAdapter)
    check_help "$@"; log_call CometAdapter
    in_f="" db_f="" exe="" hits="" mc="" out_f=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        -in) need_val "$1" "$#"; in_f="$2"; shift 2 ;;
        -database) need_val "$1" "$#"; db_f="$2"; shift 2 ;;
        -comet_executable) need_val "$1" "$#"; exe="$2"; shift 2 ;;
        -num_hits) need_val "$1" "$#"; hits="$2"; shift 2 ;;
        -missed_cleavages) need_val "$1" "$#"; mc="$2"; shift 2 ;;
        -out) need_val "$1" "$#"; out_f="$2"; shift 2 ;;
        *) echo "unexpected CometAdapter arg: $1" >&2; exit 2 ;;
      esac
    done
    [[ -f "${in_f}" && -f "${db_f}" && -x "${exe}" && -n "${out_f}" ]] || { echo "invalid CometAdapter paths" >&2; exit 2; }
    [[ "${hits}" =~ ^[1-9][0-9]*$ && "${mc}" =~ ^[0-9]+$ ]] || { echo "invalid CometAdapter numeric args" >&2; exit 2; }
    maybe_fail "${STUB_FAIL_COMET_ADAPTER:-}"
    printf '<?xml version="1.0" encoding="UTF-8"?>\n<IdXML version="1.5"/>\n' > "${out_f}" ;;
  PercolatorAdapter)
    check_help "$@"; log_call PercolatorAdapter
    in_f="" exe="" out_f=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        -in) need_val "$1" "$#"; in_f="$2"; shift 2 ;;
        -percolator_executable) need_val "$1" "$#"; exe="$2"; shift 2 ;;
        -out) need_val "$1" "$#"; out_f="$2"; shift 2 ;;
        *) echo "unexpected PercolatorAdapter arg: $1" >&2; exit 2 ;;
      esac
    done
    [[ -f "${in_f}" && -x "${exe}" && -n "${out_f}" ]] || { echo "invalid PercolatorAdapter args" >&2; exit 2; }
    maybe_fail "${STUB_FAIL_PERCOLATOR_ADAPTER:-}"
    printf '<?xml version="1.0" encoding="UTF-8"?>\n<IdXML version="1.5"/>\n' > "${out_f}" ;;
  OpenSwathWorkflow)
    check_help "$@"; log_call OpenSwathWorkflow
    in_f="" tr_f="" rt_f="" out_chrom="" out_feat="" out_qc=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        -in) need_val "$1" "$#"; in_f="$2"; shift 2 ;;
        -tr) need_val "$1" "$#"; tr_f="$2"; shift 2 ;;
        -Calibration:rt_norm) need_val "$1" "$#"; rt_f="$2"; shift 2 ;;
        -out_chrom) need_val "$1" "$#"; out_chrom="$2"; shift 2 ;;
        -out_features) need_val "$1" "$#"; out_feat="$2"; shift 2 ;;
        -out_qc) need_val "$1" "$#"; out_qc="$2"; shift 2 ;;
        *) echo "unexpected OpenSwathWorkflow arg: $1" >&2; exit 2 ;;
      esac
    done
    [[ -f "${in_f}" && -f "${tr_f}" && -f "${rt_f}" && -n "${out_chrom}" && -n "${out_feat}" && -n "${out_qc}" ]] || {
      echo "invalid OpenSwathWorkflow args" >&2; exit 2
    }
    maybe_fail "${STUB_FAIL_OPENSWATH_WORKFLOW:-}"
    printf '<?xml version="1.0" encoding="UTF-8"?>\n<indexedmzML xmlns="http://psi.hupo.org/ms/mzml"><mzML xmlns="http://psi.hupo.org/ms/mzml" version="1.1.0"><run id="stub_run"><chromatogramList count="0"/></run></mzML></indexedmzML>\n' > "${out_chrom}"
    {
      printf '<?xml version="1.0" encoding="UTF-8"?>\n<featureMap version="1.9" id="fm_stub"><featureList count="6">\n'
      for i in 0 1 2 3 4 5; do
        printf '  <feature id="f_%s"><intensity>100.0</intensity><overallquality>1.0</overallquality><subordinate><feature id="f_%s_s0"><intensity>100.0</intensity><UserParam type="string" name="native_id" value="%s"/><UserParam type="string" name="FeatureLevel" value="MS2"/></feature></subordinate><UserParam type="string" name="PeptideRef" value="0"/><UserParam type="float" name="PrecursorMZ" value="40%s.5"/></feature>\n' "${i}" "${i}" "${i}" "${i}"
      done
      printf '</featureList></featureMap>\n'
    } > "${out_feat}"
    printf '{\n  "ChargeDistributionMS1": [[2, 6]]\n}\n' > "${out_qc}" ;;
  ProSE)
    check_help "$@"
    in_f="" db_f="" exe="" threads="" no_summary=0 out_idxml="" sum_out=""
    pd=0 ms2="" rt="" inst=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        -in) need_val "$1" "$#"; in_f="$2"; shift 2 ;;
        -database) need_val "$1" "$#"; db_f="$2"; shift 2 ;;
        -percolator_executable) need_val "$1" "$#"; exe="$2"; shift 2 ;;
        -threads) need_val "$1" "$#"; threads="$2"; shift 2 ;;
        -no_summary) no_summary=1; shift ;;
        -out_idxml) need_val "$1" "$#"; out_idxml="$2"; shift 2 ;;
        -summary_out) need_val "$1" "$#"; sum_out="$2"; shift 2 ;;
        -Search:peptdeep:enable) pd=1; shift ;;
        -Search:peptdeep:ms2_model) need_val "$1" "$#"; ms2="$2"; shift 2 ;;
        -Search:peptdeep:rt_model) need_val "$1" "$#"; rt="$2"; shift 2 ;;
        -Search:peptdeep:instrument) need_val "$1" "$#"; inst="$2"; shift 2 ;;
        *) echo "unexpected ProSE arg: $1" >&2; exit 2 ;;
      esac
    done
    arm="baseline"; [[ "${pd}" -eq 1 ]] && arm="peptdeep"
    log_call "ProSE:${arm}"
    [[ -f "${in_f}" && -f "${db_f}" && -x "${exe}" && -n "${out_idxml}" && -n "${sum_out}" ]] || { echo "invalid ProSE paths" >&2; exit 2; }
    [[ "${threads}" =~ ^[1-9][0-9]*$ && "${no_summary}" -eq 1 ]] || { echo "invalid ProSE -threads/-no_summary" >&2; exit 2; }
    if [[ "${pd}" -eq 0 ]]; then
      [[ -z "${ms2}${rt}${inst}" ]] || { echo "unexpected peptdeep flags on baseline arm" >&2; exit 2; }
      maybe_fail "${STUB_FAIL_PROSE_BASELINE:-}"
      extras="score,delta_score,isotope_error"
    else
      [[ -n "${ms2}" && -n "${rt}" && -n "${inst}" ]] || { echo "missing peptdeep flags" >&2; exit 2; }
      maybe_fail "${STUB_FAIL_PROSE_PEPTDEEP:-}"
      extras="score,delta_score,ms2_cosine,ms2_spectral_angle,ms2_pearson,ms2_frac_pred_found,rt_abs_error"
    fi
    {
      printf '<?xml version="1.0" encoding="UTF-8"?>\n<IdXML version="1.5">\n'
      printf '  <SearchParameters id="SP_0" db="prose_entrapment.fasta"><UserParam type="string" name="extra_features" value="%s"/></SearchParameters>\n' "${extras}"
      printf '  <IdentificationRun date="2026-09-06T00:00:00" search_engine="ProSE" search_engine_version="stub-1.0.0" search_parameters_ref="SP_0">\n'
      printf '    <ProteinIdentification score_type="" higher_score_better="true">\n'
      printf '      <ProteinHit id="PH_0" accession="TARGET1" score="0.0" sequence=""/><ProteinHit id="PH_1" accession="TARGET2" score="0.0" sequence=""/>\n'
      printf '      <ProteinHit id="PH_2" accession="ENTRAPMENT_1" score="0.0" sequence=""/><ProteinHit id="PH_3" accession="DECOY_TARGET1" score="0.0" sequence=""/>\n'
      printf '    </ProteinIdentification>\n'
      emit_prose_hit 0 PEPTIDEA 0.001 PH_0 target "${pd}"
      emit_prose_hit 1 PEPTIDEB 0.002 PH_2 target "${pd}"
      emit_prose_hit 2 PEPTIDEC 0.5   PH_3 decoy  "${pd}"
      [[ "${pd}" -eq 1 ]] && emit_prose_hit 3 PEPTIDED 0.005 PH_1 target "${pd}"
      printf '  </IdentificationRun>\n</IdXML>\n'
    } > "${out_idxml}"
    printf 'arm: %s\nshared: {seconds_total: 0.1}\n' "${arm}" > "${sum_out}" ;;
  *) echo "unknown stub tool: ${tool}" >&2; exit 2 ;;
esac
SH
  chmod +x "${dir}/stub_dispatch"

  local entry rel name
  for entry in \
    "openms_bin/DecoyDatabase:DecoyDatabase" \
    "openms_bin/CometAdapter:CometAdapter" \
    "openms_bin/FileConverter:FileConverter" \
    "openms_bin/PercolatorAdapter:PercolatorAdapter" \
    "openms_bin/OpenSwathWorkflow:OpenSwathWorkflow" \
    "openms_bin/ProSE:ProSE" \
    "engines_dir/Comet/comet.exe:comet.exe" \
    "engines_dir/Percolator/percolator:percolator"; do
    rel="${entry%%:*}"; name="${entry#*:}"
    printf '#!/usr/bin/env bash\nexec %q %q "$@"\n' "${dir}/stub_dispatch" "${name}" > "${dir}/${rel}"
    chmod +x "${dir}/${rel}"
  done
}

run_isolated() {
  local dir="$1"; shift
  local envs=()
  while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
  shift
  local runner="$1"
  set +e
  (
    unset OPENMS_BIN ENGINES_DIR OPENMS_SHA USE_MS2RESCORE RESULTS_DIR FIXTURES_DIR \
      PROSE_INPUT PROSE_FASTA PROSE_ENTRAPMENT_PREFIX PERCOLATOR_EXE PROSE_EXE \
      PEPTDEEP_MS2_MODEL PEPTDEEP_RT_MODEL PEPTDEEP_INSTRUMENT PROSE_THREADS \
      PROSE_EXTRA_SEARCH_ARGS GITHUB_RUN_ID STUB_CALL_LOG \
      STUB_FAIL_DECOY_DATABASE STUB_FAIL_COMET_ADAPTER STUB_FAIL_PERCOLATOR_ADAPTER \
      STUB_FAIL_OPENSWATH_WORKFLOW STUB_FAIL_PROSE_BASELINE STUB_FAIL_PROSE_PEPTDEEP
    for kv in "${envs[@]}"; do export "${kv?}"; done
    exec "${BASH}" "${runner}"
  ) > "${dir}/stdout" 2> "${dir}/stderr"
  RUN_RC=$?
  set -e
}

# Create an isolated copy of a runner with its /usr/bin/time check forced false
# (and SCRIPT_DIR pinned to benchmark/) so the coarse-timing fallback runs even
# on Linux hosts where GNU time is installed, without editing production runners.
make_no_time_runner() {
  local src="$1" dst="$2"
  mkdir -p "$(dirname "${dst}")"
  python3 - "${src}" "${dst}" "${REPO_ROOT_PY}" <<'PY'
import os, shlex, sys
src, dst, repo_root = sys.argv[1], sys.argv[2], sys.argv[3]
text = open(src, encoding="utf-8", newline="").read()
old_sd = 'SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"'
new_sd = "SCRIPT_DIR=" + shlex.quote(repo_root.rstrip("/") + "/benchmark")
old_t = "  if command -v /usr/bin/time >/dev/null 2>&1 && [[ -x /usr/bin/time ]]; then"
new_t = "  if false; then"
if text.count(old_sd) != 1 or text.count(old_t) != 1:
    raise SystemExit(
        f"unexpected runner structure in {src}: "
        f"SCRIPT_DIR matches={text.count(old_sd)}, /usr/bin/time matches={text.count(old_t)}"
    )
text = text.replace(old_sd, new_sd, 1).replace(old_t, new_t, 1)
with open(dst, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(text)
os.chmod(dst, 0o755)
PY
}

run_smoke() {
  local d="$1"; shift; setup_stubs "${d}"
  run_isolated "${d}" "OPENMS_BIN=${d}/openms_bin" "ENGINES_DIR=${d}/engines_dir" \
    "FIXTURES_DIR=${d}/fixtures" "RESULTS_DIR=${d}/results" "OPENMS_SHA=stubsha123" \
    "STUB_CALL_LOG=${d}/calls.log" "$@" -- "${RUNNER_OVERRIDE:-${SMOKE_RUNNER}}"
}
run_openswath() {
  local d="$1"; shift; setup_stubs "${d}"
  run_isolated "${d}" "OPENMS_BIN=${d}/openms_bin" "FIXTURES_DIR=${d}/fixtures" \
    "RESULTS_DIR=${d}/results" "OPENMS_SHA=stubsha123" "STUB_CALL_LOG=${d}/calls.log" \
    "$@" -- "${RUNNER_OVERRIDE:-${OPENSWATH_RUNNER}}"
}
run_prose() {
  local d="$1"; shift; setup_stubs "${d}"
  run_isolated "${d}" "OPENMS_BIN=${d}/openms_bin" "PROSE_INPUT=${d}/fixtures/prose_input.mzML" \
    "PROSE_FASTA=${d}/fixtures/prose_entrapment.fasta" "PERCOLATOR_EXE=${d}/engines_dir/Percolator/percolator" \
    "RESULTS_DIR=${d}/results" "OPENMS_SHA=stubsha123" "STUB_CALL_LOG=${d}/calls.log" \
    "$@" -- "${RUNNER_OVERRIDE:-${PROSE_RUNNER}}"
}

# --- 1. Smoke runner ---------------------------------------------------------
echo "== smoke runner contract tests =="

d="${WORK_ROOT}/smoke_pass"; run_smoke "${d}"
assert_eq "smoke pass: exit code 0" "0" "${RUN_RC}"
assert_lines "smoke pass: stage execution order" "${d}/calls.log" DecoyDatabase CometAdapter PercolatorAdapter
assert_file_exists "smoke pass: decoy.fasta created" "${d}/results/decoy.fasta"
assert_file_exists "smoke pass: comet.idXML created" "${d}/results/comet.idXML"
assert_file_exists "smoke pass: rescored.idXML created" "${d}/results/rescored.idXML"
assert_stage_row "smoke pass: decoy_database pass row" "${d}/results/stages.tsv" decoy_database true 0 pass
assert_stage_row "smoke pass: comet pass row" "${d}/results/stages.tsv" comet true 0 pass
assert_stage_row "smoke pass: percolator pass row" "${d}/results/stages.tsv" percolator false 0 pass
assert_json_contract "smoke pass: smoke.json contract" "${d}/results/smoke.json" smoke_pass

d="${WORK_ROOT}/smoke_percolator_skip"; run_smoke "${d}" "STUB_FAIL_PERCOLATOR_ADAPTER=3"
assert_eq "smoke percolator skip: exit code 0" "0" "${RUN_RC}"
assert_lines "smoke percolator skip: all three stages attempted" "${d}/calls.log" DecoyDatabase CometAdapter PercolatorAdapter
assert_file_exists "smoke percolator skip: decoy.fasta created" "${d}/results/decoy.fasta"
assert_file_exists "smoke percolator skip: comet.idXML created" "${d}/results/comet.idXML"
assert_file_not_exists "smoke percolator skip: rescored.idXML absent" "${d}/results/rescored.idXML"
assert_stage_count "smoke percolator skip: 3 stage rows" "${d}/results/stages.tsv" 3
assert_stage_row "smoke percolator skip: decoy_database pass row" "${d}/results/stages.tsv" decoy_database true 0 pass
assert_stage_row "smoke percolator skip: comet pass row" "${d}/results/stages.tsv" comet true 0 pass
assert_stage_row "smoke percolator skip: percolator skipped row" "${d}/results/stages.tsv" percolator false 3 skipped
assert_json_contract "smoke percolator skip: smoke.json contract" "${d}/results/smoke.json" smoke_percolator_skip

d="${WORK_ROOT}/smoke_decoy_fail"; run_smoke "${d}" "STUB_FAIL_DECOY_DATABASE=7"
assert_eq "smoke decoy fail: exit code 1" "1" "${RUN_RC}"
assert_lines "smoke decoy fail: later stages not executed" "${d}/calls.log" DecoyDatabase
assert_stage_count "smoke decoy fail: 1 stage row" "${d}/results/stages.tsv" 1
assert_stage_row "smoke decoy fail: decoy_database fail row" "${d}/results/stages.tsv" decoy_database true 7 fail
assert_stage_absent "smoke decoy fail: comet absent" "${d}/results/stages.tsv" comet
assert_stage_absent "smoke decoy fail: percolator absent" "${d}/results/stages.tsv" percolator
assert_file_not_exists "smoke decoy fail: decoy.fasta absent" "${d}/results/decoy.fasta"
assert_file_not_exists "smoke decoy fail: comet.idXML absent" "${d}/results/comet.idXML"
assert_file_not_exists "smoke decoy fail: rescored.idXML absent" "${d}/results/rescored.idXML"

d="${WORK_ROOT}/smoke_comet_fail"; run_smoke "${d}" "STUB_FAIL_COMET_ADAPTER=8"
assert_eq "smoke comet fail: exit code 1" "1" "${RUN_RC}"
assert_lines "smoke comet fail: percolator not executed" "${d}/calls.log" DecoyDatabase CometAdapter
assert_stage_count "smoke comet fail: 2 stage rows" "${d}/results/stages.tsv" 2
assert_stage_row "smoke comet fail: decoy_database pass row" "${d}/results/stages.tsv" decoy_database true 0 pass
assert_stage_row "smoke comet fail: comet fail row" "${d}/results/stages.tsv" comet true 8 fail
assert_stage_absent "smoke comet fail: percolator absent" "${d}/results/stages.tsv" percolator
assert_file_not_exists "smoke comet fail: comet.idXML absent" "${d}/results/comet.idXML"
assert_file_not_exists "smoke comet fail: rescored.idXML absent" "${d}/results/rescored.idXML"

d="${WORK_ROOT}/smoke_missing_both"; setup_stubs "${d}"
run_isolated "${d}" "RESULTS_DIR=${d}/results" -- "${SMOKE_RUNNER}"
assert_eq "smoke missing both: exit code 2" "2" "${RUN_RC}"
assert_contains "smoke missing both: message" "OPENMS_BIN and ENGINES_DIR must be set" "${d}/stderr"

d="${WORK_ROOT}/smoke_missing_openms"; setup_stubs "${d}"
run_isolated "${d}" "ENGINES_DIR=${d}/engines_dir" "RESULTS_DIR=${d}/results" -- "${SMOKE_RUNNER}"
assert_eq "smoke missing OPENMS_BIN: exit code 2" "2" "${RUN_RC}"
assert_contains "smoke missing OPENMS_BIN: message" "OPENMS_BIN" "${d}/stderr"

d="${WORK_ROOT}/smoke_missing_engines"; setup_stubs "${d}"
run_isolated "${d}" "OPENMS_BIN=${d}/openms_bin" "RESULTS_DIR=${d}/results" -- "${SMOKE_RUNNER}"
assert_eq "smoke missing ENGINES_DIR: exit code 2" "2" "${RUN_RC}"
assert_contains "smoke missing ENGINES_DIR: message" "ENGINES_DIR" "${d}/stderr"

# --- 2. OpenSwath runner -----------------------------------------------------
echo; echo "== openswath runner contract tests =="

d="${WORK_ROOT}/openswath_pass"; run_openswath "${d}"
assert_eq "openswath pass: exit code 0" "0" "${RUN_RC}"
assert_lines "openswath pass: OpenSwathWorkflow executed" "${d}/calls.log" OpenSwathWorkflow
assert_file_exists "openswath pass: output.featureXML created" "${d}/results/output.featureXML"
assert_file_exists "openswath pass: output.json created" "${d}/results/output.json"
assert_file_exists "openswath pass: output.chrom.mzML created" "${d}/results/output.chrom.mzML"
assert_xml_well_formed "openswath pass: output.chrom.mzML valid" "${d}/results/output.chrom.mzML" indexedmzML
assert_stage_row "openswath pass: openswath_workflow pass row" "${d}/results/stages.tsv" openswath_workflow true 0 pass
assert_json_contract "openswath pass: openswath.json contract" "${d}/results/openswath.json" openswath_pass

d="${WORK_ROOT}/openswath_fail"; run_openswath "${d}" "STUB_FAIL_OPENSWATH_WORKFLOW=9"
assert_eq "openswath fail: exit code 1" "1" "${RUN_RC}"
assert_lines "openswath fail: OpenSwathWorkflow executed once" "${d}/calls.log" OpenSwathWorkflow
assert_stage_count "openswath fail: 1 stage row" "${d}/results/stages.tsv" 1
assert_stage_row "openswath fail: openswath_workflow fail row" "${d}/results/stages.tsv" openswath_workflow true 9 fail
assert_file_not_exists "openswath fail: output.featureXML absent" "${d}/results/output.featureXML"
assert_file_not_exists "openswath fail: output.json absent" "${d}/results/output.json"
assert_file_not_exists "openswath fail: output.chrom.mzML absent" "${d}/results/output.chrom.mzML"

d="${WORK_ROOT}/openswath_missing_env"; setup_stubs "${d}"
run_isolated "${d}" "RESULTS_DIR=${d}/results" -- "${OPENSWATH_RUNNER}"
assert_eq "openswath missing OPENMS_BIN: exit code 2" "2" "${RUN_RC}"
assert_contains "openswath missing OPENMS_BIN: message" "OPENMS_BIN must be set" "${d}/stderr"

# --- 3. ProSE runner ---------------------------------------------------------
echo; echo "== prose runner contract tests =="

d="${WORK_ROOT}/prose_pass"; run_prose "${d}" "PROSE_ENTRAPMENT_PREFIX=ENTRAPMENT_" "PROSE_THREADS=2"
assert_eq "prose pass: exit code 0" "0" "${RUN_RC}"
assert_lines "prose pass: baseline then peptdeep order" "${d}/calls.log" ProSE:baseline ProSE:peptdeep
assert_file_exists "prose pass: baseline.idXML created" "${d}/results/baseline.idXML"
assert_file_exists "prose pass: peptdeep.idXML created" "${d}/results/peptdeep.idXML"
assert_file_exists "prose pass: baseline_summary.yaml created" "${d}/results/baseline_summary.yaml"
assert_file_exists "prose pass: peptdeep_summary.yaml created" "${d}/results/peptdeep_summary.yaml"
assert_contains "prose pass: baseline summary content" "seconds_total" "${d}/results/baseline_summary.yaml"
assert_contains "prose pass: peptdeep summary content" "seconds_total" "${d}/results/peptdeep_summary.yaml"
assert_stage_row "prose pass: prose_baseline pass row" "${d}/results/stages.tsv" prose_baseline true 0 pass
assert_stage_row "prose pass: prose_peptdeep pass row" "${d}/results/stages.tsv" prose_peptdeep true 0 pass
assert_json_contract "prose pass: prose.json contract" "${d}/results/prose.json" prose_pass

d="${WORK_ROOT}/prose_baseline_fail"; run_prose "${d}" "STUB_FAIL_PROSE_BASELINE=5"
assert_eq "prose baseline fail: exit code 1" "1" "${RUN_RC}"
assert_lines "prose baseline fail: peptdeep arm not executed" "${d}/calls.log" ProSE:baseline
assert_stage_count "prose baseline fail: 1 stage row" "${d}/results/stages.tsv" 1
assert_stage_row "prose baseline fail: prose_baseline fail row" "${d}/results/stages.tsv" prose_baseline true 5 fail
assert_stage_absent "prose baseline fail: prose_peptdeep absent" "${d}/results/stages.tsv" prose_peptdeep
assert_file_not_exists "prose baseline fail: baseline.idXML absent" "${d}/results/baseline.idXML"
assert_file_not_exists "prose baseline fail: baseline_summary.yaml absent" "${d}/results/baseline_summary.yaml"
assert_file_not_exists "prose baseline fail: peptdeep.idXML absent" "${d}/results/peptdeep.idXML"
assert_file_not_exists "prose baseline fail: peptdeep_summary.yaml absent" "${d}/results/peptdeep_summary.yaml"

d="${WORK_ROOT}/prose_peptdeep_fail"; run_prose "${d}" "STUB_FAIL_PROSE_PEPTDEEP=6"
assert_eq "prose peptdeep fail: exit code 1" "1" "${RUN_RC}"
assert_lines "prose peptdeep fail: both arms attempted" "${d}/calls.log" ProSE:baseline ProSE:peptdeep
assert_stage_count "prose peptdeep fail: 2 stage rows" "${d}/results/stages.tsv" 2
assert_stage_row "prose peptdeep fail: prose_baseline pass row" "${d}/results/stages.tsv" prose_baseline true 0 pass
assert_stage_row "prose peptdeep fail: prose_peptdeep fail row" "${d}/results/stages.tsv" prose_peptdeep true 6 fail
assert_file_not_exists "prose peptdeep fail: peptdeep.idXML absent" "${d}/results/peptdeep.idXML"
assert_file_not_exists "prose peptdeep fail: peptdeep_summary.yaml absent" "${d}/results/peptdeep_summary.yaml"

for var in OPENMS_BIN PROSE_INPUT PROSE_FASTA PERCOLATOR_EXE; do
  d="${WORK_ROOT}/prose_missing_${var}"; setup_stubs "${d}"
  envs=("RESULTS_DIR=${d}/results")
  [[ "${var}" != "OPENMS_BIN" ]]     && envs+=("OPENMS_BIN=${d}/openms_bin")
  [[ "${var}" != "PROSE_INPUT" ]]    && envs+=("PROSE_INPUT=${d}/fixtures/prose_input.mzML")
  [[ "${var}" != "PROSE_FASTA" ]]    && envs+=("PROSE_FASTA=${d}/fixtures/prose_entrapment.fasta")
  [[ "${var}" != "PERCOLATOR_EXE" ]] && envs+=("PERCOLATOR_EXE=${d}/engines_dir/Percolator/percolator")
  run_isolated "${d}" "${envs[@]}" -- "${PROSE_RUNNER}"
  assert_eq "prose missing ${var}: exit code 2" "2" "${RUN_RC}"
  assert_contains "prose missing ${var}: message" "${var}" "${d}/stderr"
done

# --- 4. Forced no-/usr/bin/time fallback contract tests ----------------------
echo; echo "== no-/usr/bin/time fallback contract tests =="

no_time_dir="${WORK_ROOT}/no_time_runners"
make_no_time_runner "${SMOKE_RUNNER}" "${no_time_dir}/run_smoke_benchmark.sh"
make_no_time_runner "${OPENSWATH_RUNNER}" "${no_time_dir}/run_openswath_benchmark.sh"
make_no_time_runner "${PROSE_RUNNER}" "${no_time_dir}/run_prose_benchmark.sh"

d="${WORK_ROOT}/smoke_fallback_pass"
RUNNER_OVERRIDE="${no_time_dir}/run_smoke_benchmark.sh" run_smoke "${d}"
assert_eq "smoke fallback pass: exit code 0" "0" "${RUN_RC}"
assert_lines "smoke fallback pass: stage order" "${d}/calls.log" DecoyDatabase CometAdapter PercolatorAdapter
assert_fallback_stages "smoke fallback pass: stages.tsv metrics" "${d}/results/stages.tsv" 3
assert_json_contract "smoke fallback pass: smoke.json contract" "${d}/results/smoke.json" smoke_pass
assert_fallback_json "smoke fallback pass: zero cpu/rss in JSON" "${d}/results/smoke.json"

d="${WORK_ROOT}/smoke_fallback_skip"
RUNNER_OVERRIDE="${no_time_dir}/run_smoke_benchmark.sh" run_smoke "${d}" "STUB_FAIL_PERCOLATOR_ADAPTER=3"
assert_eq "smoke fallback skip: exit code 0" "0" "${RUN_RC}"
assert_stage_row "smoke fallback skip: percolator skipped row" "${d}/results/stages.tsv" percolator false 3 skipped
assert_fallback_stages "smoke fallback skip: stages.tsv metrics" "${d}/results/stages.tsv" 3
assert_json_contract "smoke fallback skip: smoke.json contract" "${d}/results/smoke.json" smoke_percolator_skip
assert_fallback_json "smoke fallback skip: zero cpu/rss in JSON" "${d}/results/smoke.json"

d="${WORK_ROOT}/smoke_fallback_fail"
RUNNER_OVERRIDE="${no_time_dir}/run_smoke_benchmark.sh" run_smoke "${d}" "STUB_FAIL_COMET_ADAPTER=8"
assert_eq "smoke fallback fail: exit code 1" "1" "${RUN_RC}"
assert_lines "smoke fallback fail: percolator not executed" "${d}/calls.log" DecoyDatabase CometAdapter
assert_stage_row "smoke fallback fail: decoy_database pass row" "${d}/results/stages.tsv" decoy_database true 0 pass
assert_stage_row "smoke fallback fail: comet fail row" "${d}/results/stages.tsv" comet true 8 fail
assert_fallback_stages "smoke fallback fail: stages.tsv metrics" "${d}/results/stages.tsv" 2
assert_file_not_exists "smoke fallback fail: comet.idXML absent" "${d}/results/comet.idXML"
assert_file_not_exists "smoke fallback fail: rescored.idXML absent" "${d}/results/rescored.idXML"

d="${WORK_ROOT}/openswath_fallback_pass"
RUNNER_OVERRIDE="${no_time_dir}/run_openswath_benchmark.sh" run_openswath "${d}"
assert_eq "openswath fallback pass: exit code 0" "0" "${RUN_RC}"
assert_fallback_stages "openswath fallback pass: stages.tsv metrics" "${d}/results/stages.tsv" 1
assert_json_contract "openswath fallback pass: openswath.json contract" "${d}/results/openswath.json" openswath_pass
assert_fallback_json "openswath fallback pass: zero cpu/rss in JSON" "${d}/results/openswath.json"

d="${WORK_ROOT}/prose_fallback_pass"
RUNNER_OVERRIDE="${no_time_dir}/run_prose_benchmark.sh" run_prose "${d}" "PROSE_ENTRAPMENT_PREFIX=ENTRAPMENT_" "PROSE_THREADS=2"
assert_eq "prose fallback pass: exit code 0" "0" "${RUN_RC}"
assert_fallback_stages "prose fallback pass: stages.tsv metrics" "${d}/results/stages.tsv" 2
assert_json_contract "prose fallback pass: prose.json contract" "${d}/results/prose.json" prose_pass
assert_fallback_json "prose fallback pass: zero cpu/rss in JSON" "${d}/results/prose.json"

echo; echo "== summary =="
echo "total:  $((passed + failed))"
echo "passed: ${passed}"
echo "failed: ${failed}"
[[ "${failed}" -eq 0 ]] || { echo "RESULT: FAIL" >&2; exit 1; }
echo "RESULT: PASS"
