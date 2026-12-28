#!/usr/bin/env python3
"""Unit tests for benchmark/validate_definitions.py."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate_definitions import validate_definitions


def _write_json(directory, filename, payload):
    path = os.path.join(directory, filename)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    return path


class TestValidateDefinitionsFixtures(unittest.TestCase):
    def test_null_fixtures_reports_error_and_continues(self):
        with tempfile.TemporaryDirectory() as root:
            defs = os.path.join(root, "benchmark", "definitions")
            os.makedirs(defs)
            _write_json(defs, "a.json", {"id": "a", "fixtures": None})
            _write_json(defs, "b.json", {"id": "b", "fixtures": ["missing.txt"]})

            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = validate_definitions(defs)

            out = buf.getvalue()
            self.assertFalse(ok)
            self.assertIn("a.json: 'fixtures' must be a list of path strings", out)
            self.assertIn("b.json: fixture not found: missing.txt", out)

    def test_string_fixtures_reports_single_type_error(self):
        with tempfile.TemporaryDirectory() as root:
            defs = os.path.join(root, "benchmark", "definitions")
            os.makedirs(defs)
            _write_json(
                defs,
                "a.json",
                {"id": "a", "fixtures": "benchmark/fixtures/smoke_input.fasta"},
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = validate_definitions(defs)

            out = buf.getvalue()
            self.assertFalse(ok)
            self.assertEqual(
                out.count("[ERROR]"),
                1,
                f"Expected a single type error, got:\n{out}",
            )
            self.assertIn("a.json: 'fixtures' must be a list of path strings", out)

    def test_non_string_fixture_element_reports_single_error(self):
        with tempfile.TemporaryDirectory() as root:
            defs = os.path.join(root, "benchmark", "definitions")
            os.makedirs(defs)
            _write_json(defs, "a.json", {"id": "a", "fixtures": [123]})

            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = validate_definitions(defs)

            out = buf.getvalue()
            self.assertFalse(ok)
            self.assertEqual(out.count("[ERROR]"), 1)
            self.assertIn("a.json: 'fixtures' must be a list of path strings", out)

    def test_valid_and_omitted_fixtures_pass(self):
        with tempfile.TemporaryDirectory() as root:
            defs = os.path.join(root, "benchmark", "definitions")
            os.makedirs(defs)
            fixture_file = os.path.join(root, "ok.txt")
            with open(fixture_file, "w", encoding="utf-8") as fh:
                fh.write("ok\n")
            _write_json(defs, "a.json", {"id": "a", "name": "A", "runner": "ok.txt", "fixtures": ["ok.txt"]})
            _write_json(defs, "b.json", {"id": "b", "name": "B", "runner": "ok.txt"})

            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = validate_definitions(defs)

            self.assertTrue(ok)
            self.assertIn("[OK] All definitions valid", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
