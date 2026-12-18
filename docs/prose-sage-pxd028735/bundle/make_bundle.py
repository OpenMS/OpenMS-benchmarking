#!/usr/bin/env python3
"""Build the reviewer-accessible bundle for the ProSE-vs-Sage PXD028735 report.

The bundle is a compact, deterministic projection of the frozen run root: it
keeps every field and log line that emit_tables.py, plot_psm_yield.py,
verify_entrapment.py and reproduce.sh read, and nothing else. The full run root
is ~340 MB; the bundle is ~26 MB because the two idXML files and two Sage tables
are reduced to the elements/columns the scripts consume, and every file is
gzipped with a fixed mtime.

What is dropped, exactly:

* idXML: PeptideIdentification/PeptideHit attributes and the SearchParameters,
  ProteinHit sequence/score, per-hit scores other than the q-value in
  PeptideHit@score, and every element the scripts do not read. Kept per hit:
  sequence, score (the q-value), protein_refs, target_decoy UserParam.
* Sage TSV: only the columns in SAGE_COLUMNS are kept.
* FASTA: kept in full, because verify_entrapment.py digests it.

The source file SHA-256 of every bundled file is recorded in MANIFEST.json, so
the projection can be related back to the frozen outputs documented in
hashes.sha256. Every entry in hashes.sha256 is verified before any output is
written, including the mzML inputs and Sage configs that are checked but not
projected.

Usage:
    make_bundle.py <run root> [<bundle dir>]

Rerunning it on the same run root, or on identical inputs in another directory,
produces byte-identical files. The manifest records no absolute run-root path.
"""
import collections
import gzip
import hashlib
import io
import json
import os
import sys
import xml.etree.ElementTree as ET

SAGE_COLUMNS = ["label", "peptide", "proteins", "protein_groups", "hyperscore",
                "sage_discriminant_score", "spectrum_q", "peptide_q", "protein_q",
                "protein_group_q"]

LOG_FILES = ["prose_A.stdout.log", "prose_A.stderr.log", "prose_A.time.txt",
             "prose_A.command.txt", "prose_A.exit.txt",
             "prose_B.stdout.log", "prose_B.stderr.log", "prose_B.time.txt",
             "prose_B.command.txt", "prose_B.exit.txt",
             "sage_A.stderr.log", "sage_A.time.txt",
             "sage_A.command.txt", "sage_A.exit.txt",
             "sage_B.stderr.log", "sage_B.time.txt",
             "sage_B.command.txt", "sage_B.exit.txt"]


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def gz(data):
    """Deterministic gzip: fixed mtime, no stored filename."""
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as fh:
        fh.write(data)
    return buf.getvalue()


def trim_idxml(path):
    """Keep only the elements emit_tables.py and verify_entrapment.py read."""
    root = ET.parse(path).getroot()
    out = ET.Element("IdXML", {"version": root.get("version") or "1.5"})
    for pr in root.iter("ProteinIdentification"):
        npr = ET.SubElement(out, "ProteinIdentification")
        for ph in pr.findall("ProteinHit"):
            ET.SubElement(npr, "ProteinHit",
                          {"id": ph.get("id") or "", "accession": ph.get("accession") or ""})
    for pid in root.iter("PeptideIdentification"):
        npid = ET.SubElement(out, "PeptideIdentification")
        if pid.get("spectrum_reference"):
            npid.set("spectrum_reference", pid.get("spectrum_reference"))
        for hit in pid.findall("PeptideHit")[:1]:
            nh = ET.SubElement(npid, "PeptideHit", {
                "sequence": hit.get("sequence") or "",
                "score": hit.get("score") or "",
                "protein_refs": hit.get("protein_refs") or "",
            })
            up = hit.find('UserParam[@name="target_decoy"]')
            if up is not None:
                ET.SubElement(nh, "UserParam",
                              {"type": up.get("type") or "string",
                               "name": "target_decoy", "value": up.get("value") or ""})
    return ET.tostring(out, encoding="utf-8", xml_declaration=True)


def trim_tsv(path):
    out = ["\t".join(SAGE_COLUMNS)]
    with open(path) as fh:
        header = fh.readline().rstrip("\n").split("\t")
        idx = [header.index(c) for c in SAGE_COLUMNS]
        for line in fh:
            f = line.rstrip("\n").split("\t")
            out.append("\t".join(f[i] for i in idx))
    return ("\n".join(out) + "\n").encode("utf-8")


def read_hashes(path):
    expected = collections.OrderedDict()
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            digest, name = line.split(None, 1)
            expected[name.strip()] = digest
    return expected


def main():
    if len(sys.argv) not in (2, 3):
        raise SystemExit("usage: make_bundle.py <run root> [<bundle dir>]")
    root = os.path.abspath(sys.argv[1])
    here = os.path.dirname(os.path.abspath(__file__))
    outdir = os.path.abspath(sys.argv[2]) if len(sys.argv) == 3 else here

    expected = read_hashes(os.path.join(here, "..", "hashes.sha256"))
    if not expected:
        raise SystemExit("hashes.sha256 is empty or missing")

    # Verify every pinned input before writing any output, including files that
    # are only hash-inventoried and never projected (mzML inputs, Sage configs).
    verified = {}
    for name, want in expected.items():
        path = os.path.join(root, name)
        if not os.path.isfile(path):
            raise SystemExit("missing frozen input: %s" % path)
        digest = sha256_file(path)
        if digest != want:
            raise SystemExit("hash mismatch for %s: %s != documented %s"
                             % (name, digest, want))
        verified[name] = (path, digest)

    entries = []

    def emit(rel, data, source, source_sha, transform):
        target = os.path.join(outdir, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as fh:
            fh.write(data)
        entries.append({
            "bundle_path": rel,
            "bytes": len(data),
            "sha256": sha256_bytes(data),
            "source_path_in_run_root": source,
            "source_sha256": source_sha,
            "transformation": transform,
        })

    def source(name):
        if name in verified:
            return verified[name]
        path = os.path.join(root, name)
        if not os.path.isfile(path):
            raise SystemExit("missing frozen input: %s" % path)
        return path, sha256_file(path)

    # --- results: trimmed, deterministic gzip -------------------------------------------
    for cond in ("A", "B"):
        name = "results/prose_%s/ProSE_%s.idXML" % (cond, cond)
        path, digest = source(name)
        emit("results/prose_%s/ProSE_%s.idXML.gz" % (cond, cond),
             gz(trim_idxml(path)), name, digest,
             "idXML reduced to ProteinHit(id, accession) and one PeptideHit per "
             "PeptideIdentification with sequence, score (q-value), protein_refs and "
             "the target_decoy UserParam; gzip -9, mtime=0")

        name = "results/sage_%s/results.sage.tsv" % cond
        path, digest = source(name)
        emit("results/sage_%s/results.sage.tsv.gz" % cond,
             gz(trim_tsv(path)), name, digest,
             "TSV reduced to the columns %s; gzip -9, mtime=0" % ", ".join(SAGE_COLUMNS))

        name = "results/sage_%s/results.json" % cond
        path, digest = source(name)
        with open(path, "rb") as fh:
            raw = fh.read()
        emit("results/sage_%s/results.json" % cond, raw, name, digest, "verbatim")

    # --- FASTA: kept whole, gzipped -----------------------------------------------------
    name = "data/entrapment_hye_soce.fasta"
    path, digest = source(name)
    with open(path, "rb") as fh:
        raw = fh.read()
    emit("data/entrapment_hye_soce.fasta.gz", gz(raw), name, digest,
         "verbatim content; gzip -9, mtime=0")

    # --- logs: verbatim, they are the log-to-output reconciliation inputs ---------------
    for name in LOG_FILES:
        path, digest = source("logs/" + name)
        with open(path, "rb") as fh:
            raw = fh.read()
        emit("logs/" + name, raw, "logs/" + name, digest, "verbatim")

    # --- checksums over every bundled file except the checksum list itself --------------
    lines = ["%s  %s" % (e["sha256"], e["bundle_path"]) for e in
             sorted(entries, key=lambda e: e["bundle_path"])]
    with open(os.path.join(outdir, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")

    manifest = {
        "description": "Reviewer bundle for docs/prose-sage-pxd028735/EXPERIMENT_REPORT.md. "
                       "A deterministic projection of the frozen PXD028735 run root; every "
                       "field and log line the verification scripts read is retained.",
        "generated_by": "make_bundle.py",
        "source_hashes": "hashes.sha256",
        "files": entries,
    }
    with open(os.path.join(outdir, "MANIFEST.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.write("\n")

    total = sum(e["bytes"] for e in entries)
    print("wrote %d files, %d bytes total (%.1f MiB) to %s"
          % (len(entries), total, total / 1048576.0, outdir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
