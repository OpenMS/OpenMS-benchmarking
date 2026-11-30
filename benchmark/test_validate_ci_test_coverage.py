#!/usr/bin/env python3
"""Tests for the Python and shell CI test coverage guard."""

import contextlib
import importlib.util
import io
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
GUARD_PATH = HERE.parent / "tests" / "validate_ci_test_coverage.py"
SPEC = importlib.util.spec_from_file_location("validate_ci_test_coverage", GUARD_PATH)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


def fixture_workflow(run, shell="bash"):
    indented_run = "".join(f"          {line}\n" for line in run.splitlines())
    return f"""
jobs:
  tests:
    steps:
      - name: {guard.SHELL_WORKFLOW_STEP}
        shell: {shell}
        run: |
{indented_run}"""


def parse_shell_fixture(run, shell="bash"):
    with tempfile.TemporaryDirectory() as tmp:
        workflow = Path(tmp) / "workflow.yml"
        workflow.write_text(fixture_workflow(run, shell), encoding="utf-8")
        with mock.patch.object(guard, "WORKFLOW", workflow):
            return guard.configured_shell_tests()


def expect_fatal(run, shell="bash"):
    stderr = io.StringIO()
    try:
        with contextlib.redirect_stderr(stderr):
            parse_shell_fixture(run, shell)
    except SystemExit as exc:
        assert exc.code == 2, exc.code
        return stderr.getvalue()
    raise AssertionError("expected guard configuration failure")


def test_shell_fixture_parser():
    tests = parse_shell_fixture(
        "# Shell contract tests stay explicit for the coverage guard.\n"
        "set -euo pipefail\n"
        "bash benchmark/test_one.sh\n"
        "  # Keep related workflow checks together.\n"
        "bash tests/test_two.sh"
    )
    assert tests == ["benchmark/test_one.sh", "tests/test_two.sh"], tests

    message = expect_fatal(
        "set -euo pipefail\nfor f in tests/test_one.sh; do bash \"$f\"; done"
    )
    assert "unexpected command" in message, message

    message = expect_fatal("set -euo pipefail\nsh tests/test_one.sh")
    assert "expected one 'bash <test-path>'" in message, message

    message = expect_fatal("set -euo pipefail\nbash tests/test_one.sh|tee")
    assert "unexpected shell operator" in message, message

    message = expect_fatal("set -euo pipefail\nbash tests/test_one.sh", shell="sh")
    assert "must declare shell: bash" in message, message
    print("PASS: shell workflow parser allows comments and explicit bash entries")


def test_shell_mismatch_classes():
    expected = ["benchmark/test_one.sh", "tests/test_two.sh"]
    configured = [
        "benchmark/test_one.sh",
        "benchmark/test_one.sh",
        "tests/test_missing.sh",
        "scripts/test_wrong.sh",
    ]
    mismatches = guard.coverage_mismatches(
        expected, configured, {}, guard._shell_path_in_scope
    )
    assert mismatches["missing"] == ["tests/test_two.sh"], mismatches
    assert mismatches["stale"] == ["tests/test_missing.sh"], mismatches
    assert mismatches["duplicates"] == ["benchmark/test_one.sh"], mismatches
    assert mismatches["out_of_scope"] == ["scripts/test_wrong.sh"], mismatches
    assert mismatches["stale_exclusions"] == [], mismatches
    print("PASS: shell missing, stale, duplicate and out-of-scope entries are distinct")


def test_shell_mismatch_exit_and_diagnostics():
    expected = ["benchmark/test_one.sh", "tests/test_two.sh"]
    configured = [
        "benchmark/test_one.sh",
        "benchmark/test_one.sh",
        "tests/test_missing.sh",
        "scripts/test_wrong.sh",
    ]
    stdout = io.StringIO()
    with mock.patch.object(guard, "discovered_python_tests", return_value=[]), \
            mock.patch.object(guard, "configured_python_tests", return_value=[]), \
            mock.patch.object(guard, "discovered_shell_tests", return_value=expected), \
            mock.patch.object(
                guard, "configured_shell_tests", return_value=configured
            ), contextlib.redirect_stdout(stdout):
        result = guard.main()
    output = stdout.getvalue()
    assert result == 1, output
    for label, path in (
        ("[SHELL MISSING]", "tests/test_two.sh"),
        ("[SHELL STALE]", "tests/test_missing.sh"),
        ("[SHELL DUPLICATE]", "benchmark/test_one.sh"),
        ("[SHELL OUT-OF-SCOPE]", "scripts/test_wrong.sh"),
    ):
        assert label in output, output
        assert path in output, output
    print("PASS: shell mismatches exit 1 and name every affected path")


def test_shell_exclusion_policy():
    excluded = {"tests/test_heavy.sh": "requires an external service"}
    stdout = io.StringIO()
    with mock.patch.object(guard, "EXCLUDED_SHELL_TESTS", excluded), \
            mock.patch.object(guard, "discovered_python_tests", return_value=[]), \
            mock.patch.object(guard, "configured_python_tests", return_value=[]), \
            mock.patch.object(
                guard, "discovered_shell_tests", return_value=["tests/test_heavy.sh"]
            ), \
            mock.patch.object(guard, "configured_shell_tests", return_value=[]), \
            contextlib.redirect_stdout(stdout):
        result = guard.main()
    output = stdout.getvalue()
    assert result == 0, output
    assert "[excluded] tests/test_heavy.sh - requires an external service" in output

    stdout = io.StringIO()
    with mock.patch.object(guard, "EXCLUDED_SHELL_TESTS", excluded), \
            mock.patch.object(guard, "discovered_python_tests", return_value=[]), \
            mock.patch.object(guard, "configured_python_tests", return_value=[]), \
            mock.patch.object(
                guard, "discovered_shell_tests", return_value=["tests/test_heavy.sh"]
            ), \
            mock.patch.object(
                guard, "configured_shell_tests", return_value=["tests/test_heavy.sh"]
            ), contextlib.redirect_stdout(stdout):
        result = guard.main()
    output = stdout.getvalue()
    assert result == 1, output
    assert "[SHELL REDUNDANT-EXCLUSION]" in output, output
    assert "tests/test_heavy.sh" in output, output

    stderr = io.StringIO()
    with mock.patch.object(
        guard, "EXCLUDED_SHELL_TESTS", {"tests/test_bad.sh": ""}
    ), contextlib.redirect_stderr(stderr):
        try:
            guard.main()
        except SystemExit as exc:
            assert exc.code == 2, exc.code
        else:
            raise AssertionError("an exclusion without a reason must fail")
    assert "must have a nonempty reason" in stderr.getvalue()
    print("PASS: shell exclusions require reasons and cannot duplicate CI entries")


def main():
    test_shell_fixture_parser()
    test_shell_mismatch_classes()
    test_shell_mismatch_exit_and_diagnostics()
    test_shell_exclusion_policy()
    print("\nAll CI test coverage guard tests passed.")


if __name__ == "__main__":
    main()
