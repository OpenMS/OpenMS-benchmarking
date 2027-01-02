#!/usr/bin/env bash
# Contract tests for the S. cellulosum FASTA check in
# benchmark/prepare_pxd028735_inputs.sh (OpenMS/OpenMS-benchmarking#47).
#
# The FASTA comes from the OpenMS checkout, so the script must compare it with
# SOCE_SHA256 before anything else happens: PROVENANCE.txt records that hash
# as the one the entrapment FASTA was built from.
#
# Offline: curl is replaced by a stub that records the call and fails, so no
# dataset is downloaded. A run that gets past the check stops at the stub.
# When a case sets FAKE_HYE_FASTA, the stub serves that file for the HYE FASTA
# request only, so the run gets one step further: to the first mzML download.
# shellcheck disable=SC2319 # $? is the result of the condition on purpose: check() needs it
set -euo pipefail
IFS=$'\n\t'

HERE="$(cd "$(dirname "$0")" && pwd)"
BENCH_DIR="$(cd "$HERE/.." && pwd)"
SCRIPT="$BENCH_DIR/benchmark/prepare_pxd028735_inputs.sh"
SOCE_REL="doc/pyopenms/src/data/18Protein_SoCe_Tr_detergents_trace.fasta"
# sha256sum_file: sha256sum, or shasum -a 256 where sha256sum is missing (#77).
# shellcheck source=../benchmark/portable_shell.sh
source "$BENCH_DIR/benchmark/portable_shell.sh"

if [[ ! -f "$SCRIPT" ]]; then
  echo "ERROR: cannot find $SCRIPT" >&2
  exit 2
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# curl stub: record that a download was attempted, then fail like a network
# error. Exception: with FAKE_HYE_FASTA set, the HYE FASTA request is answered
# with a copy of that file. The script calls `curl ... -o <out> <url>`.
mkdir -p "$TMP/bin"
cat > "$TMP/bin/curl" <<'SH'
#!/usr/bin/env bash
echo "$*" >> "${CURL_CALLS:?}"
out="" url=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    -o) out="$2"; shift 2 ;;
    *) url="$1"; shift ;;  # the URL is the last argument
  esac
done
if [[ -n "${FAKE_HYE_FASTA:-}" && "$url" == */ProteoBenchFASTA_MixedSpecies_HYE.fasta ]]; then
  cp "$FAKE_HYE_FASTA" "$out"
  exit 0
fi
exit 7
SH
chmod +x "$TMP/bin/curl"
export PATH="$TMP/bin:$PATH"

passed=0
failed=0

# make_case <name> <fasta-content|-> : an OpenMS root with the SoCe FASTA
# (or without it when content is "-"), plus empty out dir and curl log paths.
make_case() {
  local root="$TMP/$1"
  mkdir -p "$root/openms"
  if [[ "$2" != "-" ]]; then
    mkdir -p "$root/openms/$(dirname "$SOCE_REL")"
    printf '%s' "$2" > "$root/openms/$SOCE_REL"
  fi
  : > "$root/curl_calls"
}

# run_case <name> <script> : runs the script for case <name>, sets rc.
run_case() {
  local root="$TMP/$1"
  set +e
  CURL_CALLS="$root/curl_calls" bash "$2" "$root/openms" "$root/out" "A" \
    > "$root/stdout" 2> "$root/stderr"
  rc=$?
  set -e
}

check() { # check <name> <description> <condition-result 0|1>
  if [[ "$3" -eq 0 ]]; then
    passed=$((passed + 1))
    echo "OK:   $1: $2"
  else
    failed=$((failed + 1))
    echo "FAIL: $1: $2" >&2
    echo "  stderr: $(tr -s ' \n' ' ' < "$TMP/$1/stderr" | head -c 400)" >&2
  fi
}

echo "== prepare_pxd028735_inputs.sh SoCe sha256 contract tests =="
echo "script: $SCRIPT"
echo

FAKE='>sp|FAKE0001|FAKE_SORC5 Fake protein OS=Sorangium cellulosum (strain So ce56) GN=x PE=3 SV=1
MAASILPFEKPVAELIEKVRELRALAAADPR
'

# 1. A FASTA whose hash differs from the pinned one is rejected before any download.
make_case mismatch "$FAKE"
run_case mismatch "$SCRIPT"
check mismatch "exits 3" "$([[ $rc -eq 3 ]]; echo $?)"
check mismatch "reports the sha256 mismatch" "$(grep -q 'sha256 mismatch' "$TMP/mismatch/stderr"; echo $?)"
check mismatch "prints the actual hash" "$(grep -q "actual   $(sha256sum_file "$TMP/mismatch/openms/$SOCE_REL" | cut -d' ' -f1)" "$TMP/mismatch/stderr"; echo $?)"
check mismatch "downloads nothing" "$([[ ! -s "$TMP/mismatch/curl_calls" ]]; echo $?)"
check mismatch "creates no output directory" "$([[ ! -e "$TMP/mismatch/out" ]]; echo $?)"

# 2. A missing FASTA keeps its existing error (exit 2).
make_case missing -
run_case missing "$SCRIPT"
check missing "exits 2" "$([[ $rc -eq 2 ]]; echo $?)"
check missing "reports the missing FASTA" "$(grep -q 'missing S. cellulosum FASTA' "$TMP/missing/stderr"; echo $?)"

# 3. A FASTA that matches the pinned hash passes the check and reaches the
# first download. The real FASTA is not available offline, so this case runs
# a copy of the script whose pinned hash is the fake FASTA's.
make_case match "$FAKE"
FAKE_SHA="$(sha256sum_file "$TMP/match/openms/$SOCE_REL" | cut -d' ' -f1)"
# The copy lives outside benchmark/, so HERE is pointed back at it as well.
# Both edits go through one sed writing to a new file (no `sed -i`, whose
# syntax differs between GNU and BSD/macOS sed).
sed -E \
  -e "s/^SOCE_SHA256=\"[0-9a-f]{64}\"$/SOCE_SHA256=\"$FAKE_SHA\"/" \
  -e "s#^HERE=.*#HERE=\"$BENCH_DIR/benchmark\"#" \
  "$SCRIPT" > "$TMP/prepare_matching.sh"
if ! grep -q "^SOCE_SHA256=\"$FAKE_SHA\"$" "$TMP/prepare_matching.sh" \
   || ! grep -qF "HERE=\"$BENCH_DIR/benchmark\"" "$TMP/prepare_matching.sh"; then
  echo "ERROR: could not repin SOCE_SHA256 / HERE in the script copy" >&2
  exit 2
fi
run_case match "$TMP/prepare_matching.sh"
check match "passes the check" "$(! grep -q 'sha256 mismatch' "$TMP/match/stderr"; echo $?)"
check match "goes on to the first download" "$([[ -s "$TMP/match/curl_calls" ]]; echo $?)"

# 4. With the HYE FASTA served, the script goes on to the run downloads, which
# look up each run's pinned hash and size (#77: this lookup must work in
# macOS's Bash 3.2, which has no associative arrays). The copy pins the
# SoCe hash as in case 3, and the HYE hash and size to the fake HYE file's.
make_case hye "$FAKE"
printf '>sp|FAKEHYE1|FAKE_HUMAN Fake protein OS=Homo sapiens\nMKWVTFISLLFLFSSAYS\n' > "$TMP/hye/fake_hye.fasta"
HYE_FAKE_SHA="$(sha256sum_file "$TMP/hye/fake_hye.fasta" | cut -d' ' -f1)"
HYE_FAKE_SIZE="$(file_size "$TMP/hye/fake_hye.fasta")"
sed -E \
  -e "s/^SOCE_SHA256=\"[0-9a-f]{64}\"$/SOCE_SHA256=\"$FAKE_SHA\"/" \
  -e "s/^HYE_SHA256=\"[0-9a-f]{64}\"$/HYE_SHA256=\"$HYE_FAKE_SHA\"/" \
  -e "s/^HYE_SIZE=[0-9]+$/HYE_SIZE=$HYE_FAKE_SIZE/" \
  -e "s#^HERE=.*#HERE=\"$BENCH_DIR/benchmark\"#" \
  "$SCRIPT" > "$TMP/prepare_hye.sh"
if ! grep -q "^SOCE_SHA256=\"$FAKE_SHA\"$" "$TMP/prepare_hye.sh" \
   || ! grep -q "^HYE_SHA256=\"$HYE_FAKE_SHA\"$" "$TMP/prepare_hye.sh" \
   || ! grep -q "^HYE_SIZE=$HYE_FAKE_SIZE$" "$TMP/prepare_hye.sh" \
   || ! grep -qF "HERE=\"$BENCH_DIR/benchmark\"" "$TMP/prepare_hye.sh"; then
  echo "ERROR: could not repin SOCE_SHA256 / HYE_SHA256 / HYE_SIZE / HERE in the script copy" >&2
  exit 2
fi
FAKE_HYE_FASTA="$TMP/hye/fake_hye.fasta" run_case hye "$TMP/prepare_hye.sh"
check hye "saves the HYE FASTA" "$(cmp -s "$TMP/hye/fake_hye.fasta" "$TMP/hye/out/ProteoBenchFASTA_MixedSpecies_HYE.fasta"; echo $?)"
check hye "then requests run A" "$(grep -q 'LFQ_Orbitrap_DDA_Condition_A_Sample_Alpha_01.mzML.gz' "$TMP/hye/curl_calls"; echo $?)"
check hye "prints run A's pinned size" "$(grep -qF '[download] LFQ_Orbitrap_DDA_Condition_A_Sample_Alpha_01.mzML.gz (478111386 bytes)' "$TMP/hye/stdout"; echo $?)"

total=$((passed + failed))
echo
echo "== summary =="
echo "total:  $total"
echo "passed: $passed"
echo "failed: $failed"
if [[ "$failed" -gt 0 ]]; then
  echo "RESULT: FAIL" >&2
  exit 1
fi
echo "RESULT: PASS"
