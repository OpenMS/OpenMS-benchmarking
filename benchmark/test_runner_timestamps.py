#!/usr/bin/env python3
"""Regression checks for UTC timestamps and UTF-8/LF JSON output from benchmark runners."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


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


if __name__ == "__main__":
    test_runners_use_timezone_aware_utc()
    test_timestamp_format_is_unchanged()
    test_smoke_runner_json_utf8_and_lf()
    test_openswath_runner_json_utf8_and_lf()
    test_prose_runner_json_utf8_and_lf()
    test_runners_survive_non_utf8_tool_version_bytes()
    print("6 tests passed")
