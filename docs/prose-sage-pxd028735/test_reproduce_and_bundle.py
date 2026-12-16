#!/usr/bin/env python3
"""Tests for reproduce.sh binary checks and bundle/make_bundle.py verification.

Uses small synthetic fixtures only; no frozen run root or engine binary is
needed. Run: python3 docs/prose-sage-pxd028735/test_reproduce_and_bundle.py
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MAKE_BUNDLE = os.path.join(HERE, "bundle", "make_bundle.py")
REPRODUCE = os.path.join(HERE, "reproduce.sh")

PINNED = [
    "results/prose_A/ProSE_A.idXML",
    "results/prose_B/ProSE_B.idXML",
    "results/sage_A/results.sage.tsv",
    "results/sage_B/results.sage.tsv",
    "results/sage_A/results.json",
    "results/sage_B/results.json",
    "data/entrapment_hye_soce.fasta",
    "data/LFQ_Orbitrap_DDA_Condition_A_Sample_Alpha_01.mzML",
    "data/LFQ_Orbitrap_DDA_Condition_B_Sample_Alpha_01.mzML",
    "cfg/sage_A.json",
    "cfg/sage_B.json",
]

LOG_FILES = [
    "prose_A.stdout.log", "prose_A.stderr.log", "prose_A.time.txt",
    "prose_A.command.txt", "prose_A.exit.txt",
    "prose_B.stdout.log", "prose_B.stderr.log", "prose_B.time.txt",
    "prose_B.command.txt", "prose_B.exit.txt",
    "sage_A.stderr.log", "sage_A.time.txt", "sage_A.command.txt",
    "sage_A.exit.txt",
    "sage_B.stderr.log", "sage_B.time.txt", "sage_B.command.txt",
    "sage_B.exit.txt",
]

IDXML = """<?xml version="1.0" encoding="UTF-8"?>
<IdXML version="1.5">
  <ProteinIdentification>
    <ProteinHit id="PH_0" accession="P1"/>
  </ProteinIdentification>
  <PeptideIdentification spectrum_reference="spectrum=1">
    <PeptideHit sequence="{seq}" score="0.001" protein_refs="PH_0">
      <UserParam type="string" name="target_decoy" value="target"/>
    </PeptideHit>
  </PeptideIdentification>
</IdXML>
"""

SAGE_TSV = (
    "label\tpeptide\tproteins\tprotein_groups\thyperscore\t"
    "sage_discriminant_score\tspectrum_q\tpeptide_q\tprotein_q\tprotein_group_q\n"
    "1\tPEPTIDEA\tP1\tP1\t10.0\t5.0\t0.001\t0.001\t0.001\t0.001\n"
)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_file(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def fixture_content(rel):
    if rel.endswith(".idXML"):
        seq = "PEPTIDEA" if "_A/" in rel else "PEPTIDEB"
        return IDXML.format(seq=seq).encode("utf-8")
    if rel.endswith("results.sage.tsv"):
        return SAGE_TSV.encode("utf-8")
    if rel.endswith("results.json"):
        return b"{}\n"
    if rel.endswith(".fasta"):
        return b">P1\nPEPTIDEAK\n"
    if rel.endswith(".mzML"):
        return ("dummy mzML %s\n" % rel).encode("utf-8")
    if rel.startswith("cfg/"):
        return ("{dummy %s}\n" % rel).encode("utf-8")
    if rel.startswith("logs/"):
        return ("log %s\n" % rel).encode("utf-8")
    raise AssertionError("no fixture content for %s" % rel)


def forward(path):
    return os.path.abspath(path).replace("\\", "/")


def build_fixture(tmp, root_name="run_alpha"):
    script_dir = os.path.join(tmp, "bundle_copy")
    os.makedirs(script_dir, exist_ok=True)
    script = os.path.join(script_dir, "make_bundle.py")
    shutil.copyfile(MAKE_BUNDLE, script)
    root = os.path.join(tmp, root_name)
    for rel in PINNED + ["logs/" + name for name in LOG_FILES]:
        write_file(os.path.join(root, rel), fixture_content(rel))
    hashes = []
    for rel in PINNED:
        hashes.append("%s  %s" % (sha256_file(os.path.join(root, rel)), rel))
    with open(os.path.join(tmp, "hashes.sha256"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(hashes) + "\n")
    return root, script


def run_make_bundle(script, root, outdir):
    return subprocess.run(
        [sys.executable, script, root, outdir],
        capture_output=True, text=True,
    )


class MakeBundleTests(unittest.TestCase):
    def test_every_missing_pinned_input_fails_before_writing(self):
        for rel in PINNED:
            with self.subTest(missing=rel), tempfile.TemporaryDirectory() as tmp:
                root, script = build_fixture(tmp)
                os.remove(os.path.join(root, rel))
                out = os.path.join(tmp, "out")
                proc = run_make_bundle(script, root, out)
                self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertIn("missing frozen input", proc.stderr)
                self.assertIn(rel, proc.stderr)
                self.assertFalse(os.path.exists(out),
                                 "output must not be written on a missing input")

    def test_every_mismatched_pinned_input_fails_before_writing(self):
        for rel in PINNED:
            with self.subTest(mismatch=rel), tempfile.TemporaryDirectory() as tmp:
                root, script = build_fixture(tmp)
                with open(os.path.join(root, rel), "wb") as fh:
                    fh.write(b"tampered\n")
                out = os.path.join(tmp, "out")
                proc = run_make_bundle(script, root, out)
                self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertIn("hash mismatch", proc.stderr)
                self.assertIn(rel, proc.stderr)
                self.assertFalse(os.path.exists(out),
                                 "output must not be written on a mismatched input")

    def test_identical_inputs_in_different_directories_produce_identical_bundles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root1, script = build_fixture(tmp, "dir_one")
            root2 = os.path.join(tmp, "dir_two")
            for rel in PINNED + ["logs/" + name for name in LOG_FILES]:
                write_file(os.path.join(root2, rel), fixture_content(rel))
            out1 = os.path.join(tmp, "out_one")
            out2 = os.path.join(tmp, "out_two")
            proc1 = run_make_bundle(script, root1, out1)
            self.assertEqual(proc1.returncode, 0, proc1.stdout + proc1.stderr)
            proc2 = run_make_bundle(script, root2, out2)
            self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)

            def snapshot(base):
                files = {}
                for dirpath, _dirnames, filenames in os.walk(base):
                    for name in filenames:
                        path = os.path.join(dirpath, name)
                        rel = os.path.relpath(path, base).replace("\\", "/")
                        with open(path, "rb") as fh:
                            files[rel] = fh.read()
                return files

            snap1 = snapshot(out1)
            snap2 = snapshot(out2)
            self.assertEqual(sorted(snap1), sorted(snap2))
            for rel in sorted(snap1):
                self.assertEqual(snap1[rel], snap2[rel],
                                 "bundle file differs: %s" % rel)
            manifest = snap1["MANIFEST.json"].decode("utf-8")
            self.assertNotIn("source_run_root", manifest)
            self.assertNotIn(root1, manifest)


class ReproduceBinaryTests(unittest.TestCase):
    def make_repro_fixture(self, tmp):
        rep = os.path.join(tmp, "repro")
        os.makedirs(rep)
        shutil.copyfile(REPRODUCE, os.path.join(rep, "reproduce.sh"))
        write_file(os.path.join(rep, "tables.md"), b"tables\n")
        write_file(os.path.join(rep, "EXPERIMENT_REPORT.md"), b"report\n")
        write_file(os.path.join(rep, "EXPERIMENT_REPORT.template.md"),
                   b"template\n")
        write_file(
            os.path.join(rep, "emit_tables.py"),
            b"import os, shutil, sys\n"
            b"here = os.path.dirname(os.path.abspath(__file__))\n"
            b"shutil.copyfile(os.path.join(here, 'tables.md'), sys.argv[2])\n",
        )
        write_file(
            os.path.join(rep, "build_report.py"),
            b"import os, shutil, sys\n"
            b"here = os.path.dirname(os.path.abspath(__file__))\n"
            b"shutil.copyfile(os.path.join(here, 'EXPERIMENT_REPORT.md'), "
            b"sys.argv[3])\n",
        )
        write_file(os.path.join(rep, "verify_entrapment.py"),
                   b"import sys\nsys.exit(0)\n")

        bundle = os.path.join(rep, "bundle")
        write_file(os.path.join(bundle, "data", "foo.txt"), b"foo\n")
        write_file(os.path.join(bundle, "MANIFEST.json"), b'{"files": []}\n')
        digest = sha256_file(os.path.join(bundle, "data", "foo.txt"))
        write_file(os.path.join(bundle, "SHA256SUMS"),
                   ("%s  data/foo.txt\n" % digest).encode("utf-8"))

        target = forward(sys.executable)
        target_hash = sha256_file(target)

        shim_dir = os.path.join(tmp, "shim")
        shim = os.path.join(shim_dir, "python3")
        write_file(
            shim,
            ("#!/usr/bin/env bash\nexec '%s' \"$@\"\n" % target).encode("utf-8"),
        )
        os.chmod(shim, 0o755)
        env = dict(os.environ)
        env.pop("PROSE_BIN", None)
        env.pop("SAGE_BIN", None)
        env["PATH"] = forward(shim_dir) + os.pathsep + env.get("PATH", "")
        return {
            "rep": rep,
            "env": env,
            "target": target,
            "target_hash": target_hash,
            "binaries_sha": os.path.join(rep, "binaries.sha256"),
        }

    def set_binaries(self, fix, prose_digest, sage_digest):
        with open(fix["binaries_sha"], "w", encoding="utf-8", newline="\n") as fh:
            fh.write("%s  ProSE\n%s  Sage\n" % (prose_digest, sage_digest))

    def run_reproduce(self, fix, args, extra_env=None):
        env = dict(fix["env"])
        if extra_env:
            env.update(extra_env)
        bash = shutil.which("bash") or "bash"
        return subprocess.run(
            [bash, os.path.join(fix["rep"], "reproduce.sh")] + args,
            cwd=fix["rep"], env=env, capture_output=True, text=True,
        )

    def test_bundle_skips_binaries_when_none_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = self.make_repro_fixture(tmp)
            self.set_binaries(fix, "0" * 64, "0" * 64)
            proc = self.run_reproduce(fix, ["--bundle"])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("engine executables skipped", proc.stdout)
            self.assertNotIn("MISMATCH", proc.stdout + proc.stderr)

    def test_bundle_honors_env_binary_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = self.make_repro_fixture(tmp)
            self.set_binaries(fix, "0" * 64, "0" * 64)
            proc = self.run_reproduce(
                fix, ["--bundle"],
                {"PROSE_BIN": fix["target"], "SAGE_BIN": fix["target"]},
            )
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(proc.stdout.count("MISMATCH: expected"), 2,
                             proc.stdout + proc.stderr)
            self.assertNotIn("engine executables skipped", proc.stdout)

    def test_bundle_honors_cli_binary_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = self.make_repro_fixture(tmp)
            self.set_binaries(fix, "0" * 64, "0" * 64)
            proc = self.run_reproduce(
                fix, ["--bundle", "--prose-bin", fix["target"],
                      "--sage-bin", fix["target"]],
            )
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(proc.stdout.count("MISMATCH: expected"), 2,
                             proc.stdout + proc.stderr)
            self.assertNotIn("engine executables skipped", proc.stdout)

    def test_bundle_env_binary_match_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = self.make_repro_fixture(tmp)
            self.set_binaries(fix, fix["target_hash"], fix["target_hash"])
            proc = self.run_reproduce(
                fix, ["--bundle"],
                {"PROSE_BIN": fix["target"], "SAGE_BIN": fix["target"]},
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(proc.stdout.count("matches binaries.sha256"), 2,
                             proc.stdout + proc.stderr)

    def test_skip_binaries_overrides_env_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = self.make_repro_fixture(tmp)
            self.set_binaries(fix, "0" * 64, "0" * 64)
            proc_env = self.run_reproduce(
                fix, ["--bundle", "--skip-binaries"],
                {"PROSE_BIN": fix["target"], "SAGE_BIN": fix["target"]},
            )
            self.assertEqual(proc_env.returncode, 0,
                             proc_env.stdout + proc_env.stderr)
            self.assertIn("engine executables skipped", proc_env.stdout)
            self.assertNotIn("MISMATCH", proc_env.stdout + proc_env.stderr)

            proc_cli = self.run_reproduce(
                fix, ["--bundle", "--skip-binaries",
                      "--prose-bin", fix["target"],
                      "--sage-bin", fix["target"]],
            )
            self.assertEqual(proc_cli.returncode, 0,
                             proc_cli.stdout + proc_cli.stderr)
            self.assertIn("engine executables skipped", proc_cli.stdout)
            self.assertNotIn("MISMATCH", proc_cli.stdout + proc_cli.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
