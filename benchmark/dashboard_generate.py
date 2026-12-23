#!/usr/bin/env python3
"""Generate the static OpenMS benchmark dashboard.

    benchmark run -> JSON result -> dashboard_generate.py -> dashboard.html

The dashboard is the primary way to explore the stored benchmark results. It
is a *view* over the same result tree the report renderer reads; it never
maintains data of its own.

Sections (mirroring the Sage CI/Benchmarks page, without copying its data):

  Latest   one card per (benchmark, dataset, runtime source) series showing
           the latest run: provenance, identification-yield metrics first,
           then verdict/correctness, then runtime and peak RSS as supporting
           measurements.
  History  small-multiple SVG line charts per series: wall time, peak RSS and
           the most relevant available benchmark metric (identification yield
           when the stored results carry it). X positions come from the real
           run timestamps; missing values are left as gaps, never
           interpolated.
  Table    every stored run with benchmark/dataset filters (vanilla JS).

Design rules enforced here:

  * Identification yield (PSMs / peptides / proteins / features @ 1% FDR or
    equivalent) is visually first-class whenever a result records it. A run
    that does not record it says "unavailable" -- it never shows a 0.
  * Runtime and peak RSS are labelled as performance/context measurements and
    are not presented as benchmark quality.
  * SOURCE and PACKAGE runs are distinct series and are never merged, so the
    page cannot imply that runs with different provenance are comparable.
  * No cross-tool ranking is computed or rendered.

Stdlib only, like the rest of the benchmarking repository.
"""

import argparse
import datetime as _dt
import html
import json
import os
import re
import sys
import importlib.util

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPORT_DIR = os.path.join(_HERE, "report")
_REPORT_PATH = os.path.join(_REPORT_DIR, "report_generate.py")
_spec = importlib.util.spec_from_file_location("report_generate", _REPORT_PATH)
rg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rg)


# ---------------------------------------------------------------------------
# identification-yield registry
#
# Only metrics actually written by the runners/normalizers are listed. The
# registry decides *presentation* (what is shown first, how it is formatted);
# it never derives a value that a result does not contain.
#
# Keys with an arm suffix (e.g. target_psms_at_1pct_fdr_baseline from the
# ProSE+PeptDeep normalizer) match by prefix and keep the suffix as a label.
# ---------------------------------------------------------------------------

YIELD_METRICS = (
    {"key": "target_psms_at_1pct_fdr", "label": "PSMs @ 1% FDR", "kind": "count"},
    {"key": "target_peptides_at_1pct_fdr", "label": "Peptides @ 1% FDR", "kind": "count"},
    {"key": "psms_total", "label": "PSMs scored (all q)", "kind": "count"},
    {"key": "identified_peptides", "label": "Identified peptides", "kind": "count"},
    {"key": "identified_proteins", "label": "Identified proteins", "kind": "count"},
    {"key": "identified_features", "label": "Identified features", "kind": "count"},
    {"key": "quantified_precursors", "label": "Quantified precursors", "kind": "count"},
)

# Yield metrics that are diagnostics, not identification yield: shown with the
# supporting metrics, never in the yield block.
YIELD_DIAGNOSTICS = (
    "entrapment_psms_at_1pct_fdr",
    "entrapment_peptides_at_1pct_fdr",
    "library_coverage",
)

PERFORMANCE_KEYS = ("wall_time_s", "peak_rss_kb", "cpu_time_s")

# Readable labels for the supporting (non-yield) metrics actually recorded by
# the stored results. Unknown keys fall back to "snake_case -> Sentence case".
SUPPORTING_LABELS = {
    "feature_quality_sum": "Feature quality sum",
    "total_intensity": "Total intensity",
    "library_coverage": "Library coverage",
    "library_peptides": "Library peptides",
    "library_peptides_identifiable": "Library peptides (identifiable)",
    "library_peptides_orphan": "Library peptides (orphan)",
    "library_precursor_mz": "Library precursors (m/z)",
    "library_transitions": "Library transitions",
    "identified_precursor_mz": "Identified precursors (m/z)",
    "transitions_used": "Transitions used",
    "entrapment_psms_at_1pct_fdr": "Entrapment PSMs @ 1% FDR",
    "entrapment_peptides_at_1pct_fdr": "Entrapment peptides @ 1% FDR",
    "cv_median": "CV median",
    "median_abs_epsilon": "Median |epsilon|",
    "mean_abs_epsilon": "Mean |epsilon|",
    "roc_auc": "ROC AUC",
}


def _metric_label(name):
    if name in SUPPORTING_LABELS:
        return SUPPORTING_LABELS[name]
    label = name.replace("_", " ").strip()
    return label[:1].upper() + label[1:]


def _yield_match(metric_name):
    """(label, kind) when metric_name is an identification-yield metric."""
    for spec in YIELD_METRICS:
        if metric_name == spec["key"]:
            return spec["label"], spec["kind"]
        prefix = spec["key"] + "_"
        if metric_name.startswith(prefix) and metric_name[len(prefix):]:
            suffix = metric_name[len(prefix):].replace("_", " ")
            return f"{spec['label']} ({suffix})", spec["kind"]
    return None


def _is_numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fmt_count(value):
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.3f}"
    return f"{int(value):,}"


def _fmt_performance(name, value):
    """Formatting for the supporting performance metrics."""
    if value is None:
        return "unavailable"
    if name == "wall_time_s":
        return rg.fmt_seconds(value)
    if name == "peak_rss_kb":
        return rg.fmt_bytes(float(value) * 1024)
    if name == "cpu_time_s":
        return f"{value:.2f} s"
    return str(value)


def _fmt_value(name, value):
    """Format one metric value for a table cell or chart point."""
    if value is None:
        return "unavailable"
    match = _yield_match(name)
    if name == "library_coverage" and _is_numeric(value):
        return f"{value * 100:.1f}%"
    if match and match[1] == "count":
        return _fmt_count(value)
    if name in PERFORMANCE_KEYS:
        return _fmt_performance(name, value)
    if _is_numeric(value):
        return _fmt_count(value)
    return str(value)


def _fmt_run_at(value):
    """'2026-11-06T03:21:53Z' -> '2026-11-06 03:21 UTC' (raw text when odd)."""
    if not value:
        return "unknown time"
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + " UTC"
    # Replace only the date/time separator, never the 'T' inside "UTC".
    head, sep, tail = text.partition("T")
    return f"{head} {tail}" if sep else text


def _parse_timestamp(value):
    """Aware/naive datetime for an ISO-8601 run_at, or None."""
    if not value:
        return None
    try:
        return _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _commit_url(sha):
    if sha and re.fullmatch(r"[0-9a-fA-F]{7,40}", str(sha)):
        return f"https://github.com/OpenMS/OpenMS/commit/{sha}"
    return None


def _series_key(result):
    """One dashboard series per benchmark/dataset/runtime source."""
    return (rg._benchmark_name(result), rg._dataset(result), rg._runtime_source(result))


def _latest_per_series(openms_runs):
    """The most recent run of every series, as (key, run) sorted by key."""
    latest = {}
    for run in openms_runs:
        key = _series_key(run)
        current = latest.get(key)
        if current is None or rg._run_at(run) >= rg._run_at(current):
            latest[key] = run
    return sorted(latest.items())


def _yield_metrics(result):
    """[(metric_name, label, value)] for the identification-yield block."""
    found = []
    for name, value in (rg._metrics(result) or {}).items():
        if name == "verdict" or name in YIELD_DIAGNOSTICS:
            continue
        match = _yield_match(name)
        if match is None or not _is_numeric(value):
            continue
        found.append((name, match[0], value))
    # Registry order (PSMs, peptides, ...), then any other matched key.
    order = {spec["key"]: i for i, spec in enumerate(YIELD_METRICS)}

    def rank(item):
        name = item[0]
        for spec in YIELD_METRICS:
            if name == spec["key"]:
                return (order[spec["key"]], name)
            if name.startswith(spec["key"] + "_"):
                return (order[spec["key"]], name)
        return (len(order), name)

    return sorted(found, key=rank)


def _supporting_metrics(result):
    """Non-yield, non-verdict metric pairs (diagnostics included)."""
    pairs = []
    for name, value in sorted((rg._metrics(result) or {}).items()):
        if name == "verdict":
            continue
        if _yield_match(name) is not None:
            continue
        if not _is_numeric(value) and not isinstance(value, (str, bool)):
            continue
        pairs.append((name, value))
    return pairs


# ---------------------------------------------------------------------------
# correctness
# ---------------------------------------------------------------------------

def _correctness_items(result):
    """[(text, ok|None)] describing the run's correctness section."""
    corr = result.get("correctness") or {}
    items = []
    if "expected_features" in corr and "actual_features" in corr:
        expected, actual = corr["expected_features"], corr["actual_features"]
        items.append((f"{actual} / {expected} expected features", expected == actual))
    for name in sorted(corr):
        value = corr[name]
        if isinstance(value, bool):
            label = name.replace("_", " ")
            items.append((f"{label}: {'yes' if value else 'no'}", value))
    if not items and corr:
        items.append((f"{len(corr)} correctness field(s) recorded", None))
    return items


# ---------------------------------------------------------------------------
# tiny SVG line charts (no JS chart library, no interpolation)
# ---------------------------------------------------------------------------

_CHART_W = 360
_CHART_H = 150
_PAD_L = 48
_PAD_R = 12
_PAD_T = 12
_PAD_B = 26


def _chart_geometry(points):
    """x/y pixel mappers for a list of (index, timestamp|None, value|None).

    X uses the real timestamps when every point has one and there are at
    least two distinct instants; otherwise points are evenly spaced. Y is
    linear over the observed values (baseline_zero pins the bottom to 0).
    """
    stamps = [stamp for _, stamp, _ in points]
    use_time = all(stamp is not None for stamp in stamps) and len(
        {stamp for stamp in stamps}) > 1
    if use_time:
        epochs = [stamp.timestamp() for stamp in stamps]
        x_lo, x_hi = min(epochs), max(epochs)
    else:
        x_lo, x_hi = 0.0, float(max(1, len(points) - 1))

    def x_at(i):
        if use_time:
            position = (points[i][1].timestamp() - x_lo) / (x_hi - x_lo)
        else:
            position = i / (x_hi - x_lo) if x_hi else 0.0
        return _PAD_L + position * (_CHART_W - _PAD_L - _PAD_R)

    return x_at


def _svg_line_chart(points, title, unit, baseline_zero=False):
    """A small multiple SVG chart.

    points: [{"run_at": str, "value": number|None, "label": str}]
    Missing values break the line (a gap), never drawn as zero.
    """
    plotted = [
        (i, _parse_timestamp(p["run_at"]), p["value"], p)
        for i, p in enumerate(points)
    ]
    values = [v for _, _, v, _ in plotted if v is not None]
    if not values:
        return ""
    x_at = _chart_geometry([(i, stamp, v) for i, stamp, v, _ in plotted])
    lo, hi = min(values), max(values)
    if baseline_zero:
        lo = 0.0
    if hi == lo:
        hi = lo + 1.0 if lo == 0 else lo * 1.1
        if hi == lo:
            hi = lo + 1.0
    plot_h = _CHART_H - _PAD_T - _PAD_B

    def y_at(value):
        return _PAD_T + (hi - value) / (hi - lo) * plot_h

    parts = [
        f'<svg class="chart" viewBox="0 0 {_CHART_W} {_CHART_H}" '
        f'role="img" aria-label="{html.escape(title)}" '
        f'preserveAspectRatio="xMidYMid meet">'
    ]
    for tick in (0.0, 0.5, 1.0):
        value = lo + tick * (hi - lo)
        y = y_at(value)
        parts.append(
            f'<line class="grid" x1="{_PAD_L}" y1="{y:.1f}" '
            f'x2="{_CHART_W - _PAD_R}" y2="{y:.1f}"/>'
        )
        parts.append(
            f'<text class="axis" x="{_PAD_L - 6}" y="{y + 3.5:.1f}" '
            f'text-anchor="end">{html.escape(unit(value))}</text>'
        )

    # One polyline per run of consecutive recorded values (gaps stay gaps).
    segment = []
    segments = []
    for index, _, value, _ in plotted:
        if value is None:
            if segment:
                segments.append(segment)
                segment = []
        else:
            segment.append((index, value))
    if segment:
        segments.append(segment)
    for segment in segments:
        if len(segment) < 2:
            continue
        coords = " ".join(f"{x_at(i):.1f},{y_at(v):.1f}" for i, v in segment)
        parts.append(f'<polyline class="line" points="{coords}"/>')
    for index, _, value, point in plotted:
        if value is None:
            continue
        title_text = f"{point['label']} · {_fmt_run_at(point['run_at'])} · {_fmt_value(point['name'], value)}"
        parts.append(
            f'<circle class="dot" cx="{x_at(index):.1f}" cy="{y_at(value):.1f}" r="2.8">'
            f"<title>{html.escape(title_text)}</title></circle>"
        )

    first_ts = plotted[0][1]
    last_ts = plotted[-1][1]
    first_label = first_ts.strftime("%Y-%m-%d") if first_ts else "run 1"
    last_label = last_ts.strftime("%Y-%m-%d") if last_ts else f"run {len(plotted)}"
    parts.append(
        f'<text class="axis" x="{_PAD_L}" y="{_CHART_H - 8}" '
        f'text-anchor="start">{html.escape(first_label)}</text>'
    )
    if len(plotted) > 1:
        parts.append(
            f'<text class="axis" x="{_CHART_W - _PAD_R}" y="{_CHART_H - 8}" '
            f'text-anchor="end">{html.escape(last_label)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _history_metric_choice(series):
    """The most relevant benchmark metric of a history series.

    Identification yield wins; otherwise the first numeric non-performance
    metric recorded for the series. Returns (name, label, unit_fn, zero_base)
    or None.
    """
    numeric = [col for col in series["columns"]
               if col["kind"] == "numeric"
               and series["values"].get(col["name"])
               and any(v is not None for v in series["values"][col["name"]])]
    with_yield = [col for col in numeric if _yield_match(col["name"])]
    if with_yield:
        name = with_yield[0]["name"]
        return (name, _yield_match(name)[0], _fmt_count, True)
    for col in numeric:
        name = col["name"]
        if name.startswith("performance."):
            continue
        return (name, name, _fmt_count, False)
    return None


def _history_card(series):
    """One small-multiple card (3 charts) for a history series."""
    runs = series["runs"]
    esc = html.escape
    bench, dataset, runtime = series["key"]
    charts = []

    def add_chart(name, label, unit_fn, zero_base):
        values = series["values"].get(name)
        if not values or not any(v is not None for v in values):
            return
        points = [
            {"run_at": rg._run_at(run), "value": value, "label": rg._run_id(run),
             "name": name}
            for run, value in zip(runs, values)
        ]
        svg = _svg_line_chart(points, label, unit_fn, zero_base)
        if svg:
            charts.append(
                f'<figure class="chart-figure"><figcaption>{esc(label)}</figcaption>'
                f"{svg}</figure>"
            )

    add_chart("performance.wall_time_s", "Wall time", rg.fmt_seconds, False)
    add_chart(
        "performance.peak_rss_kb", "Peak RSS",
        lambda v: rg.fmt_bytes(float(v) * 1024), False,
    )
    choice = _history_metric_choice(series)
    if choice:
        name, label, unit_fn, zero_base = choice
        add_chart(name, f"{label} (benchmark metric)", unit_fn, zero_base)

    missing = [label for label in ("Wall time", "Peak RSS") if not any(
        label in chart for chart in charts)]
    note = ""
    if missing:
        note += (f'<div class="note">Not recorded for this series: '
                 f'{esc(", ".join(missing))}.</div>')
    if not choice:
        note += ('<div class="note">No identification-yield metric is recorded '
                 'for this series, so no benchmark-metric chart is drawn.</div>')
    if not charts:
        return ""
    recorded = sum(1 for run in runs if rg._run_at(run))
    return f"""
    <article class="card history-card">
      <h3>{esc(bench)} <span class="dim">&middot; {esc(dataset)}</span>
        <span class="badge runtime-{esc(runtime)}">{esc(runtime.upper())}</span></h3>
      <div class="chart-grid">{''.join(charts)}</div>
      <div class="note">{len(runs)} run(s) in this series, {recorded} with a
      recorded timestamp. Points are actual runs at their real timestamps; a
      gap means the value was not recorded and is not interpolated.</div>
      {note}
    </article>"""


# ---------------------------------------------------------------------------
# Latest cards
# ---------------------------------------------------------------------------

def _provenance(result):
    """(chip_html, detail_html) describing where the binaries came from."""
    runtime = rg._runtime_source(result)
    if runtime == "package":
        package = (result.get("identity", {}).get("runtime", {}) or {}).get("package", {}) or {}
        detail = []
        if package.get("filename"):
            detail.append(f'<code>{html.escape(package["filename"])}</code>')
        if package.get("date"):
            detail.append(f'build night {html.escape(str(package["date"]))}')
        return (rg._chip("PACKAGE · nightly .deb", "warn"),
                " &middot; ".join(detail))
    return rg._chip("SOURCE · exact-SHA build", "ok"), ""


def _commit_html(result):
    sha = rg._software_version(result)
    if not sha or sha == "unknown":
        return '<span class="unavailable">commit not recorded</span>'
    url = _commit_url(sha)
    short = rg.short_sha(sha)
    if url:
        return f'<a class="mono" href="{html.escape(url)}">{html.escape(short)}</a>'
    return f'<span class="mono">{html.escape(short)}</span>'


def _yield_block(result):
    metrics = _yield_metrics(result)
    if not metrics:
        return (
            '<div class="yield unavailable-block">'
            '<div class="yield-heading">Identification yield</div>'
            '<p class="unavailable">Unavailable — this run does not record '
            'identification-yield metrics.</p></div>'
        )
    tiles = "".join(
        f'<div class="tile"><div class="tile-value">{html.escape(_fmt_value(name, value))}</div>'
        f'<div class="tile-label">{html.escape(label)}</div></div>'
        for name, label, value in metrics
    )
    return (
        '<div class="yield"><div class="yield-heading">Identification yield</div>'
        f'<div class="tiles">{tiles}</div></div>'
    )


def _latest_card(key, run):
    esc = html.escape
    bench, dataset, runtime = key
    chip, provenance_detail = _provenance(run)
    verdict = rg._verdict(run)
    correctness = _correctness_items(run)
    correctness_html = "".join(
        rg._chip(text, "ok" if ok is True else "bad" if ok is False else "neutral")
        for text, ok in correctness
    ) or '<span class="dim">no correctness section</span>'
    supporting = "".join(
        f'<div><dt>{esc(_metric_label(name))}</dt>'
        f'<dd>{esc(_fmt_value(name, value))}</dd></div>'
        for name, value in _supporting_metrics(run)
    )
    perf_rows = "".join(
        f'<div><dt>{esc(label)}</dt><dd>{esc(_fmt_value(name, (rg._performance(run) or {}).get(name)))}</dd></div>'
        for name, label in (
            ("wall_time_s", "Wall time"),
            ("peak_rss_kb", "Peak RSS"),
            ("cpu_time_s", "CPU time"),
        )
    )
    return f"""
    <article class="card latest-card"
             data-benchmark="{esc(bench, quote=True)}"
             data-dataset="{esc(dataset, quote=True)}"
             data-runtime="{esc(runtime, quote=True)}">
      <h3>{esc(bench)}</h3>
      <p class="identity">{esc(dataset)}
        <span class="badge runtime-{esc(runtime)}">{esc(runtime.upper())}</span></p>
      <p class="provenance">{chip} {provenance_detail}</p>
      {_yield_block(run)}
      <div class="supporting">
        <dl class="meta">{perf_rows}</dl>
        <p class="verdict-line">Verdict {rg._chip(verdict, rg.status_class(verdict))}
        &middot; correctness {correctness_html}</p>
        <p class="runref">Run <code>{esc(rg._run_id(run))}</code> ·
          {esc(_fmt_run_at(rg._run_at(run)))} · {_commit_html(run)}</p>
        {f'<dl class="meta extra">{supporting}</dl>' if supporting else ''}
      </div>
    </article>"""


# ---------------------------------------------------------------------------
# Table of all runs
# ---------------------------------------------------------------------------

def _table_rows(openms_runs, tool_results):
    """(yield_columns, rows_html) for every stored run/result row."""
    entries = []
    for run in openms_runs:
        entries.append(("run", run))
    for tool in tool_results:
        entries.append(("reference", tool))

    yield_columns = []
    for _, entry in entries:
        for name, label, _ in _yield_metrics(entry):
            if name not in yield_columns:
                yield_columns.append(name)

    esc = html.escape
    rows = []
    for kind, entry in entries:
        bench = rg._benchmark_name(entry)
        dataset = rg._dataset(entry)
        runtime = rg._runtime_source(entry) if kind == "run" else "reference"
        perf = rg._performance(entry) or {}
        verdict = rg._verdict(entry)
        correctness = _correctness_items(entry)
        correctness_html = " ".join(
            rg._chip(text, "ok" if ok is True else "bad" if ok is False else "neutral")
            for text, ok in correctness
        ) or '<span class="unavailable">unavailable</span>'
        yield_cells = "".join(
            f'<td class="num">{esc(_fmt_value(name, (rg._metrics(entry) or {}).get(name)))}</td>'
            for name in yield_columns
        )
        rows.append(
            f'<tr data-benchmark="{esc(bench, quote=True)}" '
            f'data-dataset="{esc(dataset, quote=True)}" '
            f'data-runtime="{esc(runtime, quote=True)}">'
            f'<td class="nowrap">{esc(_fmt_run_at(rg._run_at(entry)))}</td>'
            f'<td>{esc(bench)}</td>'
            f'<td>{esc(dataset)}</td>'
            f'<td><span class="badge runtime-{esc(runtime)}">{esc(runtime.upper())}</span></td>'
            f'<td>{_commit_html(entry)}</td>'
            f'<td>{rg._chip(verdict, rg.status_class(verdict))}</td>'
            f'<td class="num">{esc(_fmt_value("wall_time_s", perf.get("wall_time_s")))}</td>'
            f'<td class="num">{esc(_fmt_value("peak_rss_kb", perf.get("peak_rss_kb")))}</td>'
            f'{yield_cells}'
            f'<td>{correctness_html}</td>'
            f'<td class="mono">{esc(rg._run_id(entry) or "?")}</td>'
            f"</tr>"
        )
    return yield_columns, "".join(rows)


# ---------------------------------------------------------------------------
# page
# ---------------------------------------------------------------------------

CSS = """
:root {
  --ink: #1f2430; --muted: #6b7280; --line: #e5e7eb; --bg: #ffffff;
  --accent: #1a56db; --ok: #047857; --ok-bg: #ecfdf5; --bad: #b91c1c;
  --bad-bg: #fef2f2; --warn: #b45309; --warn-bg: #fffbeb;
  --mono: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; background: #f3f4f6; color: var(--ink);
       font: 14px/1.55 var(--sans); }
.page { max-width: 1180px; margin: 24px auto; padding: 0 16px; }
header.top { margin-bottom: 18px; }
h1 { font-size: 24px; margin: 0 0 4px; }
.lede { color: var(--muted); max-width: 60rem; margin: 6px 0; }
nav.topnav a { margin-right: 1rem; }
h2.section-title { font-size: 13px; letter-spacing: .08em; text-transform: uppercase;
                   color: var(--muted); margin: 26px 0 10px; }
.card { background: var(--bg); border: 1px solid var(--line); border-radius: 10px;
        padding: 14px 16px; margin-bottom: 16px; }
.card h3 { margin: 0 0 2px; font-size: 16px; }
.grid { display: grid; gap: 16px;
        grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); }
.identity { margin: 0 0 8px; color: #374151; }
.provenance { margin: 0 0 10px; color: var(--muted); font-size: 12.5px; }
.badge { display: inline-block; padding: 0 7px; border-radius: 4px; font-size: 11px;
         font-weight: 700; letter-spacing: .04em; vertical-align: 2px; }
.runtime-source { background: var(--ok-bg); color: var(--ok); border: 1px solid #a7f3d0; }
.runtime-package { background: var(--warn-bg); color: var(--warn); border: 1px solid #fde68a; }
.runtime-reference { background: #eef2ff; color: #3730a3; border: 1px solid #c7d2fe; }
.yield { border: 1px solid #c7d2fe; background: #f8faff; border-radius: 8px;
         padding: 10px 12px; margin: 10px 0; }
.yield-heading { font-size: 11px; font-weight: 700; letter-spacing: .08em;
                 text-transform: uppercase; color: #3730a3; margin-bottom: 6px; }
.tiles { display: grid; gap: 10px;
         grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); }
.tile-value { font-size: 26px; font-weight: 700; line-height: 1.1; }
.tile-label { font-size: 11.5px; color: var(--muted); }
.unavailable-block { border-color: var(--line); background: #fafafa; }
.unavailable { color: #92400e; font-style: italic; }
.supporting { margin-top: 8px; }
.meta { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
        gap: 4px 18px; margin: 8px 0; padding: 0; }
.meta div { display: flex; justify-content: space-between; gap: 12px;
            border-bottom: 1px dashed var(--line); padding: 2px 0; }
.meta dt { color: var(--muted); }
.meta dd { margin: 0; font-family: var(--mono); font-size: 12.5px; text-align: right; }
.verdict-line, .runref { margin: 6px 0 0; font-size: 12.5px; color: #374151; }
.chip { display: inline-block; padding: 1px 9px; border-radius: 999px;
        font-size: 12px; font-weight: 600; vertical-align: 2px; }
.chip.ok { background: var(--ok-bg); color: var(--ok); border: 1px solid #a7f3d0; }
.chip.bad { background: var(--bad-bg); color: var(--bad); border: 1px solid #fecaca; }
.chip.warn { background: var(--warn-bg); color: var(--warn); border: 1px solid #fde68a; }
.chip.neutral { background: #f3f4f6; color: #374151; border: 1px solid #d1d5db; }
.chart-grid { display: grid; gap: 10px;
              grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
              margin-top: 8px; }
.chart-figure { margin: 0; }
.chart-figure figcaption { font-size: 11.5px; font-weight: 600; color: #374151; }
svg.chart { width: 100%; height: auto; display: block; }
svg.chart .grid { stroke: #e5e7eb; stroke-width: 1; }
svg.chart .axis { fill: var(--muted); font-size: 9px; font-family: var(--mono); }
svg.chart .line { fill: none; stroke: var(--accent); stroke-width: 2; }
svg.chart .dot { fill: var(--accent); }
.note { color: var(--muted); font-size: 12px; margin-top: 8px; }
.dim { color: var(--muted); font-weight: 400; }
code, .mono { font-family: var(--mono); font-size: 12px; }
code { background: #f3f4f6; padding: 0 4px; border-radius: 4px; }
.controls { display: flex; flex-wrap: wrap; gap: 14px; align-items: center;
            margin-bottom: 10px; }
.controls label { font-size: 12.5px; color: var(--muted); }
.controls select { font: inherit; padding: 4px 6px; border: 1px solid #d1d5db;
                   border-radius: 6px; background: #fff; }
.table-scroll { overflow-x: auto; }
table { border-collapse: collapse; width: max-content; min-width: 100%;
        font-size: 12.5px; }
th, td { padding: 6px 9px; border-bottom: 1px solid var(--line); text-align: left;
         vertical-align: top; }
thead th { font-size: 10.5px; text-transform: uppercase; letter-spacing: .06em;
           color: var(--muted); background: #fafafa; white-space: nowrap; }
td.num, th.num { text-align: right; font-family: var(--mono); white-space: nowrap; }
td.nowrap { white-space: nowrap; }
tbody tr:nth-child(even) { background: #fcfcfd; }
.disclaimer { border: 1px solid #fde68a; background: #fffbeb; border-radius: 8px;
              padding: 10px 14px; font-size: 12.5px; margin-top: 18px; }
footer { color: var(--muted); font-size: 12px; text-align: center; padding: 10px 0 26px; }
.empty { background: #fff; border: 1px solid var(--line); border-radius: 10px;
         padding: 18px; }
"""

_SCRIPT = """
(function () {
  var benchmark = document.getElementById("filter-benchmark");
  var dataset = document.getElementById("filter-dataset");
  var rows = Array.prototype.slice.call(
    document.querySelectorAll("#runs-table tbody tr"));
  var counter = document.getElementById("visible-count");
  if (!benchmark || !dataset || rows.length === 0) { return; }

  function matches(row) {
    var b = row.getAttribute("data-benchmark");
    var d = row.getAttribute("data-dataset");
    return (benchmark.value === "all" || benchmark.value === b)
        && (dataset.value === "all" || dataset.value === d);
  }

  function apply() {
    var visible = 0;
    rows.forEach(function (row) {
      var show = matches(row);
      row.style.display = show ? "" : "none";
      if (show) { visible += 1; }
    });
    if (counter) { counter.textContent = String(visible); }
  }

  benchmark.addEventListener("change", apply);
  dataset.addEventListener("change", apply);
  apply();
})();
"""


def _page_title():
    return "OpenMS Benchmark Dashboard"


def render(openms_runs, tool_results, generated=None):
    """Render the dashboard HTML for the loaded results."""
    generated = generated or _dt.datetime.now(_dt.timezone.utc)
    esc = html.escape

    latest = _latest_per_series(openms_runs)
    latest_html = "".join(_latest_card(key, run) for key, run in latest)
    if not latest_html:
        latest_html = ('<div class="empty">No benchmark runs were found in the '
                       'results tree.</div>')

    history_cards = "".join(
        _history_card(series) for series in rg.build_history_series(openms_runs)
    )
    if not history_cards:
        history_cards = ('<div class="empty">No run history is available yet: '
                         'history charts need at least one recorded run per '
                         'series.</div>')

    yield_columns, table_rows = _table_rows(openms_runs, tool_results)
    benchmarks = sorted({rg._benchmark_name(r) for r in openms_runs}
                        | {rg._benchmark_name(t) for t in tool_results})
    datasets = sorted({rg._dataset(r) for r in openms_runs}
                      | {rg._dataset(t) for t in tool_results})
    bench_options = "".join(
        f'<option value="{esc(b, quote=True)}">{esc(b)}</option>'
        for b in benchmarks
    )
    dataset_options = "".join(
        f'<option value="{esc(d, quote=True)}">{esc(d)}</option>'
        for d in datasets
    )
    yield_headers = "".join(
        f'<th class="num">{esc(_yield_match(name)[0])}</th>' for name in yield_columns
    )
    n_rows = len(openms_runs) + len(tool_results)
    n_runs = len(openms_runs)

    table_html = f"""
    <div class="controls">
      <label>Benchmark
        <select id="filter-benchmark" aria-label="Filter by benchmark">
          <option value="all">All benchmarks</option>{bench_options}
        </select>
      </label>
      <label>Dataset
        <select id="filter-dataset" aria-label="Filter by dataset">
          <option value="all">All datasets</option>{dataset_options}
        </select>
      </label>
      <span class="dim"><span id="visible-count">{n_rows}</span> of {n_rows} row(s) shown</span>
    </div>
    <div class="table-scroll">
      <table id="runs-table">
        <thead><tr>
          <th>Run at</th><th>Benchmark</th><th>Dataset</th><th>Runtime</th>
          <th>Commit</th><th>Verdict</th>
          <th class="num">Wall</th><th class="num">Peak RSS</th>
          {yield_headers}
          <th>Correctness</th><th>Run / label</th>
        </tr></thead>
        <tbody>{table_rows}</tbody>
      </table>
    </div>
    <div class="note">Identification-yield columns appear before the correctness
    column; a run that does not record one shows <em>unavailable</em>, never 0.
    Rows marked <span class="badge runtime-reference">REFERENCE</span> are
    ProteoBench-scorer reference results stored under
    <code>benchmark/results/tools/</code>; they are not OpenMS runs and carry no
    performance measurements.</div>"""

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(_page_title())}</title>
<style>{CSS}</style></head>
<body><div class="page">
<header class="top">
  <h1>{esc(_page_title())}</h1>
  <p class="lede">Every stored benchmark run in one place: latest results per
  benchmark series, run history, and a filterable table. Identification yield
  is shown first wherever the stored results record it; runtime and memory are
  supporting performance measurements, not a measure of benchmark quality.</p>
  <nav class="topnav"><a href="index.html">Overview</a>
    <a href="report.html">Single-run report</a>
    <a href="pinned.html">ProteoBench external context</a></nav>
</header>

<h2 class="section-title">Latest &mdash; one card per benchmark / dataset / runtime source ({len(latest)} series)</h2>
<div class="grid">{latest_html}</div>

<h2 class="section-title">History &mdash; small multiples per series</h2>
{history_cards}

<h2 class="section-title">All runs &mdash; {n_runs} OpenMS run(s) and {len(tool_results)} reference result(s)</h2>
<div class="card">{table_html}</div>

<div class="disclaimer">
  <strong>Reading these numbers.</strong> Wall time, CPU time, peak RSS and
  throughput are affected by runner hardware, background load, cache state and
  the package/source runtime, so small differences are not meaningful
  benchmark improvements. Series are separated by benchmark, dataset and
  runtime source: results from different series (or a SOURCE build vs a
  PACKAGE .deb) are <em>not</em> directly comparable and no cross-tool ranking
  is implied. Identification-yield metrics are recorded only where the runner
  reports them; where a series shows none, the dashboard states
  &ldquo;unavailable&rdquo; rather than inferring a value.
</div>

<footer>Generated from the stored result JSONs by
<code>benchmark/dashboard_generate.py</code>
({esc(generated.strftime('%Y-%m-%d %H:%M %Z'))}) &middot; results schema
{esc(rg.SCHEMA)} &middot; regenerate with
<code>python3 benchmark/dashboard_generate.py --results-dir benchmark/results</code></footer>
</div>
<script>{_SCRIPT}</script>
</body></html>
"""


def generate(results_dir, out_path, generated=None):
    """Load results_dir and write the dashboard to out_path. Returns stats."""
    openms_runs, tool_results = rg.load_results(results_dir)
    doc = render(openms_runs, tool_results, generated=generated)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(doc)
    return {"runs": len(openms_runs), "reference": len(tool_results),
            "series": len(_latest_per_series(openms_runs))}


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Generate the static OpenMS benchmark dashboard.")
    parser.add_argument("--results-dir", default=os.path.join(_HERE, "results"),
                        help="results tree to read (JSON results only)")
    parser.add_argument("--out", default=os.path.join(_HERE, "reports", "dashboard.html"),
                        help="output HTML path")
    parser.add_argument("--generated", default="",
                        help="ISO-8601 timestamp to record as the generation time "
                             "(default: now, UTC)")
    args = parser.parse_args(argv)

    generated = None
    if args.generated:
        generated = _parse_timestamp(args.generated)
        if generated is None:
            sys.exit(f"--generated {args.generated!r} is not an ISO-8601 timestamp")

    if not os.path.isdir(args.results_dir):
        sys.exit(f"results directory not found: {args.results_dir}")
    stats = generate(args.results_dir, args.out, generated=generated)
    print(f"dashboard written to {args.out} "
          f"({stats['runs']} run(s), {stats['reference']} reference result(s), "
          f"{stats['series']} series)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
