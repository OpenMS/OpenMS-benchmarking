#!/usr/bin/env python3
"""Tests for benchmark/validate_definitions.py."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from validate_definitions import validate_definitions


def _write_definition(definitions_dir: Path, filename: str, payload: dict) -> None:
    (definitions_dir / filename).write_text(json.dumps(payload), encoding="utf-8")


class ValidateDefinitionsTests(unittest.TestCase):
    """Unit tests for fixture type validation in validate_definitions()."""

    def _run_validator(self, definitions: dict[str, dict], extra_files: list[str] = ()) -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            definitions_dir = root / "benchmark" / "definitions"
            definitions_dir.mkdir(parents=True)
            for rel_path in extra_files:
                target = root / rel_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("stub", encoding="utf-8")
            for name, payload in definitions.items():
                _write_definition(definitions_dir, name, payload)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                ok = validate_definitions(str(definitions_dir))
            return ok, buf.getvalue()

    def test_valid_fixtures_list_passes(self):
        ok, out = self._run_validator(
            {
                "a.json": {
                    "id": "a",
                    "name": "A",
                    "runner": "benchmark/run_a.sh",
                    "fixtures": ["benchmark/fixtures/input.fasta"],
                }
            },
            extra_files=["benchmark/run_a.sh", "benchmark/fixtures/input.fasta"],
        )
        self.assertTrue(ok, out)
        self.assertIn("[OK] All definitions valid", out)

    def test_absent_and_empty_fixtures_pass(self):
        ok, out = self._run_validator(
            {
                "a.json": {"id": "a", "name": "A", "runner": "benchmark/run_a.sh"},
                "b.json": {"id": "b", "name": "B", "runner": "benchmark/run_a.sh", "fixtures": []},
            },
            extra_files=["benchmark/run_a.sh"],
        )
        self.assertTrue(ok, out)

    def test_null_fixtures_reports_error_and_continues(self):
        ok, out = self._run_validator(
            {
                "a.json": {
                    "id": "a",
                    "name": "A",
                    "runner": "benchmark/run_a.sh",
                    "fixtures": None,
                },
                "b.json": {
                    "id": "b",
                    "name": "B",
                    "runner": "benchmark/run_a.sh",
                    "fixtures": ["benchmark/fixtures/missing.fasta"],
                },
            },
            extra_files=["benchmark/run_a.sh"],
        )
        self.assertFalse(ok)
        self.assertIn("[ERROR] a.json: 'fixtures' must be a list of path strings", out)
        self.assertIn("[ERROR] b.json: fixture not found: benchmark/fixtures/missing.fasta", out)
        self.assertIn("Validated 2 definitions", out)

    def test_string_fixtures_reports_single_error(self):
        ok, out = self._run_validator(
            {
                "a.json": {
                    "id": "a",
                    "name": "A",
                    "runner": "benchmark/run_a.sh",
                    "fixtures": "benchmark/fixtures/smoke_input.fasta",
                }
            },
            extra_files=["benchmark/run_a.sh"],
        )
        self.assertFalse(ok)
        self.assertEqual(out.count("a.json: 'fixtures' must be a list of path strings"), 1, out)
        self.assertNotIn("fixture not found:", out)

    def test_non_list_types_report_error(self):
        for bad_value in (123, {"path": "x"}, True):
            with self.subTest(bad_value=bad_value):
                ok, out = self._run_validator(
                    {
                        "a.json": {
                            "id": "a",
                            "name": "A",
                            "runner": "benchmark/run_a.sh",
                            "fixtures": bad_value,
                        }
                    },
                    extra_files=["benchmark/run_a.sh"],
                )
                self.assertFalse(ok)
                self.assertIn("[ERROR] a.json: 'fixtures' must be a list of path strings", out)

    def test_list_with_non_string_element_reports_error(self):
        for bad_list in ([None], ["benchmark/fixtures/input.fasta", 42]):
            with self.subTest(bad_list=bad_list):
                ok, out = self._run_validator(
                    {
                        "a.json": {
                            "id": "a",
                            "name": "A",
                            "runner": "benchmark/run_a.sh",
                            "fixtures": bad_list,
                        }
                    },
                    extra_files=["benchmark/run_a.sh", "benchmark/fixtures/input.fasta"],
                )
                self.assertFalse(ok)
                self.assertIn("[ERROR] a.json: 'fixtures' must be a list of path strings", out)


if __name__ == "__main__":
    unittest.main()
