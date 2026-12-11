#!/usr/bin/env python3
"""Target PSM yield at 1% nominal PSM FDR, ProSE vs Sage, PXD028735 conditions A and B.

Three bars per condition:

  ProSE                 ProSE 3.x, no Percolator / no post-scoring. Count = the engine's own
                        logged "Matched : N / M spectra" after its internal 1% PSM FDR, which
                        emit_tables.py cross-checks against the number of passing rows in
                        results/prose_<cond>/ProSE_<cond>.idXML (they are equal).
  Sage (LDA)            Sage 0.15.0-beta.2 as shipped: unconditional 20-feature LDA post-scoring
                        in crates/sage-cli/src/runner.rs::spectrum_fdr, then target-decoy
                        q-values. Count = rows with label == 1 and spectrum_q <= 0.01 in
                        results/sage_<cond>/results.sage.tsv.
  Sage (hyperscore)     DERIVED, not a Sage execution. The frozen TSV still carries Sage's own
                        pre-LDA hyperscore, so the same PSMs are re-ranked on hyperscore and
                        q-values recomputed with Sage's own procedure (decoy counter starts at 1,
                        q = D/T, reverse cumulative minimum). This is what the run would report
                        if the post-scoring step were removed; no Sage binary was run without it.

Bars are drawn in two groups, not on one axis: ProSE and Sage (hyperscore) under no post-scoring,
and Sage (LDA) separately, because the LDA arm carries a post-scoring stage ProSE does not have.
Reading across the gap would recreate the unfair raw-versus-rescored comparison this revision
removes. Common-rescorer arms live in the report's Table 6 and are not plotted here.

Every number below was validated against the frozen run: the same re-ranking applied to
`sage_discriminant_score` reproduces the published spectrum_q row for row and the published
1% target counts exactly, which is what licenses the hyperscore arm. `--verify` re-derives all
six counts from the frozen outputs and asserts they equal the constants below.

Only one measured run exists per condition and method (logs/ holds exactly one output per arm;
logs/attempt1_launch_failed/ is a launch failure with no measurement), and A and B are two
different pooled samples, not replicates. The figure therefore shows single measurements: no
per-run dots, no error bars, no geometric means.

Usage:
    python3 plot_psm_yield.py --verify --data-root ~/prose-sage-pxd028735
    python3 plot_psm_yield.py --data-root ~/prose-sage-pxd028735
    python3 plot_psm_yield.py --caption
"""
import argparse
import csv
import datetime
import gzip
import os
import re
import sys

# --- Authoritative plotted values (target PSMs at 1% nominal PSM FDR) ---------------------
# Source: frozen run root, results/sage_{A,B}/results.sage.tsv and logs/prose_{A,B}.stdout.log.
# See module docstring for how each arm is counted; `--verify` re-derives all of them.
DATA = {
    "A": {"ProSE": 45723, "Sage (LDA)": 54830, "Sage (hyperscore)": 29538},
    "B": {"ProSE": 47252, "Sage (LDA)": 55756, "Sage (hyperscore)": 31019},
}

ARM_ORDER = ["ProSE", "Sage (hyperscore)", "Sage (LDA)"]
COLORS = {
    "ProSE": "#2f6db5",
    "Sage (LDA)": "#3f9b52",
    "Sage (hyperscore)": "#e08214",
}
EDGE = "#2b2b2b"


def open_input(path, mode="rt"):
    """Read a frozen output, plain or gzipped (the reviewer bundle is gzipped)."""
    if path.endswith(".gz"):
        return gzip.open(path, mode)
    return open(path, mode)


def input_path(root, *parts):
    """Return the first of path and path.gz that exists."""
    base = os.path.join(root, *parts)
    if os.path.exists(base):
        return base
    if os.path.exists(base + ".gz"):
        return base + ".gz"
    return base

TITLE = "PSM yield at 1% nominal FDR, by scoring regime"

CAPTION = """\
Figure 1. PSM yield at 1% nominal PSM FDR, grouped by scoring regime. Left group, no post-scoring:
ProSE's own raw ln(hyperscore) ranking, and the frozen Sage PSM table re-ranked on Sage's pre-LDA
hyperscore. The Sage arm is a derived re-ranking, not an independent Sage execution, because the
pinned 0.15.0-beta.2 binary exposes no switch to disable post-scoring. Right group: stock Sage
0.15.0-beta.2, which unconditionally applies its built-in 20-feature linear discriminant analysis
before assigning target-decoy q-values; ProSE has no counterpart arm in these runs. The two groups
are different scoring regimes, not an engine-versus-engine result, and must not be read across the
gap. Common-rescorer arms — both engines put through the same Percolator-style linear SVM — are in
Table 6, from the core team's investigation; they are not plotted here because their inputs are not
part of this frozen run. Each condition was searched once per configuration, and A and B are
different pooled samples rather than replicates, so bars are single measurements without error bars."""


# --- Verification against the frozen run ---------------------------------------------------
def sage_q_values(rows, key):
    """Sage's spectrum-level TDC q-values: decoy counter starts at 1, q = D/T, reverse cum-min."""
    ordered = sorted(rows, key=lambda r: -r[key])
    decoy, target, q = 1, 0, []
    for r in ordered:
        if r["label"] == -1:
            decoy += 1
        else:
            target += 1
        q.append(decoy / target if target else float("inf"))
    q_min = 1.0
    for i in range(len(q) - 1, -1, -1):
        q_min = min(q_min, q[i])
        q[i] = q_min
    for r, v in zip(ordered, q):
        r["_q"] = v


def load_sage(path):
    rows = []
    with open_input(path) as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            r["label"] = int(r["label"])
            r["hyperscore"] = float(r["hyperscore"])
            r["sage_discriminant_score"] = float(r["sage_discriminant_score"])
            r["spectrum_q"] = float(r["spectrum_q"])
            rows.append(r)
    return rows


def count_at(rows, threshold=0.01):
    return sum(1 for r in rows if r["label"] == 1 and r["_q"] <= threshold)


def verify(root):
    failures = 0
    print("verifying against frozen run: %s" % root)
    for cond in ("A", "B"):
        tsv = input_path(root, "results", "sage_%s" % cond, "results.sage.tsv")
        log = input_path(root, "logs", "prose_%s.stdout.log" % cond)
        rows = load_sage(tsv)

        published = sum(1 for r in rows if r["label"] == 1 and r["spectrum_q"] <= 0.01)

        sage_q_values(rows, "sage_discriminant_score")
        relaid = count_at(rows)
        agree = sum(1 for r in rows if abs(r["_q"] - r["spectrum_q"]) < 1e-6)

        sage_q_values(rows, "hyperscore")
        hyper = count_at(rows)

        with open_input(log) as fh:
            m = re.search(r"Matched\s*:\s*(\d+) / (\d+) spectra", fh.read())
        prose = int(m.group(1)) if m else None

        checks = [
            ("ProSE %s logged Matched" % cond, prose, DATA[cond]["ProSE"]),
            ("Sage %s published spectrum_q<=0.01" % cond, published, DATA[cond]["Sage (LDA)"]),
            ("Sage %s re-ranked LDA" % cond, relaid, DATA[cond]["Sage (LDA)"]),
            ("Sage %s hyperscore re-ranking" % cond, hyper, DATA[cond]["Sage (hyperscore)"]),
            ("Sage %s row-level q agreement" % cond, agree, len(rows)),
        ]
        for label, got, want in checks:
            ok = got == want
            failures += 0 if ok else 1
            print("  %-42s %8s  %s" % (label, "{:,}".format(got),
                                       "ok" if ok else "MISMATCH (expected %s)" % "{:,}".format(want)))
    print("  -> %s" % ("VERIFIED" if failures == 0 else "%d FAILED" % failures))
    return failures


# --- Figure --------------------------------------------------------------------------------
def strip_trailing_whitespace(path):
    """Matplotlib's SVG writer breaks path data across lines, leaving a space before each newline.

    Strip it so `git diff --check` stays clean. Only whitespace at line ends changes; the drawing
    and every coordinate are untouched.
    """
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(line.rstrip() for line in lines) + "\n")


def render(outdir, dpi, formats=("png",)):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.ticker import FuncFormatter

    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans"],
        "font.size": 8,
        "axes.linewidth": 0.8,
        "axes.edgecolor": EDGE,
        "axes.labelsize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        # Fixed salt keeps the generated element ids stable between runs.
        "svg.hashsalt": "openms-benchmarking-psm-yield",
    })

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 4.6), sharey=True,
                             gridspec_kw={"wspace": 0.10})
    bar_w = 0.62
    # The gap between x=1.0 and x=2.8 separates the two scoring regimes.
    pos = {"ProSE": 0.0, "Sage (hyperscore)": 1.0, "Sage (LDA)": 2.8}
    xs = [pos[a] for a in ARM_ORDER]
    ymax = float(max(max(v.values()) for v in DATA.values()))

    for ax, cond in zip(axes, ("A", "B")):
        vals = [DATA[cond][arm] for arm in ARM_ORDER]
        ax.bar(xs, vals, width=bar_w,
               color=[COLORS[a] for a in ARM_ORDER],
               edgecolor=EDGE, linewidth=0.7, zorder=3)
        for x, v in zip(xs, vals):
            ax.text(x, v + ymax * 0.018, "{:,}".format(v), ha="center", va="bottom",
                    fontsize=7, color=EDGE, zorder=4)
        ax.axvline(1.9, color="#9a9a9a", linewidth=0.8, linestyle=(0, (2, 2)), zorder=1)
        ax.set_xticks(xs)
        ax.set_xticklabels(["ProSE\nraw score", "Sage\nraw hyperscore\n(derived)",
                            "Sage\nbuilt-in LDA"])
        ax.text(0.5, -0.205, "no post-scoring", ha="center", va="top",
                fontsize=7.5, color="#444444", transform=ax.get_xaxis_transform())
        ax.text(2.8, -0.205, "Sage post-scoring", ha="center", va="top",
                fontsize=7.5, color="#444444", transform=ax.get_xaxis_transform())
        ax.set_title("Condition %s" % cond, fontsize=9, fontweight="bold", pad=6)
        ax.set_ylim(0, ymax * 1.16)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: "%d" % (v / 1000.0)))
        ax.grid(axis="y", color="#d9d9d9", linewidth=0.6, zorder=0)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.tick_params(length=3, width=0.8, colors=EDGE)

    axes[0].set_ylabel("Target PSMs at 1% nominal FDR (thousands)")

    handles = [Patch(facecolor=COLORS[a], edgecolor=EDGE,
                     linewidth=0.7, label=a) for a in ARM_ORDER]
    fig.legend(handles=handles, loc="upper center", ncol=3, frameon=False,
               bbox_to_anchor=(0.5, 0.925), handlelength=1.1, columnspacing=1.6)
    fig.suptitle(TITLE, fontsize=10.5, fontweight="bold", y=0.968)
    fig.text(0.5, 0.025,
             "Single measurement per condition and configuration; no replicates, so no error bars. "
             "Groups are scoring regimes, not an engine-versus-engine comparison.\n"
             "Sage raw is a re-ranking of the frozen Sage tables, not a Sage run with post-scoring "
             "disabled.  Common-rescorer arms are in Table 6 (core team).",
             ha="center", va="bottom", fontsize=6.3, color="#444444")

    fig.subplots_adjust(left=0.095, right=0.985, top=0.80, bottom=0.245)
    os.makedirs(outdir, exist_ok=True)
    written = []
    # Fixed metadata so repeated runs are byte-identical.
    meta = {
        "png": {"Date": None},
        "pdf": {"CreationDate": datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
                "ModDate": datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)},
        "svg": {"Date": None},
    }
    chosen = [("png", {"dpi": dpi}), ("pdf", {}), ("svg", {})]
    for ext, extra in [(e, x) for e, x in chosen if e in formats]:
        path = os.path.join(outdir, "psm_yield_1pct.%s" % ext)
        fig.savefig(path, facecolor="white", metadata=meta[ext], **extra)
        if ext == "svg":
            strip_trailing_whitespace(path)
        written.append(path)
    plt.close(fig)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root", default=os.path.expanduser("~/prose-sage-pxd028735"),
                    help="frozen run root (results/, logs/) used by --verify")
    ap.add_argument("--outdir", default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                    "figures"))
    ap.add_argument("--dpi", type=int, default=600)
    ap.add_argument("--formats", default="png",
                    help="comma-separated output formats (png, pdf, svg); the report embeds the "
                         "checked-in PNG, the other formats are generated on demand")
    ap.add_argument("--verify", action="store_true", help="re-derive the plotted values and exit")
    ap.add_argument("--caption", action="store_true", help="print the proposed caption and exit")
    args = ap.parse_args(argv)

    if args.caption:
        print(CAPTION)
        return 0
    if args.verify:
        return 1 if verify(args.data_root) else 0

    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    unknown = [f for f in formats if f not in ("png", "pdf", "svg")]
    if unknown:
        ap.error("unknown format(s): %s (use png, pdf, svg)" % ", ".join(unknown))
    for path in render(args.outdir, args.dpi, tuple(formats)):
        print("wrote %s (%d bytes)" % (path, os.path.getsize(path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
