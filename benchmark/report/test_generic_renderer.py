#!/usr/bin/env python3
"""
Comprehensive tests for the generic renderer.

Tests:
1. v1 backward compatibility (old files still render)
2. v2 Smoke rendering
3. v2 ProteoBench rendering
4. v2 OpenSwath rendering
5. Synthetic future benchmark rendering
6. Mixed v1/v2 results
7. Dynamic stage discovery (no hard-coded names)
8. Dynamic metric comparison
9. Missing/optional sections
10. OpenSwath normalization (raw v1 -> v2)
11. OpenSwath baseline selection + comparison end-to-end
12. CI artifact discovery at any depth (merged-artifact layout)
"""

import json
import math
import os
import re
import sys
import tempfile
import shutil

# Ensure we can import the module
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from report_generate import (
    _promote_v1, load_results, render, _identity, _run, _performance,
    _metrics, _verdict, _cache, _stages, _build, _software_version,
    _benchmark_name, _dataset, _run_id, _discover_shared_metrics,
    _flat_compare, fmt_seconds, fmt_bytes, fmt_delta, pick_baseline,
    normalize_openswath, _sha_is_ancestor, _GH_COMPARE_CACHE, _GH_API_DISABLED,
    _runtime_source, _runtime_identity, render_cmd,
    build_history_series, _trend_series_section, _fmt_metric
)


def test_promote_v1_smoke():
    """v1 smoke file should be promoted to v2 correctly."""
    v1 = {
        "schema": "openms-benchmarking/report/v1",
        "source": "openms",
        "benchmark": "smoke",
        "milestone": 1,
        "run_id": "31881021123",
        "run_at": "2026-08-15T11:01:59Z",
        "openms_sha": "f1768367fa66f7901b4fa78a9ebece64b2ce9024",
        "cache": "warm",
        "dataset": "smoke fixture (CometAdapter_3)",
        "use_ms2rescore": False,
        "build": {"wall_time_s": 363.0, "artifact_bytes": 149265170},
        "stages": [
            {"name": "decoy_database", "wall_time_s": 5.05, "status": "pass"},
            {"name": "comet", "wall_time_s": 5.23, "status": "pass"},
        ],
        "verdict": "pass",
    }
    v2 = _promote_v1(v1)
    assert v2["schema"] == "openms-benchmarking/report/v2"
    assert _benchmark_name(v2) == "smoke"
    assert _software_version(v2) == "f1768367fa66f7901b4fa78a9ebece64b2ce9024"
    assert _cache(v2) == "warm"
    assert _verdict(v2) == "pass"
    assert len(_stages(v2)) == 2
    assert _build(v2)["wall_time_s"] == 363.0
    print("  PASS: v1 smoke promotion")


def test_promote_v1_proteobench():
    """v1 proteobench file should be promoted to v2 correctly."""
    v1 = {
        "schema": "openms-benchmarking/report/v1",
        "source": "tool",
        "benchmark": "proteobench",
        "run_id": "Exp 1",
        "label": "Exp 1",
        "run_at": "2026-08-11T12:00:43",
        "tool": {"name": "quantms", "version": "1.8.0"},
        "proteobench": {"version": "0.18.2", "module": "quant_lfq_DDA_ion_QExactive"},
        "dataset": "PXD028735",
        "metrics": {"quantified_precursors": 34635, "roc_auc": 0.89},
    }
    v2 = _promote_v1(v1)
    assert v2["schema"] == "openms-benchmarking/report/v2"
    assert _benchmark_name(v2) == "proteobench"
    assert _run_id(v2) == "Exp 1"
    assert _metrics(v2)["quantified_precursors"] == 34635
    assert v2.get("tool", {}).get("name") == "quantms"
    print("  PASS: v1 proteobench promotion")


def test_v2_passthrough():
    """v2 results should pass through without modification."""
    v2 = {
        "schema": "openms-benchmarking/report/v2",
        "identity": {"benchmark": "smoke", "software": {"version": "abc123"}},
        "run": {"run_id": "test", "cache": "warm"},
        "performance": {"stages": []},
        "metrics": {"verdict": "pass"},
    }
    result = _promote_v1(v2)
    assert result is v2  # same object, no copy
    assert _software_version(result) == "abc123"
    print("  PASS: v2 passthrough")


def test_render_smoke_v1():
    """Renderer should handle v1 smoke files via promotion."""
    tmpdir = tempfile.mkdtemp()
    try:
        # Write v1 smoke file
        os.makedirs(os.path.join(tmpdir, "openms"), exist_ok=True)
        v1 = {
            "schema": "openms-benchmarking/report/v1",
            "source": "openms",
            "benchmark": "smoke",
            "milestone": 1,
            "run_id": "31881021123",
            "run_at": "2026-08-15T11:01:59Z",
            "openms_sha": "f1768367fa66f7901b4fa78a9ebece64b2ce9024",
            "cache": "warm",
            "dataset": "smoke fixture",
            "use_ms2rescore": False,
            "build": {"wall_time_s": 363.0, "artifact_bytes": 149265170},
            "stages": [
                {"name": "decoy_database", "wall_time_s": 5.05, "status": "pass", "cpu_time_s": 0.01, "peak_rss_kb": 41328},
                {"name": "comet", "wall_time_s": 5.23, "status": "pass", "cpu_time_s": 0.22, "peak_rss_kb": 62072},
                {"name": "percolator", "wall_time_s": 5.06, "status": "pass", "cpu_time_s": 0.06, "peak_rss_kb": 50004},
            ],
            "verdict": "pass",
            "skipped_optional": [],
            "tool_versions": {},
        }
        path = os.path.join(tmpdir, "openms", "smoke-31881021123.json")
        with open(path, "w") as f:
            json.dump(v1, f)

        openms_runs, tool_results = load_results(tmpdir)
        assert len(openms_runs) == 1
        current = openms_runs[0]

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(current, None, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))

        with open(out_path, encoding="utf-8") as f:
            html = f.read()

        assert "smoke" in html.lower()
        assert "decoy_database" in html
        assert "comet" in html
        assert "percolator" in html
        assert "No regression detected" in html
        assert "31881021123" in html
        print("  PASS: render smoke v1")
    finally:
        shutil.rmtree(tmpdir)


def test_render_openswath():
    """Renderer should handle OpenSwath results with correctness section."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "openswath", "openms"), exist_ok=True)
        v2 = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {
                "benchmark": "openswath",
                "dataset": "OpenSwath DIA fixture",
                "software": {"name": "OpenMS", "version": "f1768367"},
            },
            "run": {"run_id": "999", "run_at": "2026-08-27T10:00:00Z", "cache": "warm"},
            "performance": {
                "wall_time_s": 12.5,
                "cpu_time_s": 45.2,
                "peak_rss_kb": 280000,
                "build": {"wall_time_s": 363, "artifact_bytes": 149265170},
                "stages": [
                    {"name": "openswath_workflow", "wall_time_s": 12.5, "status": "pass", "cpu_time_s": 45.2, "peak_rss_kb": 280000}
                ],
            },
            "metrics": {"verdict": "pass"},
            "correctness": {"features_match": True, "actual_features": 6},
        }
        path = os.path.join(tmpdir, "openswath", "openms", "openswath-999.json")
        with open(path, "w") as f:
            json.dump(v2, f)

        openms_runs, tool_results = load_results(tmpdir)
        current = openms_runs[0]

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(current, None, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))

        with open(out_path, encoding="utf-8") as f:
            html = f.read()

        assert "openswath" in html.lower()
        assert "openswath_workflow" in html
        assert "Correctness" in html
        assert "features_match" in html
        assert "actual_features" in html
        print("  PASS: render OpenSwath")
    finally:
        shutil.rmtree(tmpdir)


def test_render_proteobench():
    """Renderer should handle ProteoBench tool results."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "proteobench", "reference"), exist_ok=True)
        v2 = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {
                "benchmark": "proteobench",
                "dataset": "PXD028735",
                "software": {"name": "quantms", "version": "1.8.0"},
            },
            "run": {"run_id": "Exp 1", "run_at": "2026-08-11T12:00:43"},
            "metrics": {"quantified_precursors": 34635, "roc_auc": 0.89},
            "tool": {"name": "quantms", "version": "1.8.0"},
        }
        path = os.path.join(tmpdir, "proteobench", "reference", "proteobench-exp1.json")
        with open(path, "w") as f:
            json.dump(v2, f)

        # Need at least one openms run for load_results to work
        os.makedirs(os.path.join(tmpdir, "openms"), exist_ok=True)
        v2_openms = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "fixture", "software": {"version": "abc"}},
            "run": {"run_id": "1", "cache": "warm"},
            "performance": {"stages": []},
            "metrics": {"verdict": "pass"},
        }
        with open(os.path.join(tmpdir, "openms", "smoke-1.json"), "w") as f:
            json.dump(v2_openms, f)

        openms_runs, tool_results = load_results(tmpdir)
        assert len(tool_results) == 1
        current = openms_runs[0]

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(current, None, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))

        with open(out_path, encoding="utf-8") as f:
            html = f.read()

        assert "Reference results" in html
        assert "quantified_precursors" in html
        assert "roc_auc" in html
        assert "PXD028735" in html
        print("  PASS: render ProteoBench")
    finally:
        shutil.rmtree(tmpdir)


def test_render_synthetic_future_benchmark():
    """Renderer should handle a completely new benchmark type without code changes."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "metabolomics", "openms"), exist_ok=True)
        v2 = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {
                "benchmark": "metabolomics",
                "dataset": "HMDB test set",
                "software": {"name": "OpenMS", "version": "abc123"},
                "configuration": {"mode": "positive"},
            },
            "run": {"run_id": "42", "run_at": "2026-08-27T10:00:00Z", "cache": "cold"},
            "performance": {
                "wall_time_s": 45.0,
                "cpu_time_s": 120.0,
                "peak_rss_kb": 500000,
                "build": {"wall_time_s": 600, "artifact_bytes": 200000000},
                "stages": [
                    {"name": "feature_detection", "wall_time_s": 20.0, "status": "pass", "cpu_time_s": 60.0, "peak_rss_kb": 300000},
                    {"name": "annotation", "wall_time_s": 25.0, "status": "pass", "cpu_time_s": 60.0, "peak_rss_kb": 500000},
                ],
            },
            "metrics": {
                "verdict": "pass",
                "metabolites_identified": 1234,
                "false_discovery_rate": 0.05,
            },
        }
        path = os.path.join(tmpdir, "metabolomics", "openms", "metabolomics-42.json")
        with open(path, "w") as f:
            json.dump(v2, f)

        openms_runs, tool_results = load_results(tmpdir)
        current = openms_runs[0]

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(current, None, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))

        with open(out_path, encoding="utf-8") as f:
            html = f.read()

        assert "metabolomics" in html.lower()
        assert "feature_detection" in html
        assert "annotation" in html
        assert "metabolites_identified" in html
        assert "false_discovery_rate" in html
        assert "HMDB test set" in html
        print("  PASS: render synthetic future benchmark")
    finally:
        shutil.rmtree(tmpdir)


def test_dynamic_stage_discovery():
    """Stages should be discovered dynamically, not hard-coded."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "custom", "openms"), exist_ok=True)
        v2 = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "custom", "dataset": "test", "software": {"version": "v1"}},
            "run": {"run_id": "1", "cache": "warm"},
            "performance": {
                "stages": [
                    {"name": "stage_alpha", "wall_time_s": 1.0, "status": "pass", "cpu_time_s": 0.5, "peak_rss_kb": 100},
                    {"name": "stage_beta", "wall_time_s": 2.0, "status": "pass", "cpu_time_s": 1.0, "peak_rss_kb": 200},
                    {"name": "stage_gamma", "wall_time_s": 3.0, "status": "fail", "cpu_time_s": 1.5, "peak_rss_kb": 300},
                ],
            },
            "metrics": {"verdict": "fail"},
        }
        path = os.path.join(tmpdir, "custom", "openms", "custom-1.json")
        with open(path, "w") as f:
            json.dump(v2, f)

        openms_runs, tool_results = load_results(tmpdir)
        current = openms_runs[0]

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(current, None, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))

        with open(out_path, encoding="utf-8") as f:
            html = f.read()

        # All three custom stage names should appear
        assert "stage_alpha" in html
        assert "stage_beta" in html
        assert "stage_gamma" in html
        # No hard-coded smoke stages
        assert "decoy_database" not in html
        assert "comet" not in html
        assert "percolator" not in html
        print("  PASS: dynamic stage discovery")
    finally:
        shutil.rmtree(tmpdir)


def test_dynamic_metric_comparison():
    """Comparison should discover shared metrics dynamically."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"), exist_ok=True)
        base = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "old"}},
            "run": {"run_id": "1", "run_at": "2026-08-01", "cache": "warm"},
            "performance": {"stages": []},
            "metrics": {"verdict": "pass", "my_custom_metric": 100},
        }
        current = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "new"}},
            "run": {"run_id": "2", "run_at": "2026-08-02", "cache": "warm"},
            "performance": {"stages": []},
            "metrics": {"verdict": "pass", "my_custom_metric": 120},
        }
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-1.json"), "w") as f:
            json.dump(base, f)
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-2.json"), "w") as f:
            json.dump(current, f)

        openms_runs, tool_results = load_results(tmpdir)
        assert len(openms_runs) == 2
        cur = openms_runs[-1]
        bl = openms_runs[0]

        shared = _discover_shared_metrics(cur, bl)
        assert "verdict" in shared
        assert "my_custom_metric" in shared

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(cur, bl, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))

        with open(out_path, encoding="utf-8") as f:
            html = f.read()

        assert "my_custom_metric" in html
        assert "Comparison" in html
        print("  PASS: dynamic metric comparison")
    finally:
        shutil.rmtree(tmpdir)


def test_no_duplicate_v2_fields():
    """v2 output should not contain duplicate v1 fields at top level."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "openms"), exist_ok=True)
        # Simulate what normalize_smoke now outputs (v2 only)
        v2 = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {
                "benchmark": "smoke",
                "dataset": "test",
                "software": {"name": "OpenMS", "version": "abc123"},
                "configuration": {"use_ms2rescore": False},
            },
            "run": {"run_id": "1", "cache": "warm"},
            "performance": {
                "wall_time_s": 10.0,
                "stages": [{"name": "test_stage", "wall_time_s": 10.0, "status": "pass"}],
            },
            "metrics": {"verdict": "pass"},
        }
        # Verify no duplicate top-level fields
        assert "openms_sha" not in v2  # should be in identity.software.version
        assert "cache" not in v2  # should be in run.cache
        assert "verdict" not in v2 or isinstance(v2.get("verdict"), type(None))  # should be in metrics
        # The 'verdict' key IS in metrics dict, not at top level
        assert "verdict" in v2["metrics"]
        assert "verdict" not in {k: v for k, v in v2.items() if k != "metrics"}

        with open(os.path.join(tmpdir, "openms", "smoke-1.json"), "w") as f:
            json.dump(v2, f)

        openms_runs, _ = load_results(tmpdir)
        assert len(openms_runs) == 1
        print("  PASS: no duplicate v2 fields")
    finally:
        shutil.rmtree(tmpdir)


def test_flat_compare_includes_stage_and_build():
    """_flat_compare should flatten stage and build data for comparison."""
    from report_generate import _flat_compare
    result = {
        "schema": "openms-benchmarking/report/v2",
        "identity": {"benchmark": "smoke", "software": {"version": "abc"}},
        "run": {"run_id": "1", "run_at": "2026-08-01"},
        "performance": {
            "build": {"wall_time_s": 363.0, "artifact_bytes": 149265170},
            "stages": [
                {"name": "comet", "status": "pass", "wall_time_s": 5.0, "cpu_time_s": 0.2, "peak_rss_kb": 60000},
                {"name": "percolator", "status": "pass", "wall_time_s": 4.0, "cpu_time_s": 0.1, "peak_rss_kb": 50000},
            ],
        },
        "metrics": {"verdict": "pass"},
        "correctness": {"feature_count": 6},
    }
    flat = _flat_compare(result)
    assert flat["verdict"] == "pass"
    assert flat["build.wall_time_s"] == 363.0
    assert flat["build.artifact_bytes"] == 149265170
    assert flat["stage.comet.status"] == "pass"
    assert flat["stage.comet.wall_time_s"] == 5.0
    assert flat["stage.comet.cpu_time_s"] == 0.2
    assert flat["stage.comet.peak_rss_kb"] == 60000
    assert flat["stage.percolator.status"] == "pass"
    assert flat["correctness.feature_count"] == 6
    print("  PASS: _flat_compare includes stage and build")


def test_flat_compare_empty_sections():
    """_flat_compare should not produce spurious keys for empty sections."""
    from report_generate import _flat_compare
    result = {
        "schema": "openms-benchmarking/report/v2",
        "identity": {"benchmark": "proteobench", "software": {"version": "v1"}},
        "run": {"run_id": "1"},
        "performance": {"build": {}, "stages": []},
        "metrics": {"verdict": "unknown", "roc_auc": 0.89},
    }
    flat = _flat_compare(result)
    assert "verdict" in flat
    assert "roc_auc" in flat
    # No stage or build keys for empty sections
    assert not any(k.startswith("stage.") for k in flat)
    assert not any(k.startswith("build.") for k in flat)
    print("  PASS: _flat_compare empty sections")


def test_smoke_comparison_shows_stage_data():
    """Comparison table should include stage and build metrics for Smoke runs."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"), exist_ok=True)
        base = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "old"}},
            "run": {"run_id": "1", "run_at": "2026-08-01", "cache": "warm"},
            "performance": {
                "build": {"wall_time_s": 500.0, "artifact_bytes": 100000},
                "stages": [
                    {"name": "decoy_database", "wall_time_s": 5.0, "cpu_time_s": 0.01, "peak_rss_kb": 40000, "status": "pass"},
                    {"name": "comet", "wall_time_s": 5.0, "cpu_time_s": 0.2, "peak_rss_kb": 60000, "status": "pass"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        current = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "new"}},
            "run": {"run_id": "2", "run_at": "2026-08-02", "cache": "warm"},
            "performance": {
                "build": {"wall_time_s": 360.0, "artifact_bytes": 100000},
                "stages": [
                    {"name": "decoy_database", "wall_time_s": 3.0, "cpu_time_s": 0.01, "peak_rss_kb": 40000, "status": "pass"},
                    {"name": "comet", "wall_time_s": 4.0, "cpu_time_s": 0.2, "peak_rss_kb": 60000, "status": "pass"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-1.json"), "w") as f:
            json.dump(base, f)
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-2.json"), "w") as f:
            json.dump(current, f)

        openms_runs, tool_results = load_results(tmpdir)
        cur = openms_runs[-1]
        bl = openms_runs[0]

        shared = _discover_shared_metrics(cur, bl)
        # Must include stage and build keys, not just verdict
        assert "stage.decoy_database.wall_time_s" in shared
        assert "stage.comet.wall_time_s" in shared
        assert "build.wall_time_s" in shared
        assert "verdict" in shared

        # Render and check HTML contains stage data
        import datetime as _dt
        out_path = os.path.join(tmpdir, "report.html")
        render(cur, bl, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html_content = f.read()
        assert "stage.decoy_database.wall_time_s" in html_content
        assert "build.wall_time_s" in html_content
        print("  PASS: smoke comparison shows stage data")
    finally:
        shutil.rmtree(tmpdir)


def test_boolean_metrics_render_categorical_deltas():
    """bool metrics are categorical in the comparison and reference tables."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "openswath_dia", "openms"), exist_ok=True)
        base = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "openswath_dia", "dataset": "test", "software": {"version": "old"}},
            "run": {"run_id": "1", "run_at": "2026-08-01", "cache": "warm"},
            "performance": {"stages": []},
            "correctness": {"features_match": True, "qc_flag": True},
            "metrics": {"verdict": "pass", "library_coverage": 0.5},
        }
        current = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "openswath_dia", "dataset": "test", "software": {"version": "new"}},
            "run": {"run_id": "2", "run_at": "2026-08-02", "cache": "warm"},
            "performance": {"stages": []},
            "correctness": {"features_match": False, "qc_flag": True},
            "metrics": {"verdict": "pass", "library_coverage": 0.75},
        }
        with open(os.path.join(tmpdir, "openswath_dia", "openms", "openswath_dia-1.json"), "w") as f:
            json.dump(base, f)
        with open(os.path.join(tmpdir, "openswath_dia", "openms", "openswath_dia-2.json"), "w") as f:
            json.dump(current, f)

        openms_runs, _ = load_results(tmpdir)
        cur = openms_runs[-1]
        bl = openms_runs[0]
        tool_results = [
            {"_file": "tools/a.json", "tool": {"name": "ProteoBench", "version": "1"},
             "identity": {"dataset": "test"}, "run": {"run_id": "a"},
             "metrics": {"features_match": True, "score": 1.0}},
            {"_file": "tools/b.json", "tool": {"name": "ProteoBench", "version": "1"},
             "identity": {"dataset": "test"}, "run": {"run_id": "b"},
             "metrics": {"features_match": False, "score": 3.0}},
        ]

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(cur, bl, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html_content = f.read()

        # Comparison: a changed bool is a categorical transition, not a
        # numeric delta (-1.0 (-100.0%)), while a real number keeps its delta.
        cmp_start = html_content.index("<h2>Comparison")
        cmp_html = html_content[cmp_start:html_content.index('<div class="card">', cmp_start)]
        m = re.search(r"<tr><td class='mono'>correctness\.features_match</td>(.*?)</tr>",
                      cmp_html, re.S)
        assert m, "features_match comparison row not found"
        assert "yes" in m.group(1) and "no" in m.group(1)
        assert "→" in m.group(1)
        assert "-1.0" not in m.group(1) and "-100.0%" not in m.group(1)
        m = re.search(r"<tr><td class='mono'>correctness\.qc_flag</td>(.*?)</tr>",
                      cmp_html, re.S)
        assert m and "same" in m.group(1), "unchanged bool should render as 'same'"
        m = re.search(r"<tr><td class='mono'>library_coverage</td>(.*?)</tr>",
                      cmp_html, re.S)
        assert m and "+50.0%" in m.group(1), "numeric metric lost its numeric delta"

        # Reference results: bool rows get a categorical delta cell, not a
        # numeric one, and the cell exists so the row matches the header.
        m = re.search(r"<tr><td>features_match</td>(.*?)</tr>", html_content, re.S)
        assert m, "features_match reference row not found"
        assert "-1.0" not in m.group(1) and "-100.0%" not in m.group(1)
        assert "True → False" in m.group(1)
        m = re.search(r"<tr><td>score</td>(.*?)</tr>", html_content, re.S)
        assert m and "+2.0" in m.group(1), "numeric reference metric lost its numeric delta"
        print("  PASS: bool metrics render categorical deltas")
    finally:
        shutil.rmtree(tmpdir)


def test_reference_results_delta_column_alignment():
    """Reference table: delta cells exist exactly when the header has a Δ column."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"), exist_ok=True)
        run = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "v1"}},
            "run": {"run_id": "1", "run_at": "2026-08-01", "cache": "warm"},
            "performance": {"stages": []},
            "metrics": {"verdict": "pass"},
        }
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-1.json"), "w") as f:
            json.dump(run, f)
        openms_runs, _ = load_results(tmpdir)

        def reference_card(tool_results):
            out_path = os.path.join(tmpdir, "report.html")
            import datetime as _dt
            render(openms_runs[-1], None, openms_runs, tool_results, out_path,
                   _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))
            with open(out_path, encoding="utf-8") as f:
                page = f.read()
            start = page.index("<h2>Reference results")
            return page[start:page.index("</table>", start)]

        def column_counts(card_html):
            head = re.search(r"<thead>(.*?)</thead>", card_html, re.S).group(1)
            counts = [len(re.findall(r"<th", head))]
            body = re.search(r"<tbody>(.*?)</tbody>", card_html, re.S).group(1)
            for row in re.findall(r"<tr>(.*?)</tr>", body, re.S):
                counts.append(len(re.findall(r"<td", row)))
            return counts

        # One tool result: no Δ header, no self-delta cells, counts agree.
        one_tool = [{"_file": "tools/a.json", "tool": {"name": "ProteoBench", "version": "1"},
                     "identity": {"dataset": "test"}, "run": {"run_id": "a"},
                     "metrics": {"note_metric": "hello", "score": 1.5}}]
        card = reference_card(one_tool)
        assert "Δ" not in card, "single tool result should not get a Δ header"
        assert "+0.0%" not in card, "single tool result got a self-delta cell"
        counts = column_counts(card)
        assert len(set(counts)) == 1, f"header/body column counts disagree: {counts}"

        # Two tool results: every row matches the Δ header, categorical rows
        # render a categorical delta instead of being one cell short.
        two_tools = one_tool + [
            {"_file": "tools/b.json", "tool": {"name": "ProteoBench", "version": "1"},
             "identity": {"dataset": "test"}, "run": {"run_id": "b"},
             "metrics": {"note_metric": "world", "score": 3.0}}]
        card = reference_card(two_tools)
        assert "Δ" in card, "two tool results should get a Δ header"
        counts = column_counts(card)
        assert len(set(counts)) == 1, f"header/body column counts disagree: {counts}"
        m = re.search(r"<tr><td>note_metric</td>(.*?)</tr>", card, re.S)
        assert m and "hello → world" in m.group(1), "categorical row lost its delta cell"
        m = re.search(r"<tr><td>score</td>(.*?)</tr>", card, re.S)
        assert m and "+1.5" in m.group(1), "numeric row lost its numeric delta"
        print("  PASS: reference results delta column matches header")
    finally:
        shutil.rmtree(tmpdir)


def test_stage_regression_detection():
    """Stage pass->fail regression should be detected."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"), exist_ok=True)
        base = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "old"}},
            "run": {"run_id": "1", "run_at": "2026-08-01", "cache": "warm"},
            "performance": {
                "build": {},
                "stages": [
                    {"name": "comet", "required": True, "wall_time_s": 5.0, "status": "pass"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        current = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "new"}},
            "run": {"run_id": "2", "run_at": "2026-08-02", "cache": "warm"},
            "performance": {
                "build": {},
                "stages": [
                    {"name": "comet", "required": True, "wall_time_s": 5.0, "status": "fail"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-1.json"), "w") as f:
            json.dump(base, f)
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-2.json"), "w") as f:
            json.dump(current, f)

        openms_runs, tool_results = load_results(tmpdir)
        cur = openms_runs[-1]
        bl = openms_runs[0]

        # Directly test regression detection logic
        shared = _discover_shared_metrics(cur, bl)
        cur_c = _flat_compare(cur)
        base_c = _flat_compare(bl)
        regressed = []
        for key in shared:
            if key.startswith("stage.") and key.endswith(".status"):
                if cur_c.get(key) != "pass" and base_c.get(key) == "pass":
                    regressed.append(key)
        assert "stage.comet.status" in regressed, f"Expected regression detected, got {regressed}"

        # Also verify the rendered HTML contains "Regression detected"
        import datetime as _dt
        out_path = os.path.join(tmpdir, "report.html")
        render(cur, bl, openms_runs, tool_results, out_path, _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html_content = f.read()
        assert "Regression detected" in html_content
        print("  PASS: stage regression detection")
    finally:
        shutil.rmtree(tmpdir)


def test_optional_stage_skip_is_not_regression():
    """An optional stage going pass -> skipped must not be marked as a regression.

    Matches the actual behaviour of benchmark/run_smoke_benchmark.sh, which runs
    percolator with required: false and records skipped when the small fixture
    produces too few PSMs. The Status card's own note already says only required
    stage flips count; the regression check now enforces that.
    """
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"), exist_ok=True)
        base = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "old"}},
            "run": {"run_id": "1", "run_at": "2026-08-01", "cache": "warm"},
            "performance": {
                "build": {},
                "stages": [
                    {"name": "comet", "required": True, "wall_time_s": 5.0, "status": "pass"},
                    {"name": "percolator", "required": False, "wall_time_s": 1.0, "status": "pass"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        current = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "new"}},
            "run": {"run_id": "2", "run_at": "2026-08-02", "cache": "warm"},
            "performance": {
                "build": {},
                "stages": [
                    {"name": "comet", "required": True, "wall_time_s": 5.0, "status": "pass"},
                    {"name": "percolator", "required": False, "wall_time_s": 0.0,
                     "status": "skipped",
                     "reason": "optional stage failed (exit 1); fixture too small for this stage"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-1.json"), "w") as f:
            json.dump(base, f)
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-2.json"), "w") as f:
            json.dump(current, f)

        openms_runs, tool_results = load_results(tmpdir)
        cur = openms_runs[-1]
        bl = openms_runs[0]

        import datetime as _dt
        out_path = os.path.join(tmpdir, "report.html")
        render(cur, bl, openms_runs, tool_results, out_path,
               _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html_content = f.read()
        assert "No regression detected" in html_content, (
            "Optional stage skip must not trigger regression detection; "
            "expected 'No regression detected' in Status card.")
        assert "Regression detected:" not in html_content, (
            "Optional stage skip must not surface as 'Regression detected:'.")
        print("  PASS: optional stage skip is not a regression")
    finally:
        shutil.rmtree(tmpdir)


def test_unflagged_stages_still_detect_regression():
    """Flagless legacy data: a stage with no `required` key defaults to required.

    benchmark/results/ carries 48 v1-legacy result JSONs that were promoted to
    v2 without the `required` key being synthesised on the stages. Defaulting
    unflagged stages to optional would silently hide pass -> fail flips on all
    of them. The renderer defaults unflagged stages to required (fail-closed),
    so legacy-vs-legacy and legacy-vs-current comparisons stay detectable
    unless a runner explicitly writes `required: false`.
    """
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"), exist_ok=True)
        base = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "old"}},
            "run": {"run_id": "1", "run_at": "2026-08-01", "cache": "warm"},
            "performance": {
                "build": {},
                "stages": [
                    {"name": "comet", "wall_time_s": 5.0, "status": "pass"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        current = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "new"}},
            "run": {"run_id": "2", "run_at": "2026-08-02", "cache": "warm"},
            "performance": {
                "build": {},
                "stages": [
                    {"name": "comet", "wall_time_s": 5.0, "status": "fail"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-1.json"), "w") as f:
            json.dump(base, f)
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-2.json"), "w") as f:
            json.dump(current, f)

        openms_runs, tool_results = load_results(tmpdir)
        cur = openms_runs[-1]
        bl = openms_runs[0]

        import datetime as _dt
        out_path = os.path.join(tmpdir, "report.html")
        render(cur, bl, openms_runs, tool_results, out_path,
               _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html_content = f.read()
        assert "Regression detected:" in html_content, (
            "Flagless stage pass -> fail must still be reported as a regression; "
            "the fail-closed default treats missing `required` as required.")
        assert "stage.comet.status" in html_content, (
            "The regressed stage key must appear in the Status card.")
        # Status card and stage row must agree on how the flagless stage is treated:
        # the row should say "(required)" so the report cannot label the same comet both
        # a regression (Status card) and an "(optional)" stage (Stages card) at once.
        assert "(required)" in html_content, (
            "Flagless stage must render as (required) in the Stages card so the row "
            "label matches the Status card's regression accounting.")
        assert "(optional)" not in html_content, (
            "A flagless stage must not render as (optional) under the fail-closed default.")
        print("  PASS: flagless stage regression still detected (fail-closed default)")
    finally:
        shutil.rmtree(tmpdir)


def test_explicit_optional_overrides_flagless_baseline():
    """A runner writing `required: false` on the current side opts the stage out.

    Baseline has no `required` key (legacy); the current run marks the stage
    `required: false`. The stage's pass -> skipped flip must not count as a
    regression because at least one side is explicitly not required. This is
    the mixed-vintage case that lets new runners phase in the flag without
    needing a migration of stored baselines.
    """
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"), exist_ok=True)
        base = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "old"}},
            "run": {"run_id": "1", "run_at": "2026-08-01", "cache": "warm"},
            "performance": {
                "build": {},
                "stages": [
                    {"name": "comet", "wall_time_s": 5.0, "status": "pass"},
                    {"name": "percolator", "wall_time_s": 1.0, "status": "pass"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        current = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "new"}},
            "run": {"run_id": "2", "run_at": "2026-08-02", "cache": "warm"},
            "performance": {
                "build": {},
                "stages": [
                    {"name": "comet", "required": True, "wall_time_s": 5.0, "status": "pass"},
                    {"name": "percolator", "required": False, "wall_time_s": 0.0,
                     "status": "skipped",
                     "reason": "optional stage failed (exit 1); fixture too small for this stage"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-1.json"), "w") as f:
            json.dump(base, f)
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-2.json"), "w") as f:
            json.dump(current, f)

        openms_runs, tool_results = load_results(tmpdir)
        cur = openms_runs[-1]
        bl = openms_runs[0]

        import datetime as _dt
        out_path = os.path.join(tmpdir, "report.html")
        render(cur, bl, openms_runs, tool_results, out_path,
               _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html_content = f.read()
        assert "No regression detected" in html_content, (
            "Explicit `required: false` on the current side must suppress the "
            "regression even when the baseline is flagless.")
        assert "Regression detected:" not in html_content, (
            "Explicit `required: false` on the current side must not surface "
            "as 'Regression detected:' in the Status card.")
        print("  PASS: explicit required: false overrides a flagless baseline")
    finally:
        shutil.rmtree(tmpdir)


def test_proteobench_no_spurious_stage_keys():
    """ProteoBench comparison should not invent stage/build keys."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "proteobench", "reference"), exist_ok=True)
        base = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "proteobench", "dataset": "PXD028735", "software": {"version": "quantms-1.0"}},
            "run": {"run_id": "Exp 1", "run_at": "2026-08-01"},
            "performance": {"build": {}, "stages": []},
            "metrics": {"verdict": "unknown", "roc_auc": 0.89, "quantified_precursors": 34635},
            "tool": {"name": "quantms", "version": "1.0"},
        }
        current = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "proteobench", "dataset": "PXD028735", "software": {"version": "quantms-1.1"}},
            "run": {"run_id": "Exp 2", "run_at": "2026-08-02"},
            "performance": {"build": {}, "stages": []},
            "metrics": {"verdict": "unknown", "roc_auc": 0.91, "quantified_precursors": 41379},
            "tool": {"name": "quantms", "version": "1.1"},
        }
        with open(os.path.join(tmpdir, "proteobench", "reference", "pb-1.json"), "w") as f:
            json.dump(base, f)
        with open(os.path.join(tmpdir, "proteobench", "reference", "pb-2.json"), "w") as f:
            json.dump(current, f)

        _, tool_results = load_results(tmpdir)
        cur = tool_results[-1]
        bl = tool_results[0]

        shared = _discover_shared_metrics(cur, bl)
        # Should only have real metrics, no stage/build keys
        stage_keys = [k for k in shared if k.startswith('stage.')]
        build_keys = [k for k in shared if k.startswith('build.')]
        assert not stage_keys, f'Unexpected stage keys: {stage_keys}'
        assert not build_keys, f'Unexpected build keys: {build_keys}'
        assert "roc_auc" in shared
        assert "quantified_precursors" in shared
        print("  PASS: proteobench no spurious stage keys")
    finally:
        shutil.rmtree(tmpdir)


def test_formatter_helpers():
    """Test formatting helper functions."""
    assert fmt_seconds(5.05) == "5.0s"
    assert fmt_seconds(65.0) == "1m 05s"
    assert fmt_seconds(3665.0) == "1h 01m 05s"
    assert fmt_bytes(149265170) == "142.4 MiB"
    assert fmt_bytes(41328 * 1024) == "40.4 MiB"
    assert fmt_delta(5.0, 0.0, True) == "+5.000 (from 0)"
    assert fmt_delta(-2.5, 0.0, True) == "-2.500 (from 0)"
    assert fmt_delta(0.0, 0.0, True) == "+0.000 (+0.0%)"
    assert fmt_delta(0.0, 5.0, True) == "-5.0 (-100.0%)"
    assert fmt_delta(None, 5.0, True) == "—"
    assert fmt_delta(5.0, None, True) == "—"
    print("  PASS: formatter helpers")


def _write_raw_openswath(path, run_id, run_at, wall=2.76, verdict="pass"):
    """Write a raw CI-style openswath.json (mirrors run_openswath_benchmark.sh output)."""
    raw = {
        "schema": "openms-benchmarking/report/v1",
        "source": "openms",
        "benchmark": "openswath_dia",
        "milestone": 2,
        "run_id": run_id,
        "run_at": run_at,
        "openms_sha": "f1768367fa66f7901b4fa78a9ebece64b2ce9024",
        "cache": "none",
        "dataset": "OpenSwathWorkflow_1 (DIA, 7 peptides, 5 SWATH windows)",
        "stages": [
            {"name": "openswath_workflow", "required": True, "exit_code": 0,
             "wall_time_s": wall, "cpu_time_s": 0.21, "peak_rss_kb": 65656,
             "status": "pass", "reason": ""}
        ],
        "verdict": verdict,
        "correctness": {
            "expected_features": 6, "actual_features": 6, "features_match": True,
            "overall_quality_sum": 14.088245, "total_intensity": 149891.59,
            "qc_charge_distribution": [[1, 19], [2, 19], [3, 19]],
        },
        "tool_versions": {"openswath_version": "n/a"},
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(raw, fh)
    return raw


def _normalize_args(raw_path, run_id, results_dir, **overrides):
    import argparse
    kw = dict(cache="", build_time=3412.0, artifact_bytes=149265164,
              run_at="", dataset="", out=None,
              runtime_source="source", package_filename="", package_sha256="",
              package_archive_dir="", package_date="")
    kw.update(overrides)
    return argparse.Namespace(openswath_json=raw_path, run_id=run_id,
                              results_dir=results_dir, **kw)


def _mk_run(bench, run_id, sha, run_at, cache="none"):
    """Minimal stored v2 OpenMS run for baseline-selection tests."""
    return {
        "schema": "openms-benchmarking/report/v2",
        "_file": f"{bench}/openms/{bench}-{run_id}.json",
        "identity": {
            "benchmark": bench,
            "benchmark_version": 1,
            "dataset": "synthetic",
            "software": {"name": "OpenMS", "version": sha},
            "configuration": {"use_ms2rescore": False},
        },
        "run": {"run_id": run_id, "run_at": run_at, "cache": cache},
        "performance": {
            "wall_time_s": 1.0, "cpu_time_s": 1.0, "peak_rss_kb": 1,
            "build": {"wall_time_s": 60.0, "artifact_bytes": 1000},
            "stages": [],
        },
        "metrics": {"verdict": "pass"},
    }


def test_sha_is_ancestor_offline_safe(monkeypatch=None):
    """_sha_is_ancestor treats unknown/failed lookups as None (never raises)
    and short-form prefixes of the same commit are not ancestors."""
    old_cache, old_disabled = _GH_COMPARE_CACHE.copy(), _GH_API_DISABLED
    _GH_COMPARE_CACHE.clear()
    try:
        # short-form prefix of itself -> same commit -> not an ancestor
        full = "e4b9609c95cac0c64b7d991d0c047d5fac2c7a27"
        assert _sha_is_ancestor(full, full) is False
        assert _sha_is_ancestor(full[:10], full) is False
        assert _sha_is_ancestor(full, full[:10]) is False
        # empty inputs are unknown
        assert _sha_is_ancestor("", full) is None
        # unreachable API -> None, not an exception (bogus host + no network
        # path is not a GitHub error class we can rely on, so assert only on
        # the non-raising contract for empty/disabled cases)
    finally:
        _GH_COMPARE_CACHE.clear()
        _GH_COMPARE_CACHE.update(old_cache)
        import report_generate
        report_generate._GH_API_DISABLED = old_disabled


def test_sha_is_ancestor_uses_compare_api(monkeypatch=None):
    """The compare-API path returns True for ancestors and False for
    non-ancestors, using an injected urllib handler (no real network)."""
    import report_generate
    import urllib.request as _ur

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"{}"

    def make_urlopen(compare_status):
        def urlopen(req, timeout=None):
            url = req.full_url
            assert "api.github.com/repos/OpenMS/OpenMS/compare/" in url
            # report_generate reads via json.load(resp): feed a tiny file obj
            import io

            resp_read = io.BytesIO(
                ('{"status": "%s"}' % compare_status).encode("ascii")
            )
            resp_read.__enter__ = lambda s: s
            resp_read.__exit__ = lambda s, *a: False
            return resp_read
        return urlopen

    old_cache, old_disabled = _GH_COMPARE_CACHE.copy(), _GH_API_DISABLED
    _GH_COMPARE_CACHE.clear()
    real_urlopen = _ur.urlopen
    try:
        base = "5f0f5de7b5019a9114a8231670534b1621250556"
        head = "e4b9609c95cac0c64b7d991d0c047d5fac2c7a27"
        _ur.urlopen = make_urlopen("ahead")  # base is ancestor of head
        assert _sha_is_ancestor(base, head) is True
        assert (base, head) in _GH_COMPARE_CACHE  # cached

        other = "ffffffffffffffffffffffffffffffffffffffff"
        _ur.urlopen = make_urlopen("diverged")  # not an ancestor
        assert _sha_is_ancestor(other, head) is False
    finally:
        _ur.urlopen = real_urlopen
        _GH_COMPARE_CACHE.clear()
        _GH_COMPARE_CACHE.update(old_cache)
        report_generate._GH_API_DISABLED = old_disabled


def test_sha_is_ancestor_rate_limit_disables(monkeypatch=None):
    """A 403/429 response disables further API use for the process instead of
    hammering a rate-limited endpoint; already-cached pairs stay cached."""
    import report_generate
    import urllib.error
    import urllib.request as _ur

    calls = []

    def urlopen_403(req, timeout=None):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 403, "rate limited", {}, None)

    old_cache, old_disabled = _GH_COMPARE_CACHE.copy(), _GH_API_DISABLED
    _GH_COMPARE_CACHE.clear()
    real_urlopen = _ur.urlopen
    try:
        _ur.urlopen = urlopen_403
        assert _sha_is_ancestor("aaaa", "bbbb") is None
        assert _sha_is_ancestor("cccc", "dddd") is None
        assert len(calls) == 1  # second lookup served from the disabled flag
        assert report_generate._GH_API_DISABLED is True
    finally:
        _ur.urlopen = real_urlopen
        _GH_COMPARE_CACHE.clear()
        _GH_COMPARE_CACHE.update(old_cache)
        report_generate._GH_API_DISABLED = old_disabled


def test_pick_baseline_prefers_ancestor_sha():
    """With SHA ancestry available, the baseline is the newest ancestor run,
    even when a newer non-ancestor run exists by timestamp."""
    sha_a = "1111111111111111111111111111111111111111"
    sha_b = "2222222222222222222222222222222222222222"
    sha_c = "3333333333333333333333333333333333333333"
    old_cache = _GH_COMPARE_CACHE.copy()
    _GH_COMPARE_CACHE.clear()
    _GH_COMPARE_CACHE[(sha_a, sha_c)] = True   # run A is an ancestor
    _GH_COMPARE_CACHE[(sha_b, sha_c)] = False  # run B is NOT (diverged)
    try:
        runs = [
            _mk_run("smoke", "A", sha_a, "2026-08-01T00:00:00Z"),
            _mk_run("smoke", "B", sha_b, "2026-08-02T00:00:00Z"),
        ]
        current = _mk_run("smoke", "C", sha_c, "2026-08-03T00:00:00Z")
        baseline = pick_baseline(current, runs)
        assert _run_id(baseline) == "A", _run_id(baseline)
    finally:
        _GH_COMPARE_CACHE.clear()
        _GH_COMPARE_CACHE.update(old_cache)


def test_pick_baseline_falls_back_to_timestamp_when_no_ancestor():
    """No ancestor (or ancestry unresolvable) -> timestamp rule, unchanged."""
    sha_a = "1111111111111111111111111111111111111111"
    sha_b = "2222222222222222222222222222222222222222"
    sha_c = "3333333333333333333333333333333333333333"
    old_cache = _GH_COMPARE_CACHE.copy()
    _GH_COMPARE_CACHE.clear()
    _GH_COMPARE_CACHE[(sha_a, sha_c)] = False  # A is not an ancestor
    _GH_COMPARE_CACHE[(sha_b, sha_c)] = False  # B is not an ancestor
    try:
        runs = [
            _mk_run("smoke", "A", sha_a, "2026-08-01T00:00:00Z"),
            _mk_run("smoke", "B", sha_b, "2026-08-02T00:00:00Z"),
        ]
        current = _mk_run("smoke", "C", sha_c, "2026-08-03T00:00:00Z")
        baseline = pick_baseline(current, runs)
        assert _run_id(baseline) == "B"  # latest by run_at
        # same result when ancestry explicitly disabled
        baseline = pick_baseline(current, runs, use_sha_ancestry=False)
        assert _run_id(baseline) == "B"
        # and when the current run's SHA is unusable
        current2 = _mk_run("smoke", "C", "unknown", "2026-08-03T00:00:00Z")
        baseline = pick_baseline(current2, runs)
        assert _run_id(baseline) == "B"
    finally:
        _GH_COMPARE_CACHE.clear()
        _GH_COMPARE_CACHE.update(old_cache)


def test_pick_baseline_unknown_ancestry_falls_back():
    """Unresolvable ancestry (API unavailable -> None) falls back to the
    timestamp rule rather than crashing or selecting nothing."""
    sha_a = "1111111111111111111111111111111111111111"
    sha_b = "2222222222222222222222222222222222222222"
    sha_c = "3333333333333333333333333333333333333333"
    old_cache, old_disabled = _GH_COMPARE_CACHE.copy(), _GH_API_DISABLED
    _GH_COMPARE_CACHE.clear()
    _GH_COMPARE_CACHE[(sha_a, sha_c)] = None  # ancestry unresolvable
    _GH_COMPARE_CACHE[(sha_b, sha_c)] = None
    try:
        runs = [
            _mk_run("smoke", "A", sha_a, "2026-08-01T00:00:00Z"),
            _mk_run("smoke", "B", sha_b, "2026-08-02T00:00:00Z"),
        ]
        current = _mk_run("smoke", "C", sha_c, "2026-08-03T00:00:00Z")
        baseline = pick_baseline(current, runs)
        assert _run_id(baseline) == "B"
    finally:
        _GH_COMPARE_CACHE.clear()
        _GH_COMPARE_CACHE.update(old_cache)
        import report_generate
        report_generate._GH_API_DISABLED = old_disabled


def test_pick_baseline_oldest_run_has_no_baseline():
    """The oldest stored run is not compared against a newer one."""
    runs = [_mk_run("smoke", str(m), "unknown", f"2026-0{m}-01T00:00:00Z")
            for m in (1, 2, 3)]
    assert pick_baseline(runs[1], runs, use_sha_ancestry=False) is runs[0]
    assert pick_baseline(runs[0], runs, use_sha_ancestry=False) is None


def test_pick_baseline_needs_run_at_on_both_sides():
    """Without run_at the order of two runs is unknown, so neither is a baseline."""
    dated = _mk_run("smoke", "A", "unknown", "2026-01-01T00:00:00Z")
    undated = _mk_run("smoke", "B", "unknown", "")
    assert pick_baseline(undated, [dated, undated], use_sha_ancestry=False) is None
    assert pick_baseline(dated, [dated, undated], use_sha_ancestry=False) is None


def test_normalize_openswath_to_v2():
    """normalize openswath maps a raw v1 result into valid v2, preserving identity,
    stage metrics, correctness and verdict."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        _write_raw_openswath(raw_path, "32995654115", "2026-08-26T18:40:29Z")
        normalize_openswath(_normalize_args(raw_path, "32995654115", tmpdir))

        out_path = os.path.join(tmpdir, "openswath_dia", "openms",
                                "openswath_dia-32995654115.json")
        assert os.path.exists(out_path), "default output path not created"
        with open(out_path, encoding="utf-8") as fh:
            out = json.load(fh)

        assert out["schema"] == "openms-benchmarking/report/v2"
        assert out["identity"]["benchmark"] == "openswath_dia"
        assert out["identity"]["software"]["version"] == \
            "f1768367fa66f7901b4fa78a9ebece64b2ce9024"
        assert out["identity"]["dataset"].startswith("OpenSwathWorkflow_1")
        assert out["run"]["run_id"] == "32995654115"
        assert out["run"]["run_at"] == "2026-08-26T18:40:29Z"  # taken from raw
        assert out["run"]["cache"] == "none"                    # taken from raw
        st = out["performance"]["stages"][0]
        assert st["name"] == "openswath_workflow" and st["wall_time_s"] == 2.76
        assert st["peak_rss_kb"] == 65656 and st["status"] == "pass"
        assert out["performance"]["wall_time_s"] == 2.76
        assert out["performance"]["build"] == {"wall_time_s": 3412.0,
                                                "artifact_bytes": 149265164}
        assert out["metrics"]["verdict"] == "pass"
        assert out["correctness"]["actual_features"] == 6
        assert out["correctness"]["features_match"] is True

        # the stored file must round-trip through the generic loader
        runs, _ = load_results(tmpdir)
        assert len(runs) == 1 and _benchmark_name(runs[0]) == "openswath_dia"
        print("  PASS: normalize openswath -> v2")
    finally:
        shutil.rmtree(tmpdir)


def test_normalize_openswath_rejects_nonfinite():
    """NaN/Infinity stage metrics must fail loudly, not silently enter the schema."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        raw = _write_raw_openswath(raw_path, "X", "2026-08-26T18:40:29Z")
        raw["stages"][0]["wall_time_s"] = float("nan")
        with open(raw_path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)  # emits a bare NaN token
        try:
            normalize_openswath(_normalize_args(raw_path, "X", tmpdir))
        except SystemExit:
            print("  PASS: normalize openswath rejects non-finite metrics")
        else:
            raise AssertionError("NaN wall_time_s was accepted")
    finally:
        shutil.rmtree(tmpdir)


def test_normalize_openswath_baseline_comparison():
    """Two normalized OpenSwath runs get baseline selection and a comparison
    table from the existing generic machinery - no OpenSwath-specific code."""
    tmpdir = tempfile.mkdtemp()
    try:
        for rid, at, wall in (("100", "2026-08-26T18:40:29Z", 2.76),
                              ("200", "2026-08-27T18:40:29Z", 3.10)):
            raw_path = os.path.join(tmpdir, f"raw-{rid}.json")
            _write_raw_openswath(raw_path, rid, at, wall=wall)
            normalize_openswath(_normalize_args(raw_path, rid, tmpdir))

        runs, tools = load_results(tmpdir)
        assert len(runs) == 2 and not tools
        current = runs[-1]                     # newest by run_at
        baseline = pick_baseline(current, runs)
        assert _run_id(baseline) == "100" and _run_id(current) == "200"

        shared = _discover_shared_metrics(current, baseline)
        assert "stage.openswath_workflow.wall_time_s" in shared
        assert "correctness.actual_features" in shared
        assert "build.wall_time_s" in shared

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(current, baseline, runs, tools, out_path,
               _dt.datetime(2026, 8, 27, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as fh:
            html = fh.read()
        assert "openswath_dia" in html
        assert "openswath_workflow" in html
        assert "Correctness" in html and "features_match" in html
        assert "current vs previous run" in html
        assert "32995654115" not in html  # synthetic ids only
        print("  PASS: normalize openswath baseline comparison end-to-end")
    finally:
        shutil.rmtree(tmpdir)


def test_normalize_openswath_missing_correctness_defaults():
    """Adapted from PR #1's test_normalize_openswath_missing_files: a raw result
    without correctness/tool_versions blocks normalizes with empty defaults
    instead of crashing (promised by the current raw-JSON implementation)."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        raw = _write_raw_openswath(raw_path, "MIN", "2026-08-26T18:40:29Z")
        raw.pop("correctness")
        raw.pop("tool_versions")
        with open(raw_path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        normalize_openswath(_normalize_args(raw_path, "MIN", tmpdir))

        out_path = os.path.join(tmpdir, "openswath_dia", "openms",
                                "openswath_dia-MIN.json")
        with open(out_path, encoding="utf-8") as fh:
            out = json.load(fh)
        assert out["schema"] == "openms-benchmarking/report/v2"
        assert out["correctness"] == {}
        assert out["tool_versions"] == {}
        assert out["metrics"]["verdict"] == "pass"
        print("  PASS: normalize openswath missing correctness/tool_versions -> empty defaults")
    finally:
        shutil.rmtree(tmpdir)


def test_normalize_openswath_missing_or_empty_stages():
    """Adapted from PR #1's test_normalize_openswath_missing_stages/_empty_stages:
    missing or empty stage lists must not crash and must aggregate to zero,
    with verdict taken from the raw payload (default 'unknown')."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        raw = _write_raw_openswath(raw_path, "NOSTAGE", "2026-08-26T18:40:29Z")
        raw.pop("stages")
        raw.pop("verdict")
        with open(raw_path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        normalize_openswath(_normalize_args(raw_path, "NOSTAGE", tmpdir))
        with open(os.path.join(tmpdir, "openswath_dia", "openms",
                               "openswath_dia-NOSTAGE.json"), encoding="utf-8") as fh:
            out = json.load(fh)
        assert out["performance"]["stages"] == []
        assert out["performance"]["wall_time_s"] == 0
        assert out["performance"]["cpu_time_s"] == 0
        assert out["performance"]["peak_rss_kb"] == 0
        assert out["metrics"]["verdict"] == "unknown"

        raw2_path = os.path.join(tmpdir, "openswath-empty.json")
        raw2 = _write_raw_openswath(raw2_path, "EMPTYSTAGE", "2026-08-26T18:40:29Z")
        raw2["stages"] = []
        with open(raw2_path, "w", encoding="utf-8") as fh:
            json.dump(raw2, fh)
        normalize_openswath(_normalize_args(raw2_path, "EMPTYSTAGE", tmpdir))
        with open(os.path.join(tmpdir, "openswath_dia", "openms",
                               "openswath_dia-EMPTYSTAGE.json"), encoding="utf-8") as fh:
            out2 = json.load(fh)
        assert out2["performance"]["stages"] == []
        assert out2["performance"]["wall_time_s"] == 0
        print("  PASS: normalize openswath missing/empty stages -> zero aggregates")
    finally:
        shutil.rmtree(tmpdir)


def test_normalize_openswath_failure_propagation():
    """Adapted from PR #1's test_normalize_openswath_required_stage_fail: a failing
    required stage and a fail verdict must survive normalization unchanged."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        raw = _write_raw_openswath(raw_path, "FAILRUN", "2026-08-26T18:40:29Z",
                                   wall=0.5, verdict="fail")
        raw["stages"][0]["status"] = "fail"
        raw["stages"][0]["exit_code"] = 1
        raw["stages"][0]["reason"] = "crashed"
        with open(raw_path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        normalize_openswath(_normalize_args(raw_path, "FAILRUN", tmpdir))
        with open(os.path.join(tmpdir, "openswath_dia", "openms",
                               "openswath_dia-FAILRUN.json"), encoding="utf-8") as fh:
            out = json.load(fh)
        assert out["metrics"]["verdict"] == "fail"
        st = out["performance"]["stages"][0]
        assert st["status"] == "fail" and st["exit_code"] == 1
        assert st["reason"] == "crashed"
        assert out["performance"]["wall_time_s"] == 0.5
        print("  PASS: normalize openswath failure propagation")
    finally:
        shutil.rmtree(tmpdir)


def test_runtime_source_default():
    """Pre-Stage-1 results (no identity.runtime) read as source mode."""
    run = {"schema": "openms-benchmarking/report/v2",
           "identity": {"benchmark": "smoke", "software": {"version": "abc123"}}}
    assert _runtime_source(run) == "source"
    # _runtime_identity with default args emits the minimal source object
    import argparse
    ns = argparse.Namespace(runtime_source="source")
    assert _runtime_identity(ns) == {"runtime_source": "source"}
    print("  PASS: runtime_source defaults to source")


def test_runtime_identity_package_requires_metadata():
    """Package mode without full package metadata must fail loudly (normalize
    can never write a package run whose provenance is incomplete)."""
    import argparse
    ns = argparse.Namespace(runtime_source="package", package_filename="",
                            package_sha256="abc", package_archive_dir="",
                            package_date="")
    try:
        _runtime_identity(ns)
    except SystemExit:
        print("  PASS: package identity refuses incomplete metadata")
    else:
        raise AssertionError("incomplete package metadata did not fail")


def test_normalize_openswath_package_provenance():
    """normalize openswath with --runtime-source package records the full
    package identity and keeps it distinct from a source run's identity."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        _write_raw_openswath(raw_path, "424242", "2026-09-27T00:00:00Z")
        normalize_openswath(_normalize_args(
            raw_path, "424242", tmpdir,
            runtime_source="package",
            package_filename="OpenMS-3.6.0-pre-nightly-2026-09-24-Debian-Linux-x86_64.deb",
            package_sha256="deadbeef" * 8,
            package_archive_dir="2026.09.25",
            package_date="2026-09-24",
            build_time=0.0,
        ))
        out_path = os.path.join(tmpdir, "openswath_dia", "openms",
                                "openswath_dia-424242.json")
        with open(out_path, encoding="utf-8") as fh:
            out = json.load(fh)
        rt = out["identity"]["runtime"]
        assert rt["runtime_source"] == "package"
        assert rt["package"]["filename"].endswith(".deb")
        assert rt["package"]["sha256"] == "deadbeef" * 8
        assert rt["package"]["archive_dir"] == "2026.09.25"
        assert rt["package"]["date"] == "2026-09-24"
        # ...and the same file still round-trips through the loader
        runs, _ = load_results(tmpdir)
        assert len(runs) == 1 and _runtime_source(runs[0]) == "package"
        print("  PASS: normalize openswath records package provenance")
    finally:
        shutil.rmtree(tmpdir)


def test_package_run_excluded_from_sha_ancestry():
    """A package run must never be selected as an SHA-ancestor baseline, and a
    package current run must fall back to the timestamp rule."""
    base = _mk_run("smoke", "111", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                   "2026-09-01T00:00:00Z")
    base["identity"]["runtime"] = {"runtime_source": "source"}
    pkg_newer = _mk_run("smoke", "222", "8b25c6e",
                        "2026-09-02T00:00:00Z")
    pkg_newer["identity"]["runtime"] = {
        "runtime_source": "package",
        "package": {"filename": "x.deb", "sha256": "d" * 64,
                    "archive_dir": "2026.09.03", "date": "2026-09-02"},
    }
    current = _mk_run("smoke", "333", "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                      "2026-09-03T00:00:00Z")
    current["identity"]["runtime"] = {"runtime_source": "source"}
    import report_generate
    saved_fn = report_generate._sha_is_ancestor
    try:
        # Deterministic ancestry: every source run is an "ancestor". The
        # package run must be filtered from the candidate pool BEFORE this
        # predicate is consulted, so despite qualifying by SHA it can't win.
        report_generate._sha_is_ancestor = lambda b, h: True
        b1 = pick_baseline(current, [base, pkg_newer, current])
        assert b1 is base, "package run selected as SHA-ancestor baseline"
        # Package current: ancestry comparison is skipped entirely, so even a
        # source run that would qualify by SHA is not used; timestamp decides.
        report_generate._sha_is_ancestor = lambda b, h: False
        b2 = pick_baseline(pkg_newer, [base, current, pkg_newer])
        assert b2 is base, "package current did not fall back to timestamp rule"
    finally:
        report_generate._sha_is_ancestor = saved_fn
    print("  PASS: package runs excluded from SHA-ancestor selection")


def test_current_run_never_its_own_baseline():
    """--current must never compare a run against itself: the current file is
    also discovered from the results tree as a *separate* object, and
    pick_baseline excludes only by object identity. Baseline selection must
    therefore exclude the current run by file path; with no other candidates
    the report renders without a comparison card instead of self-comparing."""
    tmpdir = tempfile.mkdtemp()
    try:
        run = {"schema": "openms-benchmarking/report/v2",
               "identity": {"benchmark": "smoke", "dataset": "t",
                            "software": {"version": "a" * 40}},
               "run": {"run_id": "77", "run_at": "2026-09-01T00:00:00Z",
                       "cache": "none"},
               "performance": {"stages": []},
               "metrics": {"verdict": "pass"}}
        cur_path = os.path.join(tmpdir, "smoke", "openms", "smoke-77.json")
        os.makedirs(os.path.dirname(cur_path), exist_ok=True)
        with open(cur_path, "w", encoding="utf-8") as fh:
            json.dump(run, fh)

        import argparse
        args = argparse.Namespace(results_dir=tmpdir, current=cur_path,
                                  baseline=None, no_sha_baseline=False,
                                  out=os.path.join(tmpdir, "report.html"))
        render_cmd(args)  # must not exit even with zero baseline candidates
        with open(args.out, encoding="utf-8") as fh:
            html = fh.read()
        assert "current vs previous run" not in html, \
            "current run was compared against itself"
        print("  PASS: --current is never its own baseline")
    finally:
        shutil.rmtree(tmpdir)


def _write_v1_smoke(path, run_id, run_at, wall):
    """Write one flat v1 smoke result, as stored before the v2 schema."""
    v1 = {"schema": "openms-benchmarking/report/v1", "source": "openms",
          "benchmark": "smoke", "run_id": run_id, "run_at": run_at,
          "openms_sha": "f1768367fa66f7901b4fa78a9ebece64b2ce9024",
          "cache": "cold", "verdict": "pass",
          "build": {"wall_time_s": 60.0, "artifact_bytes": 1024},
          "stages": [{"name": "comet", "required": True, "exit_code": 0,
                      "wall_time_s": wall, "cpu_time_s": 0.5,
                      "peak_rss_kb": 2048, "status": "pass", "reason": ""}]}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(v1, fh)


def _render_cmd_html(results_dir, current, baseline=None):
    """Run render_cmd offline and return the report HTML."""
    import argparse
    args = argparse.Namespace(results_dir=results_dir, current=current,
                              baseline=baseline, no_sha_baseline=True,
                              out=os.path.join(results_dir, "report.html"))
    render_cmd(args)
    with open(args.out, encoding="utf-8") as fh:
        return fh.read()


def _render_cmd_exit_message(results_dir, current=None, baseline=None):
    """Run render_cmd offline, expecting it to exit; return the message."""
    import argparse
    args = argparse.Namespace(results_dir=results_dir, current=current,
                              baseline=baseline, no_sha_baseline=True,
                              out=os.path.join(results_dir, "report.html"))
    try:
        render_cmd(args)
    except SystemExit as exc:
        assert isinstance(exc.code, str), f"expected a message, got {exc.code!r}"
        return exc.code
    raise AssertionError("render_cmd did not exit")


def test_baseline_directory_exits_with_message():
    """--baseline <directory> must name the flag and the reason."""
    tmpdir = tempfile.mkdtemp()
    try:
        _write_v1_smoke(os.path.join(tmpdir, "openms", "smoke-5.json"),
                        "5", "2026-08-01T00:00:00Z", 1.5)
        msg = _render_cmd_exit_message(tmpdir, baseline=tmpdir)
        assert "--baseline " in msg, msg
        assert "is a directory" in msg, msg
        print("  PASS: --baseline <directory> exits with a message")
    finally:
        shutil.rmtree(tmpdir)


def test_baseline_invalid_json_exits_with_message():
    """--baseline <file that is not JSON> must report the parse error."""
    tmpdir = tempfile.mkdtemp()
    try:
        _write_v1_smoke(os.path.join(tmpdir, "openms", "smoke-5.json"),
                        "5", "2026-08-01T00:00:00Z", 1.5)
        bad = os.path.join(tmpdir, "notjson.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("not json")
        msg = _render_cmd_exit_message(tmpdir, baseline=bad)
        assert "cannot read result JSON" in msg, msg
        assert "Expecting value" in msg, msg
        print("  PASS: --baseline <invalid JSON> exits with a message")
    finally:
        shutil.rmtree(tmpdir)


def test_current_missing_file_exits_with_message():
    """--current <missing path> must name the flag and the reason."""
    tmpdir = tempfile.mkdtemp()
    try:
        _write_v1_smoke(os.path.join(tmpdir, "openms", "smoke-5.json"),
                        "5", "2026-08-01T00:00:00Z", 1.5)
        msg = _render_cmd_exit_message(
            tmpdir, current=os.path.join(tmpdir, "missing.json"))
        assert "--current " in msg, msg
        assert "No such file or directory" in msg, msg
        print("  PASS: --current <missing path> exits with a message")
    finally:
        shutil.rmtree(tmpdir)


def test_current_v1_file_is_promoted():
    """--current reads its file directly rather than through load_results, so
    it must promote v1 itself; otherwise a passing v1 run renders as
    'Verdict is unknown' without its build and stage cards."""
    tmpdir = tempfile.mkdtemp()
    try:
        path = os.path.join(tmpdir, "openms", "smoke-5.json")
        _write_v1_smoke(path, "5", "2026-08-01T00:00:00Z", 1.5)
        html = _render_cmd_html(tmpdir, path)
        assert "Verdict is unknown" not in html, "v1 verdict was lost"
        assert "No regression detected" in html
        assert "smoke benchmark" in html
        assert "f1768367fa" in html
        assert "<h2>Build</h2>" in html, "v1 build metrics were lost"
        assert "Pipeline stages" in html, "v1 stages were lost"
        assert "openms/smoke-5.json" in html
        assert "current vs previous run" not in html, \
            "promoted current run was compared against itself"
        print("  PASS: --current promotes a v1 result file")
    finally:
        shutil.rmtree(tmpdir)


def test_baseline_v1_path_is_promoted():
    """--baseline <path> also reads its file directly: a v1 baseline must be
    promoted or the comparison has no baseline values at all."""
    tmpdir = tempfile.mkdtemp()
    try:
        cur = os.path.join(tmpdir, "results", "openms", "smoke-6.json")
        base = os.path.join(tmpdir, "elsewhere", "smoke-5.json")
        _write_v1_smoke(cur, "6", "2026-08-02T00:00:00Z", 2.5)
        _write_v1_smoke(base, "5", "2026-08-01T00:00:00Z", 1.5)
        html = _render_cmd_html(os.path.join(tmpdir, "results"), cur, base)
        row = re.search(r"<tr><td class='mono'>stage\.comet\.wall_time_s</td>"
                        r"(.*?)</tr>", html, re.S)
        assert row, "no comparison row for the comet stage"
        cells = re.findall(r"<td class='num'>(.*?)</td>", row.group(1))
        assert cells[:2] == ["1.5s", "2.5s"], cells
        assert "elsewhere/smoke-5.json" in html, "baseline source label was lost"
        print("  PASS: --baseline <path> promotes a v1 result file")
    finally:
        shutil.rmtree(tmpdir)


def test_promote_v1_carries_file_reference():
    """load_results records _file before v1 promotion; the promoted run must
    keep it. Without this, every promoted v1 run renders with an empty source
    label and --current deduplication (which keys on _file) cannot see it."""
    v1 = {"schema": "openms-benchmarking/report/v1", "source": "openms",
          "benchmark": "smoke", "run_id": "5",
          "run_at": "2026-08-01T00:00:00Z",
          "openms_sha": "f1768367fa66f7901b4fa78a9ebece64b2ce9024"}
    v1["_file"] = "smoke/openms/smoke-5.json"  # as load_results sets it
    promoted = _promote_v1(v1)
    assert promoted.get("_file") == "smoke/openms/smoke-5.json"
    # ...and a v1 run discovered from disk carries it end to end
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "openms"))
        with open(os.path.join(tmpdir, "openms", "smoke-5.json"), "w") as fh:
            json.dump(v1, fh)
        runs, _ = load_results(tmpdir)
        assert runs and runs[0].get("_file") == "openms/smoke-5.json"
        print("  PASS: v1 promotion carries the _file reference")
    finally:
        shutil.rmtree(tmpdir)


def _trend_run(run_id, run_at, benchmark="smoke", dataset="fixture",
               runtime_source="source", metrics=None, **performance):
    """Build a minimal v2 OpenMS result for trend tests."""
    return {
        "schema": "openms-benchmarking/report/v2",
        "identity": {
            "benchmark": benchmark,
            "dataset": dataset,
            "software": {"name": "OpenMS", "version": "abc123"},
            "runtime": {"runtime_source": runtime_source},
        },
        "run": {"run_id": run_id, "run_at": run_at, "cache": "warm"},
        "performance": dict(performance),
        "metrics": dict(metrics or {}),
    }


def test_build_history_series_groups_by_benchmark_dataset_runtime():
    """Runs split into one series per (benchmark, dataset, runtime_source)."""
    runs = [
        _trend_run("1", "2026-08-01T00:00:00Z"),
        _trend_run("2", "2026-08-02T00:00:00Z", dataset="other"),
        _trend_run("3", "2026-08-03T00:00:00Z", benchmark="openswath_dia"),
        _trend_run("4", "2026-08-04T00:00:00Z", runtime_source="package"),
    ]
    series = build_history_series(runs)
    keys = [s["key"] for s in series]
    assert len(series) == 4
    assert ("smoke", "fixture", "source") in keys
    assert ("smoke", "other", "source") in keys
    assert ("openswath_dia", "fixture", "source") in keys
    assert ("smoke", "fixture", "package") in keys
    assert [s["key"] for s in series] == sorted(keys)
    print("  PASS: history series grouping")


def test_build_history_series_orders_chronologically():
    """Each series lists runs oldest -> newest regardless of input order."""
    runs = [
        _trend_run("late", "2026-08-03T00:00:00Z"),
        _trend_run("early", "2026-08-01T00:00:00Z"),
        _trend_run("mid", "2026-08-02T00:00:00Z"),
    ]
    series = build_history_series(runs)
    assert len(series) == 1
    assert [r["run"]["run_id"] for r in series[0]["runs"]] == ["early", "mid", "late"]
    print("  PASS: history series chronological ordering")


def test_build_history_series_discovers_metrics_and_preserves_missing():
    """Metric keys are discovered dynamically; missing values stay None."""
    runs = [
        _trend_run("1", "2026-08-01T00:00:00Z",
                   wall_time_s=10.0, cpu_time_s=20.0, peak_rss_kb=300000,
                   metrics={"psms": 100}),
        _trend_run("2", "2026-08-02T00:00:00Z",
                   wall_time_s=11.0, cpu_time_s=21.0, peak_rss_kb=310000,
                   metrics={"psms": 120, "score": 0.5}),
        _trend_run("3", "2026-08-03T00:00:00Z",
                   wall_time_s=12.0, cpu_time_s=22.0, peak_rss_kb=320000,
                   metrics={"psms": 110, "score": 1.25}),
    ]
    series = build_history_series(runs)
    assert len(series) == 1
    cols = {c["name"]: c["kind"] for c in series[0]["columns"]}
    # fixed performance scalars are always discovered
    assert "performance.wall_time_s" in cols
    assert "performance.cpu_time_s" in cols
    assert "performance.peak_rss_kb" in cols
    # dynamic metrics keys are discovered, verdict excluded
    assert "psms" in cols and "score" in cols
    assert "verdict" not in cols
    # score is absent from the first two runs -> None placeholders kept
    assert series[0]["values"]["score"] == [None, 0.5, 1.25]
    assert series[0]["values"]["psms"] == [100, 120, 110]
    print("  PASS: dynamic metric discovery + missing values")


def test_build_history_series_numeric_vs_categorical_and_bool():
    """Series-wide classification: bools are categorical, mixed types too."""
    runs = [
        _trend_run("1", "2026-08-01T00:00:00Z",
                   wall_time_s=10.0, metrics={"ok": True}),
        _trend_run("2", "2026-08-02T00:00:00Z",
                   wall_time_s=20.0, metrics={"ok": False, "label": "v2"}),
        _trend_run("3", "2026-08-03T00:00:00Z",
                   wall_time_s=30.0, metrics={"label": "v1"}),
    ]
    series = build_history_series(runs)
    cols = {c["name"]: c["kind"] for c in series[0]["columns"]}
    assert cols["ok"] == "categorical"  # bool must not count as numeric
    assert cols["label"] == "categorical"  # mixed strings
    assert cols["performance.wall_time_s"] == "numeric"
    assert series[0]["values"]["ok"] == [True, False, None]
    print("  PASS: numeric vs categorical classification (incl. bool)")


def test_render_trends_v1_promotion_path():
    """v1 files promoted through load_results() still produce a Trends card."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "openms"))
        for i, (run_id, run_at) in enumerate([("101", "2026-08-01T10:00:00Z"),
                                              ("102", "2026-08-02T10:00:00Z")]):
            v1 = {
                "schema": "openms-benchmarking/report/v1",
                "source": "openms",
                "benchmark": "smoke",
                "milestone": 1,
                "run_id": run_id,
                "run_at": run_at,
                "openms_sha": "f1768367fa66f7901b4fa78a9ebece64b2ce9024",
                "cache": "warm",
                "dataset": "smoke fixture (CometAdapter_3)",
                "stages": [{"name": "comet", "wall_time_s": 5.0 + i, "status": "pass"}],
                "verdict": "pass",
                "metrics": {"psms": 100 + i},
            }
            with open(os.path.join(tmpdir, "openms", f"smoke-{run_id}.json"), "w") as fh:
                json.dump(v1, fh)

        openms_runs, tool_results = load_results(tmpdir)
        current = openms_runs[-1]
        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(current, None, openms_runs, tool_results, out_path,
               _dt.datetime(2026, 8, 2, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html = f.read()

        assert "Trends " in html
        assert "smoke · smoke fixture (CometAdapter_3) · source" in html
        assert "psms" in html
        # verdict is excluded from Trends entirely
        assert '<th class="num">verdict</th>' not in html
        # rows are oldest -> newest inside the Trends card
        idx = html.find("Trends ")
        assert idx != -1
        assert html.find("<td>2026-08-01T10:00:00Z</td>", idx) \
            < html.find("<td>2026-08-02T10:00:00Z</td>", idx)
        print("  PASS: render Trends via v1 promotion path")
    finally:
        shutil.rmtree(tmpdir)


def test_render_trends_single_run_and_missing_metric():
    """Single-run series render; missing values show an em dash and no bar."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "openswath_dia", "openms"))
        runs = [
            _trend_run("201", "2026-08-01T00:00:00Z", benchmark="openswath_dia",
                       dataset="DIA fixture", wall_time_s=10.0, cpu_time_s=1.0,
                       peak_rss_kb=280000, metrics={"psms": 50, "verdict": "pass"}),
            _trend_run("202", "2026-08-02T00:00:00Z", benchmark="openswath_dia",
                       dataset="DIA fixture", wall_time_s=20.0, cpu_time_s=2.0,
                       metrics={"verdict": "pass"}),  # psms not recorded
        ]
        for run in runs:
            path = os.path.join(tmpdir, "openswath_dia", "openms",
                                f"openswath_dia-{run['run']['run_id']}.json")
            with open(path, "w") as fh:
                json.dump(run, fh)

        # data level: a single run still forms a renderable series
        single = build_history_series([runs[0]])
        assert len(single) == 1 and len(single[0]["runs"]) == 1
        assert "psms" in [c["name"] for c in single[0]["columns"]]

        openms_runs, tool_results = load_results(tmpdir)
        current = openms_runs[-1]
        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(current, None, openms_runs, tool_results, out_path,
               _dt.datetime(2026, 8, 2, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html = f.read()

        assert 'Trends <span class="sub">— openswath_dia · DIA fixture · source</span>' in html
        # constant column (psms has one value) -> deterministic full bar, no div by zero
        assert "width:100.0%" in html
        # min-max normalization across runs -> both extremes occur
        assert "width:0.0%" in html
        # missing psms/peak_rss in run 202 -> em dash cell, no bar
        assert html.count('<td class="num tbar-cell">—</td>') == 2
        # exactly six bars: wall/cpu x2 runs + psms/peak_rss x1 recorded run each
        assert html.count('<div class="tbar"') == 6
        print("  PASS: render Trends single run + missing values")
    finally:
        shutil.rmtree(tmpdir)


def _library_correctness():
    """The correctness block run_openswath_benchmark.sh records after the
    TraML <-> featureXML join (see benchmark/openswath_metrics.py).

    Mirrors the reference fixture: 7 declared peptides, one of which
    (PEPTIDEA_Extra) carries no transitions, so 6 are identifiable and all 6
    were identified -> library_coverage 1.0 over the identifiable base.
    """
    return {
        "expected_features": 6,
        "actual_features": 6,
        "features_match": True,
        "overall_quality_sum": 14.088245,
        "total_intensity": 149891.59,
        "qc_charge_distribution": [[1, 19], [2, 19], [3, 19]],
        "library_peptides": 7,
        "library_peptides_identifiable": 6,
        "library_peptides_orphan": 1,
        "library_precursor_mz": 6,
        "library_transitions": 18,
        "identified_peptides": 6,
        "identified_precursor_mz": 6,
        "identified_proteins": 1,
        "transitions_used": 18,
        "library_coverage": 1.0,
    }


def test_normalize_openswath_lifts_library_metrics():
    """The OpenSwath measurements reach metrics{} under their documented
    names, and the raw correctness block stays verbatim. expected_features /
    features_match / qc_charge_distribution are not measurements and must not
    be lifted; PSM/FDR keys must never appear (DIA emits none)."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        raw = _write_raw_openswath(raw_path, "555", "2026-09-20T12:00:00Z")
        raw["correctness"] = _library_correctness()
        with open(raw_path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        normalize_openswath(_normalize_args(raw_path, "555", tmpdir))

        with open(os.path.join(tmpdir, "openswath_dia", "openms",
                               "openswath_dia-555.json"), encoding="utf-8") as fh:
            out = json.load(fh)
        m = out["metrics"]

        assert m["verdict"] == "pass", m
        # renamed on the way into the flat metric bag
        assert m["identified_features"] == 6, m
        assert m["feature_quality_sum"] == 14.088245, m
        # same names, straight from the library join
        assert m["total_intensity"] == 149891.59, m
        assert m["library_peptides"] == 7, m
        assert m["library_peptides_identifiable"] == 6, m
        assert m["library_peptides_orphan"] == 1, m
        assert m["library_precursor_mz"] == 6, m
        assert m["library_transitions"] == 18, m
        assert m["identified_peptides"] == 6, m
        assert m["identified_precursor_mz"] == 6, m
        assert m["identified_proteins"] == 1, m
        assert m["transitions_used"] == 18, m
        # coverage is over the identifiable base, so a run that finds every
        # searchable peptide reads 1.0 while the orphan stays visible above
        assert m["library_coverage"] == 1.0, m

        # not measurements -> not lifted
        assert "expected_features" not in m, m
        assert "features_match" not in m, m
        assert "qc_charge_distribution" not in m, m
        # DIA has no spectrum-level identifications: no PSM/FDR claim
        assert not [k for k in m if "psm" in k.lower()], m
        assert not [k for k in m if "fdr" in k.lower()], m
        # every lifted value is numeric, so Trends can chart it
        assert all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   for k, v in m.items() if k != "verdict"), m

        # the raw correctness block is preserved unchanged
        assert out["correctness"] == _library_correctness(), out["correctness"]
        print("  PASS: normalize openswath lifts library metrics into metrics{}")
    finally:
        shutil.rmtree(tmpdir)


def test_openswath_library_metrics_reach_trends():
    """The generic Trends machinery discovers the new OpenSwath metric keys
    with no renderer change: they become numeric trend columns, and a stored
    run that predates them still renders with a dash."""
    tmpdir = tempfile.mkdtemp()
    try:
        # run 1: historical shape, no library metrics recorded
        p1 = os.path.join(tmpdir, "raw-1.json")
        _write_raw_openswath(p1, "100", "2026-08-26T18:40:29Z")
        normalize_openswath(_normalize_args(p1, "100", tmpdir))
        # run 2: carries the library metrics
        p2 = os.path.join(tmpdir, "raw-2.json")
        raw = _write_raw_openswath(p2, "200", "2026-09-20T12:00:00Z")
        raw["correctness"] = _library_correctness()
        with open(p2, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        normalize_openswath(_normalize_args(p2, "200", tmpdir))

        runs, _ = load_results(tmpdir)
        assert len(runs) == 2, len(runs)
        series = build_history_series(runs)
        assert len(series) == 1, series
        cols = {c["name"]: c["kind"] for c in series[0]["columns"]}
        for key in ("identified_peptides", "identified_precursor_mz",
                    "identified_proteins", "library_peptides",
                    "library_peptides_identifiable",
                    "library_peptides_orphan",
                    "library_coverage", "identified_features",
                    "feature_quality_sum", "total_intensity"):
            assert key in cols, (key, sorted(cols))
            assert cols[key] == "numeric", (key, cols[key])

        # the run that predates the metrics keeps a None (rendered as a dash)
        assert series[0]["values"]["identified_peptides"] == [None, 6], \
            series[0]["values"]["identified_peptides"]
        assert series[0]["values"]["library_coverage"] == [None, 1.0], \
            series[0]["values"]["library_coverage"]
        assert series[0]["values"]["library_peptides_orphan"] == [None, 1], \
            series[0]["values"]["library_peptides_orphan"]

        # and the values reach the rendered HTML through the generic path
        import datetime as _dt
        out_path = os.path.join(tmpdir, "report.html")
        render(runs[-1], runs[0], runs, [], out_path,
               _dt.datetime(2026, 9, 20, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as fh:
            html = fh.read()
        assert "identified_peptides" in html, "metric column not rendered"
        assert "library_coverage" in html, "metric column not rendered"
        assert "library_peptides_identifiable" in html, "metric column not rendered"
        assert "library_peptides_orphan" in html, "metric column not rendered"
        # Assert against a LITERAL expected rendering, not a live
        # _fmt_metric() call. Comparing against the formatter's own output
        # passes for the wrong reason: any formatter change, including a total
        # regression, would satisfy it. Instead the coverage CELL is extracted
        # from the rendered row and compared to the expected literal, so the
        # formatter is genuinely protected. library_coverage is a fraction of
        # a population, so it must render as a percentage (1.0 -> "100.0%")
        # and never as a bare "1.000" scalar.
        cell = re.search(
            r"<td class='mono'>library_coverage</td><td class='num'>([^<]*)</td>",
            html)
        assert cell, "library_coverage row not found in rendered HTML"
        assert cell.group(1) == "100.0%", (
            "library_coverage rendered as %r, expected '100.0%%'" % cell.group(1))
        # same expectation for the comparison table, whose key is namespaced.
        # That row is [key | baseline | current | delta]; the baseline run
        # predates the library metrics, so its cell is an em dash and the
        # current run's cell is the formatted value.
        cell_cmp = re.search(
            r"<td class='mono'>correctness\.library_coverage</td>"
            r"<td class='num'>([^<]*)</td><td class='num'>([^<]*)</td>", html)
        assert cell_cmp, "correctness.library_coverage row not found"
        assert cell_cmp.group(1) == "—", (
            "expected an em dash for the pre-metrics baseline, got %r"
            % cell_cmp.group(1))
        assert cell_cmp.group(2) == "100.0%", (
            "correctness.library_coverage rendered as %r, expected '100.0%%'"
            % cell_cmp.group(2))
        print("  PASS: OpenSwath library metrics reach the generic Trends table")
    finally:
        shutil.rmtree(tmpdir)


def test_normalize_openswath_null_correctness_is_not_fatal():
    """A raw result whose correctness is JSON null must normalize to empty
    correctness rather than raising: the pre-existing code stored such a value
    verbatim, so lifting metrics must not turn it into a crash."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        raw = _write_raw_openswath(raw_path, "NULL", "2026-09-20T12:00:00Z")
        raw["correctness"] = None
        with open(raw_path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        normalize_openswath(_normalize_args(raw_path, "NULL", tmpdir))
        with open(os.path.join(tmpdir, "openswath_dia", "openms",
                               "openswath_dia-NULL.json"), encoding="utf-8") as fh:
            out = json.load(fh)
        assert out["correctness"] == {}, out["correctness"]
        assert out["metrics"] == {"verdict": "pass"}, out["metrics"]
    finally:
        shutil.rmtree(tmpdir)
    print("  PASS: normalize openswath tolerates null correctness")


def test_load_results_finds_nested_ci_artifact_layout():
    """CI merges several uploaded artifacts into one results/ directory, and each
    artifact carries the job's own top-level directory (results/,
    results-openswath/, results-prose/, ...). The v2 runs therefore land at
    results/<artifact-dir>/<benchmark>/openms/*.json - one level deeper than the
    local layout. Discovery used to glob a fixed depth, so every one of those
    runs (the OpenSwath ones especially) was invisible to the CI report even
    though the Trends machinery can plot them once loaded.

    Runs must be found at any depth, the flat v1 and v2 layouts must keep
    working, and nothing may be loaded twice.
    """

    def write_json(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def v2_run(bench, run_id, run_at, sha="v2test"):
        return {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": bench, "benchmark_version": 1,
                         "dataset": "synthetic",
                         "software": {"name": "OpenMS", "version": sha},
                         "configuration": {"use_ms2rescore": False}},
            "run": {"run_id": run_id, "run_at": run_at, "cache": "none"},
            "performance": {"wall_time_s": 1.0, "cpu_time_s": 1.0,
                            "peak_rss_kb": 1,
                            "build": {"wall_time_s": 60.0, "artifact_bytes": 1000},
                            "stages": []},
            "metrics": {"verdict": "pass"},
        }

    tmpdir = tempfile.mkdtemp()
    try:
        merged = os.path.join(tmpdir, "results")

        # nested OpenSwath run, exactly where the merged CI artifact puts it
        raw_path = os.path.join(merged, "results-openswath", "openswath.json")
        os.makedirs(os.path.dirname(raw_path), exist_ok=True)
        _write_raw_openswath(raw_path, "900", "2026-09-20T12:00:00Z")
        normalize_openswath(_normalize_args(
            raw_path, "900", os.path.join(merged, "results-openswath")))

        # nested tool result from the ProSE artifact
        write_json(os.path.join(merged, "results-prose", "proteobench",
                                "reference", "comet.json"),
                   v2_run("proteobench", "333", "2026-03-01T00:00:00Z"))

        # flat v1 layout, unchanged
        write_json(os.path.join(merged, "openms", "smoke-111.json"), {
            "schema": "openms-benchmarking/report/v1", "benchmark": "smoke",
            "openms_sha": "v1test", "run_id": "111",
            "run_at": "2026-01-01T00:00:00Z", "cache": "warm",
            "stages": [], "verdict": "pass", "build": {},
        })
        # flat v2 layout, unchanged
        write_json(os.path.join(merged, "smoke", "openms", "smoke-222.json"),
                   v2_run("smoke", "222", "2026-02-01T00:00:00Z"))

        runs, tools = load_results(merged)

        # exactly the four files written above: depth-agnostic discovery must not
        # also re-scan the nested trees through a second, shallower glob
        assert len(runs) == 3, [r["_file"] for r in runs]
        assert len(tools) == 1, [t["_file"] for t in tools]

        by_id = {r["run"]["run_id"]: r for r in runs}
        assert set(by_id) == {"111", "222", "900"}, sorted(by_id)
        assert by_id["900"]["_file"] == \
            "results-openswath/openswath_dia/openms/openswath_dia-900.json", \
            by_id["900"]["_file"]
        assert by_id["222"]["_file"] == "smoke/openms/smoke-222.json", \
            by_id["222"]["_file"]
        # the flat v1 run is still promoted on the way in
        assert by_id["111"]["schema"] == "openms-benchmarking/report/v2", by_id["111"]
        # oldest first, with the nested run joining the same ordering
        assert [r["run"]["run_id"] for r in runs] == ["111", "222", "900"]
        assert tools[0]["_file"] == \
            "results-prose/proteobench/reference/comet.json", tools[0]["_file"]
        print("  PASS: load_results finds runs in the nested CI artifact layout")
    finally:
        shutil.rmtree(tmpdir)


def test_string_metric_values_are_html_escaped():
    """Issue #6: a string value reaching an HTML table cell through
    _fmt_metric() must be escaped at the insertion point - correctness,
    primary metrics, reference/tool results, and both comparison columns -
    while the Trends card, which already escapes, keeps escaping exactly
    once. _fmt_metric() itself must stay a plain-text formatter: escaping
    belongs to the HTML insertion points, so putting it inside the formatter
    would double-escape through esc(_fmt_metric(...))."""
    payload = "<script>alert(1)</script>"
    esc_payload = "&lt;script&gt;alert(1)&lt;/script&gt;"
    amp = "A & B"
    esc_amp = "A &amp; B"

    # plain-text contract of the formatter itself
    assert _fmt_metric("k", payload) == payload
    assert _fmt_metric("k", amp) == amp

    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "escape_check", "openms"))
        os.makedirs(os.path.join(tmpdir, "escape_check", "reference"))

        def write_openms(run_id, run_at, metrics, correctness):
            run = {
                "schema": "openms-benchmarking/report/v2",
                "identity": {"benchmark": "escape_check", "dataset": "fixture",
                             "software": {"name": "OpenMS", "version": "abc123"}},
                "run": {"run_id": run_id, "run_at": run_at, "cache": "warm"},
                "performance": {"stages": []},
                "metrics": dict(metrics, verdict="pass"),
                "correctness": correctness,
            }
            path = os.path.join(tmpdir, "escape_check", "openms",
                                f"escape_check-{run_id}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(run, fh)

        # Both runs carry a string-valued metric/correctness entry so the
        # comparison renders strings in BOTH the baseline and current column.
        # "trend_only" exists in the current run alone so its escaped value
        # occurs exactly once inside the Trends card.
        write_openms("1", "2026-08-01T00:00:00Z",
                     {"shared_script": payload},
                     {"qc_expect": amp})
        write_openms("2", "2026-08-02T00:00:00Z",
                     {"shared_script": payload, "trend_only": amp},
                     {"qc_expect": amp, "qc_charge": payload})

        # a reference/tool result with string-valued metrics
        tool = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "escape_check", "dataset": "fixture",
                         "software": {"name": "quantms", "version": "1.8.0"}},
            "run": {"run_id": "Ref 1", "run_at": "2026-07-01T00:00:00Z"},
            "tool": {"name": "quantms", "version": "1.8.0"},
            "metrics": {"roc_auc": 0.89, "tool_script": payload,
                        "tool_amp": amp},
        }
        with open(os.path.join(tmpdir, "escape_check", "reference", "ref-1.json"),
                  "w", encoding="utf-8") as fh:
            json.dump(tool, fh)

        openms_runs, tool_results = load_results(tmpdir)
        assert len(openms_runs) == 2, len(openms_runs)
        assert len(tool_results) == 1, len(tool_results)

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(openms_runs[-1], openms_runs[0], openms_runs, tool_results,
               out_path, _dt.datetime(2026, 8, 2, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as fh:
            doc = fh.read()

        def card(marker):
            """One report card's HTML, sliced at the next sibling card so an
            assertion for one table cannot be satisfied by another table."""
            start = doc.find(marker)
            assert start != -1, "card %r not found in rendered HTML" % marker
            end = doc.find('<div class="card">', start)
            return doc[start:] if end == -1 else doc[start:end]

        def cell(table_html, row_re, where):
            """First capture group of one row inside one card."""
            m = re.search(row_re, table_html)
            assert m, "%s row not found in rendered HTML" % where
            return m.group(1)

        # 1. Correctness table value
        c_card = card("<h2>Correctness</h2>")
        assert cell(c_card, r"<td class='mono'>qc_charge</td>"
                           r"<td class='num'>(.*?)</td>",
                    "correctness qc_charge") == esc_payload
        assert cell(c_card, r"<td class='mono'>qc_expect</td>"
                           r"<td class='num'>(.*?)</td>",
                    "correctness qc_expect") == esc_amp
        assert payload not in c_card, "raw <script> in Correctness card"
        assert amp not in c_card, "raw 'A & B' in Correctness card"

        # 2. Primary metrics table value
        m_card = card("<h2>Metrics</h2>")
        assert cell(m_card, r"<td class='mono'>trend_only</td>"
                           r"<td class='num'>(.*?)</td>",
                    "metrics trend_only") == esc_amp
        assert cell(m_card, r"<td class='mono'>shared_script</td>"
                           r"<td class='num'>(.*?)</td>",
                    "metrics shared_script") == esc_payload
        assert payload not in m_card, "raw <script> in Metrics card"
        assert amp not in m_card, "raw 'A & B' in Metrics card"

        # 3. Reference / tool-results metric value
        r_card = card("<h2>Reference results")
        assert cell(r_card, r"<tr><td>tool_script</td>"
                            r"<td class='num'>(.*?)</td>",
                    "reference tool_script") == esc_payload
        assert cell(r_card, r"<tr><td>tool_amp</td>"
                            r"<td class='num'>(.*?)</td>",
                    "reference tool_amp") == esc_amp
        assert payload not in r_card, "raw <script> in Reference results card"
        assert amp not in r_card, "raw 'A & B' in Reference results card"

        # 4/5. Comparison baseline and current cells
        cmp_card = card("<h2>Comparison")
        m = re.search(r"<td class='mono'>shared_script</td>"
                      r"<td class='num'>(.*?)</td>"
                      r"<td class='num'>(.*?)</td>", cmp_card)
        assert m, "comparison shared_script row not found"
        assert m.group(1) == esc_payload, \
            "baseline cell not escaped: %r" % m.group(1)
        assert m.group(2) == esc_payload, \
            "current cell not escaped: %r" % m.group(2)
        m = re.search(r"<td class='mono'>correctness\.qc_expect</td>"
                      r"<td class='num'>(.*?)</td>"
                      r"<td class='num'>(.*?)</td>", cmp_card)
        assert m, "comparison correctness.qc_expect row not found"
        assert m.group(1) == esc_amp, \
            "baseline cell not escaped: %r" % m.group(1)
        assert m.group(2) == esc_amp, \
            "current cell not escaped: %r" % m.group(2)
        assert payload not in cmp_card, "raw <script> in Comparison card"
        assert amp not in cmp_card, "raw 'A & B' in Comparison card"

        # Trends: the categorical string value is escaped exactly once
        # (single occurrence, single escaping level)
        t_card = card("Trends <span")
        assert t_card.count('<td class="num tbar-cell">%s</td>' % esc_amp) == 1, \
            "expected exactly one escaped categorical Trends cell"
        assert payload not in t_card, "raw <script> in Trends card"
        assert amp not in t_card, "raw 'A & B' in Trends card"

        # global invariants across the whole document
        assert payload not in doc, "raw <script> markup emitted from a value"
        assert "&amp;lt;" not in doc, "double-escaped value detected"
        print("  PASS: string metric values are html-escaped")
    finally:
        shutil.rmtree(tmpdir)


def test_render_tool_versions_card():
    """Issue #66: recorded tool_versions render as their own card, with sorted
    and escaped keys/values, and no card when the field is missing or empty."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"))
        path = os.path.join(tmpdir, "smoke", "openms", "smoke-1.json")
        v2 = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "fixture",
                         "software": {"name": "OpenMS", "version": "abc123"}},
            "run": {"run_id": "1", "run_at": "2026-12-01T00:00:00Z", "cache": "warm"},
            "performance": {"stages": []},
            "metrics": {"verdict": "pass"},
            "tool_versions": {
                "OpenSwathWorkflow_version": "3.4.0",
                "CometAdapter_version": "CometAdapter <2024> & co",
            },
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(v2, f)

        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt

        def render_doc():
            openms_runs, tool_results = load_results(tmpdir)
            render(openms_runs[0], None, openms_runs, tool_results, out_path,
                   _dt.datetime(2026, 12, 1, tzinfo=_dt.timezone.utc))
            with open(out_path, encoding="utf-8") as f:
                return f.read()

        doc = render_doc()
        start = doc.find("<h2>Tool versions</h2>")
        assert start != -1, "Tool versions card missing"
        end = doc.find('<div class="card">', start)
        card = doc[start:] if end == -1 else doc[start:end]
        assert "<td class='mono'>CometAdapter_version</td>" in card
        assert "<td class='num'>CometAdapter &lt;2024&gt; &amp; co</td>" in card
        assert "OpenSwathWorkflow_version" in card
        assert card.index("CometAdapter_version") < card.index("OpenSwathWorkflow_version"), \
            "tool version keys not sorted"
        assert "CometAdapter <2024>" not in card, "raw tool version not escaped"

        # no card when the field is missing or empty
        v2.pop("tool_versions")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(v2, f)
        assert "Tool versions" not in render_doc(), "card rendered without tool_versions"
        v2["tool_versions"] = {}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(v2, f)
        assert "Tool versions" not in render_doc(), "card rendered for empty tool_versions"
        print("  PASS: render tool versions card")
    finally:
        shutil.rmtree(tmpdir)


def test_normalize_smoke_missing_required_defaults_true():
    """normalize smoke stores a stage without `required` as required (fail-closed),
    and preserves an explicit `required: false` (the only opt-out). Refs #75."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "smoke.json")
        raw = {
            "schema": "openms-benchmarking/report/v1",
            "source": "openms",
            "benchmark": "smoke",
            "milestone": 1,
            "run_id": "reqtest",
            "run_at": "2026-12-23T00:00:00Z",
            "openms_sha": "f1768367fa66f7901b4fa78a9ebece64b2ce9024",
            "dataset": "smoke fixture",
            "stages": [
                {"name": "comet", "exit_code": 0, "wall_time_s": 5.0,
                 "cpu_time_s": 0.2, "peak_rss_kb": 60000,
                 "status": "pass", "reason": ""},
                {"name": "percolator", "required": False, "exit_code": 0,
                 "wall_time_s": 4.0, "cpu_time_s": 0.1, "peak_rss_kb": 50000,
                 "status": "skipped", "reason": "too few PSMs"},
            ],
            "verdict": "pass",
        }
        with open(raw_path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)

        from report_generate import normalize_smoke
        normalize_smoke(_normalize_args(raw_path, "reqtest", tmpdir, smoke_json=raw_path))

        out_path = os.path.join(tmpdir, "smoke", "openms", "smoke-reqtest.json")
        with open(out_path, encoding="utf-8") as fh:
            stored = json.load(fh)
        stages = {s["name"]: s for s in stored["performance"]["stages"]}
        assert stages["comet"]["required"] is True, (
            "flagless stage must be stored as required (fail-closed), "
            f"got {stages['comet']['required']!r}")
        assert stages["percolator"]["required"] is False, (
            "explicit required: false must survive normalization, "
            f"got {stages['percolator']['required']!r}")
        print("  PASS: normalize smoke defaults missing required to true")
    finally:
        shutil.rmtree(tmpdir)


def test_normalize_openswath_missing_required_defaults_true():
    """normalize openswath stores a stage without `required` as required (fail-closed),
    and preserves an explicit `required: false`. Refs #75."""
    tmpdir = tempfile.mkdtemp()
    try:
        raw_path = os.path.join(tmpdir, "openswath.json")
        _write_raw_openswath(raw_path, "reqtest", "2026-12-23T00:00:00Z")
        with open(raw_path, encoding="utf-8") as fh:
            raw = json.load(fh)
        raw["stages"] = [
            {"name": "openswath_workflow", "exit_code": 0, "wall_time_s": 2.76,
             "cpu_time_s": 0.21, "peak_rss_kb": 65656,
             "status": "pass", "reason": ""},
            {"name": "pyprophet", "required": False, "exit_code": 0,
             "wall_time_s": 1.0, "cpu_time_s": 0.1, "peak_rss_kb": 40000,
             "status": "skipped", "reason": "optional"},
        ]
        with open(raw_path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)

        normalize_openswath(_normalize_args(raw_path, "reqtest", tmpdir))

        out_path = os.path.join(tmpdir, "openswath_dia", "openms",
                                "openswath_dia-reqtest.json")
        with open(out_path, encoding="utf-8") as fh:
            stored = json.load(fh)
        stages = {s["name"]: s for s in stored["performance"]["stages"]}
        assert stages["openswath_workflow"]["required"] is True, (
            "flagless stage must be stored as required (fail-closed), "
            f"got {stages['openswath_workflow']['required']!r}")
        assert stages["pyprophet"]["required"] is False, (
            "explicit required: false must survive normalization, "
            f"got {stages['pyprophet']['required']!r}")
        print("  PASS: normalize openswath defaults missing required to true")
    finally:
        shutil.rmtree(tmpdir)


def test_stage_reason_renders_as_valid_table_row():
    """A stage reason must render inside the table body as its own row.

    The renderer used to append the reason <span> after the closing </tr>,
    leaving a bare <span> between rows: invalid HTML, and the browser's error
    recovery decided where it landed. It now renders as a colspan row inside
    the tbody."""
    tmpdir = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmpdir, "smoke", "openms"), exist_ok=True)
        v2 = {
            "schema": "openms-benchmarking/report/v2",
            "identity": {"benchmark": "smoke", "dataset": "test", "software": {"version": "abc"}},
            "run": {"run_id": "1", "run_at": "2026-12-26", "cache": "warm"},
            "performance": {
                "stages": [
                    {"name": "percolator", "required": False, "wall_time_s": 4.0,
                     "cpu_time_s": 0.1, "peak_rss_kb": 50000,
                     "status": "skipped", "reason": "too few PSMs"},
                ],
            },
            "metrics": {"verdict": "pass"},
        }
        with open(os.path.join(tmpdir, "smoke", "openms", "smoke-1.json"), "w") as f:
            json.dump(v2, f)

        openms_runs, tool_results = load_results(tmpdir)
        out_path = os.path.join(tmpdir, "report.html")
        import datetime as _dt
        render(openms_runs[0], None, openms_runs, tool_results, out_path,
               _dt.datetime(2026, 12, 26, tzinfo=_dt.timezone.utc))
        with open(out_path, encoding="utf-8") as f:
            html_content = f.read()

        assert "too few PSMs" in html_content
        assert "</tr><span" not in html_content, (
            "reason span leaked outside the table row")
        m = re.search(r"<tr class='reason-row'><td></td><td colspan='4'>(.*?)</td></tr>",
                      html_content, re.S)
        assert m, "reason row missing from the rendered report"
        assert "too few PSMs" in m.group(1), "reason text must live in the colspan cell"
        print("  PASS: stage reason renders as valid table row")
    finally:
        shutil.rmtree(tmpdir)


def main():
    print("Running generic renderer tests...\n")
    tests = [
        test_promote_v1_smoke,
        test_promote_v1_proteobench,
        test_v2_passthrough,
        test_formatter_helpers,
        test_render_smoke_v1,
        test_render_openswath,
        test_render_proteobench,
        test_render_synthetic_future_benchmark,
        test_dynamic_stage_discovery,
        test_dynamic_metric_comparison,
        test_no_duplicate_v2_fields,
        test_flat_compare_includes_stage_and_build,
        test_flat_compare_empty_sections,
        test_smoke_comparison_shows_stage_data,
        test_boolean_metrics_render_categorical_deltas,
        test_reference_results_delta_column_alignment,
        test_stage_regression_detection,
        test_optional_stage_skip_is_not_regression,
        test_unflagged_stages_still_detect_regression,
        test_explicit_optional_overrides_flagless_baseline,
        test_proteobench_no_spurious_stage_keys,
        test_normalize_openswath_to_v2,
        test_normalize_openswath_rejects_nonfinite,
        test_sha_is_ancestor_offline_safe,
        test_sha_is_ancestor_uses_compare_api,
        test_sha_is_ancestor_rate_limit_disables,
        test_pick_baseline_prefers_ancestor_sha,
        test_pick_baseline_falls_back_to_timestamp_when_no_ancestor,
        test_pick_baseline_unknown_ancestry_falls_back,
        test_pick_baseline_oldest_run_has_no_baseline,
        test_pick_baseline_needs_run_at_on_both_sides,
        test_normalize_openswath_baseline_comparison,
        test_normalize_openswath_missing_correctness_defaults,
        test_normalize_openswath_missing_or_empty_stages,
        test_normalize_openswath_failure_propagation,
        test_runtime_source_default,
        test_runtime_identity_package_requires_metadata,
        test_normalize_openswath_package_provenance,
        test_package_run_excluded_from_sha_ancestry,
        test_current_run_never_its_own_baseline,
        test_current_v1_file_is_promoted,
        test_baseline_v1_path_is_promoted,
        test_baseline_directory_exits_with_message,
        test_baseline_invalid_json_exits_with_message,
        test_current_missing_file_exits_with_message,
        test_promote_v1_carries_file_reference,
        test_load_results_finds_nested_ci_artifact_layout,
        test_build_history_series_groups_by_benchmark_dataset_runtime,
        test_build_history_series_orders_chronologically,
        test_build_history_series_discovers_metrics_and_preserves_missing,
        test_build_history_series_numeric_vs_categorical_and_bool,
        test_render_trends_v1_promotion_path,
        test_render_trends_single_run_and_missing_metric,
        test_normalize_openswath_lifts_library_metrics,
        test_openswath_library_metrics_reach_trends,
        test_normalize_openswath_null_correctness_is_not_fatal,
        test_string_metric_values_are_html_escaped,
        test_render_tool_versions_card,
        test_normalize_smoke_missing_required_defaults_true,
        test_normalize_openswath_missing_required_defaults_true,
        test_stage_reason_renders_as_valid_table_row,
    ]
    passed = 0
    failed = 0
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            print(f"  FAIL: {test.__name__}: {e}")
            failed += 1
    print(f"\n{passed}/{passed + failed} tests passed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
