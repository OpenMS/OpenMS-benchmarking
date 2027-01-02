"""Contract tests for benchmark workflow revision selection and package guard."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/benchmark.yml"


# These tests run the workflow's Bash steps and need a POSIX shell.
skip_on_windows = unittest.skipIf(os.name == "nt", "requires a POSIX shell")


class WorkflowShaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")
        cls.workflow = yaml.safe_load(cls.text)
        cls.jobs = cls.workflow["jobs"]
        cls.selector = cls.jobs["resolve-sha"]["steps"][0]
        cls.fallback = cls.selector["env"]["FALLBACK_REVISION"]
        cls.provenance = next(s for s in cls.jobs["package-runtime"]["steps"]
                              if s.get("id") == "provenance")

    def test_shared_source_revision_and_provenance(self):
        self.assertEqual(self.text.count(self.fallback), 1)
        self.assertEqual(self.workflow[True]["workflow_dispatch"]["inputs"]["openms_sha"]["default"], "")
        self.assertNotIn("PINNED_DEFAULT_SHA", self.text)
        for name in ("build-openms", "build-openms-onnx"):
            job = self.jobs[name]
            self.assertEqual(job["needs"], "resolve-sha")
            checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@"))
            self.assertEqual(checkout["with"]["ref"], "${{ needs.resolve-sha.outputs.revision }}")
            self.assertEqual(job["outputs"]["openms_sha"], "${{ steps.sha.outputs.sha }}")
        self.assertEqual(self.jobs["package-runtime"]["outputs"]["openms_sha"], "${{ steps.provenance.outputs.pkg_sha }}")

    def run_selector(self, requested):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "output"
            env = dict(os.environ, REQUESTED_REVISION=requested,
                       FALLBACK_REVISION=self.fallback, GITHUB_OUTPUT=str(out))
            result = subprocess.run(["bash", "-e", "-c", self.selector["run"]], env=env, capture_output=True, text=True)
            return result, out.read_text() if out.exists() else ""

    @skip_on_windows
    def test_source_selection(self):
        for requested, expected in (("", self.fallback), ("abc1234", "abc1234")):
            with self.subTest(requested=requested):
                result, output = self.run_selector(requested)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output, f"revision={expected}\n")
        for requested in ("abc1234\nrevision=evil", "abc1234\n", "abc1234\rdef", "abc1234\r"):
            with self.subTest(requested=requested):
                result, output = self.run_selector(requested)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("must be a single line", result.stderr)
                self.assertEqual(output, "")

    def run_guard(self, requested, package_sha, resolve=True):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            header = root / "deb-prefix/usr/include/OpenMS/openms_package_version.h"
            header.parent.mkdir(parents=True)
            header.write_text(f'#define OPENMS_GIT_SHA1 "{package_sha[:7]}"\n#define OPENMS_GIT_BRANCH "develop"\n#define OPENMS_PACKAGE_VERSION "1"\n')
            curl = root / "curl"
            curl.write_text('#!/bin/sh\n' + (f'for arg do last=$arg; done\ncase "$last" in */{package_sha[:7]}) sha={package_sha} ;; *) sha=${{last##*/}} ;; esac\nprintf \'{{"sha":"%s"}}\\n\' "$sha"\n' if resolve else 'exit 1\n'))
            curl.chmod(0o755)
            output = root / "output"
            env = dict(os.environ, RUNNER_TEMP=tmp, GITHUB_OUTPUT=str(output),
                       REQUESTED_SHA=requested, PATH=f"{tmp}:{os.environ['PATH']}")
            result = subprocess.run(["bash", "-c", self.provenance["run"]], env=env, capture_output=True, text=True)
            return result, output.read_text() if output.exists() else ""

    @skip_on_windows
    def test_package_guard(self):
        package_sha = "a" * 40
        result, output = self.run_guard("", package_sha, resolve=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pkg_sha=aaaaaaa", output)
        result, output = self.run_guard(package_sha, package_sha)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"pkg_sha={package_sha}", output)
        for requested, resolve in ((self.fallback, True), ("invalid", True), (package_sha, False)):
            with self.subTest(requested=requested, resolve=resolve):
                result, _ = self.run_guard(requested, package_sha, resolve)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ERROR:", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
