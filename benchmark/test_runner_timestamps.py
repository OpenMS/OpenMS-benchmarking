#!/usr/bin/env python3
"""Regression checks for UTC timestamps and UTF-8/LF JSON output from benchmark runners."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath

from prose_metrics import PEPTDEEP_FEATURES
from test_prose_metrics import make_idxml, pid


ROOT = Path(__file__).resolve().parent
RUNNERS = (
    ROOT / "run_openswath_benchmark.sh",
    ROOT / "run_prose_benchmark.sh",
)
BLOCK_RE = re.compile(r"python3\s+-\s+<<'PY'\r?\n(.*?)\r?\nPY", re.DOTALL)
MINIMAL_IDXML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<IdXML version="1.5">\n'
    "  <SearchParameters />\n"
    "</IdXML>\n"
)


def test_runners_use_timezone_aware_utc():
    for runner in RUNNERS:
        source = runner.read_text(encoding="utf-8")
        assert ".utcnow(" not in source, runner
        assert "timezone.utc" in source, runner
        assert '.strftime("%Y-%m-%dT%H:%M:%SZ")' in source, runner


def test_timestamp_format_is_unchanged():
    import datetime

    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", timestamp)


def _extract_json_block(runner_name: str) -> str:
    source = (ROOT / runner_name).read_text(encoding="utf-8")
    match = BLOCK_RE.search(source)
    assert match is not None, f"Could not find inline Python block in {runner_name}"
    return match.group(1)


def _run_block(
    runner_name: str,
    env_vars: dict[str, str],
    *,
    simulate_windows_defaults: bool = False,
) -> None:
    block = _extract_json_block(runner_name)
    if simulate_windows_defaults:
        harness = (
            "import builtins\n"
            "_orig_open = builtins.open\n"
            "def _win_open(file, mode='r', buffering=-1, encoding=None, "
            "errors=None, newline=None, closefd=True, opener=None):\n"
            "    if 'b' not in mode:\n"
            "        if encoding is None:\n"
            "            encoding = 'cp1252'\n"
            "        if newline is None and ('w' in mode or 'a' in mode or 'x' in mode):\n"
            "            newline = '\\r\\n'\n"
            "    return _orig_open(file, mode, buffering=buffering, "
            "encoding=encoding, errors=errors, newline=newline, "
            "closefd=closefd, opener=opener)\n"
            "builtins.open = _win_open\n"
            f"exec(compile({block!r}, {runner_name!r}, 'exec'), {{'__name__': '__main__'}})\n"
        )
    else:
        harness = block

    env = os.environ.copy()
    env.update(env_vars)
    result = subprocess.run(
        [sys.executable, "-c", harness],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"{runner_name} (windows_sim={simulate_windows_defaults}) failed "
        f"with rc={result.returncode}:\n{result.stderr}"
    )


def _assert_lf_utf8_json(path: Path, expected_tool_version: str) -> dict:
    raw = path.read_bytes()
    assert b"\r\n" not in raw, f"{path.name} contains CRLF bytes: {raw!r}"
    assert raw.endswith(b"\n"), f"{path.name} is missing a trailing newline"
    payload = json.loads(raw.decode("utf-8"))
    assert payload["tool_versions"]["comet_version"] == expected_tool_version
    return payload


def _write_common_inputs(results_dir: Path, stage_rows: str, tool_version: str) -> None:
    (results_dir / "meta.txt").write_text(
        f"openms_sha=deadbeef\nuse_ms2rescore=false\ncomet_version={tool_version}\n",
        encoding="utf-8",
    )
    (results_dir / "stages.tsv").write_text(stage_rows, encoding="utf-8")


def test_smoke_runner_json_utf8_and_lf():
    tool_version = "Comet 2025 — αβ"
    stage_rows = "comet\ttrue\t0\t1.2\t1.1\t1024\tpass\t\n"
    for simulate_win in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            results_dir = Path(tmp)
            _write_common_inputs(results_dir, stage_rows, tool_version)
            _run_block(
                "run_smoke_benchmark.sh",
                {"RESULTS_DIR": str(results_dir)},
                simulate_windows_defaults=simulate_win,
            )
            payload = _assert_lf_utf8_json(results_dir / "smoke.json", tool_version)
            assert payload["verdict"] == "pass"


def test_openswath_runner_json_utf8_and_lf():
    tool_version = "OpenSwath 3.4 — αβ"
    stage_rows = "openswath_workflow\ttrue\t0\t2.0\t1.9\t2048\tpass\t\n"
    for simulate_win in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            results_dir = Path(tmp)
            _write_common_inputs(results_dir, stage_rows, tool_version)
            (results_dir / "output.json").write_text(
                json.dumps({"ChargeDistributionMS1": [1, 2]}),
                encoding="utf-8",
            )
            _run_block(
                "run_openswath_benchmark.sh",
                {
                    "RESULTS_DIR": str(results_dir),
                    "FIXTURES_DIR": str(ROOT / "fixtures"),
                    "SCRIPT_DIR": str(ROOT),
                },
                simulate_windows_defaults=simulate_win,
            )
            payload = _assert_lf_utf8_json(results_dir / "openswath.json", tool_version)
            assert payload["correctness"]["qc_charge_distribution"] == [1, 2]


def test_prose_runner_json_utf8_and_lf():
    tool_version = "ProSE 1.0 — αβ"
    stage_rows = (
        "prose_baseline\ttrue\t0\t1.0\t0.9\t1024\tpass\t\n"
        "prose_peptdeep\ttrue\t0\t1.5\t1.4\t2048\tpass\t\n"
    )
    for simulate_win in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            results_dir = Path(tmp)
            _write_common_inputs(results_dir, stage_rows, tool_version)
            (results_dir / "baseline.idXML").write_text(MINIMAL_IDXML, encoding="utf-8")
            (results_dir / "peptdeep.idXML").write_text(MINIMAL_IDXML, encoding="utf-8")
            _run_block(
                "run_prose_benchmark.sh",
                {
                    "RESULTS_DIR": str(results_dir),
                    "PROSE_ENTRAPMENT_PREFIX": "DECOY_",
                    "SCRIPT_DIR_EXPORT": str(ROOT),
                },
                simulate_windows_defaults=simulate_win,
            )
            payload = _assert_lf_utf8_json(results_dir / "prose.json", tool_version)
            assert payload["benchmark"] == "prose_peptdeep"


def test_runners_survive_non_utf8_tool_version_bytes():
    with tempfile.TemporaryDirectory() as tmp:
        results_dir = Path(tmp)
        (results_dir / "meta.txt").write_bytes(b"openms_sha=abc\ncomet_version=tool\xffv1\n")
        (results_dir / "stages.tsv").write_text(
            "comet\ttrue\t0\t1.0\t0.9\t512\tpass\t\n",
            encoding="utf-8",
        )
        _run_block(
            "run_smoke_benchmark.sh",
            {"RESULTS_DIR": str(results_dir)},
            simulate_windows_defaults=True,
        )
        raw = (results_dir / "smoke.json").read_bytes()
        assert b"\r\n" not in raw
        assert raw.endswith(b"\n")
        payload = json.loads(raw.decode("utf-8"))
        assert payload["tool_versions"]["comet_version"] == "tool\ufffdv1"


def _bash_runner_command(bash_exe, root, runner):
    # Forward slashes work for Git Bash and native Windows Python alike.
    return [bash_exe, (root / f"run_{runner}_benchmark.sh").as_posix()]


def test_runner_path_is_bash_compatible():
    root = PureWindowsPath(r"C:\Work Folder\benchmark")
    command = _bash_runner_command("bash", root, "prose")
    assert command == ["bash", "C:/Work Folder/benchmark/run_prose_benchmark.sh"], command


def test_stage_failures_preserve_json():
    # Real shell entry points with controlled stand-ins for expensive binaries.
    # Failed tools may leave corrupt partial scientific outputs.
    stub = """#!/usr/bin/env bash
if [[ "$1" == "-help" ]]; then
  echo "Version: test-stub"
  exit 0
fi
name="$(basename "$0")"
if [[ "$name" == "ProSE" ]]; then
  name=prose_baseline
  for arg in "$@"; do
    [[ "$arg" != "-Search:peptdeep:enable" ]] || name=prose_peptdeep
  done
fi
echo "$name" >> "$STUB_TRACE"
if [[ ",$FAIL_STAGE," == *",$name,"* ]]; then
  while [[ $# -gt 1 ]]; do
    case "$1" in
      -out_features|-out_qc|-out_idxml) echo "partial" > "$2" ;;
    esac
    shift
  done
  exit 7
fi
if [[ "$name" == prose_* ]]; then
  while [[ $# -gt 1 ]]; do
    if [[ "$1" == "-out_idxml" ]]; then cp "$STUB_FIXTURES/$name.idXML" "$2"; fi
    shift
  done
fi
exit 0
"""
    cases = (
        ("smoke", "smoke.json", "DecoyDatabase", ["DecoyDatabase"], "decoy_database"),
        ("smoke", "smoke.json", "CometAdapter", ["DecoyDatabase", "CometAdapter"], "comet"),
        ("smoke", "smoke.json", "PercolatorAdapter",
         ["DecoyDatabase", "CometAdapter", "PercolatorAdapter"], "percolator"),
        ("openswath", "openswath.json", "OpenSwathWorkflow", ["OpenSwathWorkflow"],
         "openswath_workflow"),
        ("prose", "prose.json", "prose_baseline", ["prose_baseline", "prose_peptdeep"],
         "prose_baseline"),
        ("prose", "prose.json", "prose_peptdeep", ["prose_baseline", "prose_peptdeep"],
         "prose_peptdeep"),
        ("prose", "prose.json", "prose_baseline,prose_peptdeep",
         ["prose_baseline", "prose_peptdeep"], "prose_baseline,prose_peptdeep"),
        ("prose", "prose.json", "", ["prose_baseline", "prose_peptdeep"], ""),
    )
    failures = []
    for runner, filename, failed, trace, stage in cases:
        with tempfile.TemporaryDirectory(prefix="runner fixture ") as tmp:
            root = Path(tmp)
            binaries = root / "bin"
            binaries.mkdir()
            for name in ("CometAdapter", "DecoyDatabase", "FileConverter",
                         "PercolatorAdapter", "OpenSwathWorkflow", "ProSE"):
                path = binaries / name
                path.write_text(stub, encoding="utf-8", newline="\n")
                path.chmod(0o755)
            engines = root / "engines"
            engines.mkdir()
            for name in ("comet", "percolator"):
                path = engines / name
                path.write_text("#!/usr/bin/env bash\necho stub\n", encoding="utf-8",
                                newline="\n")
                path.chmod(0o755)
            for name in ("input.mzML", "database.fasta"):
                (root / name).touch()
            if runner == "prose":
                make_idxml(root / "prose_baseline.idXML",
                           [pid("PEPTIDEA", 0.001, "PH_0", "target")])
                make_idxml(root / "prose_peptdeep.idXML",
                           [pid("PEPTIDEA", 0.001, "PH_0", "target",
                                extra={f: 0.5 for f in PEPTDEEP_FEATURES})],
                           extra_features=",".join(PEPTDEEP_FEATURES))
            # Match test_prose_metrics.py: avoid the Windows python3 Store alias
            # and the WSL launcher, and keep shell scripts LF-terminated.
            shim = binaries / "python3"
            shim.write_text(
                "#!/usr/bin/env bash\nexec %s \"$@\"\n"
                % shlex.quote(Path(sys.executable).as_posix()),
                encoding="utf-8", newline="\n",
            )
            shim.chmod(0o755)
            bash_exe = shutil.which("bash") or "bash"
            results = root / "results"
            trace_file = root / "trace"
            env = {
                **os.environ, "LC_ALL": "C",
                "PATH": binaries.as_posix() + os.pathsep + os.environ.get("PATH", ""),
                "OPENMS_BIN": binaries.as_posix(),
                "ENGINES_DIR": engines.as_posix(), "RESULTS_DIR": results.as_posix(),
                "PROSE_INPUT": (root / "input.mzML").as_posix(),
                "PROSE_FASTA": (root / "database.fasta").as_posix(),
                "PROSE_EXE": (binaries / "ProSE").as_posix(),
                "PERCOLATOR_EXE": (engines / "percolator").as_posix(),
                "FAIL_STAGE": failed, "STUB_TRACE": trace_file.as_posix(),
                "STUB_FIXTURES": root.as_posix(),
            }
            result = subprocess.run(
                _bash_runner_command(bash_exe, ROOT, runner),
                capture_output=True, text=True, env=env, timeout=30,
            )
            optional = stage == "percolator"
            failed_stages = stage.split(",") if stage else []
            verdict = "pass" if optional or not failed_stages else "fail"
            try:
                assert result.returncode == (0 if verdict == "pass" else 1), (
                    runner, result.returncode, result.stderr
                )
                assert trace_file.read_text().splitlines() == trace, (runner, failed)
                assert (results / filename).is_file(), (runner, failed, "missing JSON")
                report = json.loads((results / filename).read_text())
                assert report["verdict"] == verdict, report
                for failed_stage in failed_stages:
                    recorded = next(s for s in report["stages"] if s["name"] == failed_stage)
                    assert recorded["status"] == ("skipped" if optional else "fail"), recorded
                    assert recorded["exit_code"] == 7, recorded
                assert f"Verdict: {verdict}" in (results / "summary.txt").read_text()
                normalized = root / "normalized.json"
                cmd = [sys.executable, str(ROOT / "report/report_generate.py"), "normalize"]
                if runner == "prose":
                    cmd += ["prose-peptdeep", "--results-dir", str(results)]
                else:
                    cmd += [runner, str(results / filename), "--build-time", "1",
                            "--artifact-bytes", "1"]
                cmd += ["--run-id", "stub-run", "--out", str(normalized)]
                normalization = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                assert normalization.returncode == 0, normalization.stderr
                assert json.loads(normalized.read_text())["metrics"]["verdict"] == verdict
                if runner == "openswath":
                    assert "actual_features" not in report["correctness"]
                    assert "stage openswath_workflow: status=fail" in result.stdout
                    assert "stage_error: Required stage failed;" in result.stdout
                    assert "library_error:" not in result.stdout
                elif runner == "prose":
                    assert [s["name"] for s in report["stages"]] == trace
                    for arm in ("baseline", "peptdeep"):
                        arm_report = report["arms"][arm]
                        if f"prose_{arm}" in failed_stages:
                            assert "error" in arm_report
                            assert "target_psms_at_1pct_fdr" not in arm_report
                        else:
                            assert "error" not in arm_report, arm_report
                            assert arm_report["target_psms_at_1pct_fdr"] == 1
                            if arm == "peptdeep":
                                assert arm_report["peptdeep_features_missing"] == []
            except AssertionError as exc:
                failures.append(str(exc))
    assert not failures, failures


if __name__ == "__main__":
    test_runners_use_timezone_aware_utc()
    test_timestamp_format_is_unchanged()
    test_smoke_runner_json_utf8_and_lf()
    test_openswath_runner_json_utf8_and_lf()
    test_prose_runner_json_utf8_and_lf()
    test_runners_survive_non_utf8_tool_version_bytes()
    test_runner_path_is_bash_compatible()
    test_stage_failures_preserve_json()
    print("8 tests passed")
