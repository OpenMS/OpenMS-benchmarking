# OpenMS Benchmarking Agent Notes

This file gives context and instructions to AI coding agents working on this
repository. It follows the [AGENTS.md](https://agents.md) standard.

## AI Contribution Policy

**Read the [OpenMS AI Policy](https://openms.de/ai-policy/) before
contributing.** It applies to every OpenMS repository, including this one. In
short:

- AI is a tool, not a contributor. The human contributor is the author and is
  fully accountable for the quality, license compliance and usefulness of the
  change. They must understand, review, test and be able to debug every
  AI-assisted change before submitting it. Make changes they can review:
  small, explained and checked.
- **Disclose AI use where authorship is recorded.** Substantial AI work (e.g.
  agentic tools like you) needs a `Co-authored-by:` trailer in the commit
  message. Lighter use should get an `Assisted-by:` trailer. Minor grammar or
  wording help needs no disclosure.
- Tick the AI disclosure box in `PULL_REQUEST_TEMPLATE.md`, and for
  significant changes give the design intent, rationale and expected behavior
  in the PR description. The human should be able to explain it in their own
  words.
- AI-assisted work is held to the same standards (correctness, security,
  maintainability, tests, documentation) as any other. Maintainers may close
  contributions that cost more to review than to write, or that the author
  cannot explain (labels `AI-needs-explanation`, `AI-guidelines-not-met`).
- Do not use AI as the sole or final judge of a contribution or of a person's
  standing in the community.

## Critical Constraints

**NEVER do these things:**

- Commit secrets, credentials or `.env` files.
- Commit generated benchmark runs to `main`. Run JSONs are written by the
  nightly workflow to the unprotected `benchmark-results` branch.
- Edit the stored run history under `benchmark/results/` or the reference
  results under `benchmark/results/tools/` by hand.
- Regenerate stored results, or relax a test, to make a failing check pass.
  Find the cause first.
- Add or replace a vendored fixture without recording its source, size and
  rationale in `benchmark/fixtures/PROVENANCE.md`.
- Change the result schema `openms-benchmarking/report/v2` or the provenance
  schema `openms-benchmarking/provenance/v1` without a version bump and a
  migration path.
- Skip the checks below when you change code.

## Checks Before a Pull Request

Run every check that `.github/workflows/pr-checks.yml` runs with one command:

```bash
bash tests/run_pr_checks.sh
```

The script runs `bash -n` on every script, `benchmark/validate_definitions.py`,
all Python test suites and all shell contract tests. It exits non-zero if any
check fails and prints a summary.

It cannot drift from CI, because it does not keep its own list. The test lists
come from `tests/validate_ci_test_coverage.py`, the guard that compares the
workflow with the tracked test files, through its `--list-python` and
`--list-shell` options. So a local run covers exactly the configured CI
entries: nested suites included, untracked files and documented exclusions
left out. If the workflow and the tracked tests disagree, the script stops
before it runs anything.

Needs `python3`, `bash` and `git`. `tests/test_id_validation.sh` and
`tests/test_dispatch_step.sh` also need `jq`; install it, or expect those two
to fail.

The full benchmark run needs the OpenMS binaries and is not expected locally:
the runners (`benchmark/run_*_benchmark.sh`) only run in CI or with a local
OpenMS build, as described in `README.md`.

## Conventions

- Python tooling under `benchmark/` uses the standard library only. The only
  test dependency is `PyYAML`, pinned in `pr-checks.yml`.
- A new test file must be registered in `.github/workflows/pr-checks.yml`
  (Python suite list or shell contract list). The coverage guard fails
  otherwise.
- Results and provenance must be reproducible: pin commit SHAs, byte sizes and
  SHA256 values; record values you cannot determine as JSON `null` instead of
  guessing them.
- Shell scripts run under `set -euo pipefail`. Keep them readable by
  BSD/macOS users where practical: no `sed -i` without a portable form, and no
  GNU-only flags in scripts that a contributor may run locally.
- Exit codes in the preparation scripts have meaning (2 = missing input or
  tool, 3 = integrity failure). Keep them consistent.

## Repository Layout

```
benchmark/definitions/     per-benchmark definitions (validated in CI)
benchmark/run_*.sh         runner scripts (Smoke, OpenSwath, ProSE/PeptDeep)
benchmark/report/          normalizer and renderer (stdlib only)
benchmark/fixtures/        vendored inputs (provenance: fixtures/PROVENANCE.md)
benchmark/results/         pinned reference results on main
tests/                     shell contract tests and the CI coverage guard
.github/workflows/         benchmark, nightly, pages and PR checks
```

## Resources

- [OpenMS AI Policy](https://openms.de/ai-policy/)
- [OpenMS](https://github.com/OpenMS/OpenMS) - the main repository
- [`README.md`](README.md) - architecture, runners, reporting and CI details
