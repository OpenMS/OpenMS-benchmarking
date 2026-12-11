#!/usr/bin/env python3
"""Independent peptide-to-FASTA mapping for ProSE entrapment PSMs.

ProSE is run with ``FDR:protein 0.01``, and its protein-FDR finalization calls
``removeDanglingProteinReferences``: a PSM whose proteins fail picked-protein
FDR keeps its ``target_decoy = target`` annotation but loses every
``protein_refs`` entry. Entrapment hits are concentrated in those rows, so any
entrapment count built from surviving references is biased downward.

This script therefore ignores the serialized references entirely and maps each
identified peptide back to the supplied FASTA by digestion:

* trypsin, cleaving after K/R and (per this run's ProSE configuration) not
  before P,
* 0-2 missed cleavages,
* peptide length 7-50, matching the search parameters,
* sequence only (modifications are mass shifts and do not change the residues).

A PSM is ``entrapment_only`` when every protein containing its peptide has an
``ENTRAPMENT_`` accession, ``shared`` when it occurs in both an entrapment and a
non-entrapment protein, and ``target_only`` when every containing protein is
non-entrapment. ``unmapped`` means the peptide is in no digested FASTA entry
(modification syntax, a missed cleavage, or a sequence outside the digest
rules) and is reported rather than silently folded into a class.

Usage: verify_entrapment.py <run root>
Exit status: 0 when both conditions were parsed and every reported count is
internally consistent; 1 otherwise.
"""
import collections
import gzip
import os
import sys
import xml.etree.ElementTree as ET

ENTRAPMENT_PREFIX = "ENTRAPMENT_"
MIN_LEN, MAX_LEN, MAX_MC = 7, 50, 2

# Entrapment-only PSMs the mapped classes must reproduce for the frozen run
# (report Section 8.5). A different run root will legitimately differ, and this
# check then fails rather than silently re-basing the report on new data.
EXPECTED = {"A": 110, "B": 116}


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


def read_fasta(path):
    """Return {accession: sequence} for every entry."""
    proteins = {}
    acc, chunks = None, []
    with open_input(path) as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if line.startswith(">"):
                if acc is not None:
                    proteins[acc] = "".join(chunks)
                header = line[1:].split()[0]
                acc = header
                chunks = []
            elif acc is not None:
                chunks.append(line.strip())
    if acc is not None:
        proteins[acc] = "".join(chunks)
    return proteins


def tryptic_peptides(seq):
    """Yield peptides under trypsin (after K/R, not before P), <= MAX_MC misses."""
    sites = []
    for i, aa in enumerate(seq[:-1]):
        if aa in "KR" and seq[i + 1] != "P":
            sites.append(i)
    starts = [0] + [s + 1 for s in sites]
    ends = [s + 1 for s in sites] + [len(seq)]
    n = len(starts)
    for i in range(n):
        for mc in range(MAX_MC + 1):
            j = i + mc
            if j >= n:
                break
            pep = seq[starts[i]:ends[j]]
            if MIN_LEN <= len(pep) <= MAX_LEN:
                yield pep


def build_peptide_map(proteins):
    """bare sequence -> set of classes it occurs in ('E' entrapment, 'N' other)."""
    mapping = collections.defaultdict(set)
    for acc, seq in proteins.items():
        cls = "E" if acc.startswith(ENTRAPMENT_PREFIX) else "N"
        for pep in tryptic_peptides(seq):
            mapping[pep].add(cls)
    return mapping


def strip_mods(sequence):
    """Drop modification tokens: 'M(Oxidation)' -> 'M', '(Acetyl)X' -> 'X'."""
    out, depth = [], 0
    for ch in sequence:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and ch.isalpha():
            out.append(ch.upper())
    return "".join(out)


def prose_rows(path):
    """Yield (bare_sequence, has_protein_refs) for every PSM in the idXML."""
    root = ET.parse(open_input(path, "rb")).getroot()
    for pid in root.iter("PeptideIdentification"):
        for hit in pid.findall("PeptideHit"):
            seq = strip_mods(hit.get("sequence") or "")
            refs = (hit.get("protein_refs") or "").strip()
            yield seq, bool(refs)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_entrapment.py <run root>")
    root_dir = sys.argv[1]
    fasta = input_path(root_dir, "data", "entrapment_hye_soce.fasta")
    proteins = read_fasta(fasta)
    n_ent = sum(1 for a in proteins if a.startswith(ENTRAPMENT_PREFIX))
    print("FASTA: %d entries, %d entrapment-prefixed" % (len(proteins), n_ent))
    mapping = build_peptide_map(proteins)
    print("digest: %d distinct peptide sequences" % len(mapping))

    ok = True
    for cond in ("A", "B"):
        path = input_path(root_dir, "results", "prose_%s" % cond,
                          "ProSE_%s.idXML" % cond)
        totals = collections.Counter()
        by_map = collections.Counter()
        noref_by_map = collections.Counter()
        withref_only = 0
        examples = collections.defaultdict(list)
        for seq, has_ref in prose_rows(path):
            totals["psms"] += 1
            classes = mapping.get(seq)
            if not classes:
                cls = "unmapped"
            elif classes == {"E"}:
                cls = "entrapment_only"
            elif classes == {"N"}:
                cls = "target_only"
            else:
                cls = "shared"
            by_map[cls] += 1
            if has_ref:
                withref_only += 1
            else:
                noref_by_map[cls] += 1
            if len(examples[cls]) < 3:
                examples[cls].append(seq)

        print("\ncondition %s: %d PSMs (%d with a surviving protein reference)"
              % (cond, totals["psms"], withref_only))
        print("  independent mapping:")
        for cls in ("entrapment_only", "shared", "target_only", "unmapped"):
            print("    %-16s %7d   (of which no protein ref: %d)"
                  % (cls, by_map[cls], noref_by_map[cls]))
        print("  entrapment_only by mapping: %d" % by_map["entrapment_only"])
        if by_map["entrapment_only"] != EXPECTED[cond]:
            print("  MISMATCH: report expects %d entrapment-only PSMs"
                  % EXPECTED[cond])
            ok = False

        # Internal consistency: every PSM is classified exactly once, and the
        # no-reference rows are all present in the totals.
        if sum(by_map.values()) != totals["psms"]:
            print("  INCONSISTENT: mapped classes do not sum to the PSM total")
            ok = False
        if sum(noref_by_map.values()) != totals["psms"] - withref_only:
            print("  INCONSISTENT: no-reference split does not sum")
            ok = False
        if by_map["unmapped"]:
            print("  unmapped examples: %s" % ", ".join(examples["unmapped"]))

    print("\n%s" % ("CONSISTENT" if ok else "INCONSISTENT"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
