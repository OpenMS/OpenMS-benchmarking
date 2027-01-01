# Reviewer bundle: frozen outputs for the ProSE vs Sage PXD028735 report

This directory makes the report independently checkable without access to the
audit machine. It holds a compact, deterministic projection of the frozen run
root: every element, TSV column and log line that the verification scripts read
is present, so `reproduce.sh --bundle` reproduces `tables.md` and
`EXPERIMENT_REPORT.md` byte-for-byte and re-derives the entrapment counts.

The full run root is about 340 MB. The bundle is about 23 MiB because the two
ProSE idXML files and the two Sage TSV files are reduced to the fields the
scripts use, and every file is gzipped with a fixed timestamp.

## 1. What each file contains

| Path | Contents | Used by |
|---|---|---|
| `results/prose_A/ProSE_A.idXML.gz`, `results/prose_B/ProSE_B.idXML.gz` | ProSE result: every `PeptideIdentification` with its first `PeptideHit` (`sequence`, `score` = q-value, `protein_refs`, `target_decoy`), plus every `ProteinHit` (`id`, `accession`). Spectrum reference kept; other attributes and elements dropped. | `emit_tables.py` (Tables 1, 2, 3, 5), `verify_entrapment.py` (Section 8.5), `plot_psm_yield.py --verify` (reads only the log, not this file) |
| `results/sage_A/results.sage.tsv.gz`, `results/sage_B/results.sage.tsv.gz` | Sage PSM table, one row per PSM, reduced to `label`, `peptide`, `proteins`, `protein_groups`, `hyperscore`, `sage_discriminant_score`, `spectrum_q`, `peptide_q`, `protein_q`, `protein_group_q` | `emit_tables.py` (Tables 1, 2, 3, 5), `plot_psm_yield.py --verify` (Figure 1 arms) |
| `results/sage_A/results.json`, `results/sage_B/results.json` | Sage run sidecars, verbatim | hash inventory only (`MANIFEST.json`) |
| `data/entrapment_hye_soce.fasta.gz` | The pinned search database, 41,209 entries, verbatim content | `verify_entrapment.py` (Section 8.5) |
| `logs/prose_{A,B}.stdout.log` | ProSE summary lines: `Matched`, `Peptides/prot`, stage timings | `emit_tables.py` (Tables 1, 2, 4, 5), `plot_psm_yield.py --verify` |
| `logs/sage_{A,B}.stderr.log` | Sage summary lines: discovered PSMs, peptides, proteins, groups, search time | `emit_tables.py` (Tables 4, 5) |
| `logs/{engine}_{A,B}.time.txt` | `/usr/bin/time -v` output: wall clock, CPU, peak RSS | `emit_tables.py` (Table 4) |
| `logs/{engine}_{A,B}.command.txt`, `.exit.txt`, `logs/prose_{A,B}.stderr.log` | Exact command line, exit code, stderr | provenance |
| `MANIFEST.json` | For every bundled file: size, SHA-256, source path in the run root, source SHA-256, and the transformation applied | this README, `reproduce.sh` |
| `SHA256SUMS` | SHA-256 of every bundled file listed above, relative paths | `reproduce.sh`, `sha256sum -c` |
| `make_bundle.py` | Rebuilds this directory from a full run root and verifies the source hashes first | maintainers |

The reduction is exact for the scripts: `make_bundle.py` keeps every field they
index by name, and `reproduce.sh --bundle` proves it by regenerating the tables
and the report from the bundle alone. If you also have the full run root, run
`reproduce.sh /path/to/run-root` to check the unprojected outputs; the results
must be identical.

## 2. Verify the checksums

```bash
cd docs/prose-sage-pxd028735/bundle
sha256sum -c SHA256SUMS
```

Every line must print `OK`. `SHA256SUMS` does not cover itself. `MANIFEST.json`
links each bundled file to the frozen file it came from and records that file's
SHA-256, which is the same value printed in the report's Section 12 and in
`../hashes.sha256`.

## 3. Reproduce the calculations

From `docs/prose-sage-pxd028735`:

```bash
bash reproduce.sh --bundle
```

This performs four checks and exits non-zero on any mismatch:

1. `sha256sum -c bundle/SHA256SUMS`.
2. Engine executables (skipped in bundle mode unless a binary is configured; see Section 5).
3. `emit_tables.py` recomputes every table and every class count from the
   bundled idXML and TSV, asserts the 18 log-to-output identities, and diffs the
   result against the checked-in `tables.md`.
4. `build_report.py` rebuilds `EXPERIMENT_REPORT.md` from the template and the
   regenerated tables; `verify_entrapment.py` maps every ProSE peptide to the
   bundled FASTA and asserts 110 (A) / 116 (B) entrapment-only PSMs.

To run the steps by hand:

```bash
python3 emit_tables.py bundle /tmp/tables.md
python3 build_report.py EXPERIMENT_REPORT.template.md /tmp/tables.md /tmp/report.md
python3 verify_entrapment.py bundle
python3 plot_psm_yield.py --verify --data-root bundle     # Figure 1 values
```

## 4. Table 6: what is bundled, and what is not

Table 6 reports the core team's common-rescorer arms (56,103/57,482;
55,716/57,240; 57,532/58,593; 58,766/59,646 and the 0.9–1.2% entrapment FDP
range). **Those rows cannot be recomputed from this bundle and are not verified
here.** The inputs were never part of the frozen run, which contains only the
engines' final idXML/TSV. The exact missing inputs are:

* `results/prose_{A,B}/*.pin` — the Percolator input generated from ProSE's
  `PeptideIdentification` objects for these two runs.
* `results/sage_{A,B}/*.pin` — the equivalent Sage PSM feature tables.
* the rescorer configuration (linear SVM, 3-fold cross-validation by spectrum)
  and per-PSM output q-values from the core team, which are the inputs to all
  four rescorer rows;
* the definition of the built-in-LDA operating point behind 58,766/59,646,
  which is not the `spectrum_q ≤ 0.01` cut measured in this run.

What the bundle *does* support is the one Table 6 row that is derivable here:
the Sage raw-hyperscore arm. `plot_psm_yield.py --verify --data-root bundle`
re-ranks the bundled Sage table on `hyperscore` with Sage's own q-value
procedure and asserts 29,538 (A) / 31,019 (B), against the core team's
29,524/31,121. The ProSE raw row (45,723/47,252) is the bundled ProSE count.

To close this gap, the core team needs to publish the four `.pin` files, the
rescorer output and the LDA operating-point definition. Until then, Table 6 is
marked as supplied, not verified, in the report.

## 5. Engine executables

The two binaries are not redistributed: ProSE is a local build of OpenMS
PR #9975 and Sage is the upstream 0.15.0-beta.2 release binary. Their digests
are pinned in `../binaries.sha256`, and the report's counts are unchanged
without them. To check a binary you have:

```bash
bash reproduce.sh --bundle \
    --prose-bin /path/to/ProSE \
    --sage-bin /path/to/sage
```

`reproduce.sh` accepts `--prose-bin` / `--sage-bin` (or `PROSE_BIN` /
`SAGE_BIN`), refuses a path that does not exist or is not executable with an
actionable message, hashes the executable you name, compares it with
`binaries.sha256`, and records its path and version. A mismatching digest is a
failure, never a warning. The audit machine's paths are only defaults; they are
not read from the repository. Configuring either form in `--bundle` mode enables
the binary checks; `--skip-binaries` always opts out, even when a binary is
configured.

ProSE's build prints no version string on `--version`, so `reproduce.sh` reports
`(no --version output)` for it; the SHA-256 digest is the identifier. Sage
reports `sage 0.15.0-beta.2`.

## 6. Environment

* `bash`, `sha256sum`, `diff`, `gzip`, `python3` (3.9 or later). No third-party
  Python packages are needed for the checks.
* `matplotlib` is needed only to redraw Figure 1, which the report does not
  require: `python3 plot_psm_yield.py --data-root bundle` writes
  `figures/psm_yield_1pct.png` (add `--formats png,pdf,svg` for the other
  formats).
* The mzML inputs are not bundled: they are two public PRIDE files for
  PXD028735, and the report reads only their pinned SHA-256 values from
  `../hashes.sha256`.

## 7. Rebuilding the bundle

On a machine that has the frozen run root:

```bash
python3 make_bundle.py /path/to/prose-sage-pxd028735
```

The script first verifies all 11 source digests in `../hashes.sha256` before
writing any output, including the mzML inputs and Sage configs that are checked
but not bundled. A missing file or a mismatched digest aborts with no files
written. It writes the same files with the same content, and the manifest
records no absolute run-root path, so rebuilding identical inputs in different
directories produces identical bundles.
