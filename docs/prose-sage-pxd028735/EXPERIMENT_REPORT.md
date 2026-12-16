# ProSE vs Sage on PXD028735: a pinned, audited two-condition benchmark

**Status.** Experiment complete: four primary searches, one per engine per condition, no repeats.
Metrics independently audited and reconciled against source and raw output. Results frozen; this
report is generated from the frozen outputs, not transcribed from them.

**Date.** Runs and audit 2026-11-27; report 2026-11-28; revised 2026-12-02.

**Revision.** The 2026-12-02 revision responds to the core team's investigation of the same
`.pin` outputs. Section 9 is rewritten: the earlier reading of the yield gap as an engine
property is withdrawn, because the comparison put raw ProSE against LDA-rescored Sage. Section 8.5
replaces the ProSE entrapment counts, which were computed only from the references that survived
ProSE's protein-FDR finalization. Figure 1 is regrouped by scoring regime and Table 6 reports
the core team's common-rescorer arms. Table 6 now labels each row's operating point, because the
core team's LDA count exceeds the all-label count at `spectrum_q ≤ 0.01` and cannot be the same cut;
8.5 rules out a peptide-mapping cause for the entrapment discrepancy, leaves protein assignment as
an unconfirmed explanation, and corrects its own shared-class row; and 9.3 drops the methodologically asymmetric ProSE-versus-Sage
entrapment contrast and restores the core team's spectrum-level figures, marked as supplied.

**Revision (2026-12-11).** Reviewer follow-up. A checked-in bundle (`bundle/`, with a README and
checksums) now carries the frozen outputs the verification scripts read, so another reviewer can
rebuild every table and this document without the audit machine. Engine paths are configurable and
their digests are pinned in `binaries.sha256`, so a different build is rejected rather than
silently accepted. Section 8.5 now separates the 110/116 and 123/129 counts by the procedure that
produced each, and treats protein assignment as one unconfirmed explanation. Section 9.2 separates
the observed +0.7%/+0.4% yield difference from the single-injection limitation, and no longer
uses the entrapment FDP range as an uncertainty statement about that difference. Only the PNG
figure is checked in; `plot_psm_yield.py --formats` generates the other formats.

Section 8.5 had reported 0 (A) / 0 (B) shared-class PSMs carrying a surviving entrapment
`protein_ref`; that was incorrect. Reinspecting the frozen idXML gives 31 (A) / 25 (B), the Table 1
basis, and a separate 1 (A) / 3 (B) carrying no surviving reference. Those shared-class PSMs are
excluded from the entrapment-only count because they also reference non-entrapment proteins, so
losing that non-entrapment reference for 13 PSMs per condition is a hypothesis for the core team's
123/129, not an established explanation. The reproducible entrapment-only counts remain 110/116;
123/129 is not reproduced here and is not claimed to be false.

**Scope.** A comparison of two search engines on one public dataset under a shared parameter set.
It reports what each engine output, why the raw summary figures differ, and how many target
identifications each engine recovered at a common nominal 1% PSM FDR. The last of these is a
sensitivity measurement for these two configured pipelines on this sample; it does not establish a
general ranking of the engines, because the two operating points are not equally stringent
(Section 4.1) and one injection per condition cannot support a generalisation.

---

## 1. Question

Two engines, ProSE (OpenMS) and Sage, were run on the two conditions of PXD028735 with the same
database, the same trypsin-family digestion rules apart from one proline rule that only ProSE
applied (Section 4.1), the same tolerances, the same fixed and variable modifications, and a common
nominal 1% PSM FDR target. The primary measurement is the number of target identifications each
engine recovers at that threshold (Section 9); the questions were:

1. How many PSMs, peptides and proteins does each engine report at 1% FDR?
2. Do the engines' own summary figures agree with their serialized output?
3. Where they differ, is the difference a property of the search or a property of how the number is
   counted and reported?

Question 3 turned out to be the substantive one: two of the three headline discrepancies are
reporting artefacts, and one is a classification error in the first version of the comparison.
A fourth problem, found after the first publication of this report, is not a counting error at all:
the headline yield comparison put raw ProSE against LDA-rescored Sage and attributed the difference
to the search engines. Section 9 corrects that. Settling all four is a prerequisite for the
comparison rather than a substitute for it.

## 2. Data

| Item | Value |
|---|---|
| Dataset | PXD028735, LFQ Orbitrap DDA, *Sample Alpha 01* |
| Conditions | A and B, one mzML each |
| MS2 spectra | 109,507 (A), 111,088 (B) |
| Database | `entrapment_hye_soce.fasta`, 41,209 entries |
| Entrapment | HYE proteins, accessions prefixed `ENTRAPMENT_` (PR #34, merged) |
| Replicates | none — one injection per condition |

The entrapment sequences are present in the search database and are treated by both engines as
ordinary target entries; they are separated at analysis time by accession prefix. Decoys were
generated internally by each engine and never supplied as a file.

Because there is one injection per condition, every number here is a single observation. No
run-to-run variance can be estimated, and no significance test is meaningful.

## 3. Engines and pins

| Engine | Version | Binary SHA-256 |
|---|---|---|
| ProSE | OpenMS `ProSE`, PR #9975 build | `56958d4e428fa3c7af4b8501f63d08075d0d59bea5e371b3a77b580cf7a263dd` |
| Sage | 0.15.0-beta.2, prebuilt `x86_64-unknown-linux-gnu` | `d1a96a7d14836f0846a55cede74456595169399abdc6a12e468f234eb4fcf7c0` |

Sage was installed as a release binary with no bundled source. Its behaviour was interpreted from
the upstream tag `v0.15.0-beta.2`; the tag-to-binary correspondence is inferred from the version
string the binary prints, not established cryptographically. This matters only for explanations
that cite Sage source (Section 8.1); every *count* in this report comes from Sage's own output.

Environment: WSL2 Ubuntu 24.04, 4 vCPU, 11 GiB RAM. Both engines were given 4 threads.

## 4. Parameter alignment

The ProSE invocation was built flag by flag against the Sage configuration. Of the 23 rows below,
11 state a setting both engines executed, 11 are approximately comparable (same intent, different
semantics or a different stage of the search), and one has no counterpart. Two differences the table
cannot express are quantified in Section 4.1, and one row (fragment m/z window) records a setting
Sage silently discarded. Different internal algorithms are part of what is being compared; what the
table has to establish is that the search conditions match, and Section 4.1 states where they do not.

| Parameter | ProSE setting | Sage setting |
|---|---|---|
| Enzyme | `Trypsin` (no cleavage before P) | `cleave_at = KR`, `c_terminal = true`, `restrict` unset (cleaves before P) |
| Specificity | `enzyme_specificity full` | `semi_enzymatic = false` |
| Peptide length | `min_size 7`, `max_size 50` | `min_len 7`, `max_len 50` |
| Missed cleavages | `2` | `2` |
| Peptide mass | `500`–`5000` | `500.0`–`5000.0` |
| Precursor tolerance | `±10 ppm` | `ppm [-10, 10]` |
| Precursor charge | `2`–`4` | `[2, 4]` |
| Isotope error | `-1`–`2` | `[-1, 2]` |
| Fragment tolerance | `0.02 Da` | `da [-0.02, 0.02]` |
| Fragment m/z window | `150`–`2000` | none applied — `fragment_min_mz`/`fragment_max_mz` are not fields of this Sage version and were ignored |
| Min. ion index | `2` | `2` |
| Max. fragment charge | `3` | `3` |
| Deisotope | `true` | `true` |
| Min. matched ions | `4` | `min_matched_peaks 4` |
| Fixed modification | `Carbamidomethyl (C)` | `C: 57.02146` |
| Variable modifications | `Oxidation (M)`, `Acetyl (Protein N-term)` | `M: 15.9949`, `[^: 42.010567` (input JSON: 42.010565) |
| Max. variable mods | `2` | `2` |
| Report top hits | `1` | `report_psms 1` |
| Decoys | internal, `DECOY_` prefix | internal, `rev_` tag |
| PSM FDR | `0.01` | 1% (`spectrum_q`) |
| Protein FDR | `0.01` | 1% (proteotypic peptides) |
| Protein grouping | not produced | `protein_grouping = true` at 1% peptide FDR |
| Quantification | none | LFQ disabled |

Residual differences are internal to each engine and are part of what is being compared, not
configuration drift: ProSE's automatic resolution-aware peak cap versus Sage's `min_peaks 15 /
max_peaks 150`; both engines score at most 50 candidates per spectrum, although they select those
candidates differently: ProSE uses `scoring:max_candidates_per_spectrum`, whereas Sage retains the
top 50 by matched peaks; and each engine's own score (OpenMS HyperScore versus `SageHyperScore`
plus an LDA discriminant, which is also the score Sage's q-values rank on).

### 4.1 Where the two searches were not identical

Four differences are demonstrable from the frozen evidence, and they are the ones that put the two
1% cuts on slightly different footings:

* **Digestion.** ProSE's `Trypsin` does not cleave before proline; this run's Sage configuration has
  `restrict` unset and therefore does. The digestion difference affects approximately 1.0% of Sage
  PSMs under the C-terminal pre-proline cleavage definition used for this estimate. This estimate
  does not include additional peptides whose N-terminal cleavage context is also incompatible with
  ProSE's digestion rule. The exact magnitude depends on the peptide-occurrence definition;
  excluding the estimated affected subset does not eliminate Sage's higher observed PSM yield.
* **Fragment window.** ProSE restricted fragment ions to 150–2000 m/z; the keys that were meant to
  set the same window for Sage are not fields of the version that ran and were ignored, so Sage
  indexed every b/y ion. The effect on either count cannot be measured from the frozen outputs.
* **Score basis.** ProSE's q-values rank `ln(hyperscore)`; Sage's `spectrum_q` ranks the LDA
  discriminant. Sorting by Sage's discriminant score produces a monotonic spectrum-q ordering apart
  from 32 tie-level exceptions in condition A (105,726 rows) and 38 in condition B (107,623 rows).
  These exceptions occur within groups sharing identical printed discriminant scores; the largest
  observed discrepancies are 1.7 × 10⁻⁵ in A and 2.3 × 10⁻⁵ in B. Sorting by hyperscore produces
  substantially more q-value ordering violations. The two 1% cuts therefore select different spectra
  by construction, though both threshold the same nominal quantity.
* **Estimator.** OpenMS assigns q = D/T (decoys at or above the score, over targets at or above it);
  Sage assigns (D + 1)/T. The pseudo-count admits at most one fewer decoy at these target counts
  (~0.002 percentage points), in the conservative direction for Sage.

None of these is a reason to withhold the comparison. Each is a property of the two configurations
that can be named, bounded where the evidence allows, and left as an open qualification where it
cannot. The PSM and peptide yields in Section 9 are therefore reported as observed, at a common
nominal threshold, with these differences stated rather than used to disqualify the numbers.

## 5. Execution protocol

* Strictly sequential: ProSE A → Sage A → ProSE B → Sage B, one process at a time.
* A guard re-verified the 11 pinned input/config/binary/script hashes before the first run and
  aborted on any mismatch; it also refused to start if `results/` was non-empty, so no run could
  overwrite another.
* Every run captured its exact command line, stdout, stderr, exit code and `/usr/bin/time -v`
  record. All four exited 0.
* Sage was invoked with `--disable-telemetry-i-dont-want-to-improve-sage`. The flag is accepted and
  documented by the binary, but this build prints no acknowledgement line; nothing in the logs
  confirms the opt-out beyond the accepted argument.
* The FASTA hash was re-checked after the last run and was unchanged.

## 6. Counting definitions

Every figure in Tables 1–5 is recomputed from the serialized outputs by `emit_tables.py`, which
also asserts the identities in Table 5; no table entry is copied from an engine's summary
line without being reconstructed. The few numbers quoted only in the text come from the audit
scripts and are marked as such.

* **PSM** — one `PeptideIdentification` element (ProSE idXML) or one TSV row (Sage). Both engines
  emit exactly one hit per spectrum (`report:top_hits 1`; `report_psms 1`), so a PSM count in either
  column is a count of spectra identified.
* **Threshold** — a common nominal 1% PSM FDR, inclusive (`q ≤ 0.01`), at each engine's native
  PSM-level score (`score` under `score_type="q-value"` for ProSE; `spectrum_q` for Sage). *Nominal*
  is meant literally: the two operating points share a target, which is not a demonstration that
  they have identical statistical stringency, because they rank different candidate sets on
  different scores. The estimators also differ — OpenMS assigns q = D/T, Sage (D + 1)/T — which at
  these target counts moves the cut by at most one decoy.
* **Peptide** — distinct sequence string as the engine writes it. ProSE embeds modifications in
  parentheses (`M(Oxidation)`); Sage uses bracketed mass shifts (`M[+15.9949]`). "Bare" means the
  modification token is stripped. Bare sequences still differ in N-terminal annotation conventions,
  so peptide identities are only ever compared within an engine. Peptide counts are compared across
  engines on one basis only: distinct sequences carried by target-class PSMs at the common 1% PSM
  threshold (Section 9).
* **Protein** — a surviving `ProteinHit` accession (ProSE) or an accession with
  `protein_q ≤ 0.01` (Sage). ProSE protein hits and Sage protein groups are different objects and
  are never pooled or ranked against each other.

Each hit is assigned to exactly one class, evaluated in this order:

| Class | Definition |
|---|---|
| `pure_target` | ≥1 accession, no entrapment, no decoy; ProSE `target_decoy = target` |
| `target_decoy_shared` | ProSE only: references both target and decoy proteins, none entrapment |
| `target_shared_entrapment` | ≥1 entrapment accession and ≥1 non-entrapment accession |
| `entrapment_only` | every accession is entrapment |
| `decoy` | every accession is a decoy (non-entrapment) |
| `decoy_entrapment` | every accession is a decoy of an entrapment protein |
| `no_protein_reference` | zero surviving accessions after protein-FDR finalization |

**"Not observable" is not zero.** ProSE deletes decoy PSMs and then removes dangling protein
references during protein-FDR finalization, so decoy and decoy-entrapment evidence cannot be
counted in its output at all. Those cells are marked *not observable*; only Sage's decoy columns
are measurements.

## 7. Results

### Table 1 — PSM level

All engine-native q thresholds are a common nominal 1% PSM FDR and inclusive; the shared target is not a claim that the two operating points have identical statistical stringency (Section 4.1). ProSE removes decoy PSMs and their protein references at protein-FDR finalization, so decoy rows cannot be observed in its output; Sage writes targets and decoys alike. The two entrapment rows for ProSE are computed from surviving protein references and are lower bounds: finalization removes references for PSMs whose proteins fail protein FDR. Section 8.5 recomputes them from an independent peptide-to-FASTA mapping (110 / 116 entrapment-only PSMs).

| Metric | ProSE A | ProSE B | Sage A | Sage B |
|---|---:|---:|---:|---:|
| Engine log: PSM figure (as labelled by the engine) | 45,723 | 47,252 | 55,377 | 56,312 |
| Serialized rows, target class (engine-native threshold) | 45,723 | 47,252 | 54,830 | 55,756 |
| Serialized rows, all labels at threshold | not observable | not observable | 55,377 | 56,312 |
| **Pure target** | 44,807 | 46,352 | 54,654 | 55,614 |
| Target+decoy shared | 4 | 1 | — | — |
| Target-shared entrapment (surviving refs) | 31 | 25 | 49 | 43 |
| Entrapment only (surviving refs; ProSE lower bound, §8.5) | 19 | 18 | 127 | 99 |
| Target, no surviving protein reference (see §8.5) | 862 | 856 | 0 | 0 |
| Decoy | not observable | not observable | 409 | 417 |
| Decoy-entrapment | not observable | not observable | 138 | 139 |

![PSM yield at 1% nominal PSM FDR by scoring regime](figures/psm_yield_1pct.png)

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
different pooled samples rather than replicates, so bars are single measurements without error bars.

Table 1 and Figure 1 draw on the same ProSE and Sage outputs but do not report the same counts:
Figure 1 adds the derived Sage raw-hyperscore arm (29,538 / 31,019), which has no counterpart row in
Table 1, and it separates the arms by scoring regime instead of lining them up as three
interchangeable bars. The left group is the only like-for-like engine comparison the frozen run
supports: both arms are ranked on a raw search score, and ProSE yields more target PSMs than Sage
there (Section 9.1). The right group is Sage's shipped
pipeline after its built-in LDA. ProSE was not post-scored in these runs, so that bar measures Sage's
pipeline, not the search engine, and it is not compared with the ProSE bar.

### Table 2 — Distinct peptide sequences

A peptide is counted once per class it appears in; the two engines write different sequence syntaxes, so sequence identities are only ever compared within an engine — counts are compared across engines in Section 9. *Modified* is the engine's own string (OpenMS `M(Oxidation)` vs Sage `M[+15.9949]`); *bare* has modification tokens stripped.

| Metric | ProSE A | ProSE B | Sage A | Sage B |
|---|---:|---:|---:|---:|
| Engine log: unique peptides | 31,991 | 32,465 | 36,875 | 37,269 |
| Recomputed set behind that figure | 31,991 | 32,465 | 36,875 | 37,269 |
| Bare sequences in the same set | 30,991 | 31,206 | 35,732 | 35,835 |
| **Pure target, modified** | 31,094 | 31,586 | 36,767 | 37,190 |
| Pure target, bare | 30,094 | 30,328 | 35,624 | 35,756 |
| Target+decoy shared | 4 | 1 | — | — |
| Target-shared entrapment (surviving refs) | 17 | 14 | 25 | 25 |
| Entrapment only (surviving refs; ProSE lower bound, §8.5) | 19 | 17 | 122 | 95 |
| Target, no surviving protein reference (see §8.5) | 857 | 847 | 0 | 0 |

Rows 7–9 for Sage are taken at the PSM threshold (`spectrum_q ≤ 0.01`). The engine's reported peptide total and its pure-target part, however, come from Sage's separate peptide-level stage, so they are not on the same basis as the ProSE rows above them: at the common PSM threshold the same set is 38,181 (A) / 38,455 (B) distinct sequences, 1,306 / 1,186 more. Section 9 makes that like-for-like comparison; the `peptide_q` sets are:

| Sage peptide set | Sage A | Sage B |
|---|---:|---:|
| Unique peptides, `peptide_q ≤ 0.01` | 36,875 | 37,269 |
| Pure target | 36,767 | 37,190 |
| Target-shared entrapment | 24 | 22 |
| Entrapment only | 84 | 57 |
| Unique peptides, `spectrum_q ≤ 0.01` | 38,181 | 38,455 |

### Table 3 — Proteins and protein groups

ProSE's protein count is a picked-protein list over complete protein sets with no grouping step in the output; Sage's is the picked protein list restricted to proteotypic peptides, plus a separate IDPicker-style grouping. The two protein columns are different quantities and are not compared.

| Metric | ProSE A | ProSE B | Sage A | Sage B |
|---|---:|---:|---:|---:|
| Protein identifications at 1% FDR | 5,709 | 5,755 | 5,276 | 5,225 |
| — non-entrapment | 5,680 | 5,727 | 5,262 | 5,218 |
| — entrapment | 29 | 28 | 14 | 7 |
| Protein groups | not emitted (0 elements) | not emitted (0 elements) | 5,380 | 5,336 |
| — entrapment groups | — | — | 14 | 6 |

### Table 4 — Runtime and resources

From `/usr/bin/time -v` on the recorded runs; nothing was re-timed. Peak RSS is shown in MiB; the raw figures are 5,636,512 / 5,635,720 / 8,237,792 / 7,913,656 kB.

| Metric | ProSE A | ProSE B | Sage A | Sage B |
|---|---:|---:|---:|---:|
| Wall clock | 2:47.23 | 2:55.83 | 3:28.38 | 4:49.09 |
| User CPU (s) | 500.82 | 558.20 | 536.65 | 824.97 |
| System CPU (s) | 30.57 | 21.79 | 33.62 | 35.45 |
| CPU utilisation | 317% | 329% | 273% | 297% |
| Peak RSS (MiB) | 5,504 | 5,504 | 8,045 | 7,728 |

Engine-internal stages (from the same logs): ProSE index build 44.3 s / 38.8 s, search 86.9 s / 104.3 s, FDR 0.6 s / 0.9 s; Sage search 94.8 s / 163.0 s.

### Table 5 — Log-to-output reconciliation

Each engine summary figure is recomputed from the serialized output. A zero delta means the logged number is fully explained by the stated reconstruction.

| Quantity | Logged | Reconstructed | Δ |
|---|---:|---:|---:|
| ProSE A PSMs (logged `Matched`) | 45,723 | 45,723 | 0 |
| ProSE A unique peptides | 31,991 | 31,991 | 0 |
| ProSE A proteins | 5,709 | 5,709 | 0 |
| Sage A PSM figure (all labels at threshold) | 55,377 | 55,377 | 0 |
| Sage A unique peptides (`peptide_q`) | 36,875 | 36,875 | 0 |
| Sage A proteins | 5,276 | 5,276 | 0 |
| Sage A protein groups | 5,380 | 5,380 | 0 |
| ProSE B PSMs (logged `Matched`) | 47,252 | 47,252 | 0 |
| ProSE B unique peptides | 32,465 | 32,465 | 0 |
| ProSE B proteins | 5,755 | 5,755 | 0 |
| Sage B PSM figure (all labels at threshold) | 56,312 | 56,312 | 0 |
| Sage B unique peptides (`peptide_q`) | 37,269 | 37,269 | 0 |
| Sage B proteins | 5,225 | 5,225 | 0 |
| Sage B protein groups | 5,336 | 5,336 | 0 |

### Table 6 — Common-rescoring comparison (core team)

Supplied by the core team from the same two searches' `.pin` outputs, with one Percolator-style
linear SVM (3-fold cross-validation by spectrum) applied to both engines. Entrapment-estimated FDP
is 0.9–1.2% for every row according to that analysis; that range is each row's own estimated
false-discovery level, not an uncertainty estimate for any difference between rows (Section 9.2).
The `.pin` inputs and the rescorer outputs are not part of the frozen run; what those files must
contain, and how to re-check the one row this run can derive, are in `bundle/README.md`.

| Arm | A | B | Operating point |
|---|---:|---:|---|
| ProSE, raw score | 45,723 | 47,252 | nominal 1% PSM FDR (this run) |
| Sage, raw hyperscore | 29,524 | 31,121 | nominal 1% PSM FDR (core team; this run derives 29,538 / 31,019) |
| ProSE + common rescorer | 56,103 | 57,482 | entrapment FDP, 0.9–1.2% (core team) |
| Sage + common rescorer | 55,716 | 57,240 | entrapment FDP, 0.9–1.2% (core team) |
| Sage + common rescorer + RT features | 57,532 | 58,593 | entrapment FDP, 0.9–1.2% (core team) |
| Sage built-in LDA | 58,766 | 59,646 | looser FDP-based cut; not the 1% `spectrum_q` threshold, exact definition unavailable |

**The rows are not at one operating point.** The all-label counts at `spectrum_q ≤ 0.01` in this run
are 55,377 (A) / 56,312 (B). The Sage built-in LDA row, 58,766 / 59,646, exceeds both totals, so it
cannot be a stricter-or-equal cut on the same `spectrum_q` column; it must reflect a looser FDP-based
cut or a different score/q-value definition. The exact alternative operating point is not available
from the frozen run and is not inferred here. The common-rescorer rows are likewise FDP-based
(0.9–1.2% entrapment-estimated, as supplied), not cuts on this report's `spectrum_q` column. Table 6
therefore combines different scoring regimes and different operating-point definitions: the rows are
not interchangeable, no row is silently substituted for another, and the 58,766 / 59,646 row is not
a discrepancy in the locally verified 54,830 / 55,756 count — it is a different measurement.

**Provenance, and what is not verified here.** None of these rows is regenerated by this
repository's scripts: the `.pin` files and the rescorer outputs are not part of the frozen run, which
contains only the engines' final idXML/TSV. The ProSE raw row matches this run exactly. The Sage raw
row differs from this run's derived hyperscore arm by 14 (A) and 102 (B) — 29,524/31,121 against
29,538/31,019 — and the source of that difference is not established. The Sage built-in LDA row
(58,766/59,646) is 3,936/3,890 above the 54,830/55,756 measured from this run's `spectrum_q`; that
gap is an operating-point difference, not an error in the local count, and neither value is silently
substituted for the other. The common-rescorer rows, the RT-feature row and the FDP range are
reported as the core team supplied them and are **not independently verified** in this revision.

## 8. The three discrepancies, and how each resolves

### 8.1 Sage's logged PSM figure includes decoys

Sage logs `discovered 55377 target peptide-spectrum matches at 1% FDR` (A) and `56312` (B). The
serialized output contains 54,830 and 55,756 target rows at `spectrum_q ≤ 0.01`. The gap is exactly
the decoy rows that fall inside the same q block: 547 (A) and 556 (B).

The mechanism is in `spectrum_q_value` (`crates/sage/src/ml/qvalue.rs`, tag `v0.15.0-beta.2`): the
returned counter is incremented for every feature whose cumulative-minimum q is ≤ 0.01, with no
test of `label == 1`.

```rust
for score in scores.iter_mut().rev() {
    q_min = q_min.min(score.spectrum_q);
    score.spectrum_q = q_min;
    if q_min <= 0.01 { passing += 1; }   // no label test
}
passing
```

`runner.rs` logs that return value verbatim as "target peptide-spectrum matches". The arithmetic
closes to the unit on both runs (Table 5), so this is a reconciliation rather than a coincidence.

The peptide-level counter in the same crate (`fdr.rs`, `Competition::assign_q_value`) does test
`!score.decoy`, which is why the 36,875 / 37,269 peptide figure is target-only; only the
spectrum-level counter lacks the test.

**Consequence.** The logged figure is a counter over the target+decoy block. It is named here
**Sage logged PSM counter (includes decoys)** and is never used as a target count. The target
count — **Sage target PSMs from serialized TSV (label == 1, `spectrum_q ≤ 0.01`)** — is
54,830 / 55,756; the **Sage pure-target PSMs** figure, which also excludes entrapment-mapped
PSMs, is 54,654 / 55,614.

### 8.2 ProSE target identifications without surviving protein references

ProSE logs `45723 target / 0 decoy PSMs`. Of those 45,723, **862 (A) / 856 (B)** reference no
surviving protein: their proteins failed picked-protein FDR or were decoys, and
`removeDanglingProteinReferences` cleared the refs. They retain `target_decoy = "target"` and
q ≤ 0.01 (max 0.009995 (A) / 0.009968 (B), median 0.005033 / 0.004531, per
`audit/counts2.csv`), so they are genuine
target-classified peptide identifications — but no protein in the output supports them.

The first version of this comparison counted them as protein-supported targets. They are now
reported separately as **target PSMs without surviving protein references**. They are not
discarded: the peptide evidence exists. They are not counted as pure target either: the output does
not attribute them to a protein. On the protein side they are already absent, which is why
ProSE's 5,709 / 5,755 protein hits do not shrink.

The same correction applies at peptide level: 857 (A) / 847 (B) distinct sequences. Section 8.5
shows why this same finalization step also invalidated the entrapment counts in the first version of
Table 1.

### 8.3 ProSE's logged unique-peptide figure is a union over classes

ProSE logs 31,991 (A) / 32,465 (B) unique peptides. That is the size of the union of *all*
post-FDR classes, not the pure-target set:

| Run | Pure target | No protein ref | Shared entrapment | Entrapment only | Target+decoy | Sum |
|---|---:|---:|---:|---:|---:|---:|
| A | 31,094 | 857 | 17 | 19 | 4 | 31,991 |
| B | 31,586 | 847 | 14 | 17 | 1 | 32,465 |

Both sums are exact, matching source: `updateFinalStats` accumulates every top hit without a class
filter. The engine summary is therefore internally consistent; it simply answers a different
question from "how many pure-target peptides were identified".

### 8.4 A fourth difference, in structure rather than arithmetic

Sage runs a separate peptide-level FDR stage (`peptide_q`) before protein inference. Its reported
36,875 / 37,269 peptides come from that stage, which is not a subset of the PSM-level set: it admits
3,200 (A) / 3,412 (B) rows that fail `spectrum_q ≤ 0.01` and excludes 1,318 / 1,199 that pass it
(measured by `audit/cross_threshold.py`, which is where those four numbers are reproduced).
ProSE has no peptide-level stage; its peptides inherit the PSM q-value. The two peptide totals are
therefore produced by different procedures even though both are "unique peptides at 1% FDR".

### 8.5 Protein-FDR finalization biases the ProSE entrapment count

`FDR:protein 0.01` makes ProSE remove protein references for PSMs whose proteins fail protein FDR
(`removeDanglingProteinReferences`, Section 8.2). Entrapment hits are concentrated in exactly those
rows — an entrapment peptide's proteins are often supported by too few peptides to survive picked-
protein FDR — so an entrapment count built from surviving `protein_refs` is biased downward. The
first version of Table 1 made that mistake: it reported 19 (A) / 18 (B) entrapment-only PSMs.

The correction is an independent peptide-to-FASTA mapping that ignores the serialized references
entirely. `verify_entrapment.py` digests the same `entrapment_hye_soce.fasta` with this run's rules
(trypsin, cleavage after K/R and not before P, 0–2 missed cleavages, length 7–50), maps every
identified peptide sequence back to the proteins containing it, and classifies a PSM as
entrapment-only when **every** containing protein carries the `ENTRAPMENT_` prefix. Modifications are
mass shifts, so the mapping uses the bare sequence.

| ProSE | A | B |
|---|---:|---:|
| Entrapment-only PSMs, surviving refs (old Table 1 basis) | 19 | 18 |
| **Entrapment-only PSMs, independent peptide map** | **110** | **116** |
| — of which PSMs with no surviving protein reference | 91 | 98 |
| PSMs with no surviving protein reference (total) | 862 | 856 |
| — of which map to an entrapment protein (only or shared) | 92 | 101 |
| Entrapment-only distinct peptide sequences, peptide map | 109 | 115 |
| Target-only-class PSMs (peptide maps only to non-entrapment proteins) | 45,580 | 47,103 |
| Shared-class PSMs (peptide maps to entrapment and non-entrapment proteins) | 33 | 33 |
| — of which carry a surviving entrapment `protein_ref` (Table 1 basis) | 31 | 25 |
| — of which carry no surviving `protein_ref` | 1 | 3 |
| — of which carry only non-entrapment references | 1 | 5 |
| PSMs whose peptide maps to no FASTA entry | 0 | 0 |

Two checks make the mapping auditable rather than asserted: every PSM is classified exactly once
(0 unmapped sequences in both conditions), and the no-reference split sums to 862/856. The old
19/18 and the new 110/116 are therefore the same class measured two ways; the difference is the 91/98
unreferenced entrapment PSMs that the reference-based count could not see.

**The core team's 123/129 is not reproduced here.** The same investigation reports 123 (A) / 129 (B)
with protein references retained, a shortfall of exactly 13 in both conditions against the
110/116 above. The two numbers are **not interchangeable measurements of one quantity**:

* **110/116** is this report's count. Every identified sequence is digested from the FASTA and
  assigned to the proteins that contain it, without reading the serialized protein references. A
  PSM counts when all of those proteins are entrapment entries.
* **123/129** is the core team's count, built from retained protein assignments, that is, from the
  protein references ProSE kept after its own protein-FDR step, on a procedure this report does
  not have access to.

Because the procedures differ, their difference does not by itself establish a biological or an
algorithmic effect, and no such effect is claimed. The following tests only bound where it can
and cannot come from:

* Every identified sequence maps to at least one FASTA entry (0 unmapped in both conditions), so no
  entrapment peptide is missing for want of a digestion or residue rule.
* Because every sequence already maps, a more permissive mapping rule can only add non-entrapment
  proteins to a peptide's protein set. That can turn an entrapment-only PSM into a shared one; it
  cannot turn a shared or non-entrapment PSM into entrapment-only.
* The restrictive variants tried also reduce the count rather than raise it: 3–4 missed cleavages and
  cleavage before P leave it unchanged, a fully tryptic rule lowers it, I/L equivalence lowers it,
  and no non-standard residue occurs in any entrapment sequence.
* The 33 shared-class PSMs per condition map to both entrapment and non-entrapment proteins. Of
  these, 31 (A) / 25 (B) already carry a surviving entrapment `protein_ref` — they are exactly
  Table 1's target-shared-entrapment counts — and are kept out of the entrapment-only class only
  because they also reference a non-entrapment protein. Dropping that non-entrapment reference for
  13 of them would move 13 PSMs per condition into the entrapment-only class, so a different
  protein-level assignment is a plausible route to 13 more per condition — a hypothesis, not a
  reconciliation.

A peptide residue-mapping rule therefore cannot explain the shortfall: the mapping is exhaustive
on the identified peptides, and a looser rule could only move PSMs out of the entrapment-only
class. Protein assignment is a plausible explanation but it is **unconfirmed**, because the frozen
output no longer contains the assignment that would decide it. Nothing here establishes that
protein assignment is the cause.

The exact evidence needed to settle it is the retained-reference assignment for the 33
shared-class PSMs per condition: for each of those PSMs, the `protein_refs` ProSE held before
protein-FDR finalization and the picked-protein set it survived, or the equivalent from a
`FDR:protein 0` rerun. Those PSMs are the only candidates, because each one maps to entrapment and
non-entrapment proteins and is excluded from 110/116 only while its non-entrapment reference
survives; 31 (A) / 25 (B) of them still carry a surviving entrapment reference, and 13 per
condition would have to lose their non-entrapment reference to reach 123/129. That assignment is
not in the frozen outputs and is not bundled, so the 13-per-condition route remains a hypothesis.
**110/116 is what the frozen outputs support and is what this report uses.** 123/129 is not
claimed to be false: it cannot be adjudicated from the finalized output. Either the core team's
intermediate assignment or a rerun retaining protein inference and references would replace
110/116 only with evidence.

## 9. What the numbers do and do not show

### 9.0 The comparison this report previously made, and why it is withdrawn

The first version compared ProSE as run — no Percolator and no other post-scoring — with stock Sage,
which unconditionally applies its built-in 20-feature LDA before assigning q-values. It then read the
resulting ~20% gap (45,723 vs 54,830; 47,252 vs 55,756) as "Sage recovers more target
identifications". That inference was not supported. The two arms differ in post-scoring, so the gap
measures the LDA step at least as much as the search. It is withdrawn, and nothing below depends on
it.

### 9.1 Raw scores on both sides: ProSE yields more

With neither engine's post-scoring applied, at the common nominal 1% PSM FDR:

| Condition | ProSE raw | Sage raw hyperscore | Difference |
|---|---:|---:|---:|
| A | 45,723 | 29,538 | ProSE +54.8% |
| B | 47,252 | 31,019 | ProSE +52.3% |

The ProSE arm is its own ln(hyperscore) ranking. The Sage arm is the frozen Sage table re-ranked on
Sage's pre-LDA hyperscore with Sage's q-value procedure; it is derived, not a Sage run with
post-scoring disabled (Section 7). On this basis the ordering reverses: the difference in the old
headline came from giving Sage a rescoring stage ProSE did not have. The core team's independent
extraction of the same raw hyperscore counts is 29,524/31,121, within 14/102 of these values
(Table 6), so the direction does not depend on the re-ranking implementation.

### 9.2 The same rescorer on both engines: the engines are close

**Observed result.** Table 6 applies one Percolator-style linear SVM, with 3-fold cross-validation
by spectrum, to both engines' `.pin` outputs. On that common basis ProSE is 56,103/57,482 and Sage
is 55,716/57,240: ProSE is ahead by 387 (+0.7%) in A and 242 (+0.4%) in B. Those are small
differences between two observed yields.

**Experimental limitation.** The run has one injection per condition and no repeats (Section 10,
item 5), so it gives no measure of run-to-run spread, and these two differences cannot be
separated from that unmeasured variation. The entrapment FDP of 0.9–1.2% in Table 6 does not
supply the missing measure: it is each row's own estimated false-discovery level, not the
uncertainty of a difference between rows, and it is not a confidence interval for +0.7%/+0.4%.
The defensible statement is the observed difference plus the absence of a repeat-based
uncertainty, not a claim that the difference falls inside a known range. Adding RT features to Sage gives 57,532/58,593; the ProSE
common-rescorer arm had no retention-time features, so that row has no ProSE counterpart and is not
an engine-versus-engine comparison. Sage's built-in LDA gives 58,766/59,646. Those two arms differ
from the common rescorer in their feature set and implementation, not in the search engine.

Three arms must therefore be kept distinct, and are:

* **Common rescoring** — the same external linear SVM applied to both engines' outputs.
* **Sage + RT features** — that same rescorer with retention time added; still not Sage's pipeline.
* **Sage built-in LDA** — Sage's own 20-feature discriminant, applied unconditionally inside the
  binary. It is *not* the same model as the common rescorer, even though both are linear
discriminants over PSMs, and the 58,766/59,646 row must not be read as "what the common rescorer
does to Sage".

### 9.3 What survives, and what does not

Three descriptive observations survive:

1. On raw search score, ProSE yields more target PSMs than Sage in both conditions (9.1).
2. With the same external rescorer applied to both, the two engines are within about 1% of each
   other and the ordering is not stable across the feature sets tried (9.2).
3. ProSE reports more non-entrapment protein identifications than Sage in both conditions, under
   the different protein definitions of Section 6.

The following claims do **not** survive and are removed: that Sage intrinsically recovers more
target identifications than ProSE; that the ~20% yield gap measures search-engine performance; and
that the two engines attribute materially different amounts of evidence to the entrapment proteins.
The last is not assessable from this run and no numerical cross-engine contrast is made: the
corrected ProSE count comes from an independent peptide-to-FASTA mapping, whereas the Sage count
comes from serialized protein references and accession class, and the same mapping was not applied
to Sage. The two figures are produced by different procedures and are not comparable as an
engine-versus-engine result; 8.5 treats only the ProSE count and its own discrepancy with the core
team's number.

Figure 1 now plots the raw pair (9.1) in one group and Sage's post-scored pipeline in a separate
group; the two groups are not read across. Table 6 adds the common-rescorer arms from the core team's
investigation. The core team also reports a spectrum-level analysis of the same two runs. It is
reproduced here as supplied, with approximate notation, and is **not independently recomputed** in
this revision: approximately 15,000 (A) / 14,500 (B) spectra are accepted by Sage but not by ProSE;
for approximately 11,000 / 10,600 of those, ProSE's top hit is the same peptide just above the 1%
cut, with a median q of approximately 3.3%; and approximately 800 spectra per run have no ProSE PSM
at all. The last group is materially different from the same-peptide group: those spectra do have a
ProSE candidate at a slightly weaker score, whereas the ~800 have no ProSE identification to compare.
According to that analysis, spectrum filtering, charge handling and the proline rule do not explain
the difference.

As a share of all MS2 spectra, the raw ProSE counts are 41.8% / 42.5% and the raw Sage counts are
27.0% / 27.9%; Sage's post-scored pipeline reaches 50.1% / 50.2%. At the same threshold the peptide
sets are 31,991 / 32,465 (ProSE) against 38,181 / 38,455 (Sage at `spectrum_q`), but the Sage peptide
total includes its separate peptide-level stage (8.4), so those two peptide totals are not a
like-for-like pair either.

What the corrected comparison does **not** show is a general ranking of the engines or of their
rescoring pipelines. There is one injection per condition, two of the shared conditions did not
carry over exactly (Section 4.1 — the proline-rule difference affects approximately 1.0% of Sage's
PSMs under the C-terminal pre-proline cleavage definition used for this estimate), and scoring,
candidate caps, peak selection, decoy generation, peptide-level FDR and protein inference differ by
design. The two 1% cuts are not equally strict: *nominal* is exact in both directions, same target,
not same stringency. With no ground truth for the endogenous peptides, these are yields, not
correctness.

Two comparisons are explicitly *not* made:

* **ProSE protein hits vs Sage protein groups.** ProSE serializes no grouping (0 `ProteinGroup`
  elements) and counts any supporting peptide; Sage counts proteotypic-only support and then groups.
  5,709 / 5,755 and 5,380 / 5,336 are different quantities.
* **Peptide identities across engines.** The sequences use different modification syntaxes and
  different N-terminal conventions, and no cross-engine identity mapping was computed, so overlap,
  unique-to-either and per-sequence recovery are not reported. Counts at a common threshold are
  compared above; the sets behind them are not.

Entrapment counts are in the tens to low hundreds of PSMs (110/116 for ProSE after correction). They
are not precise false-discovery estimates: with one injection per condition and a single decoy
generation scheme per engine, they support only the statement that entrapment evidence was detected
and how much of it ProSE reported.

## 10. Limitations

1. **Sage source-to-binary correspondence is inferred.** The binary ships without source; the tag
   was chosen from the version string. The numeric reconciliation makes a mismatch unlikely, but it
   is not cryptographic.
2. **Sage telemetry suppression is unconfirmed by the binary.** The flag was passed and is
   documented in `--help`; 0.15.0-beta.2 prints no acknowledgement.
3. **ProSE decoy evidence is unrecoverable.** Finalization deletes decoys and dangling references,
   so decoy-level classes are *not observable*, not zero.
4. **The 862 / 856 unreferenced ProSE PSMs cannot be re-attributed to a protein** without rerunning
   the search with protein inference retained, which was out of scope. Section 8.5 maps their
   peptides to the FASTA independently, which assigns 92/101 of them to entrapment proteins but does
   not recover ProSE's own protein-FDR decision.
5. **One injection per condition, no repeats.** The experiment establishes observed results, not
   run-to-run reproducibility.
6. **Entrapment denominators are small**, so entrapment ratios are coarse.
7. **Residual parameter differences remain** in peak handling, candidate generation and scoring,
   by construction. Two settings the two configurations were meant to share also did not carry over:
   Sage's fragment m/z window was ignored, and its digest lacked the proline rule. Section 4.1
   quantifies both where the frozen evidence allows and marks what it cannot.
8. **The common-rescorer values are core-team evidence, not this run's.** Table 6's `.pin` inputs
   and rescorer outputs are not in the frozen run, so they cannot be regenerated here and are
   documented as missing in `bundle/README.md`. The Sage raw
   row differs from this run's derived arm by 14/102, and the Sage built-in LDA row differs from the
   measured `spectrum_q` count by 3,936/3,890; both differences are unresolved.
9. **The corrected ProSE entrapment count is 110/116; the core team's 123/129 is not reproduced
   here and is not claimed to be false.** The two counts come from different procedures (8.5), and
   the 13-per-condition gap is not explained by the mapping rules tested there. Settling it needs
   the core team's retained-reference assignment or a rerun with protein inference retained.
10. **The engine binaries are not redistributed.** `binaries.sha256` pins their digests, but a
   reviewer without the same builds cannot pass the binary check; the bundle therefore skips it
   by default.

None of these invalidate the corrected comparison; each bounds what it can be used to claim.

## 11. Reproducing this report without rerunning any search

Everything in this report is derived from the frozen outputs: the tables and this document by
`emit_tables.py` and `build_report.py`, Figure 1 by `plot_psm_yield.py`. The outputs themselves
remain unchanged. The full outputs stay in the run root used for the experiment, which is not part
of this repository. A deterministic gzipped projection of the files these scripts read — 25 files,
about 23 MiB — is checked in under `bundle/`, with `MANIFEST.json`, `SHA256SUMS`, `make_bundle.py`
and a `README.md` that lists the contents, who needs them and how to consume them, so a reviewer
can rebuild every table and this document without the audit machine:

```bash
bash reproduce.sh --bundle                       # verify the checked-in bundle
bash reproduce.sh /path/to/prose-sage-pxd028735  # defaults to ~/prose-sage-pxd028735
```

`reproduce.sh` runs the checks below in four steps and exits non-zero on any mismatch:

1. `sha256sum -c` over the frozen inputs, with no writes: 11 entries relative to the run root in
   run-root mode (four result files, two Sage JSON sidecars, the FASTA, both mzML files, both Sage
   configs), or `bundle/SHA256SUMS` in bundle mode.
2. Checks the engine executables. It hashes the ProSE and Sage binaries you configure
   (`--prose-bin`, `--sage-bin`, `$PROSE_BIN`, `$SAGE_BIN`, or the audit-machine defaults),
   compares each digest with `binaries.sha256`, records the path and the reported version, and
   fails with an actionable message when a path is missing, is not executable, or is a different
   build. The binaries are not redistributed, so `--bundle` skips this check only when neither a
   binary flag nor the matching environment variable is set; `--skip-binaries` always opts out.
3. Re-runs `emit_tables.py`, which recomputes every table and every class count from the raw idXML
   and TSV, asserts the 18 log-to-output identities, and diffs the regenerated tables against the
   ones printed in Section 7.
4. Rebuilds this document from `EXPERIMENT_REPORT.template.md` plus the regenerated tables and diffs
   it against the file on disk, then re-runs `verify_entrapment.py`, which maps every ProSE peptide to the FASTA independently of the
   serialized protein references and asserts the corrected entrapment-only counts (110/116).

Table 6 stays outside this loop: its `.pin` inputs and rescorer outputs are not in the run or the
bundle (Section 10, item 8), so those rows are checked against `bundle/README.md`, not rebuilt.

Figure 1 is not regenerated by reproduce.sh; `plot_psm_yield.py --verify --data-root <run root>`
re-derives its six values from the same frozen outputs.

To regenerate the report after an intentional change, rebuild the table block and then the report:

```bash
python3 emit_tables.py /path/to/prose-sage-pxd028735 tables.md
python3 build_report.py EXPERIMENT_REPORT.template.md tables.md EXPERIMENT_REPORT.md
```

Rerunning the searches themselves is neither required nor supported by this document; the run
scripts and the guard are archived in the run root under `scripts/` and `audit/` for provenance
only.

## 12. Artifacts and hashes

The experimental artifacts — results, logs, data, configurations and run scripts — live outside
the git worktree, which neither the experiment nor the audit modified: HEAD
`86ea502f1035990dc4f6eaa50abbafe89bdb6c39` at audit time and again on re-verification
(2026-11-28), six status entries that are CRLF-only, zero substantive changes. This report and
its generation scripts are the only additions to the repository; they read the frozen outputs
and never produce them. The raw outputs and the mzML inputs are not part of this repository.

Raw results (SHA-256):

```
1ce35721a4dedc9878a76f0c753cc4ee5bf0ec0c6248d0948581ef348415c30b  results/prose_A/ProSE_A.idXML
19f64705513e3d4cf904346c4e1f46018267a08d0d654f3e387a397ef600cb7f  results/prose_B/ProSE_B.idXML
bf72afde43d0f495539bfc1dcefe8cf1281f824639889b3e6bf9d5447c034c1a  results/sage_A/results.sage.tsv
1d9630969c788c9e2a093c20017f3280949357bf16434cb97a10ad1e9c3ae41f  results/sage_B/results.sage.tsv
f144a889c8e100d166447e3373a91723ce3a2777a62156d975c368ff6ca74424  results/sage_A/results.json
8b3f8bfde3b21b4df0249ed8f19e698d67159b8e2f6d91243f80036c021389fd  results/sage_B/results.json
```

Paths other than "this directory" are relative to the run root (`$HOME/prose-sage-pxd028735` on
the audit machine); they are provenance, not repository content. These hashes are of the original
files. `bundle/` carries deterministic gzipped projections of the four result files and of the
inputs the scripts read; `bundle/SHA256SUMS` pins the projections and `bundle/README.md` records
the projection rules.

| Location | Contents |
|---|---|
| this directory | this report, its template, `emit_tables.py`, `build_report.py`, `plot_psm_yield.py`, `verify_entrapment.py`, `reproduce.sh`, `hashes.sha256`, `binaries.sha256`, `tables.md` (the generated Tables 1–5 block), `figures/` (Figure 1 in PNG only; `plot_psm_yield.py --formats png,pdf,svg` writes the other formats) |
| `bundle/` | reviewer bundle: gzipped, deterministic projection of the frozen inputs and outputs the scripts read, with `MANIFEST.json`, `SHA256SUMS`, `make_bundle.py` and `README.md`. The engine binaries are not redistributed; `binaries.sha256` holds their digests, and `bundle/README.md` documents the missing Table 6 inputs |
| `audit/REPORT.md` | the independent read-only audit, with per-claim evidence tags |
| `audit/counts2.csv` | authoritative per-class counts, one row per metric |
| `audit/counts.csv` | first audit pass, superseded classification, retained for provenance |
| `audit/freeze_manifest.txt` | 13 expected-vs-actual hashes, file sizes, mtimes, worktree state |
| `audit/COMMANDS.md` | exact audit commands |
| `logs/` | per-run command line, stdout, stderr, exit code, `/usr/bin/time -v` |
| `results/` | the six raw outputs listed above |
| `scripts/` | run scripts, parameter set, preflight guard |

## Acknowledgements and Project Contributions

All research decisions, experimental design, analysis, documentation, repository changes, and
commits were carried out by the project author. Codebuff and ChatGPT provided AI-assisted support
during the development, auditing, analysis, documentation, and reproducibility review of this
work. The project author retained responsibility for reviewing and approving the work and its
final results.
