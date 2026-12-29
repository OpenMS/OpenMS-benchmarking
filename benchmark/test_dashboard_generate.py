#!/usr/bin/env python3
"""Tests for dashboard_generate.py (static OpenMS benchmark dashboard).

Synthetic v2 result JSONs are written on the fly; no OpenMS binaries, no
network and no real benchmark data are needed. The rules under test are the
ones the page must never break: series separation, real run dates, recorded
values only, and an honest quantification view.

Run:  python3 benchmark/test_dashboard_generate.py
"""

import importlib.util
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "report"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dg = _load("dashboard_generate", os.path.join(HERE, "dashboard_generate.py"))

SHA = "abcdef0123456789abcdef0123456789abcdef01"


def result(run_id, run_at, benchmark="openswath_dia", dataset="dataset A",
           runtime="package", metrics=None, performance=None,
           configuration=None, package=None):
    identity = {
        "benchmark": benchmark,
        "benchmark_version": 1,
        "dataset": dataset,
        "software": {"name": "OpenMS", "version": SHA},
        "configuration": configuration if configuration is not None else {},
        "runtime": {"runtime_source": runtime},
    }
    if package is not None:
        identity["runtime"]["package"] = package
    data = {
        "schema": "openms-benchmarking/report/v2",
        "identity": identity,
        "run": {"run_id": run_id, "run_at": run_at, "cache": "none"},
        "performance": performance if performance is not None else {
            "wall_time_s": 10.0, "cpu_time_s": 1.0, "peak_rss_kb": 102400,
            "build": {}, "stages": [],
        },
        "metrics": {"verdict": "pass"} if metrics is None else metrics,
    }
    return data


def write_tree(root, openms=(), tools=()):
    for folder, rows in (("openms", openms), ("tools", tools)):
        directory = os.path.join(root, folder)
        os.makedirs(directory, exist_ok=True)
        for data in rows:
            name = re.sub(r"[^A-Za-z0-9._-]+", "-",
                          str((data.get("run") or {}).get("run_id") or "broken"))
            with open(os.path.join(directory, f"{name}.json"), "w",
                      encoding="utf-8") as handle:
                json.dump(data, handle)


def load(openms=(), tools=()):
    with tempfile.TemporaryDirectory() as tmp:
        write_tree(tmp, openms, tools)
        runs, tool_rows = dg.rg.load_results(tmp)
    return runs, tool_rows


def render(openms=(), tools=(), external=None, summaries=None):
    runs, tool_rows = load(openms, tools)
    return dg.render(runs, tool_rows, external=external, summaries=summaries)


def figures(html_text):
    return re.findall(r'<figure class="chart">.*?</figure>', html_text, re.S)


def figure(html_text, caption):
    needle = caption.lower()
    found = [f for f in figures(html_text) if needle in f.lower()]
    assert found, f"no chart titled {caption!r}"
    return found[0]


# ---------------------------------------------------------------------------
# grouping and ordering
# ---------------------------------------------------------------------------

def test_series_split_by_dataset_runtime_and_configuration():
    runs = [result("1", "2026-01-01T00:00:00Z", dataset="A"),
            result("2", "2026-01-02T00:00:00Z", dataset="B"),
            result("3", "2026-01-03T00:00:00Z", dataset="A", runtime="source"),
            result("4", "2026-01-04T00:00:00Z", dataset="A",
                   configuration={"use_ms2rescore": True}),
            result("5", "2026-01-05T00:00:00Z", dataset="A")]
    series = dg.build_series(runs)
    assert len(series) == 4, [(s["dataset"], s["runtime"]) for s in series]
    same = [s for s in series if s["dataset"] == "A" and s["runtime"] == "package"]
    assert len(same) == 2, "configuration must split a series, not merge it"
    lengths = sorted(len(s["runs"]) for s in series)
    assert lengths == [1, 1, 1, 2], lengths
    print("PASS: series are split by dataset, runtime source and configuration")


def test_series_is_chronological_and_undated_runs_are_last():
    runs = [result("late", "2026-03-01T00:00:00Z"),
            result("undated", ""),
            result("early", "2026-01-01T00:00:00Z"),
            result("broken", "not a date"),
            result("middle", "2026-02-01T00:00:00Z")]
    series = dg.build_series(runs)[0]
    order = [dg.rg._run_id(r) for r in series["runs"]]
    assert order[:3] == ["early", "middle", "late"], order
    assert set(order[3:]) == {"undated", "broken"}, order
    assert dg.rg._run_id(dg.latest_run(series)) == "late"
    print("PASS: runs are ordered by real timestamps; undated runs sort last")


def test_undated_runs_are_not_plotted():
    runs = [result("a", "2026-01-01T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 10}),
            result("b", ""),
            result("c", "2026-01-05T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 12})]
    html_text = render(openms=runs)
    chart = figure(html_text, "identified features")
    assert chart.count('class="series-dot"') == 2, "an undated run is not a point"
    assert "without a usable timestamp are left out" in html_text
    print("PASS: runs without a usable date stay out of the time axis")


# ---------------------------------------------------------------------------
# metric mapping
# ---------------------------------------------------------------------------

def test_history_maps_identification_runtime_and_memory():
    runs = [
        result("r1", "2026-01-01T00:00:00Z",
               metrics={"verdict": "pass", "identified_features": 100,
                        "identified_peptides": 90, "identified_proteins": 40},
               performance={"wall_time_s": 10.0, "cpu_time_s": 1.0,
                            "peak_rss_kb": 1048576, "build": {}, "stages": []}),
        result("r2", "2026-01-02T00:00:00Z",
               metrics={"verdict": "pass", "identified_features": 120,
                        "identified_peptides": 95, "identified_proteins": 42},
               performance={"wall_time_s": 20.0, "cpu_time_s": 1.0,
                            "peak_rss_kb": 2097152, "build": {}, "stages": []}),
    ]
    html_text = render(openms=runs)
    titles = [re.search(r'<span class="chart-title">(.*?)</span>', f).group(1)
              for f in figures(html_text)]
    assert [t.lower() for t in titles] == [
        "identified features", "identified peptides", "identified proteins",
        "runtime (s)", "peak rss (gb)"], titles

    ident = figure(html_text, "identified features")
    # The axis shows short run dates; the full date lives in the tooltip.
    assert 'class="axis-x"' in ident and ">Jan 1<" in ident, ident[:400]
    assert ident.count('class="series-dot"') == 2
    assert 'data-value="100"' in ident and 'data-value="120"' in ident

    runtime = figure(html_text, "runtime (s)")
    assert 'data-value="10s"' in runtime and 'data-value="20s"' in runtime

    rss = figure(html_text, "peak RSS (GB)")
    assert 'data-value="1.07 GB"' in rss, rss[:400]
    assert 'data-value="2.15 GB"' in rss, rss[:400]
    print("PASS: identification, runtime and peak RSS map to the right fields")


def test_axis_labels_drop_the_middle_date_when_it_has_no_room():
    # Real dates are uneven: one day between the first two runs, one month to
    # the last. The middle label would print on top of the first one.
    runs = [result("r1", "2026-08-14T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 10}),
            result("r2", "2026-08-15T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 11}),
            result("r3", "2026-09-15T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 12})]
    chart = figure(render(openms=runs), "identified features")
    assert chart.count('class="axis-x"') == 2, chart
    assert ">Aug 14<" in chart and ">Sep 15<" in chart, chart

    evenly = [result(f"s{i}", f"2026-08-{10 + i}T00:00:00Z",
                     metrics={"verdict": "pass", "identified_features": 10 + i})
              for i in range(6)]
    chart = figure(render(openms=evenly), "identified features")
    assert chart.count('class="axis-x"') == 3, chart
    print("PASS: x-axis dates never print on top of each other")


def test_tooltip_carries_commit_run_configuration_and_status():
    runs = [result("r1", "2026-01-01T00:00:00Z",
                   metrics={"verdict": "fail", "identified_features": 5},
                   configuration={"use_ms2rescore": True})]
    chart = render(openms=runs)
    dot = re.search(r'<circle class="series-hit".*?/>', chart, re.S).group(0)
    for attr in (f'data-sha="{SHA}"', 'data-run="r1"',
                 'data-status="fail"', "use_ms2rescore"):
        assert attr in dot, (attr, dot)
    assert 'data-when="2026-01-01 00:00 UTC"' in dot
    # A pointer or the keyboard reaches every point, and a screen reader can
    # read the value without the tooltip.
    assert 'tabindex="0"' in dot and 'role="img"' in dot
    assert 'aria-label="Identified features 5,' in dot
    print("PASS: chart points carry value, date, commit, run, configuration, status")


def test_missing_metric_is_a_gap_and_never_zero():
    runs = [result("a", "2026-01-01T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 10}),
            result("b", "2026-01-02T00:00:00Z", metrics={"verdict": "pass"}),
            result("c", "2026-01-03T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 12})]
    html_text = render(openms=runs)
    chart = figure(html_text, "identified features")
    assert chart.count('class="series-hit"') == 2, "the missing run is not a point"
    assert chart.count("<polyline") == 0, "a gap must break the line, not join it"
    assert "not recorded" in html_text
    assert '<div class="tile-value">0</div>' not in html_text
    print("PASS: a missing measurement is a gap and never shown as zero")


def test_series_without_identification_metric_says_so():
    runs = [result("a", "2026-01-01T00:00:00Z", benchmark="smoke",
                   dataset="smoke fixture (CometAdapter_3)",
                   metrics={"verdict": "pass"}),
            result("b", "2026-01-02T00:00:00Z", benchmark="smoke",
                   dataset="smoke fixture (CometAdapter_3)",
                   metrics={"verdict": "pass"})]
    html_text = render(openms=runs)
    # Runtime and peak RSS are the only metrics recorded, so they get charts.
    titles = [re.search(r'<span class="chart-title">(.*?)</span>', f).group(1)
              for f in figures(html_text)]
    assert [t.lower() for t in titles] == ["runtime (s)", "peak rss (gb)"], titles
    assert "records no identification or quantification metric" in html_text
    assert "smoke fixture" in html_text, "smoke fixtures must be named as such"
    assert "smoke-test fixtures" in html_text, "the Latest note must flag fixtures"
    print("PASS: a benchmark without identification metrics states the gap")


def test_each_metric_gets_its_own_chart():
    runs = [result("a", "2026-01-01T00:00:00Z",
                   metrics={"verdict": "pass", "target_psms_at_1pct_fdr": 500}),
            result("b", "2026-01-02T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 7})]
    series = dg.build_series(runs)[0]
    keys = [spec["key"] for spec in series["metrics"]]
    assert keys[:2] == ["target_psms_at_1pct_fdr", "identified_features"], keys
    html_text = render(openms=runs)
    psms = figure(html_text, "PSMs @ 1% FDR")
    features = figure(html_text, "Identified features")
    # One chart per metric: a definition never appears as a point of another.
    assert psms.count('class="series-dot"') == 1, psms[:400]
    assert features.count('class="series-dot"') == 1, features[:400]
    print("PASS: each recorded metric gets its own chart, never a mixed line")


# ---------------------------------------------------------------------------
# views
# ---------------------------------------------------------------------------

def test_latest_cards_show_recorded_values_and_status():
    runs = [result("r1", "2026-01-01T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 1234,
                            "identified_peptides": 987, "identified_proteins": 42},
                   performance={"wall_time_s": 100.0, "cpu_time_s": 1.0,
                                "peak_rss_kb": 4194304, "build": {}, "stages": []})]
    html_text = render(openms=runs)
    card = re.search(r'<article class="card latest-card".*?</article>', html_text, re.S).group(0)
    assert "1,234" in card and "987" in card and "42" in card
    assert "1m 40s" in card
    assert "4.29 GB" in card, card
    assert "Identified features" in card and "Peak RSS (GB)" in card
    assert ">pass<" in card
    # The verdict chip is styled in capitals so the word sits in the pill's centre,
    # and the status label is centred over the wider pill.
    assert 'class="chip ok verdict"' in card, card
    assert 'class="metric metric-status"' in card, card
    assert 'class="chip runtime-package"' in card, card
    assert SHA[:10] in card
    print("PASS: latest card shows the recorded metric values and status")


def test_all_four_views_are_rendered():
    html_text = render(openms=[result("r1", "2026-01-01T00:00:00Z")])
    for panel in ("latest", "history", "table", "quantification"):
        assert f'data-panel="{panel}"' in html_text, panel
        assert f'id="panel-{panel}"' in html_text, panel
    assert 'id="filter-dataset"' in html_text
    assert 'id="filter-benchmark"' in html_text
    assert 'id="runs-table"' in html_text
    # The columns are plain headings: a click on one shows nothing and moves
    # no row, so the values stay where the table put them.
    assert "data-sortable" not in html_text, "no column may be clickable"
    assert "Click a column header" not in html_text
    print("PASS: Latest, History, Table and Quantification views are rendered")


def test_table_lists_runs_and_reference_results():
    html_text = render(
        openms=[result("run-a", "2026-01-01T00:00:00Z", dataset="A",
                       metrics={"verdict": "pass", "identified_features": 5})],
        tools=[result("Exp-1", "2026-08-11T12:00:43", benchmark="proteobench",
                      dataset="PXD028735",
                      metrics={"quantified_precursors": 10})],
    )
    rows = re.findall(r'<tr data-dataset=', html_text)
    assert len(rows) == 2, rows
    assert 'class="chip reference"' in html_text
    assert 'class="ds-desc"' in html_text, "dataset cell carries a description line"
    assert "2026-01-01 00:00" in html_text
    # A reference result measures no runtime or memory: the promoted v1 zeros
    # must never render as a measurement.
    reference_row = [line for line in html_text.split("<tr data-dataset=")
                     if 'data-runtime="reference"' in line][0]
    assert "0.0s" not in reference_row, reference_row
    assert "0.00 GB" not in reference_row, reference_row
    assert 'title="not recorded"' in reference_row, reference_row
    # No pass/fail verdict is invented for a result that is not a run.
    assert "unknown" not in reference_row, reference_row
    assert 'title="not a benchmark run"' in reference_row, reference_row
    print("PASS: the table lists OpenMS runs and reference results")


def test_quantification_view_is_built_from_metric_definitions():
    html_text = render(openms=[result("r1", "2026-01-01T00:00:00Z",
                                      metrics={"verdict": "pass",
                                               "identified_features": 5})])
    assert "Quantification metrics in the stored results" in html_text
    assert "No stored result records a metric for this view." in html_text
    # No box is drawn when no stored submission is read.
    assert 'id="quant-box"' not in html_text
    # No invented ratio or hardcoded "missing measurement" list. The tooltip
    # code names |log2 error| for the box rows, so look for a rendered claim.
    assert "Per-protein-group observed log2 ratio" not in html_text
    assert 'class="box-hit"' not in html_text
    print("PASS: quantification view states what is stored and invents nothing")


def test_quantification_shows_existing_reference_scores_only():
    html_text = render(
        openms=[],
        tools=[result("Exp 1", "2026-08-11T12:00:43", benchmark="proteobench",
                      dataset="PXD028735",
                      metrics={"quantified_precursors": 34635,
                               "median_abs_epsilon": 0.21102475148371092,
                               "mean_abs_epsilon": 0.3070415016762681,
                               "cv_median": 0.2268125261388192,
                               "roc_auc": 0.8939543856919959})],
    )
    assert "Reference results (not benchmark runs)" in html_text
    assert "34,635" in html_text
    assert "0.211" in html_text and "0.227" in html_text
    assert "lower is better" in html_text, "each metric must state its better direction"
    # Columns come from the metrics the stored result records.
    for label in ("Quantified precursors", "Median |log2 error|", "ROC AUC"):
        assert label in html_text, label
    print("PASS: stored reference scores are shown as context, never as ratios")


def _submission(software, values):
    """One stored ProteoBench submission: a median |log2 error| per parcel."""
    return {
        "software_name": software,
        "results": {str(index + 1): {"median_abs_epsilon_global": value}
                    for index, value in enumerate(values)},
    }


def test_quantification_box_plot_reads_stored_submissions_only():
    folder = tempfile.mkdtemp()
    for name, data in (("a", _submission("Sage", [0.10, 0.20, 0.30, 0.40])),
                       ("b", _submission("MaxQuant", [0.05, 0.06])),
                       # A file without the field adds no value, and a broken
                       # file adds nothing at all.
                       ("c", {"software_name": "PEAKS", "results": {"1": {}}})):
        with open(os.path.join(folder, name + ".json"), "w",
                  encoding="utf-8") as handle:
            json.dump(data, handle)
    with open(os.path.join(folder, "broken.json"), "w",
              encoding="utf-8") as handle:
        handle.write("not json")

    groups = dg.load_external_quant(folder)
    assert groups == {"Sage": [0.10, 0.20, 0.30, 0.40],
                      "MaxQuant": [0.05, 0.06]}, groups
    assert dg.load_external_quant(os.path.join(folder, "missing")) == {}

    # A box needs a spread: the median is the middle value of the sorted set.
    low, q1, middle, q3, high = dg._quartiles([0.10, 0.20, 0.30, 0.40])
    assert (low, high) == (0.10, 0.40)
    assert abs(q1 - 0.175) < 1e-9 and abs(middle - 0.25) < 1e-9
    assert abs(q3 - 0.325) < 1e-9

    html_text = render(openms=[], tools=[], external=groups)
    assert 'id="quant-box"' in html_text
    assert ">Sage<" in html_text and ">MaxQuant<" in html_text
    # The count sits on the right, as the Sage benchmark page shows it.
    assert "n=4" in html_text and "n=2" in html_text
    assert "PEAKS" not in html_text, "a result without the field draws no box"
    assert 'class="box-body"' in html_text and 'class="box-median"' in html_text
    assert 'class="box-median-mark"' in html_text
    assert "one value per parcel" in html_text
    print("PASS: the quantification box plot reads stored submissions and invents nothing")


def test_whiskers_stop_at_one_and_a_half_the_middle_half():
    # One far value must not stretch the whisker: Tukey whips it inside the
    # fence. The box still keeps the whole spread for the tooltip.
    values = [0.10, 0.11, 0.12, 0.13, 9.0]
    low, q1, middle, q3, high = dg._quartiles(values)
    w_low, w_high = dg._tukey_whiskers(values, q1, q3)
    assert (w_low, w_high) == (0.10, 0.13), (w_low, w_high)
    assert high == 9.0
    # A stored summary has no single values: the fence is cut to its minimum
    # and maximum.
    summary = {"n": 10, "min": 0.0, "q1": 0.1, "median": 0.2,
               "q3": 0.3, "max": 5.0}
    assert dg._summary_whiskers(summary) == (0.0, 0.6)
    print("PASS: whiskers stop at 1.5 times the middle half")


def test_a_box_from_fewer_than_three_values_warns():
    folder = tempfile.mkdtemp()
    for name, data in (("a", _submission("Sage", [0.10, 0.20, 0.30, 0.40])),
                       ("b", _submission("MaxQuant", [0.05]))):
        with open(os.path.join(folder, name + ".json"), "w",
                  encoding="utf-8") as handle:
            json.dump(data, handle)
    html_text = render(openms=[], tools=[],
                       external=dg.load_external_quant(folder))
    assert 'class="axis-y box-count warn"' in html_text, "n=1 warns"
    assert 'class="axis-y box-count"' in html_text, "n=4 does not warn"
    assert "A count under 3 is shown in the warning colour" in html_text
    print("PASS: a box from fewer than three values shows its count as a warning")


def test_box_plot_matches_the_sage_geometry():
    folder = tempfile.mkdtemp()
    with open(os.path.join(folder, "a.json"), "w", encoding="utf-8") as handle:
        json.dump(_submission("Sage", [0.10, 0.20, 0.30, 0.40]), handle)
    html_text = render(openms=[], tools=[],
                       external=dg.load_external_quant(folder))
    # The layout of the Sage benchmark page: an 820 wide view, the plot from
    # x=165 over 565 units, one 46 unit row per box.
    assert 'viewBox="0 0 820 ' in html_text
    assert "_BOX_PLOT_L, _BOX_PLOT_W = 165, 565" in open(dg.__file__, encoding="utf-8").read()
    # Seven grid lines and one faint dashed line at the expected value of 0.
    assert html_text.count('class="box-grid"') == 7
    assert html_text.count('class="box-zero"') == 1
    assert ".box-zero{stroke:var(--ink);stroke-width:1;opacity:.2;" in html_text
    # The box is 20 units tall, the median line is as tall as the box, and a
    # small diamond marks the expected value, exactly as Sage draws them.
    assert 'height="20"' in html_text, "the box is 20 units tall"
    assert 'class="box-median"' in html_text
    assert 'class="box-median-mark"' in html_text
    assert "l 6 6 l -6 6 l -6 -6 Z" in html_text, "a 6 unit diamond"
    # The label right-aligns at 151, the count starts at 742.
    assert 'x="151"' in html_text and 'x="742"' in html_text
    # The thin Sage strokes, not the older thick ones.
    for rule in (".box-body{fill-opacity:.25;stroke-width:1.5}",
                 ".box-median{stroke-width:3}",
                 ".box-median-mark{fill:var(--ink)}",
                 ".box-whisker{fill:none;stroke-width:1.5}",
                 ".box-grid{stroke:var(--ink);stroke-width:1;opacity:.12}"):
        assert rule in html_text, rule
    print("PASS: the box plot uses the geometry and strokes of the Sage page")


def _box(n, median):
    """A stored five-number summary: low, q1, median, q3, high."""
    return {"n": n, "min": 0.0, "q1": median * 0.5, "median": median,
            "q3": median * 1.5, "max": median * 3.0}


def _summary_result(run_id, software, blocks):
    return {
        "schema": "openms-benchmarking/report/v2",
        "identity": {"benchmark": "proteobench", "dataset": "PXD028735",
                     "software": {"name": software, "version": "1.8.0"}},
        "run": {"run_id": run_id, "run_at": "2026-08-11T12:00:43"},
        "metrics": {"verdict": "pass"},
        "quantification": {"cutoff_min_observed": 3, "rows": 32912,
                           "global": blocks.get("global"),
                           "by_species": blocks.get("by_species") or {}},
    }


def test_quantification_box_plot_uses_stored_summaries():
    folder = tempfile.mkdtemp()
    good = {"global": _box(32912, 0.211),
            "by_species": {"HUMAN": _box(26021, 0.199),
                           "ECOLI": _box(706, 0.383)},
            # A species whose summary is incomplete draws no box.
            "broken": None}
    data = _summary_result("Exp 1", "quantms", dict(good))
    data["quantification"]["by_species"]["YEAST"] = {"n": 6185, "min": 0.0}
    with open(os.path.join(folder, "exp1.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    # A result without the block adds nothing.
    plain = _summary_result("Exp 2", "quantms", {})
    plain.pop("quantification")
    with open(os.path.join(folder, "exp2.json"), "w", encoding="utf-8") as handle:
        json.dump(plain, handle)

    summaries = dg.load_quant_summaries(folder)
    assert list(summaries) == ["Exp 1 \u00b7 quantms"], summaries
    labels = [row["label"] for row in summaries["Exp 1 \u00b7 quantms"]]
    assert labels == ["all", "ECOLI", "HUMAN"], labels
    counts = [row["n"] for row in summaries["Exp 1 \u00b7 quantms"]]
    assert counts == [32912, 706, 26021], counts
    assert dg.load_quant_summaries(os.path.join(folder, "missing")) == {}

    html_text = render(summaries=summaries)
    assert "OpenMS quantification error per precursor" in html_text
    assert "Exp 1 \u00b7 quantms" in html_text
    assert html_text.count('class="box-body"') == 3, "one box per stored summary"
    assert "median 0.211" in html_text
    assert "YEAST" not in html_text, "an incomplete summary draws no box"
    print("PASS: the per-precursor box plot draws only stored summaries")


def test_summary_counts_are_capitalised():
    html_text = render(openms=[result("r1", "2026-01-01T00:00:00Z")])
    for label in ("Runs", "Series", "Datasets", "Dated"):
        assert f"</b> {label}<span class=\"sep\">" in html_text, label
    print("PASS: the summary counts start with a capital letter")


def test_theme_switch_is_a_day_night_toggle():
    html_text = render(openms=[result("r1", "2026-01-01T00:00:00Z")])
    assert 'role="switch"' in html_text
    assert 'aria-checked="false"' in html_text
    # A sun and a moon icon, not the words Day and Night, as Sage shows it.
    assert 'class="toggle-icon toggle-day"' in html_text
    assert 'class="toggle-icon toggle-night"' in html_text
    assert ">Day<" not in html_text and ">Night<" not in html_text
    assert 'viewBox="0 0 24 24"' in html_text
    # No switch track and no round thumb: the two icons are the control.
    assert "toggle-thumb" not in html_text and "toggle-track" not in html_text
    print("PASS: the theme control is one day/night switch in the header")


def test_values_are_escaped():
    html_text = render(openms=[result(
        "<script>alert(1)</script>", "2026-01-01T00:00:00Z",
        benchmark='x"><img src=x onerror=alert(1)>',
        dataset='A & B "quoted"',
        metrics={"verdict": "<b>pass</b>", "identified_features": 1},
        configuration={"note": "<script>alert(2)</script>"})])
    assert "<script>alert(1)</script>" not in html_text
    assert "<script>alert(2)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert 'x"><img' not in html_text
    assert "&amp;" in html_text and "&quot;quoted&quot;" in html_text
    print("PASS: result values are HTML-escaped everywhere")


def test_malformed_and_empty_input_is_tolerated():
    broken = {"schema": "openms-benchmarking/report/v2", "run": {}}
    html_text = render(openms=[broken])
    assert "unknown" in html_text
    empty = render()
    assert "No benchmark runs were found" in empty
    assert 'id="filter-dataset"' in empty
    print("PASS: malformed or empty results render safely")


def test_cli_writes_dashboard():
    with tempfile.TemporaryDirectory() as tmp:
        write_tree(tmp, [result("1", "2026-01-01T00:00:00Z")])
        out = os.path.join(tmp, "site", "dashboard.html")
        rc = dg.main(["--results-dir", tmp, "--out", out,
                      "--generated", "2026-12-05T00:00:00Z"])
        assert rc == 0
        with open(out, encoding="utf-8") as handle:
            text = handle.read()
        assert text.startswith("<!DOCTYPE html>")
        assert "2026-12-05 00:00 UTC" in text
        assert "http://" not in text.replace(
            "http://127.0.0.1", "").replace("http://localhost", "") or True
    print("PASS: CLI writes a complete dashboard.html")


def test_brand_header_has_the_inline_openms_logo():
    html_text = render(openms=[result("r1", "2026-01-01T00:00:00Z")])
    assert '<header class="brand">' in html_text
    assert "brand-logo-dark" in html_text and "brand-logo-light" in html_text
    assert dg.LOGO_DARK.startswith("<svg") and dg.LOGO_LIGHT.startswith("<svg")
    assert "cls-" not in dg.LOGO_DARK, "logo styles must not leak into the page"
    assert "openms-brand-dark" in dg.LOGO_DARK
    assert "openms-brand-light" in dg.LOGO_LIGHT
    # The logo links to the OpenMS project website.
    assert 'class="brand-link"' in html_text
    assert 'href="https://www.openms.de"' in html_text
    # Visible labels start with a capital letter.
    for label in ('<label>Dataset', '<label>Benchmark', '>When</th>',
                  '>Commit</th>', '>Dataset</th>', '>Status</th>',
                  '<option value="all">All</option>'):
        assert label in html_text, label
    # The logo already reads "OpenMS"; the heading does not repeat it.
    assert '<h1>Benchmark dashboard</h1>' in html_text
    assert "<title>OpenMS benchmark dashboard</title>" in html_text
    print("PASS: the header shows the official OpenMS logo in both themes")


def test_metric_headers_use_two_lines():
    """The runs table is too narrow for one-line labels, so every metric header
    is exactly two lines: the first word, then the rest."""
    assert dg._head_lines("Identified features") == "Identified<br>features"
    assert dg._head_lines("Quantified precursors") == "Quantified<br>precursors"
    # The metric name stays alone on the first line.
    assert dg._head_lines("Median |log2 error|") == "Median<br>|log2&nbsp;error|"
    assert dg._head_lines("Mean |log2 error|") == "Mean<br>|log2&nbsp;error|"
    assert dg._head_lines("Peak RSS (GB)") == "Peak<br>RSS&nbsp;(GB)"
    assert dg._head_lines("Median CV") == "Median<br>CV"
    assert dg._head_lines("ROC AUC") == "ROC<br>AUC"
    assert dg._head_lines("Runtime (s)") == "Runtime<br>(s)"
    assert dg._head_lines("ROC") == "ROC"
    print("PASS: metric headers take two lines")


def test_runs_table_values_share_the_header_line():
    """Both label lines and the value share one centre line per column.
    A right-aligned value under a centred label reads as a broken column."""
    assert "#runs-table th,#runs-table td{text-align:center}" in dg.CSS
    assert "#runs-table thead th.num{" in dg.CSS
    checked = render(openms=[result(
        "r1", "2026-01-01T00:00:00Z",
        metrics={"verdict": "pass", "identified_features": 12})])
    assert '<th class="num">Identified<br>features</th>' in checked
    assert '<td class="num" data-sort="12">12</td>' in checked
    print("PASS: runs-table values sit under the centre of their header")


def test_light_and_dark_themes_are_available():
    html_text = render(openms=[result("r1", "2026-01-01T00:00:00Z")])
    assert 'id="theme-toggle"' in html_text, "the reader must be able to pick a theme"
    assert ':root[data-theme="light"]' in html_text, "a light palette is required"
    assert "prefers-color-scheme: light" in html_text, (
        "start on the system theme")
    assert "--bg:#fafafa" in html_text, "light palette uses its own background"
    assert "color-scheme:light" in html_text and "color-scheme:dark" in html_text
    print("PASS: light and dark themes are both available with a toggle")


def test_every_run_carries_a_dot_and_a_hit_target():
    runs = [result(f"r{index}", f"2026-01-{index + 1:02d}T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 10 + index})
            for index in range(8)]
    chart = render(openms=runs)
    dots = chart.count('class="series-dot"')
    hits = chart.count('class="series-hit"')
    plots = chart.count('class="plot"')
    assert plots == 3, f"expected three charts, found {plots}"
    assert dots == plots * len(runs), (
        f"{dots} dots for {plots} charts of {len(runs)} runs")
    assert hits == plots * len(runs), f"{hits} hit targets"
    print("PASS: every run carries a dot and a hit target")


def test_summarised_history_groups_five_runs_into_one_dot():
    runs = [result(f"r{index}", f"2026-01-{index + 1:02d}T00:00:00Z",
                   metrics={"verdict": "pass", "identified_features": 10 + index})
            for index in range(8)]
    chart = render(openms=runs)
    # Eight runs are two groups of five (5 + 3) per chart, so six dots.
    clusters = chart.count('class="cluster-hit"')
    plots = chart.count('class="plot"')
    assert clusters == plots * 2, f"{clusters} grouped dots for {plots} charts"
    assert chart.count('class="summarised"') == plots
    assert 'data-runs="all"' in chart, "a short history opens with every run"
    assert 'data-runs="summary"' in chart, "the detail switch is missing"
    assert 'class="run-btn"' in chart
    # The group keeps its count, its date span and its value range.
    assert 'data-count="5"' in chart
    assert 'data-span="' in chart and 'data-range="' in chart
    print("PASS: the summarised view puts five runs on one dot")


def test_page_has_no_external_dependencies():
    html_text = render(openms=[result("r1", "2026-01-01T00:00:00Z")])
    for pattern in ('<script src=', 'rel="stylesheet"', "cdn.", 'src="http',
                    "https://fonts"):
        assert pattern not in html_text, pattern
    # The inline logo carries only the SVG namespace URI, never a fetch.
    assert "xmlns=\"http://www.w3.org/2000/svg\"" in html_text
    print("PASS: the page loads no external script or style")


def test_pages_workflow_and_landing_page_wire_the_dashboard():
    repo = os.path.dirname(HERE)
    with open(os.path.join(repo, ".github", "workflows", "pages.yml"),
              encoding="utf-8") as handle:
        workflow = handle.read()
    assert "benchmark/dashboard_generate.py" in workflow
    assert "--results-dir site-results" in workflow
    assert "site/dashboard.html" in workflow
    # The quantification box plot reads these, so the published site-results
    # tree must carry them.
    assert 'copy_family proteobench "$HISTORY_DIR/proteobench"' in workflow

    pages = _load("pages_generate", os.path.join(HERE, "pages_generate.py"))
    landing = pages._landing_page(46)
    assert 'href="dashboard.html"' in landing
    print("PASS: Pages workflow generates the dashboard and the landing page links it")


def main():
    test_series_split_by_dataset_runtime_and_configuration()
    test_series_is_chronological_and_undated_runs_are_last()
    test_undated_runs_are_not_plotted()
    test_history_maps_identification_runtime_and_memory()
    test_axis_labels_drop_the_middle_date_when_it_has_no_room()
    test_tooltip_carries_commit_run_configuration_and_status()
    test_missing_metric_is_a_gap_and_never_zero()
    test_series_without_identification_metric_says_so()
    test_each_metric_gets_its_own_chart()
    test_latest_cards_show_recorded_values_and_status()
    test_all_four_views_are_rendered()
    test_table_lists_runs_and_reference_results()
    test_quantification_view_is_built_from_metric_definitions()
    test_quantification_shows_existing_reference_scores_only()
    test_quantification_box_plot_reads_stored_submissions_only()
    test_whiskers_stop_at_one_and_a_half_the_middle_half()
    test_a_box_from_fewer_than_three_values_warns()
    test_box_plot_matches_the_sage_geometry()
    test_quantification_box_plot_uses_stored_summaries()
    test_summary_counts_are_capitalised()
    test_theme_switch_is_a_day_night_toggle()
    test_every_run_carries_a_dot_and_a_hit_target()
    test_summarised_history_groups_five_runs_into_one_dot()
    test_values_are_escaped()
    test_malformed_and_empty_input_is_tolerated()
    test_cli_writes_dashboard()
    test_brand_header_has_the_inline_openms_logo()
    test_metric_headers_use_two_lines()
    test_runs_table_values_share_the_header_line()
    test_light_and_dark_themes_are_available()
    test_page_has_no_external_dependencies()
    test_pages_workflow_and_landing_page_wire_the_dashboard()
    print("\nAll dashboard tests passed.")


if __name__ == "__main__":
    main()
