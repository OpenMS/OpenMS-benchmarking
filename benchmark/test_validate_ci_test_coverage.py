#!/usr/bin/env python3
"""Tests for the Python and shell CI test coverage guard."""

import contextlib
import importlib.util
import io
import subprocess
import sys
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


def fixture_python_workflow(run):
    indented_run = "".join(f"          {line}\n" for line in run.splitlines())
    return f"""
jobs:
  tests:
    steps:
      - name: {guard.PYTHON_WORKFLOW_STEP}
        shell: bash
        run: |
{indented_run}"""


def parse_shell_fixture(run, shell="bash"):
    with tempfile.TemporaryDirectory() as tmp:
        workflow = Path(tmp) / "workflow.yml"
        workflow.write_text(fixture_workflow(run, shell), encoding="utf-8")
        with mock.patch.object(guard, "WORKFLOW", workflow):
            return guard.configured_shell_tests()


def parse_python_fixture(run):
    with tempfile.TemporaryDirectory() as tmp:
        workflow = Path(tmp) / "workflow.yml"
        workflow.write_text(fixture_python_workflow(run), encoding="utf-8")
        with mock.patch.object(guard, "WORKFLOW", workflow):
            return guard.configured_python_tests()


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
        "bash ./tests/test_two.sh"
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

    message = expect_fatal(
        "set -euo pipefail\nbash tests/test_one.sh" + "\\"
    )
    assert "unexpected backslash continuation" in message, message

    message = expect_fatal("set -euo pipefail\nbash -x")
    assert "unexpected bash flag" in message, message

    for unsupported_path in (
        "tests/test_*.sh",
        '"tests/test_one.sh"',
        "'tests/test_one.sh'",
    ):
        message = expect_fatal(f"set -euo pipefail\nbash {unsupported_path}")
        assert "unexpected shell path syntax" in message, message

    message = expect_fatal("set -euo pipefail\nbash tests/test_one.sh", shell="sh")
    assert "must declare shell: bash" in message, message

    for unsupported in (
        "set -euo pipefail\nbash tests/test_one.sh # contract test",
        "set -eu\nbash tests/test_one.sh",
        "set -euo pipefail\nbash tests/test_one.sh \\\n--verbose",
    ):
        message = expect_fatal(unsupported)
        assert "unexpected command" in message, message

    missing = parse_shell_fixture(
        "set -euo pipefail\nbash tests/test_missing.sh"
    )
    mismatches = guard.coverage_mismatches(
        [], missing, {}, guard._shell_path_in_scope
    )
    assert mismatches["stale"] == ["tests/test_missing.sh"], mismatches
    print("PASS: shell workflow parser allows comments and explicit bash entries")


def test_python_fixture_parser():
    tests = parse_python_fixture(
        "set -euo pipefail\n"
        "for f in \\\n./benchmark/test_one.py; do\n"
        "  echo \"== python $f\"\n"
        "  python \"$f\"\n"
        "done"
    )
    assert tests == ["benchmark/test_one.py"], tests

    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        try:
            parse_python_fixture(
                "for f in benchmark/test_one.py; do\n  true\ndone"
            )
        except SystemExit as exc:
            assert exc.code == 2, exc.code
        else:
            raise AssertionError("a Python loop that does not run its tests must fail")
    assert "must invoke" in stderr.getvalue(), stderr.getvalue()
    print("PASS: Python workflow loop must invoke each normalized test path")


def test_missing_pyyaml_is_fatal():
    result = subprocess.run(
        [sys.executable, "-S", str(GUARD_PATH)],
        cwd=GUARD_PATH.parent.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2, result
    assert "PyYAML is required" in result.stderr, result.stderr
    assert "Traceback" not in result.stderr, result.stderr
    print("PASS: missing PyYAML exits 2 with a clear fatal error")


def test_exclusion_configuration_type():
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        try:
            guard._validate_exclusions([], "EXCLUDED_TESTS")
        except SystemExit as exc:
            assert exc.code == 2, exc.code
        else:
            raise AssertionError("a non-mapping exclusion configuration must fail")
    assert "must be a mapping" in stderr.getvalue(), stderr.getvalue()
    assert "Traceback" not in stderr.getvalue(), stderr.getvalue()

    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        try:
            guard._validate_exclusions(
                {None: "invalid key", "tests/test_one.sh": "valid key"},
                "EXCLUDED_SHELL_TESTS",
            )
        except SystemExit as exc:
            assert exc.code == 2, exc.code
        else:
            raise AssertionError("a non-string exclusion path must fail")
    assert "nonempty string test paths" in stderr.getvalue(), stderr.getvalue()
    assert "Traceback" not in stderr.getvalue(), stderr.getvalue()
    print("PASS: malformed exclusion configuration fails cleanly")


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


def test_nested_shell_tests_in_scope():
    for path in (
        "benchmark/test_one.sh",
        "tests/test_two.sh",
        "tests/unit/test_demo.sh",
        "benchmark/sub/deeper/test_three.sh",
    ):
        assert guard._shell_path_in_scope(path), path
    for path in (
        "scripts/test_wrong.sh",
        "testsuite/test_prefix.sh",
        "tests/unit/helper.sh",
        "tests/unit/test_demo.py",
        "tests/../scripts/test_demo.sh",
        "benchmark/sub/../../scripts/test_demo.sh",
        "tests/unit/../test_demo.sh",
    ):
        assert not guard._shell_path_in_scope(path), path
    mismatches = guard.coverage_mismatches(
        [], ["tests/../scripts/test_demo.sh"], {}, guard._shell_path_in_scope
    )
    assert mismatches["out_of_scope"] == ["tests/../scripts/test_demo.sh"], mismatches

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        nested = root / "tests" / "unit" / "test_demo.sh"
        nested.parent.mkdir(parents=True)
        nested.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "tests/unit/test_demo.sh"], cwd=root, check=True
        )
        with mock.patch.object(guard, "REPO_ROOT", root):
            discovered = guard.discovered_shell_tests()
        assert discovered == ["tests/unit/test_demo.sh"], discovered

    stdout = io.StringIO()
    with mock.patch.object(guard, "discovered_python_tests", return_value=[]), \
            mock.patch.object(guard, "configured_python_tests", return_value=[]), \
            mock.patch.object(
                guard, "discovered_shell_tests", return_value=discovered
            ), \
            mock.patch.object(guard, "configured_shell_tests", return_value=[]), \
            contextlib.redirect_stdout(stdout):
        result = guard.main()
    output = stdout.getvalue()
    assert result == 1, output
    assert "[SHELL MISSING]" in output, output
    assert "tests/unit/test_demo.sh" in output, output

    mismatches = guard.coverage_mismatches(
        discovered, discovered, {}, guard._shell_path_in_scope
    )
    assert not any(mismatches.values()), mismatches
    print("PASS: nested shell tests are discovered and must be listed in CI")


def test_tests_outside_list_steps_are_fatal():
    workflow_text = f"""
jobs:
  tests:
    steps:
      - name: Check test list coverage
        run: python tests/validate_ci_test_coverage.py
      - name: Check shell syntax
        run: for f in benchmark/*.sh tests/*.sh; do bash -n "$f"; done
      - name: {guard.PYTHON_WORKFLOW_STEP}
        run: python benchmark/test_listed.py
      - name: Run report tests
        run: python docs/report/test_report.py
      - name: Run extra shell test
        run: |
          set -euo pipefail
          # moved docs/report/test_moved.py into the list
          echo "see docs/report/test_moved.py"
          bash -n tests/test_extra.sh
          python tools/report.py  # replaces docs/report/test_old.py
          bash ./tests/test_extra.sh
      - name: Discover report tests
        run: python3 -m unittest discover -s docs/report
      - name: Discover from the report folder
        run: cd docs/report && python -m pytest -q
"""
    with tempfile.TemporaryDirectory() as tmp:
        workflow = Path(tmp) / "workflow.yml"
        workflow.write_text(workflow_text, encoding="utf-8")
        with mock.patch.object(guard, "WORKFLOW", workflow):
            assert guard.tests_in_other_steps() == [
                ("Run report tests", "docs/report/test_report.py"),
                ("Run extra shell test", "tests/test_extra.sh"),
                (
                    "Discover report tests",
                    "python3 -m unittest discover -s docs/report",
                ),
                ("Discover from the report folder", "python -m pytest -q"),
            ]
            stderr = io.StringIO()
            try:
                with contextlib.redirect_stderr(stderr):
                    guard.main()
            except SystemExit as exc:
                assert exc.code == 2, exc.code
            else:
                raise AssertionError("expected guard configuration failure")
    report = stderr.getvalue()
    assert "docs/report/test_report.py in step 'Run report tests'" in report, report
    assert "tests/test_extra.sh in step 'Run extra shell test'" in report, report
    assert "python3 -m unittest discover" in report, report
    print("PASS: a test run outside the shared lists fails the guard")


def test_python_scope_includes_docs_and_tests():
    nested = "docs/report/test_report.py"
    assert guard._python_path_in_scope(nested)
    assert guard._python_path_in_scope("tests/test_report.py")
    assert not guard._python_path_in_scope("scripts/test_report.py")
    mismatches = guard.coverage_mismatches(
        [nested], [], {}, guard._python_path_in_scope
    )
    assert mismatches["missing"] == [nested], mismatches
    print("PASS: Python tests under docs/ and tests/ must be listed")


def test_shell_tests_under_docs_in_scope():
    nested = "docs/report/test_report.sh"
    assert guard._shell_path_in_scope(nested)
    assert not guard._shell_path_in_scope("docs/report/run.sh")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        test_file = root / nested
        test_file.parent.mkdir(parents=True)
        test_file.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
        subprocess.run(["git", "add", nested], cwd=root, check=True)
        with mock.patch.object(guard, "REPO_ROOT", root):
            discovered = guard.discovered_shell_tests()
    assert discovered == [nested], discovered

    unlisted = guard.coverage_mismatches(
        discovered, [], {}, guard._shell_path_in_scope
    )
    assert unlisted["missing"] == [nested], unlisted
    listed = guard.coverage_mismatches(
        discovered, discovered, {}, guard._shell_path_in_scope
    )
    assert not any(listed.values()), listed
    print("PASS: shell tests under docs/ are discovered and must be listed in CI")


def test_python_tests_under_tests_dir_in_scope():
    for path in (
        "benchmark/test_one.py",
        "docs/report/test_report.py",
        "tests/test_two.py",
        "tests/unit/test_demo.py",
        "benchmark/sub/deeper/test_three.py",
    ):
        assert guard._python_path_in_scope(path), path
    for path in (
        "scripts/test_wrong.py",
        "testsuite/test_prefix.py",
        "tests/unit/helper.py",
        "tests/unit/test_demo.sh",
        "tests/../scripts/test_demo.py",
        "benchmark/sub/../../scripts/test_demo.py",
    ):
        assert not guard._python_path_in_scope(path), path

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        py_test = root / "tests" / "test_from_tests_dir.py"
        py_test.parent.mkdir(parents=True)
        py_test.write_text("assert True\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "tests/test_from_tests_dir.py"], cwd=root, check=True
        )
        with mock.patch.object(guard, "REPO_ROOT", root):
            discovered = guard.discovered_python_tests()
        assert discovered == ["tests/test_from_tests_dir.py"], discovered

    stdout = io.StringIO()
    with mock.patch.object(
                guard, "discovered_python_tests", return_value=discovered
            ), \
            mock.patch.object(guard, "configured_python_tests", return_value=[]), \
            mock.patch.object(guard, "discovered_shell_tests", return_value=[]), \
            mock.patch.object(guard, "configured_shell_tests", return_value=[]), \
            contextlib.redirect_stdout(stdout):
        result = guard.main()
    output = stdout.getvalue()
    assert result == 1, output
    assert "[PYTHON MISSING]" in output, output
    assert "tests/test_from_tests_dir.py" in output, output

    mismatches = guard.coverage_mismatches(
        discovered, discovered, {}, guard._python_path_in_scope
    )
    assert not any(mismatches.values()), mismatches
    print("PASS: Python tests under tests/ are discovered and must be listed in CI")


def main():
    test_shell_fixture_parser()
    test_python_fixture_parser()
    test_missing_pyyaml_is_fatal()
    test_exclusion_configuration_type()
    test_shell_mismatch_classes()
    test_shell_mismatch_exit_and_diagnostics()
    test_shell_exclusion_policy()
    test_nested_shell_tests_in_scope()
    test_tests_outside_list_steps_are_fatal()
    test_python_scope_includes_docs_and_tests()
    test_shell_tests_under_docs_in_scope()
    test_python_tests_under_tests_dir_in_scope()
    print("\nAll CI test coverage guard tests passed.")


if __name__ == "__main__":
    main()
