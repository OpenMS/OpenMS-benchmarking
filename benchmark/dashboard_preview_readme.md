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

The same four views as the production dashboard:

- **Latest** — one card per benchmark / dataset / runtime-source /
  configuration series: every metric the latest run records, with its label
  and unit, plus commit, date and status.
- **History** — one chart per metric the series records (identification,
  quantification, runtime or peak RSS), against the real run dates. Every run
  is one dot on the line; hover a dot or press Tab to focus it for its value,
  commit, run, configuration and status. A switch picks the detail: every run,
  or one dot for each group of five runs, which keeps a long history readable.
  A page with more than 40 runs opens summarised; a short one opens with every
  run. A grouped dot gives the middle value, the run count, the date span and
  the value range. Missing values are gaps and are never interpolated.
- **Table** — every OpenMS run plus the ProteoBench reference results, with
  dataset and benchmark filters and a visible row counter. The columns are
  plain headings: a click does nothing, and the rows keep their stored order.
  A column appears for each metric at least one listed row records.
- **Quantification** — the reference results that store metric values, built
  from the same metric definitions as every other view, plus box plots.
  One figure per OpenMS result that stores a `quantification` block: the spread
  of the per-precursor absolute log2 error, one box per species and one for all
  precursors. `benchmark/report/report_generate.py proteobench --intermediate
  <csv>` writes that block as a five-number summary (min, q1, median, q3, max)
  at the same cutoff as the headline metric, so the page draws stored numbers
  and computes nothing. A second chart shows one box per software over the
  stored ProteoBench submissions (the same files
  `benchmark/proteobench_compare.py` reads); each box there is the spread of the
  stored median absolute log2 error over one software's submissions, because a
  submission stores one value per parcel, not one per precursor. Only stored
  values are shown; the page never estimates a missing measurement.

All views read one small metric table in `benchmark/dashboard_generate.py`
(key, label, unit, better direction, format, one-line description). A new
metric needs one entry there and one line in the script that records it.

The page has a dark and a light theme. It follows the system setting first,
and the button in the top-right corner switches themes and remembers the choice
in the browser.

SOURCE builds and PACKAGE `.deb` runs are separate series, and so are runs
with a different configuration: they are never merged, compared or ranked
against each other, and no cross-tool ranking is computed. A metric is shown
only where a stored result records it; where it does not, the page says
*not recorded* rather than 0.

## Regenerate locally

The page is static, so it can be rebuilt from a checkout:

```
python3 benchmark/dashboard_generate.py --results-dir benchmark/results --out dashboard.html
```
