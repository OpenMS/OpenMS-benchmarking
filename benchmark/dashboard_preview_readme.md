# OpenMS benchmark dashboard preview

Dashboard generated from **pull request #@PR_NUMBER@** of @REPO_SLUG@
(head commit `@HEAD_SHA@`, base `@BASE_SHA@`, last updated @GENERATED_AT@).

This is a **PR preview artifact, not the published site**. It is built from the
pull request's own code plus the real stored results: the union of the
historical runs on `main` (`benchmark/results/`) and the generated runs on the
`benchmark-results` data branch. Nothing here is deployed, and the production
GitHub Pages site is unaffected.

## How to view it

1. Open the workflow run that produced this artifact:
   @RUN_URL@
2. Scroll to the **Artifacts** section at the bottom of that run page.
3. Download `openms-dashboard-preview.zip`.
4. Extract the zip; it contains `dashboard.html` and this README.
5. Open `dashboard.html` in any web browser (double-click it, or use
   `xdg-open dashboard.html` on Linux / `open dashboard.html` on macOS).
   No server or network access is needed: the page is self-contained.

The artifact is kept for 14 days. Every push to the pull request rebuilds it and
replaces the previous download (same artifact name; the newest run wins), so
always download from the most recent run of the "Dashboard preview" workflow.

## What the page shows

The same three views as the production dashboard:

- **Latest** — one card per benchmark / dataset / runtime-source series:
  provenance, identification yield first, then verdict/correctness, then
  runtime and peak RSS as supporting context.
- **History** — small multiples of wall time, peak RSS and the most relevant
  recorded benchmark metric, positioned at real run timestamps. Missing values
  are gaps and are never interpolated.
- **All runs** — every OpenMS run plus the ProteoBench reference results, with
  benchmark and dataset filters and a visible row counter.

SOURCE builds and PACKAGE `.deb` runs are separate series: they are never
merged, compared or ranked against each other, and no cross-tool ranking is
computed. Identification yield is shown only where a stored result records it;
where it does not, the page says *unavailable* rather than 0.

## Regenerate locally

The page is static, so it can be rebuilt from a checkout:

```
python3 benchmark/dashboard_generate.py --results-dir benchmark/results --out dashboard.html
```
