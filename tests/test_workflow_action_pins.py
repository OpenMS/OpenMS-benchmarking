#!/usr/bin/env python3
"""Every remote action in .github/workflows/*.yml must be pinned to a commit SHA.

A version tag such as ``actions/checkout@v6`` can move after review, so the
code that runs in CI would no longer be the code that was reviewed. Each
remote ``uses:`` line must name a full 40-character commit SHA followed by a
``# v...`` comment with the human-readable version, for example::

    uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803 # v6.1.0

Local actions (``./path``) and reusable workflows from this repository are
exempt. Dependabot (.github/dependabot.yml) keeps the pins current.
"""

import re
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_DIR = REPO_ROOT / ".github" / "workflows"
THIS_REPO = "openms/openms-benchmarking"

USES_RE = re.compile(r"^\s*(?:-\s+)?uses:\s*(?P<value>.*?)\s*$")
PINNED_RE = re.compile(
    r"""^["']?[^\s@"']+@[0-9a-f]{40}["']?\s+#\s*v\d\S*(?:\s.*)?$"""
)


def _is_exempt(ref):
    ref = ref.strip("\"'")
    if ref.startswith("./"):
        return True
    return ref.lower().startswith(THIS_REPO + "/.github/workflows/")


def unpinned_uses(workflow_dir):
    """Return (file name, line number, line) for each unpinned remote action."""
    problems = []
    for path in sorted(workflow_dir.glob("*.yml")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            match = USES_RE.match(line)
            if not match:
                continue
            value = match.group("value")
            if _is_exempt(value.split()[0] if value else value):
                continue
            if not PINNED_RE.match(value):
                problems.append((path.name, number, line.strip()))
    return problems


def _check_fixture(text):
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "wf.yml").write_text(text, encoding="utf-8")
        return unpinned_uses(Path(tmp))


def test_repository_workflows_are_pinned():
    assert WORKFLOW_DIR.is_dir(), f"missing {WORKFLOW_DIR}"
    assert list(WORKFLOW_DIR.glob("*.yml")), "no workflows found"
    problems = unpinned_uses(WORKFLOW_DIR)
    details = "\n".join(f"  {name}:{number}: {line}" for name, number, line in problems)
    assert not problems, (
        "remote actions must be pinned to a 40-hex commit SHA with a "
        f"'# v...' comment:\n{details}"
    )


def test_pinned_forms_pass():
    sha = "d23441a48e516b6c34aea4fa41551a30e30af803"
    assert _check_fixture(
        "steps:\n"
        f"  - uses: actions/checkout@{sha} # v6.1.0\n"
        f"    uses: actions/cache@{sha}  #  v5\n"
        f"  - uses: 'owner/repo/sub/dir@{sha}' # v1.2.3 extra note\n"
    ) == []


def test_unpinned_forms_fail():
    sha = "d23441a48e516b6c34aea4fa41551a30e30af803"
    problems = _check_fixture(
        "steps:\n"
        "  - uses: actions/checkout@v6\n"
        f"  - uses: actions/checkout@{sha}\n"
        f"  - uses: actions/checkout@{sha[:12]} # v6.1.0\n"
        f"  - uses: actions/checkout@{sha.upper()} # v6.1.0\n"
        f"  - uses: actions/checkout@{sha} # main\n"
        "  - uses: actions/checkout@main # v6\n"
    )
    assert [number for _, number, _ in problems] == [2, 3, 4, 5, 6, 7], problems


def test_local_and_same_repo_references_are_exempt():
    assert _check_fixture(
        "jobs:\n"
        "  a:\n"
        "    uses: ./.github/workflows/benchmark.yml\n"
        "  b:\n"
        "    uses: OpenMS/OpenMS-benchmarking/.github/workflows/benchmark.yml@main\n"
        "    steps:\n"
        "      - uses: ./.github/actions/local\n"
    ) == []


if __name__ == "__main__":
    test_repository_workflows_are_pinned()
    test_pinned_forms_pass()
    test_unpinned_forms_fail()
    test_local_and_same_repo_references_are_exempt()
    print("4 tests passed")
