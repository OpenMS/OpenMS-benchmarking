# shellcheck shell=bash
# Portable replacements for GNU-only shell commands (OpenMS/OpenMS-benchmarking#77).
# Meant to be sourced, not run:
#   source "${HERE}/portable_shell.sh"
#
# GNU coreutils (Linux) and BSD userland (macOS) disagree on two things the
# benchmark scripts need: macOS has no `stat -c` (BSD stat uses -f), and older
# macOS releases ship `shasum` but no `sha256sum`.

# sha256sum_file <file>... : prints "<hash>  <file>" per file, the same output
# as `sha256sum`. Uses sha256sum when present, otherwise `shasum -a 256`
# (Perl, bundled with macOS), whose output format is identical. The choice is
# made on each call, so it follows the PATH in effect at that moment.
sha256sum_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$@"
  else
    shasum -a 256 "$@"
  fi
}

# file_size <file> : prints the file's size in bytes. Replaces GNU-only
# `stat -c%s`. `wc -c` reads the size on both platforms, but macOS left-pads
# its output with spaces, so they are stripped to keep string comparisons
# against pinned sizes exact.
file_size() {
  wc -c < "$1" | tr -d ' '
}
