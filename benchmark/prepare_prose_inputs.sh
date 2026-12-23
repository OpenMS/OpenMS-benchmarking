#!/usr/bin/env bash
# prepare_prose_inputs.sh - generate the temporary ProSE entrapment inputs.
#
# Creates (deterministically; nothing is vendored or committed):
#   <out>/entrapment_target.fasta  P02769 target + ENTRAPMENT_-prefixed real
#                                  E. coli K-12 target proteins, via
#                                  make_entrapment_fasta.py (decoys are NOT
#                                  copied - ProSE generates its own via
#                                  -Search:decoys auto)
#   <out>/bsa_merged.mzML          BSA1+BSA2+BSA3.mzML merged with FileMerger
#   <out>/PROVENANCE.txt           source paths + sha256 of inputs/outputs
#
# Usage: prepare_prose_inputs.sh <openms-checkout> <build-bin-dir> [out-dir]
#   <openms-checkout>  source tree at the pinned commit; expected inputs:
#                      doc/pyopenms/src/data/P02769.fasta,
#                      share/OpenMS/examples/BSA/BSA{1,2,3}.mzML,
#                      share/OpenMS/examples/TOPPAS/data/Identification/
#                      target_decoy_Ecoli_K12_TaxID_83333.proteomes.fasta
#   <build-bin-dir>    build/bin containing FileMerger
#   [out-dir]          default: benchmark/generated/prose (git-ignored)
#
# Re-running reproduces the same bytes: the FASTA generator is
# order-deterministic and FileMerger concatenates in argument order.
set -euo pipefail

OPENMS_ROOT="${1:?usage: prepare_prose_inputs.sh <openms-checkout> <build-bin-dir> [out-dir]}"
BUILD_BIN="${2:?missing build-bin-dir argument}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# sha256sum_file: portable across Linux and macOS (#77).
# shellcheck source=portable_shell.sh
source "${HERE}/portable_shell.sh"
OUT_DIR="${3:-${HERE}/generated/prose}"

# Pinned sha256 of the four inputs, taken from OpenMS/OpenMS at
# e4b9609c95cac0c64b7d991d0c047d5fac2c7a27 (the ProSE workflow default). They
# are checked before FileMerger runs. Update them only when the OpenMS
# checkout is moved on purpose, and say so in the commit message.
P02769="${OPENMS_ROOT}/doc/pyopenms/src/data/P02769.fasta"
P02769_SHA256="a42fcd8e4290c9e2be37db7cd97ff45180c1643412834830a6216e65eb5a0db3"
BSA1="${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA1.mzML"
BSA1_SHA256="dc9ed61d595328d4ef2f1de47d21f41b83e2eae7c9145e1d9b88e910c8cec2f7"
BSA2="${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA2.mzML"
BSA2_SHA256="b1a24b44fa71c0918c0078786b9618e84696334079dd9976fd927fff57c3156f"
BSA3="${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA3.mzML"
BSA3_SHA256="b70c24e0130cdf46620715a4fcebd5fc5f23ff68d2943127edecebdc22b6e58c"
ECOLI="${OPENMS_ROOT}/share/OpenMS/examples/TOPPAS/data/Identification/target_decoy_Ecoli_K12_TaxID_83333.proteomes.fasta"
FILEMERGER="${BUILD_BIN}/FileMerger"

command -v sha256sum >/dev/null 2>&1 || command -v shasum >/dev/null 2>&1 \
  || { echo "ERROR: neither sha256sum nor shasum found" >&2; exit 2; }

missing=()
for f in "${P02769}" "${ECOLI}" "${FILEMERGER}" \
         "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA1.mzML" \
         "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA2.mzML" \
         "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA3.mzML"; do
  [[ -e "${f}" ]] || missing+=("${f}")
done
if [[ ${#missing[@]} -gt 0 ]]; then
  echo "ERROR: missing expected inputs:" >&2
  printf '  %s\n' "${missing[@]}" >&2
  exit 2
fi

# Verify the pinned inputs before anything is generated or merged: a changed
# input would otherwise silently benchmark different bytes than the stored
# results were produced from. All four are checked so one run reports every
# mismatch.
verify_sha256() { # verify_sha256 <path> <expected-sha256>
  local actual
  # A hashing failure is not a mismatch: stop with its own message (exit 2).
  # (This runs in an `||` list, where `set -e` is off, so check explicitly.)
  actual=$(sha256sum_file "$1" | cut -d' ' -f1) && [[ -n "${actual}" ]] || {
    echo "ERROR: could not compute sha256 of $1" >&2
    exit 2
  }
  [[ "${actual}" == "$2" ]] || {
    echo "ERROR: sha256 mismatch: $1" >&2
    echo "       expected $2" >&2
    echo "       actual   ${actual}" >&2
    return 1
  }
}
bad=0
verify_sha256 "${P02769}" "${P02769_SHA256}" || bad=1
verify_sha256 "${BSA1}" "${BSA1_SHA256}" || bad=1
verify_sha256 "${BSA2}" "${BSA2_SHA256}" || bad=1
verify_sha256 "${BSA3}" "${BSA3_SHA256}" || bad=1
if [[ "${bad}" -ne 0 ]]; then
  echo "       (inputs must come from the OpenMS checkout pinned in this script)" >&2
  exit 3
fi

mkdir -p "${OUT_DIR}"
rm -f "${OUT_DIR}/bsa_merged.mzML"

# (--force is safe here: OUT_DIR is owned by this script and fully regenerated)
python3 "${HERE}/make_entrapment_fasta.py" \
  --target "${P02769}" --ecoli "${ECOLI}" \
  --out "${OUT_DIR}/entrapment_target.fasta" --force

TMP_MZML="${OUT_DIR}/.bsa_merged.tmp.mzML"
rm -f "${TMP_MZML}"
"${FILEMERGER}" \
  -in "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA1.mzML" \
      "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA2.mzML" \
      "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA3.mzML" \
  -out "${TMP_MZML}"
mv "${TMP_MZML}" "${OUT_DIR}/bsa_merged.mzML"

{
  echo "# generated by benchmark/prepare_prose_inputs.sh (temporary, not vendored)"
  echo "openms_root=${OPENMS_ROOT}"
  for f in "${P02769}" "${ECOLI}" \
           "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA1.mzML" \
           "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA2.mzML" \
           "${OPENMS_ROOT}/share/OpenMS/examples/BSA/BSA3.mzML"; do
    sha256sum_file "${f}"
  done
  sha256sum_file "${OUT_DIR}/entrapment_target.fasta" "${OUT_DIR}/bsa_merged.mzML"
} > "${OUT_DIR}/PROVENANCE.txt"

echo "generated inputs in ${OUT_DIR}:"
ls -la "${OUT_DIR}"
