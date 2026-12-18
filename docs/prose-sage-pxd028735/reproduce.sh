#!/usr/bin/env bash
# Verify that this report is exactly what the frozen outputs produce.
# Read-only with respect to results/, logs/, inputs and executables.
#
# Usage:
#   reproduce.sh [RUN ROOT] [options]
#
#   --root DIR         frozen run root (default: ~/prose-sage-pxd028735)
#   --bundle           verify against the checked-in reviewer bundle
#                      (<this directory>/bundle) instead of a run root
#   --prose-bin PATH   ProSE executable to verify (default: $PROSE_BIN, else the
#                      audit-machine path recorded here)
#   --sage-bin PATH    Sage executable to verify (default: $SAGE_BIN, else the
#                      audit-machine path recorded here)
#   --skip-binaries    do not check the engine executables (bundle mode skips
#                      them only if none is configured; binaries are not
#                      redistributed)
#
# The binary hash check never trusts a path from the repository: it hashes the
# executable you configure and compares the digest with binaries.sha256. The
# recorded path is only a default for the audit machine.
set -uo pipefail

REP="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT=""
BUNDLE=""
if [ -n "${PROSE_BIN:-}" ] || [ -n "${SAGE_BIN:-}" ]; then
  EXPLICIT_BINS=1
else
  EXPLICIT_BINS=0
fi
PROSE_BIN="${PROSE_BIN:-/home/nej1gotnochill/openms-pr9975/build/bin/ProSE}"
SAGE_BIN="${SAGE_BIN:-/home/nej1gotnochill/sage-pxd/bin/sage-v0.15.0-beta.2-x86_64-unknown-linux-gnu/sage}"
CHECK_BINS=""
rc=0

usage() { sed -n '4,18p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --root)      ROOT="${2:?--root needs a directory}"; shift 2 ;;
    --bundle)    BUNDLE="$REP/bundle"; shift ;;
    --prose-bin) PROSE_BIN="${2:?--prose-bin needs a path}"; EXPLICIT_BINS=1; shift 2 ;;
    --sage-bin)  SAGE_BIN="${2:?--sage-bin needs a path}"; EXPLICIT_BINS=1; shift 2 ;;
    --skip-binaries) CHECK_BINS=0; shift ;;
    -h|--help)   usage; exit 0 ;;
    --*)         echo "unknown option: $1" >&2; usage; exit 2 ;;
    *)           if [ -z "$ROOT" ]; then ROOT="$1"; shift; else
                   echo "unexpected argument: $1" >&2; usage; exit 2; fi ;;
  esac
done

if [ -n "$BUNDLE" ]; then
  if [ -n "$ROOT" ]; then echo "--bundle and --root are alternatives" >&2; exit 2; fi
  ROOT="$BUNDLE"
fi
[ -n "$ROOT" ] || ROOT="$HOME/prose-sage-pxd028735"
if [ ! -d "$ROOT" ]; then
  echo "ERROR: run root '$ROOT' does not exist." >&2
  echo "       Pass the directory that holds results/, logs/ and data/, or use --bundle." >&2
  exit 2
fi
ROOT="$(cd "$ROOT" && pwd)"

if [ -z "$CHECK_BINS" ]; then
  if [ -n "$BUNDLE" ] && [ "$EXPLICIT_BINS" -eq 0 ]; then CHECK_BINS=0; else CHECK_BINS=1; fi
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "== 1/4 frozen artifacts"
if [ -f "$ROOT/MANIFEST.json" ] && [ -f "$ROOT/SHA256SUMS" ]; then
  echo "   bundle mode: sha256sum -c bundle/SHA256SUMS"
  if ( cd "$ROOT" && sha256sum -c SHA256SUMS ); then
    echo "bundle hashes: OK"
  else
    echo "bundle hashes: MISMATCH"
    rc=1
  fi
else
  echo "   run-root mode: sha256sum -c hashes.sha256 (11 inputs)"
  if ( cd "$ROOT" && sha256sum -c "$REP/hashes.sha256" ); then
    echo "hashes: OK"
  else
    echo "hashes: MISMATCH"
    rc=1
  fi
fi

check_bin() {
  label="$1"; path="$2"
  lower="$(echo "$label" | tr 'A-Z' 'a-z')"
  if [ ! -e "$path" ]; then
    echo "ERROR: $label binary not found: '$path'" >&2
    echo "       Pass --$lower-bin PATH (or set $(echo "$label" | tr 'a-z' 'A-Z')_BIN)." >&2
    rc=1
    return
  fi
  if [ ! -f "$path" ] || [ ! -x "$path" ]; then
    echo "ERROR: $label binary is not an executable file: '$path'" >&2
    echo "       Fix the path or its mode (chmod +x), then rerun." >&2
    rc=1
    return
  fi
  got="$(sha256sum "$path" | cut -d' ' -f1)"
  want="$(awk -v k="$label" '$2 == k { print $1 }' "$REP/binaries.sha256")"
  version="$("$path" --version 2>/dev/null | head -1 | tr -s ' ')"
  [ -n "$version" ] || version="(no --version output)"
  if [ -z "$want" ]; then
    echo "ERROR: no expected digest for $label in binaries.sha256" >&2
    rc=1
    return
  fi
  if [ "$got" = "$want" ]; then
    echo "  $label: $path"
    echo "    sha256 $got (matches binaries.sha256)"
    echo "    version: $version"
  else
    echo "  $label: $path"
    echo "    sha256 $got"
    echo "    MISMATCH: expected $want (binaries.sha256)"
    rc=1
  fi
}

echo
if [ "$CHECK_BINS" -eq 1 ]; then
  echo "== 2/4 engine executables (hash + version)"
  check_bin ProSE "$PROSE_BIN"
  check_bin Sage "$SAGE_BIN"
else
  echo "== 2/4 engine executables skipped (bundle mode default or --skip-binaries)"
  echo "   binary digests are published in binaries.sha256"
fi

echo
echo "== 3/4 regenerate the results tables from the frozen outputs"
if python3 "$REP/emit_tables.py" "$ROOT" "$TMP/tables.md"; then
  :
else
  echo "emit_tables.py: FAILED (consistency check or parse error)"
  rc=1
fi
if diff -u "$REP/tables.md" "$TMP/tables.md"; then
  echo "tables: identical to the ones in the report"
else
  echo "tables: DIFFER"
  rc=1
fi

echo
echo "== 4/4 rebuild the report and re-run the independent entrapment mapping"
python3 "$REP/build_report.py" "$REP/EXPERIMENT_REPORT.template.md" \
  "$TMP/tables.md" "$TMP/report.md" || rc=1
if diff -u "$REP/EXPERIMENT_REPORT.md" "$TMP/report.md"; then
  echo "report: identical"
else
  echo "report: DIFFERS"
  rc=1
fi
if python3 "$REP/verify_entrapment.py" "$ROOT"; then
  :
else
  echo "verify_entrapment.py: FAILED"
  rc=1
fi

echo
if [ "$rc" -eq 0 ]; then
  echo "REPRODUCED: hashes, tables and report all match the frozen outputs."
else
  echo "NOT REPRODUCED: see the messages above."
fi
exit "$rc"
