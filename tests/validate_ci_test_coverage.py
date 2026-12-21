#!/usr/bin/env python3
"""CI test coverage guard for the lightweight PR checks.

The guard compares tracked test files with the explicit test lists in
``.github/workflows/pr-checks.yml``. It covers both Python tests under
``benchmark/`` and shell contract tests directly under ``benchmark/`` or
``tests/``. A new test therefore turns CI red until it is either listed in
the workflow or deliberately excluded below with a reason.

This script never runs tests. The workflow is parsed with PyYAML. Only
``jobs`` is read because YAML 1.1 loads the top level ``on`` key as boolean
``True`` rather than the string ``"on"``.

Two list modes serve the same lists to other tools, so a local runner runs
exactly what CI runs:

    validate_ci_test_coverage.py --list-python
    validate_ci_test_coverage.py --list-shell

They print one test path per line on stdout and still exit non-zero when the
workflow and the tracked test files disagree. The full report goes to stderr
only on a mismatch, so the list stays clean.

Exit codes: 0 = in agreement, 1 = coverage mismatch, 2 = guard could not run.
"""

import contextlib
import re
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ModuleNotFoundError:
    print(
        "ERROR: PyYAML is required to parse the CI workflow; install PyYAML",
        file=sys.stderr,
    )
    raise SystemExit(2) from None

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "pr-checks.yml"
PYTHON_WORKFLOW_STEP = "Run Python test suites"
SHELL_WORKFLOW_STEP = "Run shell contract tests"
PYTHON_SCOPE_DIR = "benchmark"
SHELL_SCOPE_DIRS = ("benchmark", "tests")
SHELL_OPERATOR_RE = re.compile(r"[|&;<>`$()]")
SHELL_PATH_SYNTAX_RE = re.compile(r"[*?\[\]{}'\"]")

# Deliberate exclusions: tracked test files intentionally omitted from the
# lightweight PR CI. Each entry must have a nonempty reason. Exclusions are
# printed on every run so they never become invisible policy.
EXCLUDED_TESTS = {
    # "benchmark/test_example.py": "requires OpenMS binaries and reference data",
}
EXCLUDED_SHELL_TESTS = {
    # "tests/test_example.sh": "requires a service unavailable in PR CI",
}


def fatal(message):
    """Guard could not run (exit 2), distinct from a coverage mismatch (1)."""
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(2)


def _git_ls_files(scope_dirs):
    """Return tracked paths below scope_dirs, or exit 2 when git fails."""
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z", "--", *(f"{d}/" for d in scope_dirs)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        fatal("git is not available on PATH")
    except subprocess.CalledProcessError as exc:
        fatal(f"git ls-files failed: {exc.stderr.strip()}")
    return [path for path in result.stdout.split("\0") if path]


def discovered_python_tests():
    """Tracked test_*.py files under benchmark/, including nested paths."""
    return sorted(
        path
        for path in _git_ls_files((PYTHON_SCOPE_DIR,))
        if path.endswith(".py")
        and Path(path).name.startswith("test_")
        and (REPO_ROOT / path).is_file()
    )


def discovered_shell_tests():
    """Tracked benchmark/test_*.sh and tests/test_*.sh contract tests."""
    return sorted(
        path
        for path in _git_ls_files(SHELL_SCOPE_DIRS)
        if _shell_path_in_scope(path) and (REPO_ROOT / path).is_file()
    )


def _workflow_steps():
    if not WORKFLOW.is_file():
        fatal(f"workflow not found: {WORKFLOW}")
    try:
        doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        steps = doc["jobs"]["tests"]["steps"]
    except yaml.YAMLError as exc:
        fatal(f"cannot parse {WORKFLOW.name}: {exc}")
    except (KeyError, TypeError) as exc:
        fatal(f"unexpected structure in {WORKFLOW.name} (jobs.tests.steps): {exc!r}")
    if not isinstance(steps, list):
        fatal(f"unexpected structure in {WORKFLOW.name}: jobs.tests.steps is not a list")
    return steps


def _named_step(name):
    matches = [
        step
        for step in _workflow_steps()
        if isinstance(step, dict) and step.get("name") == name
    ]
    if not matches:
        fatal(f"no step named {name!r} in {WORKFLOW.name}")
    if len(matches) > 1:
        fatal(f"more than one step named {name!r} in {WORKFLOW.name}")
    return matches[0]


def configured_python_tests():
    """Python paths in a loop whose body invokes exactly ``python \"$f\"``."""
    step = _named_step(PYTHON_WORKFLOW_STEP)
    run = step.get("run")
    if not isinstance(run, str):
        fatal(f"step {PYTHON_WORKFLOW_STEP!r} has no run block")
    match = re.search(r"for\s+f\s+in(.*?);?\s*do\b", run, re.DOTALL)
    if not match:
        fatal(
            f"no 'for f in ...; do' test list found in step "
            f"{PYTHON_WORKFLOW_STEP!r}"
        )
    loop_tail = run[match.end() :]
    done = re.search(r"^\s*done\s*$", loop_tail, re.MULTILINE)
    if not done:
        fatal(f"no closing 'done' found in step {PYTHON_WORKFLOW_STEP!r}")
    loop_body = loop_tail[: done.start()]
    if not any(
        re.fullmatch(r'python\s+"\$f"', line.strip())
        for line in loop_body.splitlines()
    ):
        fatal(
            f"the test loop in step {PYTHON_WORKFLOW_STEP!r} must invoke "
            "'python \"$f\"' on its own line"
        )
    entries = [
        token.rstrip(";") for token in match.group(1).replace("\\", " ").split()
    ]
    tests = [
        _normalize_workflow_path(entry)
        for entry in entries
        if entry.endswith(".py")
    ]
    if not tests:
        fatal(
            f"the test list in step {PYTHON_WORKFLOW_STEP!r} contains no .py entries"
        )
    return tests


def configured_shell_tests():
    """Shell paths in the workflow's explicit ``bash <path>`` commands.

    The accepted shape is intentionally narrow. Full-line comments are
    allowed, followed by an optional exact ``set -euo pipefail`` line. Every
    other nonblank line must be one ``bash <path>`` command. Inline comments,
    alternate ``set`` flags such as ``set -eu``, backslash continuations,
    loops, ``sh`` invocations, pipelines, flags, and other commands are guard
    configuration errors rather than input that could be parsed ambiguously.
    """
    step = _named_step(SHELL_WORKFLOW_STEP)
    if step.get("shell") != "bash":
        fatal(f"step {SHELL_WORKFLOW_STEP!r} must declare shell: bash")
    run = step.get("run")
    if not isinstance(run, str):
        fatal(f"step {SHELL_WORKFLOW_STEP!r} has no run block")

    commands = [
        line.strip()
        for line in run.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if commands and commands[0] == "set -euo pipefail":
        commands = commands[1:]
    if not commands:
        fatal(f"step {SHELL_WORKFLOW_STEP!r} contains no bash test entries")

    tests = []
    for command in commands:
        match = re.fullmatch(r"bash\s+([^\s]+)", command)
        if not match:
            fatal(
                f"unexpected command in step {SHELL_WORKFLOW_STEP!r}: {command!r}; "
                "expected one 'bash <test-path>' command per line"
            )
        test_path = match.group(1)
        if test_path.startswith("-"):
            fatal(
                f"unexpected bash flag in step {SHELL_WORKFLOW_STEP!r}: "
                f"{command!r}; expected one plain test path after 'bash'"
            )
        if "\\" in test_path:
            fatal(
                f"unexpected backslash continuation in step "
                f"{SHELL_WORKFLOW_STEP!r}: {command!r}; expected one plain "
                "test path after 'bash'"
            )
        if SHELL_OPERATOR_RE.search(test_path):
            fatal(
                f"unexpected shell operator in step {SHELL_WORKFLOW_STEP!r}: "
                f"{command!r}; expected one plain test path after 'bash'"
            )
        if test_path.startswith("~") or SHELL_PATH_SYNTAX_RE.search(test_path):
            fatal(
                f"unexpected shell path syntax in step {SHELL_WORKFLOW_STEP!r}: "
                f"{command!r}; expected one plain test path after 'bash'"
            )
        tests.append(_normalize_workflow_path(test_path))
    return tests


def _normalize_workflow_path(path):
    """Return a workflow path without redundant leading ``./`` segments."""
    while path.startswith("./"):
        path = path[2:]
    return path


def _python_path_in_scope(path):
    return path.startswith(f"{PYTHON_SCOPE_DIR}/") and path.endswith(".py")


def _shell_path_in_scope(path):
    candidate = Path(path)
    return (
        candidate.parent.as_posix() in SHELL_SCOPE_DIRS
        and candidate.name.startswith("test_")
        and candidate.suffix == ".sh"
    )


def _validate_exclusions(exclusions, label):
    if not isinstance(exclusions, dict):
        fatal(f"{label} must be a mapping of test paths to exclusion reasons")
    for path, reason in exclusions.items():
        if not isinstance(path, str) or not path.strip():
            fatal(f"{label} keys must be nonempty string test paths")
        if not isinstance(reason, str) or not reason.strip():
            fatal(f"{label} entry {path!r} must have a nonempty reason")


def coverage_mismatches(expected, configured, exclusions, in_scope):
    """Return the mismatch classes shared by both test languages."""
    return {
        "missing": sorted(
            path
            for path in expected
            if path not in configured and path not in exclusions
        ),
        "stale": sorted(
            {path for path in configured if in_scope(path) and path not in expected}
        ),
        "duplicates": sorted(
            {path for path in configured if configured.count(path) > 1}
        ),
        "out_of_scope": sorted({path for path in configured if not in_scope(path)}),
        "stale_exclusions": sorted(
            path for path in exclusions if path not in expected
        ),
        "redundant_exclusions": sorted(set(configured) & set(exclusions)),
    }


def _report_group(language, expected, configured, exclusions, mismatches, step_name):
    print(f"== {language} tests ==")
    print(f"discovered: {len(expected)} tracked test file(s)")
    print(f"configured: {len(configured)} entries in the {step_name!r} step")
    print(f"excluded:   {len(exclusions)} deliberate exclusions")
    for path, reason in sorted(exclusions.items()):
        print(f"  [excluded] {path} - {reason}")
    print()

    hints = {
        "missing": f"add it to {step_name!r}, or record a reason in the exclusion map",
        "stale": "remove or correct the workflow entry",
        "duplicates": "remove the duplicate workflow entry",
        "out_of_scope": "only test paths in this guard's scope may be listed",
        "stale_exclusions": "remove the exclusion or restore the tracked test file",
        "redundant_exclusions": (
            "remove the exclusion because this test is already listed in the workflow"
        ),
    }
    labels = {
        "missing": "MISSING",
        "stale": "STALE",
        "duplicates": "DUPLICATE",
        "out_of_scope": "OUT-OF-SCOPE",
        "stale_exclusions": "STALE-EXCLUSION",
        "redundant_exclusions": "REDUNDANT-EXCLUSION",
    }
    for key in (
        "missing",
        "stale",
        "duplicates",
        "out_of_scope",
        "stale_exclusions",
        "redundant_exclusions",
    ):
        paths = mismatches[key]
        if paths:
            print(f"[{language.upper()} {labels[key]}]")
            for path in paths:
                print(f"  {path}")
            print(f"  hint: {hints[key]}")
            print()


LIST_MODES = {"--list-python": "python", "--list-shell": "shell"}
USAGE = "usage: validate_ci_test_coverage.py [--list-python | --list-shell]"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    mode = None
    if argv:
        if len(argv) != 1 or argv[0] not in LIST_MODES:
            print(USAGE, file=sys.stderr)
            return 2
        mode = LIST_MODES[argv[0]]

    _validate_exclusions(EXCLUDED_TESTS, "EXCLUDED_TESTS")
    _validate_exclusions(EXCLUDED_SHELL_TESTS, "EXCLUDED_SHELL_TESTS")

    python_expected = discovered_python_tests()
    python_configured = configured_python_tests()
    shell_expected = discovered_shell_tests()
    shell_configured = configured_shell_tests()

    python_mismatches = coverage_mismatches(
        python_expected, python_configured, EXCLUDED_TESTS, _python_path_in_scope
    )
    shell_mismatches = coverage_mismatches(
        shell_expected,
        shell_configured,
        EXCLUDED_SHELL_TESTS,
        _shell_path_in_scope,
    )

    problems = sum(len(paths) for paths in python_mismatches.values())
    problems += sum(len(paths) for paths in shell_mismatches.values())

    # In a list mode stdout carries the bare list, so the human report goes to
    # stderr, and only when there is something to repair.
    stream = sys.stderr if mode and problems else sys.stdout
    if mode and not problems:
        stream = None
    if stream is not None:
        with contextlib.redirect_stdout(stream):
            print("== CI test coverage guard ==")
            _report_group(
                "Python",
                python_expected,
                python_configured,
                EXCLUDED_TESTS,
                python_mismatches,
                PYTHON_WORKFLOW_STEP,
            )
            _report_group(
                "Shell",
                shell_expected,
                shell_configured,
                EXCLUDED_SHELL_TESTS,
                shell_mismatches,
                SHELL_WORKFLOW_STEP,
            )
            if problems:
                print(f"RESULT: FAIL - {problems} problem(s)")
            else:
                total = len(python_expected) + len(shell_expected)
                excluded = len(EXCLUDED_TESTS) + len(EXCLUDED_SHELL_TESTS)
                print(
                    f"RESULT: OK - all {total} discovered test file(s) are "
                    f"accounted for ({excluded} excluded)"
                )

    if problems:
        return 1

    if mode == "python":
        for path in python_configured:
            print(path)
    elif mode == "shell":
        for path in shell_configured:
            print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
