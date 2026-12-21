# OpenMS Benchmarking

- Run every PR check, the same set as `.github/workflows/pr-checks.yml`:
  `bash tests/run_pr_checks.sh`
- Details of each check: `AGENTS.md` → "Checks Before a Pull Request"

## AI Policy

Follow the [OpenMS AI Policy](https://openms.de/ai-policy/) (summary in
`AGENTS.md` → "AI Contribution Policy"):

- The human contributor is accountable: they must understand, review and test
  every change you make, so keep changes small, explained and checked.
- Commits with substantial AI work carry a `Co-authored-by:` trailer; lighter
  AI use gets an `Assisted-by:` trailer.
- In PRs, tick the AI disclosure box of `PULL_REQUEST_TEMPLATE.md` and state
  the design intent and rationale for significant changes.
- Never act as the sole or final judge of a contribution or of a person's
  standing in the community.

## Guidelines

- Read `README.md` before changing a runner, a workflow or the report input
  layout: it explains the definition -> runner -> normalize -> render flow.
- Generated run JSONs live on the `benchmark-results` branch. Never add them
  to `main`.
- Keep new Python tooling standard-library only.
- When a check fails, find the cause before changing expected values.
- Do not add a new test file without registering it in
  `.github/workflows/pr-checks.yml`.
