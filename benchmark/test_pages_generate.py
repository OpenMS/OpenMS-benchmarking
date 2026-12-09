#!/usr/bin/env python3
"""Regression tests for benchmark/pages_generate.py."""

import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
MODULE_PATH = HERE / "pages_generate.py"
SPEC = importlib.util.spec_from_file_location("pages_generate", MODULE_PATH)
pages_generate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pages_generate)


class LandingPageCountTest(unittest.TestCase):
    def test_count_matches_trimmed_pinned_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            external = root / "external"
            external.mkdir()
            snapshot = Path(pages_generate.pc._DEFAULT_EXTERNAL)
            for source in sorted(snapshot.glob("*.json"))[:2]:
                shutil.copy2(source, external / source.name)

            site = root / "site"
            with mock.patch.object(
                pages_generate.pc, "_DEFAULT_EXTERNAL", str(external)
            ):
                self.assertEqual(
                    pages_generate.main(["--site-dir", str(site)]), 0
                )

            index = (site / "index.html").read_text(encoding="utf-8")
            pinned = (site / "pinned.html").read_text(encoding="utf-8")
            self.assertIn("2 submission JSONs", index)
            self.assertNotIn("46 submission JSONs", index)
            self.assertIn("2 total", pinned)


if __name__ == "__main__":
    unittest.main()
