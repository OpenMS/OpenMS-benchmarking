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


class LatestViewLinksTest(unittest.TestCase):
    """Issue #41: never publish links to a latest.html that was not written."""

    def _external(self, root, count=2):
        external = root / "external"
        external.mkdir(exist_ok=True)
        snapshot = Path(pages_generate.pc._DEFAULT_EXTERNAL)
        for source in sorted(snapshot.glob("*.json"))[:count]:
            shutil.copy2(source, external / source.name)
        return external

    def _upstream_clone(self, root):
        upstream = root / "upstream"
        upstream.mkdir()
        (upstream / ".git" / "refs" / "heads").mkdir(parents=True)
        (upstream / ".git" / "HEAD").write_text(
            "ref: refs/heads/main\n", encoding="utf-8"
        )
        (upstream / ".git" / "refs" / "heads" / "main").write_text(
            "0" * 40 + "\n", encoding="utf-8"
        )
        external = self._external(root)
        for source in sorted(external.glob("*.json")):
            shutil.copy2(source, upstream / source.name)
        return upstream

    def test_no_latest_links_when_latest_view_not_generated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            external = self._external(root)
            site = root / "site"
            with mock.patch.object(
                pages_generate.pc, "_DEFAULT_EXTERNAL", str(external)
            ):
                self.assertEqual(
                    pages_generate.main(["--site-dir", str(site)]), 0
                )

            self.assertFalse((site / "latest.html").exists())
            index = (site / "index.html").read_text(encoding="utf-8")
            pinned = (site / "pinned.html").read_text(encoding="utf-8")
            self.assertNotIn("latest.html", index)
            self.assertNotIn("latest.html", pinned)
            self.assertIn("pinned.html", index)
            self.assertIn("pinned.html", pinned)

    def test_latest_links_present_when_latest_view_generated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            external = self._external(root)
            upstream = self._upstream_clone(root)
            site = root / "site"
            with mock.patch.object(
                pages_generate.pc, "_DEFAULT_EXTERNAL", str(external)
            ):
                self.assertEqual(
                    pages_generate.main(
                        [
                            "--site-dir",
                            str(site),
                            "--latest-from",
                            str(upstream),
                        ]
                    ),
                    0,
                )

            self.assertTrue((site / "latest.html").exists())
            index = (site / "index.html").read_text(encoding="utf-8")
            pinned = (site / "pinned.html").read_text(encoding="utf-8")
            self.assertIn("latest.html", index)
            self.assertIn("latest.html", pinned)


if __name__ == "__main__":
    unittest.main()
