#!/usr/bin/env bash
# Contract tests for the pinned input hashes in
# benchmark/prepare_prose_inputs.sh.
#
# The BSA{1,2,3}.mzML and P02769.fasta inputs come from the OpenMS checkout,
# so the script must compare each with its pinned sha256 before FileMerger
# runs; otherwise the benchmark could silently run on different bytes than the
# stored results were produced from.
#
# Offline: FileMerger is replaced by a stub that records the call and fails,
# so nothing is merged. A run that gets past the check stops at that stub.
# shellcheck disable=SC2319 # $? is the result of the condition on purpose: check() needs it
set -euo pipefail
IFS=$'\n\t'

HERE="$(cd "$(dirname "$0")" && pwd)"
BENCH_DIR="$(cd "$HERE/.." && pwd)"
SCRIPT="$BENCH_DIR/benchmark/prepare_prose_inputs.sh"

P02769_REL="doc/pyopenms/src/data/P02769.fasta"
BSA_REL="share/OpenMS/examples/BSA"
ECOLI_REL="share/OpenMS/examples/TOPPAS/data/Identification/target_decoy_Ecoli_K12_TaxID_83333.proteomes.fasta"

# sha256sum_file: sha256sum, or shasum -a 256 where sha256sum is missing (#77).
# shellcheck source=../benchmark/portable_shell.sh
source "$BENCH_DIR/benchmark/portable_shell.sh"

if [[ ! -f "$SCRIPT" ]]; then
  echo "ERROR: cannot find $SCRIPT" >&2
  exit 2
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# FileMerger stub: record that a merge was attempted, then fail.
mkdir -p "$TMP/bin"
cat > "$TMP/bin/FileMerger" <<'SH'
#!/usr/bin/env bash
echo "$*" >> "${MERGER_CALLS:?}"
exit 9
SH
chmod +x "$TMP/bin/FileMerger"

passed=0
failed=0

# make_case <name> : an OpenMS root holding fake versions of all inputs, plus
# an empty FileMerger call log.
make_case() {
  local root="$TMP/$1/openms"
  mkdir -p "$root/$(dirname "$P02769_REL")" "$root/$BSA_REL" "$root/$(dirname "$ECOLI_REL")"
  printf '>sp|P02769|ALBU_BOVIN fake\nMKWVTFISLLLLFSSAYS\n' > "$root/$P02769_REL"
  printf 'fake BSA1\n' > "$root/$BSA_REL/BSA1.mzML"
  printf 'fake BSA2\n' > "$root/$BSA_REL/BSA2.mzML"
  printf 'fake BSA3\n' > "$root/$BSA_REL/BSA3.mzML"
  printf '>sp|FAKE|FAKE_ECOLI fake\nMKKK\n' > "$root/$ECOLI_REL"
  : > "$TMP/$1/merger_calls"
}

# run_case <name> <script> : runs the script for case <name>, sets rc.
run_case() {
  local dir="$TMP/$1"
  set +e
  MERGER_CALLS="$dir/merger_calls" bash "$2" "$dir/openms" "$TMP/bin" "$dir/out" \
    > "$dir/stdout" 2> "$dir/stderr"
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

sha_of() { sha256sum_file "$1" | cut -d' ' -f1; }

# Cases 5 and 7 run the script with a PATH holding only a few tools. That does
# not work under MSYS/Git Bash on Windows (dirname cannot load its DLLs from
# such a PATH), so they are skipped there.
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) RESTRICTED_PATH_OK=0 ;;
  *) RESTRICTED_PATH_OK=1 ;;
esac

echo "== prepare_prose_inputs.sh pinned-sha256 contract tests =="
echo "script: $SCRIPT"
echo

# 1. Inputs whose hashes differ from the pinned ones are rejected, and every
# mismatch is reported, before FileMerger runs or any output is created.
make_case mismatch
run_case mismatch "$SCRIPT"
check mismatch "exits 3" "$([[ $rc -eq 3 ]]; echo $?)"
check mismatch "reports the sha256 mismatch" "$(grep -q 'sha256 mismatch' "$TMP/mismatch/stderr"; echo $?)"
check mismatch "reports all four inputs" "$([[ $(grep -c 'sha256 mismatch' "$TMP/mismatch/stderr") -eq 4 ]]; echo $?)"
check mismatch "prints the actual hash" "$(grep -q "actual   $(sha_of "$TMP/mismatch/openms/$BSA_REL/BSA1.mzML")" "$TMP/mismatch/stderr"; echo $?)"
check mismatch "prints an expected hash" "$(grep -qE 'expected [0-9a-f]{64}' "$TMP/mismatch/stderr"; echo $?)"
check mismatch "does not run FileMerger" "$([[ ! -s "$TMP/mismatch/merger_calls" ]]; echo $?)"
check mismatch "creates no output directory" "$([[ ! -e "$TMP/mismatch/out" ]]; echo $?)"

# 2. A missing input keeps its existing error (exit 2).
make_case missing
rm "$TMP/missing/openms/$BSA_REL/BSA2.mzML"
run_case missing "$SCRIPT"
check missing "exits 2" "$([[ $rc -eq 2 ]]; echo $?)"
check missing "reports the missing input" "$(grep -q 'missing expected inputs' "$TMP/missing/stderr"; echo $?)"

# Cases 3 and 4 need inputs that match the pinned hashes. The real inputs are
# not available offline, so they run a copy of the script whose four pinned
# hashes are those of the fake inputs. The copy lives outside benchmark/, so
# HERE is pointed back at it. All edits go through one sed writing to a new
# file (no `sed -i`, whose syntax differs between GNU and BSD/macOS sed).
repin_copy() { # repin_copy <case-name> <out-script>
  local root="$TMP/$1/openms"
  sed -E \
    -e "s/^P02769_SHA256=\"[0-9a-f]{64}\"$/P02769_SHA256=\"$(sha_of "$root/$P02769_REL")\"/" \
    -e "s/^BSA1_SHA256=\"[0-9a-f]{64}\"$/BSA1_SHA256=\"$(sha_of "$root/$BSA_REL/BSA1.mzML")\"/" \
    -e "s/^BSA2_SHA256=\"[0-9a-f]{64}\"$/BSA2_SHA256=\"$(sha_of "$root/$BSA_REL/BSA2.mzML")\"/" \
    -e "s/^BSA3_SHA256=\"[0-9a-f]{64}\"$/BSA3_SHA256=\"$(sha_of "$root/$BSA_REL/BSA3.mzML")\"/" \
    -e "s#^HERE=.*#HERE=\"$BENCH_DIR/benchmark\"#" \
    "$SCRIPT" > "$2"
  if [[ $(grep -cE '^(P02769|BSA[123])_SHA256="[0-9a-f]{64}"$' "$2") -ne 4 ]] \
     || ! grep -qF "HERE=\"$BENCH_DIR/benchmark\"" "$2"; then
    echo "ERROR: could not repin the four hashes / HERE in the script copy" >&2
    exit 2
  fi
}

# 3. Inputs that match the pinned hashes pass the check and reach FileMerger.
make_case match
repin_copy match "$TMP/prepare_matching.sh"
# the FASTA generator is not under test here and rejects the fake FASTAs
# after the check, so a stub stands in for it
mkdir -p "$TMP/match/pybin"
printf '#!/usr/bin/env bash\nexit 0\n' > "$TMP/match/pybin/python3"
chmod +x "$TMP/match/pybin/python3"
set +e
PATH="$TMP/match/pybin:$PATH" MERGER_CALLS="$TMP/match/merger_calls" \
  bash "$TMP/prepare_matching.sh" "$TMP/match/openms" "$TMP/bin" "$TMP/match/out" \
  > "$TMP/match/stdout" 2> "$TMP/match/stderr"
rc=$?
set -e
check match "passes the check" "$(! grep -q 'sha256 mismatch' "$TMP/match/stderr"; echo $?)"
check match "goes on to FileMerger" "$([[ -s "$TMP/match/merger_calls" ]]; echo $?)"

# 4. One changed input is enough: only that file is reported.
make_case single
repin_copy single "$TMP/prepare_single.sh"
printf 'tampered\n' >> "$TMP/single/openms/$BSA_REL/BSA2.mzML"
run_case single "$TMP/prepare_single.sh"
check single "exits 3" "$([[ $rc -eq 3 ]]; echo $?)"
check single "reports exactly one mismatch" "$([[ $(grep -c 'sha256 mismatch' "$TMP/single/stderr") -eq 1 ]]; echo $?)"
check single "names the changed file" "$(grep -q 'sha256 mismatch: .*BSA2.mzML' "$TMP/single/stderr"; echo $?)"
check single "does not run FileMerger" "$([[ ! -s "$TMP/single/merger_calls" ]]; echo $?)"

# 5. Neither sha256sum nor shasum: a clear dependency error (exit 2), not four
# "mismatches". PATH holds only dirname, the one tool the script needs before
# the check, and bash is started by absolute path.
if [[ $RESTRICTED_PATH_OK -eq 1 ]]; then
  make_case nosha
  mkdir -p "$TMP/nosha/emptybin"
  ln -s "$(command -v dirname)" "$TMP/nosha/emptybin/dirname"
  set +e
  PATH="$TMP/nosha/emptybin" MERGER_CALLS="$TMP/nosha/merger_calls" \
    "$BASH" "$SCRIPT" "$TMP/nosha/openms" "$TMP/bin" "$TMP/nosha/out" \
    > "$TMP/nosha/stdout" 2> "$TMP/nosha/stderr"
  rc=$?
  set -e
  check nosha "exits 2" "$([[ $rc -eq 2 ]]; echo $?)"
  check nosha "reports the missing tool" "$(grep -q 'neither sha256sum nor shasum found' "$TMP/nosha/stderr"; echo $?)"
  check nosha "does not report a mismatch" "$(! grep -q 'sha256 mismatch' "$TMP/nosha/stderr"; echo $?)"
  check nosha "does not run FileMerger" "$([[ ! -s "$TMP/nosha/merger_calls" ]]; echo $?)"
  check nosha "creates no output directory" "$([[ ! -e "$TMP/nosha/out" ]]; echo $?)"
else
  echo "SKIP: nosha (restricted PATH does not work under MSYS/Git Bash)"
fi

# 6. sha256sum exists but fails: also exit 2 with its own message, not a
# mismatch.
make_case hashfail
mkdir -p "$TMP/hashfail/bin"
printf '#!/usr/bin/env bash\nexit 1\n' > "$TMP/hashfail/bin/sha256sum"
chmod +x "$TMP/hashfail/bin/sha256sum"
set +e
PATH="$TMP/hashfail/bin:$PATH" MERGER_CALLS="$TMP/hashfail/merger_calls" \
  bash "$SCRIPT" "$TMP/hashfail/openms" "$TMP/bin" "$TMP/hashfail/out" \
  > "$TMP/hashfail/stdout" 2> "$TMP/hashfail/stderr"
rc=$?
set -e
check hashfail "exits 2" "$([[ $rc -eq 2 ]]; echo $?)"
check hashfail "reports the hashing failure" "$(grep -q 'could not compute sha256' "$TMP/hashfail/stderr"; echo $?)"
check hashfail "does not report a mismatch" "$(! grep -q 'sha256 mismatch' "$TMP/hashfail/stderr"; echo $?)"
check hashfail "does not run FileMerger" "$([[ ! -s "$TMP/hashfail/merger_calls" ]]; echo $?)"
check hashfail "creates no output directory" "$([[ ! -e "$TMP/hashfail/out" ]]; echo $?)"

# 7. macOS-style PATH: no sha256sum, only shasum. The check must go through
# the shasum fallback (a stub that hashes with the real tool), so the inputs
# are still compared and the mismatch is reported with the real hashes.
# PATH holds only dirname, cut and the stub; the stub's shebang is absolute.
if [[ $RESTRICTED_PATH_OK -eq 1 ]]; then
  make_case shasum
  mkdir -p "$TMP/shasum/macbin"
  ln -s "$(command -v dirname)" "$TMP/shasum/macbin/dirname"
  ln -s "$(command -v cut)" "$TMP/shasum/macbin/cut"
  REAL_SHA256SUM="$(command -v sha256sum || true)"
  if [[ -n "$REAL_SHA256SUM" ]]; then
    printf '#!%s\n[[ "$1 $2" == "-a 256" ]] || exit 64\nshift 2\nexec "%s" "$@"\n' \
      "$BASH" "$REAL_SHA256SUM" > "$TMP/shasum/macbin/shasum"
    chmod +x "$TMP/shasum/macbin/shasum"
    set +e
    PATH="$TMP/shasum/macbin" MERGER_CALLS="$TMP/shasum/merger_calls" \
      "$BASH" "$SCRIPT" "$TMP/shasum/openms" "$TMP/bin" "$TMP/shasum/out" \
      > "$TMP/shasum/stdout" 2> "$TMP/shasum/stderr"
    rc=$?
    set -e
    check shasum "exits 3 (mismatch found via shasum)" "$([[ $rc -eq 3 ]]; echo $?)"
    check shasum "reports all four inputs" "$([[ $(grep -c 'sha256 mismatch' "$TMP/shasum/stderr") -eq 4 ]]; echo $?)"
    check shasum "prints the real actual hash" "$(grep -q "actual   $(sha_of "$TMP/shasum/openms/$BSA_REL/BSA1.mzML")" "$TMP/shasum/stderr"; echo $?)"
    check shasum "does not run FileMerger" "$([[ ! -s "$TMP/shasum/merger_calls" ]]; echo $?)"
  else
    echo "SKIP: shasum (no sha256sum on this machine to build the shasum stub from)"
  fi
else
  echo "SKIP: shasum (restricted PATH does not work under MSYS/Git Bash)"
fi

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
