#!/usr/bin/env python3
"""Tests for benchmark/provenance.py."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import jsonschema

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import provenance  # noqa: E402


class ProvenanceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        subprocess.run(["git", "-C", self.root, "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", self.root, "config", "user.name", "Test"], check=True)
        (self.root / "tracked").write_text("content\n", encoding="utf-8")
        subprocess.run(["git", "-C", self.root, "add", "tracked"], check=True)
        subprocess.run(["git", "-C", self.root, "commit", "-qm", "fixture"], check=True)
        self.definition = self.root / "definition.json"
        self.definition.write_text('{"id": "smoke", "runner": "run.sh"}\n', encoding="utf-8")
        self.dataset = self.root / "input.mzML"
        self.dataset.write_bytes(b"fixture")

    def manifest(self, status="success", exit_code=0):
        return provenance.build_manifest(
            benchmark="smoke",
            definition_path=self.definition,
            dataset_id="fixture-dataset",
            dataset_revision=None,
            dataset_files=[f"spectra={self.dataset}"],
            parameters=["threads=4", "optional=unknown"],
            metadata_file=None,
            openms_commit="a" * 40,
            benchmarking_repo=self.root,
            started_at="2026-12-18T10:00:00Z",
            completed_at="2026-12-18T10:01:00Z",
            run_id=None,
            status=status,
            exit_code=exit_code,
            failure_message=None,
        )

    def test_generated_manifest_validates_against_schema(self):
        schema = json.loads((Path(__file__).with_name("provenance.schema.json")).read_text())
        manifest = self.manifest()
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(manifest)
        self.assertIsNone(manifest["dataset"]["revision"])
        self.assertIsNone(manifest["benchmark"]["parameters"]["optional"])
        self.assertEqual(manifest["dataset"]["files"][0]["sha256"], "f16d05ec6b29248d2c61adb1e9263f78e4f7bace1b955014a2d17872cfe4064d")
        self.assertIsNone(
            manifest["environment"]["dependencies"]["tools"]["FileConverter"]
        )

    def test_failure_is_explicit(self):
        manifest = self.manifest(status="failure", exit_code=7)
        self.assertEqual(manifest["run"]["status"], "failure")
        self.assertEqual(manifest["run"]["failure"]["exit_code"], 7)
        self.assertIn("code 7", manifest["run"]["failure"]["message"])

    def test_missing_dataset_file_is_recorded_as_unknown(self):
        manifest = provenance.build_manifest(
            benchmark="smoke",
            definition_path=self.definition,
            dataset_id=None,
            dataset_revision=None,
            dataset_files=[f"spectra={self.root / 'missing.mzML'}"],
            parameters=[],
            metadata_file=None,
            openms_commit=None,
            benchmarking_repo=self.root,
            started_at="2026-12-18T10:00:00Z",
            completed_at="2026-12-18T10:01:00Z",
            run_id=None,
            status="failure",
            exit_code=2,
            failure_message="input missing",
        )
        self.assertIsNone(manifest["dataset"]["id"])
        self.assertIsNone(manifest["sources"]["openms"]["commit"])
        self.assertIsNone(manifest["dataset"]["files"][0]["sha256"])

    def test_unreadable_dataset_file_keeps_known_metadata(self):
        with mock.patch.object(Path, "open", side_effect=PermissionError("denied")):
            files = provenance._dataset_files([f"spectra={self.dataset}"])
        self.assertEqual(files[0]["file"], self.dataset.name)
        self.assertEqual(files[0]["bytes"], len(b"fixture"))
        self.assertIsNone(files[0]["sha256"])

    def test_expected_tools_remain_when_metadata_is_missing(self):
        tools = provenance._tool_versions(None, "openswath_dia")
        self.assertEqual(tools, {"openswath": None})

        metadata = self.root / "meta.txt"
        metadata.write_text("openswath_version=3.4.1\n", encoding="utf-8")
        self.assertEqual(
            provenance._tool_versions(metadata, "openswath_dia"),
            {"openswath": "3.4.1"},
        )
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            self.assertEqual(
                provenance._tool_versions(metadata, "openswath_dia"),
                {"openswath": None},
            )
        with mock.patch.object(Path, "is_file", side_effect=PermissionError("denied")):
            self.assertEqual(
                provenance._tool_versions(metadata, "openswath_dia"),
                {"openswath": None},
            )


if __name__ == "__main__":
    unittest.main()
