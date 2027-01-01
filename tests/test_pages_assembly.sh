#!/usr/bin/env bash
# Executes benchmark/assemble_results.py, the shared local and CI assembly
# command, proving the report input contract:
#   * both run families are the UNION of main's historical tree
#     (benchmark/results/<family>) and the data branch's generated runs
#   * a run held by only one source is still published (disjoint history)
#   * a duplicated relative path is kept once when byte-identical
#   * a conflicting duplicate fails the build instead of silently winning
#   * main's tools/ reference JSONs are retained
#   * missing data, empty generated history, or missing tools fail clearly
#   * the assembled tree is exactly what the renderer expects (no duplicates)
#
# LOCAL ONLY: no network, no GH_TOKEN.
set -euo pipefail
IFS=$'\n\t'

HERE="$(cd "$(dirname "$0")" && pwd)"
BENCH_DIR="$(cd "$HERE/.." && pwd)"
PAGES="$BENCH_DIR/.github/workflows/pages.yml"
ASSEMBLER="$BENCH_DIR/benchmark/assemble_results.py"
README="$BENCH_DIR/README.md"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

PYTHON="${PYTHON:-}"
if [[ -z "$PYTHON" ]]; then
  for cand in python3 python py; do
    cpath="$(command -v "$cand" 2>/dev/null || true)"
    [[ -n "$cpath" ]] || continue
    if "$cpath" -c 'import yaml' >/dev/null 2>&1; then PYTHON="$cpath"; break; fi
  done
fi
[[ -n "$PYTHON" ]] || {
  echo "ERROR: no working python with PyYAML found (tried python3, python, py; set PYTHON=...)" >&2
  exit 2
}

WF_IN="$PAGES"; README_IN="$README"
if [[ "$("$PYTHON" -c 'import sys; print(sys.platform)')" == "win32" ]]; then
  WF_IN="$(cygpath -w "$PAGES")"
  README_IN="$(cygpath -w "$README")"
fi

# fixture_result <path> <run_id> <benchmark>
fixture_result() {
  "$PYTHON" - "$1" "$2" "$3" <<'PY'
import json, sys
path, run_id, benchmark = sys.argv[1], sys.argv[2], sys.argv[3]
json.dump({
    "schema": "openms-benchmarking/report/v2",
    "identity": {
        "benchmark": benchmark,
        "benchmark_version": 1,
        "dataset": "fixture",
        "software": {"name": "OpenMS", "version": "abc123"},
        "configuration": {},
        "runtime": {"runtime_source": "package"},
    },
    "run": {"run_id": run_id, "run_at": "2026-11-07T03:17:21Z", "cache": "none"},
    "performance": {"wall_time_s": 1.0, "cpu_time_s": 0.1, "peak_rss_kb": 1024,
                    "build": {"wall_time_s": 0.0, "artifact_bytes": 1}, "stages": []},
    "metrics": {"verdict": "pass"},
}, open(path, "w", encoding="utf-8"))
PY
}

# make_repo <with_data> <with_runs> <with_tools> <history> <duplicate>
#   with_tools: yes = one tool JSON, empty = empty tools dir, no = missing dir
#   history:   yes = main holds its historical runs, no = empty historical trees
#   duplicate: none | identical | conflict -- a data-branch run that also exists
#              in main's history at the same relative path
make_repo() {
  local with_data="$1" with_runs="$2" with_tools="$3"
  local history="$4" duplicate="$5"
  REPO="$TMP/repo"
  rm -rf "$REPO"
  mkdir -p "$REPO/benchmark/results"
  if [[ "$history" == "yes" ]]; then
    mkdir -p "$REPO/benchmark/results/openms" \
      "$REPO/benchmark/results/openswath_dia/openms"
    # Historical runs committed to main before the storage split: same relative
    # layout as the data branch, under benchmark/results/.
    fixture_result "$REPO/benchmark/results/openms/smoke-42155957466.json" \
      42155957466 smoke
    fixture_result \
      "$REPO/benchmark/results/openswath_dia/openms/openswath_dia-42155957466.json" \
      42155957466 openswath_dia
  fi
  if [[ "$with_tools" == "yes" || "$with_tools" == "empty" ]]; then
    mkdir -p "$REPO/benchmark/results/tools"
    if [[ "$with_tools" == "yes" ]]; then
      fixture_result "$REPO/benchmark/results/tools/proteobench-Exp-1.json" Exp-1 proteobench
    fi
  fi
  if [[ "$with_data" == "yes" ]]; then
    mkdir -p "$REPO/benchmark-data/openms" "$REPO/benchmark-data/openswath_dia/openms"
    if [[ "$with_runs" == "yes" ]]; then
      fixture_result "$REPO/benchmark-data/openms/smoke-42333314804.json" 42333314804 smoke
      fixture_result "$REPO/benchmark-data/openms/smoke-42951989482.json" 42951989482 smoke
      fixture_result \
        "$REPO/benchmark-data/openswath_dia/openms/openswath_dia-42333314804.json" \
        42333314804 openswath_dia
      fixture_result \
        "$REPO/benchmark-data/openswath_dia/openms/openswath_dia-42951989482.json" \
        42951989482 openswath_dia
    fi
    case "$duplicate" in
      none) ;;
      identical)
        cp "$REPO/benchmark/results/openms/smoke-42155957466.json" \
           "$REPO/benchmark-data/openms/smoke-42155957466.json"
        cp "$REPO/benchmark/results/openswath_dia/openms/openswath_dia-42155957466.json" \
           "$REPO/benchmark-data/openswath_dia/openms/openswath_dia-42155957466.json"
        ;;
      conflict)
        # Same relative path, different contents: main's history and the data
        # branch disagree about one run.
        fixture_result "$REPO/benchmark-data/openms/smoke-42155957466.json" \
          42155957466 smoke
        "$PYTHON" - "$REPO/benchmark-data/openms/smoke-42155957466.json" <<'PY'
import json, sys
path = sys.argv[1]
data = json.load(open(path, encoding="utf-8"))
data["performance"]["wall_time_s"] = 99.0
json.dump(data, open(path, "w", encoding="utf-8"))
PY
        ;;
      *) echo "unknown duplicate mode: $duplicate" >&2; exit 2 ;;
    esac
  fi
}

passed=0
failed=0
total=0

# run_step <name> <expect_rc> <expect_message|-> [<forbidden_message>]
run_step() {
  local name="$1" expect_rc="$2" expect_message="$3" forbidden="${4:-}"
  total=$((total + 1))
  local rc=0
  ( cd "$REPO" && "$PYTHON" "$ASSEMBLER" \
      --generated-dir benchmark-data --history-dir benchmark/results \
      --out-dir site-results ) \
    > "$TMP/out.log" 2> "$TMP/err.log" || rc=$?
  local ok=1 why=""
  if [[ "$rc" -ne "$expect_rc" ]]; then
    ok=0; why="rc=$rc want=$expect_rc; stderr: $(head -c 300 "$TMP/err.log")"
  fi
  if [[ "$expect_message" != "-" ]] \
      && ! grep -qF -- "$expect_message" "$TMP/out.log" "$TMP/err.log"; then
    ok=0; why="$why; missing message '$expect_message'"
  fi
  if [[ -n "$forbidden" ]] && grep -qF -- "$forbidden" "$TMP/out.log" "$TMP/err.log"; then
    ok=0; why="$why; unexpected message '$forbidden'"
  fi
  if [[ "$ok" -eq 1 ]]; then
    passed=$((passed + 1)); echo "OK:   $name"
  else
    failed=$((failed + 1)); echo "FAIL: $name --$why" >&2
  fi
}

# renderer_counts -> "<runs> <tools>" as report_generate.load_results sees it
renderer_counts() {
  "$PYTHON" - "$REPO/site-results" "$BENCH_DIR/benchmark/report" <<'PY'
import sys
sys.path.insert(0, sys.argv[2])
from report_generate import load_results
runs, tools = load_results(sys.argv[1])
print(f"{len(runs)} {len(tools)}")
PY
}

# check <name> <condition-description-when-failing> <test...>
check() {
  local name="$1" why="$2"
  shift 2
  total=$((total + 1))
  if "$@"; then
    passed=$((passed + 1)); echo "OK:   $name"
  else
    failed=$((failed + 1)); echo "FAIL: $name -- $why" >&2
  fi
}

echo "== Pages results-tree assembly tests =="
echo

# --- disjoint history: main's old runs plus the data branch's new runs -------
make_repo yes yes yes yes none
run_step "unions historical and generated runs plus main's tools/" 0 \
  "assembled 3 smoke run(s), 3 openswath run(s), 1 tool reference(s)"
run_step "reports source counts for both sources" 0 \
  "main history=2 file(s), benchmark-results=4 file(s), identical duplicate(s) collapsed=0"
check "historical result from main is published" \
  "main's historical run was dropped from site-results" \
  test -f "$REPO/site-results/openms/smoke-42155957466.json"
check "historical openswath result from main is published" \
  "main's historical openswath run was dropped from site-results" \
  test -f "$REPO/site-results/openswath_dia/openms/openswath_dia-42155957466.json"
check "generated runs from the data branch are published" \
  "the data branch's runs were not assembled" \
  test -f "$REPO/site-results/openms/smoke-42333314804.json"
check "main's tools/ reference result is published" \
  "the tool reference JSON is missing" \
  test -f "$REPO/site-results/tools/proteobench-Exp-1.json"
counts="$(renderer_counts)"
check "renderer sees exactly 6 runs and 1 tool result (no duplicates)" \
  "renderer saw '$counts' (want '6 1')" \
  test "$counts" = "6 1"

# --- identical duplicate: the same run on both sides is kept once -----------
make_repo yes yes yes yes identical
run_step "identical duplicate at the same relative path is collapsed" 0 \
  "duplicate result with identical contents at openms/smoke-42155957466.json"
run_step "identical duplicates are counted in the log" 0 \
  "main history=2 file(s), benchmark-results=6 file(s), identical duplicate(s) collapsed=2"
counts="$(renderer_counts)"
check "identical duplicates do not double-count runs" \
  "renderer saw '$counts' (want '6 1')" \
  test "$counts" = "6 1"

# --- conflicting duplicate: differing bytes fail the build ------------------
make_repo yes yes yes yes conflict
run_step "conflicting duplicate at the same relative path fails loudly" 1 \
  "conflicting result at openms/smoke-42155957466.json"
check "a conflict publishes no partial result tree" \
  "a partial site-results tree was left behind after the conflict" \
  test ! -e "$REPO/site-results"

# --- main has no historical runs: the data branch alone is still assembled --
make_repo yes yes yes no none
run_step "empty historical tree on main is reported, not fatal" 0 \
  "holds no historical results on main"
run_step "assembles the data branch's runs without main history" 0 \
  "assembled 2 smoke run(s), 2 openswath run(s), 1 tool reference(s)"

# --- failure modes ----------------------------------------------------------
make_repo no yes yes yes none
run_step "missing data checkout fails clearly" 1 "is missing"
make_repo yes no yes yes none
run_step "empty generated history fails clearly" 1 "no usable history"
make_repo yes no yes yes none
echo '{"note":"not a result"}' > "$REPO/benchmark-data/openms/notes.json"
echo '{"note":"not a result"}' > "$REPO/benchmark-data/openswath_dia/openms/notes.json"
run_step "non-result JSONs on the data branch do not satisfy the history gate" 1 \
  "no usable history"
# Each family is gated on its own: runs in one must not cover for the other.
make_repo yes yes yes yes none
rm "$REPO"/benchmark-data/openms/smoke-*.json
echo '{"note":"not a result"}' > "$REPO/benchmark-data/openms/notes.json"
run_step "unrelated JSON does not stand in for generated smoke runs" 1 \
  "no usable history (smoke=0, openswath=2)"
make_repo yes yes yes yes none
rm "$REPO"/benchmark-data/openswath_dia/openms/openswath_dia-*.json
echo '{"note":"not a result"}' > "$REPO/benchmark-data/openswath_dia/openms/notes.json"
run_step "unrelated JSON does not stand in for generated openswath runs" 1 \
  "no usable history (smoke=2, openswath=0)"
# Only direct children count: the renderer does not read nested files.
make_repo yes yes yes yes none
mkdir "$REPO/benchmark-data/openms/nested"
mv "$REPO"/benchmark-data/openms/smoke-*.json "$REPO/benchmark-data/openms/nested/"
run_step "nested smoke results do not satisfy the history gate" 1 \
  "no usable history (smoke=0, openswath=2)"
make_repo yes yes no yes none
run_step "missing tools/ on main fails clearly" 1 "tools is missing"
make_repo yes yes empty yes none
run_step "empty tools/ on main fails clearly" 1 "contains no tool-reference JSONs"
# The renderer only reads tool references placed directly in tools/.
make_repo yes yes empty yes none
mkdir "$REPO/benchmark/results/tools/archive"
fixture_result "$REPO/benchmark/results/tools/archive/ref.json" ref proteobench
run_step "nested tool references alone do not satisfy the tools check" 1 \
  "contains no tool-reference JSONs"
check "a rejected tools/ tree publishes no output" \
  "site-results was created despite the missing tool references" \
  test ! -e "$REPO/site-results"
make_repo yes yes yes yes none
printf 'previous output\n' > "$REPO/site-results"
run_step "regular file at --out-dir is rejected" 1 \
  "output directory must be a directory"
check "regular file at --out-dir remains unchanged" \
  "the existing output file was replaced or changed" \
  grep -qxF 'previous output' "$REPO/site-results"

# Read-only source directories must not make the assembled output impossible
# to replace on the next run.
make_repo yes yes yes yes none
chmod 0555 "$REPO/benchmark/results/tools"
run_step "read-only tool source assembles successfully" 0 "assembled 3 smoke run(s)"
run_step "output copied from read-only tools remains replaceable" 0 \
  "assembled 3 smoke run(s)"
chmod 0755 "$REPO/benchmark/results/tools"

echo
echo "== output installation guarantees =="
total=$((total + 1))
if "$PYTHON" - "$ASSEMBLER" "$TMP/install-test" <<'PY'
import importlib.util
import os
import sys
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("assemble_results", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
root = Path(sys.argv[2])
out = root / "site-results"
staging = root / "staging"
out.mkdir(parents=True)
staging.mkdir()
(out / "previous.txt").write_text("previous", encoding="utf-8")
(staging / "new.txt").write_text("new", encoding="utf-8")
real_replace = os.replace

def replace(source, destination):
    if Path(source) == staging and Path(destination) == out:
        raise OSError("simulated install failure")
    return real_replace(source, destination)

try:
    with mock.patch.object(module.os, "replace", side_effect=replace):
        module._install_output(staging, out)
except OSError as exc:
    assert "simulated install failure" in str(exc)
else:
    raise AssertionError("simulated installation failure was not raised")

assert (out / "previous.txt").read_text(encoding="utf-8") == "previous"
assert not (out / "new.txt").exists()
PY
then
  passed=$((passed + 1)); echo "OK:   failed installation restores the previous output"
else
  failed=$((failed + 1)); echo "FAIL: previous output restoration" >&2
fi

total=$((total + 1))
if "$PYTHON" - "$ASSEMBLER" "$TMP/symlink-cleanup-test" <<'PY'
import importlib.util
import stat
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("assemble_results", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
root = Path(sys.argv[2])
out = root / "site-results"
staging = root / "staging"
external = root / "external.txt"
out.mkdir(parents=True)
staging.mkdir()
external.write_text("external", encoding="utf-8")
external.chmod(0o400)
external_mode = stat.S_IMODE(external.stat().st_mode)
try:
    (out / "external-link").symlink_to(external)
except (NotImplementedError, OSError) as exc:
    if sys.platform != "win32":
        raise
    print(f"SKIP: Windows cannot create the test symlink: {exc}")
    raise SystemExit(0)
(staging / "new.txt").write_text("new", encoding="utf-8")

module._install_output(staging, out)

assert stat.S_IMODE(external.stat().st_mode) == external_mode
assert (out / "new.txt").is_file()
PY
then
  passed=$((passed + 1)); echo "OK:   output cleanup does not chmod symlink targets"
else
  failed=$((failed + 1)); echo "FAIL: output cleanup followed a symlink" >&2
fi

total=$((total + 1))
if "$PYTHON" - "$ASSEMBLER" "$TMP/junction-cleanup-test" <<'PY'
import contextlib
import importlib.util
import subprocess
import stat
import sys
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("assemble_results", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
root = Path(sys.argv[2])
tree = root / "previous-output"
junction = tree / "junction"
tree.mkdir(parents=True)

if sys.platform == "win32":
    external = root / "external"
    external.mkdir()
    protected = external / "external.txt"
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(external)],
        check=True,
        capture_output=True,
        text=True,
    )
    junction_check = (
        mock.patch.object(Path, "is_junction", None)
        if hasattr(Path, "is_junction")
        else contextlib.nullcontext()
    )
else:
    junction.mkdir()
    protected = junction / "external.txt"
    junction_check = mock.patch.object(
        Path, "is_junction", lambda path: path == junction, create=True
    )

protected.write_text("external", encoding="utf-8")
protected.chmod(0o400)
protected_mode = stat.S_IMODE(protected.stat().st_mode)

with junction_check:
    assert module._is_link_or_junction(junction)
    module._make_tree_writable(tree)

assert stat.S_IMODE(protected.stat().st_mode) == protected_mode
PY
then
  passed=$((passed + 1)); echo "OK:   output cleanup does not enter junction targets"
else
  failed=$((failed + 1)); echo "FAIL: output cleanup entered a junction" >&2
fi

total=$((total + 1))
if "$PYTHON" - "$ASSEMBLER" "$TMP/output-junction-test" <<'PY'
import contextlib
import importlib.util
import subprocess
import sys
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("assemble_results", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
root = Path(sys.argv[2])
external = root / "unrelated"
out = root / "site-results"
sentinel = external / "sentinel.txt"
external.mkdir(parents=True)
sentinel.write_text("keep", encoding="utf-8")

if sys.platform == "win32":
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(out), str(external)],
        check=True,
        capture_output=True,
        text=True,
    )
    junction_check = (
        mock.patch.object(Path, "is_junction", None)
        if hasattr(Path, "is_junction")
        else contextlib.nullcontext()
    )
    symlink_check = contextlib.nullcontext()
else:
    out.symlink_to(external, target_is_directory=True)
    real_is_symlink = Path.is_symlink
    junction_check = mock.patch.object(
        Path, "is_junction", lambda path: path == out, create=True
    )
    symlink_check = mock.patch.object(
        Path,
        "is_symlink",
        lambda path: False if path == out else real_is_symlink(path),
    )

with junction_check, symlink_check:
    try:
        module.assemble_results(root / "history", root / "generated", out)
    except module.AssemblyError as exc:
        assert "symlink or junction" in str(exc)
    else:
        raise AssertionError("junction output directory was accepted")

assert sentinel.read_text(encoding="utf-8") == "keep"
assert out.exists()
PY
then
  passed=$((passed + 1)); echo "OK:   junction output root is rejected before resolution"
else
  failed=$((failed + 1)); echo "FAIL: junction output root was modified" >&2
fi

total=$((total + 1))
if "$PYTHON" - "$ASSEMBLER" "$TMP/hardlink-cleanup-test" <<'PY'
import importlib.util
import os
import stat
import sys
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("assemble_results", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
root = Path(sys.argv[2])
tree = root / "previous-output"
external = root / "external.txt"
tree.mkdir(parents=True)
external.write_text("external", encoding="utf-8")
external.chmod(0o400)
external_mode = stat.S_IMODE(external.stat().st_mode)
os.link(external, tree / "hardlink.txt")

module._make_tree_writable(tree)
assert stat.S_IMODE(external.stat().st_mode) == external_mode

windows_os = mock.Mock(wraps=os)
windows_os.name = "nt"
with mock.patch.object(module, "os", windows_os):
    module._make_tree_writable(tree)

assert stat.S_IMODE(external.stat().st_mode) == external_mode
PY
then
  passed=$((passed + 1)); echo "OK:   output cleanup does not chmod hardlink targets"
else
  failed=$((failed + 1)); echo "FAIL: output cleanup changed a hardlink target" >&2
fi

echo
echo "== workflow-level guarantees =="
total=$((total + 1))
if "$PYTHON" - "$WF_IN" "$README_IN" <<'PY'
import sys, yaml

doc = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
steps = doc["jobs"]["build"]["steps"]
text = open(sys.argv[1], encoding="utf-8").read()
readme = open(sys.argv[2], encoding="utf-8").read()

assert "--results-dir site-results" in text
assert "--results-dir benchmark/results" not in text
assemble = next(
    s for s in steps if s.get("name", "").startswith("Assemble combined results tree")
)
run = assemble["run"]
assert "benchmark/assemble_results.py" in run
assert "--history-dir benchmark/results" in run
assert "--generated-dir benchmark-data" in run
assert "--out-dir site-results" in run
assert "benchmark/assemble_results.py" in readme
assert "--results-dir site-results" in readme
assert "does not generate the complete Pages site" in readme
assert "benchmark/pages_generate.py" in readme
assert readme.count(
    "git fetch origin benchmark-results:refs/remotes/origin/benchmark-results"
) == 2
assert "frozen" not in text, "comments must not claim main's result trees are frozen"
code = [s for s in steps if s.get("name", "").startswith("Checkout code")]
data = [s for s in steps if s.get("name", "").startswith("Checkout generated results")]
assert code and code[0]["with"]["ref"] == "main"
assert data and data[0]["with"]["ref"] == "benchmark-results"
PY
then
  passed=$((passed + 1)); echo "OK:   local docs and CI use the shared assembler"
else
  failed=$((failed + 1)); echo "FAIL: workflow-level guarantees" >&2
fi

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
