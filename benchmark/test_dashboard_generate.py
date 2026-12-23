#!/usr/bin/env python3
"""Tests for dashboard_generate.py (static OpenMS benchmark dashboard).

Synthetic v2 result JSONs are written on the fly; no OpenMS binaries, no
network and no real benchmark data are needed.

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


def result(run_id, run_at, benchmark="smoke", dataset="fixture",
           runtime="source", metrics=None, performance=None, correctness=None,
           sha="abcdef0123456789abcdef0123456789abcdef01", package=None):
    identity = {
        "benchmark": benchmark,
        "benchmark_version": 1,
        "dataset": dataset,
        "software": {"name": "OpenMS", "version": sha},
        "configuration": {},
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
            "build": {"wall_time_s": 0.0, "artifact_bytes": 1}, "stages": [],
        },
        "metrics": {"verdict": "pass"} if metrics is None else metrics,
    }
    if correctness is not None:
        data["correctness"] = correctness
    return data


def write_tree(root, openms=(), tools=()):
    """Write synthetic results into root/{openms,tools}/."""
    for folder, rows in (("openms", openms), ("tools", tools)):
        directory = os.path.join(root, folder)
        os.makedirs(directory, exist_ok=True)
        for data in rows:
            name = (data.get("run") or {}).get("run_id") or "broken"
            name = re.sub(r"[^A-Za-z0-9._-]+", "-", name)
            path = os.path.join(directory, f"{name}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)


def render(openms=(), tools=()):
    """Render a dashboard for the given synthetic results; return the HTML."""
    with tempfile.TemporaryDirectory() as tmp:
        write_tree(tmp, openms, tools)
        runs, tool_rows = dg.rg.load_results(tmp)
        return dg.render(runs, tool_rows)


def latest_cards(html_text):
    return re.findall(r'<article class="card latest-card".*?</article>',
                      html_text, re.S)


def history_cards(html_text):
    return re.findall(r'<article class="card history-card".*?</article>',
                      html_text, re.S)


def figures(card):
    return re.findall(r'<figure class="chart-figure">.*?</figure>', card, re.S)


# ---------------------------------------------------------------------------


def test_latest_is_one_card_per_series():
    html_text = render(openms=[
        result("1", "2026-01-01T00:00:00Z"),
        result("2", "2026-01-02T00:00:00Z"),          # newer, same series
        result("3", "2026-01-03T00:00:00Z", runtime="package",
               package={"filename": "x.deb", "sha256": "a", "archive_dir": "d",
                        "date": "2026-01-02"}),
    ])
    cards = latest_cards(html_text)
    assert len(cards) == 2, len(cards)
    source = [c for c in cards if 'data-runtime="source"' in c][0]
    package = [c for c in cards if 'data-runtime="package"' in c][0]
    assert "<code>2</code>" in source, "the latest run of the series must win"
    assert "<code>1</code>" not in source
    assert "PACKAGE" in package and "SOURCE" in source
    assert "x.deb" in package
    print("PASS: one latest card per benchmark/dataset/runtime series")


def test_yield_metrics_have_visual_priority():
    html_text = render(openms=[result(
        "9", "2026-01-01T00:00:00Z", benchmark="openswath_dia", dataset="DIA",
        metrics={
            "verdict": "pass",
            "target_psms_at_1pct_fdr": 1234,
            "target_peptides_at_1pct_fdr": 987,
            "identified_proteins": 42,
            "feature_quality_sum": 13.5,
        },
    )])
    card = latest_cards(html_text)[0]
    yield_at = card.index('class="yield"')
    wall_at = card.index("Wall time")
    assert yield_at < wall_at, "identification yield must precede performance"
    assert '<div class="tile-value">1,234</div>' in card
    assert '<div class="tile-value">987</div>' in card
    assert '<div class="tile-value">42</div>' in card
    assert "PSMs @ 1% FDR" in card and "Identified proteins" in card
    assert "Unavailable" not in card
    print("PASS: identification yield is rendered before performance metrics")


def test_missing_yield_is_unavailable_not_zero():
    single = render(openms=[result("5", "2026-01-01T00:00:00Z")])
    card = latest_cards(single)[0]
    assert "Identification yield" in card
    assert "Unavailable" in card, "a run without yield must say unavailable"
    assert 'class="tile-value"' not in card, "no fabricated 0 tiles"

    # A run that does record yield makes the column exist; run 5's table row
    # must still say unavailable there rather than 0.
    html_text = render(openms=[
        result("5", "2026-01-01T00:00:00Z", dataset="no-yield"),
        result("6", "2026-01-02T00:00:00Z",
               metrics={"verdict": "pass", "target_psms_at_1pct_fdr": 100}),
    ])
    rows = re.findall(r'<tr data-benchmark=.*?</tr>', html_text, re.S)
    row = [r for r in rows if '<td class="mono">5</td>' in r][0]
    assert '<td class="num">unavailable</td>' in row, row
    assert '<td class="num">0</td>' not in row
    print("PASS: missing identification metrics are unavailable, never zero")


def test_history_charts_use_real_timestamps_and_leave_gaps():
    html_text = render(openms=[
        result("a", "2026-01-01T00:00:00Z",
               performance={"wall_time_s": 10.0, "cpu_time_s": 1.0,
                            "peak_rss_kb": 1000, "build": {}, "stages": []}),
        result("b", "2026-01-02T00:00:00Z",
               performance={"wall_time_s": 20.0, "cpu_time_s": 1.0,
                            "build": {}, "stages": []}),   # RSS not recorded
        result("c", "2026-01-03T00:00:00Z",
               performance={"wall_time_s": 30.0, "cpu_time_s": 1.0,
                            "peak_rss_kb": 3000, "build": {}, "stages": []}),
    ])
    cards = history_cards(html_text)
    assert len(cards) == 1, cards
    charts = figures(cards[0])
    by_caption = {}
    for figure in charts:
        caption = re.search(r"<figcaption>(.*?)</figcaption>", figure).group(1)
        by_caption[caption] = figure
    wall = by_caption["Wall time"]
    rss = by_caption["Peak RSS"]
    # 3 recorded wall times -> one polyline; the RSS gap -> no line at all.
    assert wall.count("<polyline") == 1
    assert wall.count('<circle class="dot"') == 3
    assert rss.count("<polyline") == 0, "a gap must break the line, not zero it"
    assert rss.count('<circle class="dot"') == 2
    # Real run dates are the x-axis labels, not run indexes.
    assert "2026-01-01" in wall and "2026-01-03" in wall
    assert "2026-01-02" in wall, "point titles carry the real timestamp"
    print("PASS: history charts use real timestamps and never interpolate")


def test_history_prefers_identification_yield():
    html_text = render(openms=[
        result("a", "2026-01-01T00:00:00Z", benchmark="openswath_dia",
               metrics={"verdict": "pass", "identified_peptides": 6,
                        "feature_quality_sum": 13.0}),
        result("b", "2026-01-02T00:00:00Z", benchmark="openswath_dia",
               metrics={"verdict": "pass", "identified_peptides": 7,
                        "feature_quality_sum": 13.5}),
    ])
    card = history_cards(html_text)[0]
    captions = re.findall(r"<figcaption>(.*?)</figcaption>", card)
    assert "Identified peptides (benchmark metric)" in captions, captions
    assert not any("feature quality" in c for c in captions), captions
    print("PASS: history picks the identification-yield metric when available")


def test_table_lists_every_run_and_supports_filtering():
    html_text = render(
        openms=[
            result("1", "2026-01-01T00:00:00Z", benchmark="smoke", dataset="A"),
            result("2", "2026-01-02T00:00:00Z", benchmark="openswath_dia",
                   dataset="B"),
        ],
        tools=[result("Exp-1", "2026-01-03T00:00:00Z", benchmark="proteobench",
                      dataset="PXD", metrics={"verdict": "pass",
                                              "quantified_precursors": 10})],
    )
    rows = re.findall(r'<tr data-benchmark="([^"]*)" data-dataset="([^"]*)"',
                      html_text)
    assert len(rows) == 3, rows
    assert ("smoke", "A") in rows and ("openswath_dia", "B") in rows
    assert ("proteobench", "PXD") in rows
    assert 'id="filter-benchmark"' in html_text
    assert 'id="filter-dataset"' in html_text
    assert '<option value="smoke">smoke</option>' in html_text
    assert '<option value="openswath_dia">openswath_dia</option>' in html_text
    assert '<option value="all">All benchmarks</option>' in html_text
    assert "runtime-reference" in html_text
    print("PASS: table lists every stored row and exposes filters")


def test_values_are_escaped():
    html_text = render(openms=[result(
        "<script>alert(1)</script>", "2026-01-01T00:00:00Z",
        benchmark='smoke"><img src=x onerror=alert(1)>',
        dataset='A & B "quoted"',
    )])
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert 'smoke"><img' not in html_text
    assert "&amp;" in html_text and "&quot;quoted&quot;" in html_text
    print("PASS: run ids, benchmarks and datasets are HTML-escaped")


def test_malformed_and_empty_input_is_tolerated():
    broken = {"schema": "openms-benchmarking/report/v2", "run": {}}
    html_text = render(openms=[broken])
    assert "unknown" in html_text
    assert "unavailable" in html_text.lower()
    empty = render()
    assert "No benchmark runs were found" in empty
    assert 'id="filter-benchmark"' in empty
    print("PASS: malformed results render safely; empty results explain themselves")


def test_cli_writes_dashboard():
    with tempfile.TemporaryDirectory() as tmp:
        write_tree(tmp, [result("1", "2026-01-01T00:00:00Z")])
        out = os.path.join(tmp, "site", "dashboard.html")
        rc = dg.main(["--results-dir", tmp, "--out", out,
                      "--generated", "2026-12-05T00:00:00Z"])
        assert rc == 0
        with open(out, encoding="utf-8") as fh:
            text = fh.read()
        assert text.startswith("<!DOCTYPE html>")
        assert "2026-12-05 00:00 UTC" in text
    print("PASS: CLI writes a complete dashboard.html")


def test_pages_workflow_and_landing_page_wire_the_dashboard():
    repo = os.path.dirname(HERE)
    with open(os.path.join(repo, ".github", "workflows", "pages.yml"),
              encoding="utf-8") as fh:
        workflow = fh.read()
    assert "benchmark/dashboard_generate.py" in workflow
    assert "--results-dir site-results" in workflow
    assert "site/dashboard.html" in workflow

    pages = _load("pages_generate", os.path.join(HERE, "pages_generate.py"))
    landing = pages._landing_page(46)
    assert 'href="dashboard.html"' in landing
    print("PASS: Pages workflow generates the dashboard and the landing page links it")


def main():
    test_latest_is_one_card_per_series()
    test_yield_metrics_have_visual_priority()
    test_missing_yield_is_unavailable_not_zero()
    test_history_charts_use_real_timestamps_and_leave_gaps()
    test_history_prefers_identification_yield()
    test_table_lists_every_run_and_supports_filtering()
    test_values_are_escaped()
    test_malformed_and_empty_input_is_tolerated()
    test_cli_writes_dashboard()
    test_pages_workflow_and_landing_page_wire_the_dashboard()
    print("\nAll dashboard tests passed.")


if __name__ == "__main__":
    main()
