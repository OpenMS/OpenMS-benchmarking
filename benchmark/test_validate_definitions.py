#!/usr/bin/env python3
"""Tests for the benchmark definition validator."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import validate_definitions as validator  # noqa: E402

NORMALIZE = "def normalize_demo(args):\n    return args\n"


class ValidateDefinitionsTest(unittest.TestCase):
    """Each test builds a small synthetic repository in a temp directory."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.definitions = self.repo / "benchmark" / "definitions"
        self.definitions.mkdir(parents=True)
        self.write("benchmark/run_demo.sh", "#!/bin/bash\n")
        self.write("benchmark/input.mzML", "")
        self.write("benchmark/report.py", NORMALIZE)
        # Real files next to the repository: only the boundary check can
        # reject them, an existence check would accept them.
        (self.tmp / "outside.sh").write_text("", encoding="utf-8")
        (self.tmp / "outside.py").write_text(NORMALIZE, encoding="utf-8")

    def write(self, relative, text):
        (self.repo / relative).write_text(text, encoding="utf-8")

    def define(self, filename="demo.json", drop=(), **overrides):
        data = {
            "id": "demo",
            "name": "Demo",
            "runner": "benchmark/run_demo.sh",
            "fixtures": ["benchmark/input.mzML"],
            "normalization": {
                "script": "benchmark/report.py",
                "function": "normalize_demo",
            },
        }
        data.update(overrides)
        for key in drop:
            del data[key]
        self.write(f"benchmark/definitions/{filename}", json.dumps(data))

    def run_validator(self, definitions=None):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            ok = validator.validate_definitions(str(definitions or self.definitions))
        output = stdout.getvalue()
        verdicts = [
            line for line in output.splitlines() if line.startswith(("[OK]", "[FAIL]"))
        ]
        self.assertEqual(len(verdicts), 1, output)
        self.assertTrue(verdicts[0].startswith("[OK]" if ok else "[FAIL]"), output)
        return ok, output

    def assert_valid(self):
        ok, output = self.run_validator()
        self.assertTrue(ok, output)
        self.assertNotIn("[WARN]", output)

    def assert_error(self, message):
        ok, output = self.run_validator()
        self.assertFalse(ok, output)
        self.assertEqual(output.count("[ERROR]"), 1, output)
        self.assertIn(message, output)

    # Definition files and ids

    def test_complete_definition_is_valid(self):
        self.define()
        self.assert_valid()

    def test_repository_definitions_are_valid(self):
        ok, output = self.run_validator(HERE / "definitions")
        self.assertTrue(ok, output)

    def test_missing_definitions_directory_fails(self):
        ok, output = self.run_validator(self.repo / "nowhere")
        self.assertFalse(ok)
        self.assertIn("Definitions directory not found", output)

    def test_invalid_json_fails(self):
        self.write("benchmark/definitions/demo.json", "{")
        self.assert_error("Invalid JSON in demo.json")

    def test_unreadable_definition_fails(self):
        (self.definitions / "demo.json").write_bytes(b'{"id": "\xff"}')
        self.assert_error("Error reading demo.json")

    def test_non_json_files_are_ignored(self):
        self.define()
        self.write("benchmark/definitions/notes.txt", "{")
        self.assert_valid()

    def test_definition_must_be_an_object(self):
        self.write("benchmark/definitions/demo.json", '["id"]')
        self.assert_error("definition must be a JSON object")

    def test_missing_id_fails(self):
        self.define(drop=["id"])
        self.assert_error("missing 'id' field")

    def test_id_must_be_a_non_empty_string(self):
        for value in ("", None, ["demo"]):
            with self.subTest(value=value):
                self.define(id=value)
                self.assert_error("'id' must be a non-empty string")

    def test_distinct_ids_are_valid(self):
        self.define()
        self.define("other.json", id="other")
        self.assert_valid()

    def test_duplicate_id_fails(self):
        self.define()
        self.define("other.json")
        self.assert_error("Duplicate ID: demo")

    # name and runner

    def test_missing_name_fails(self):
        self.define(drop=["name"])
        self.assert_error("missing 'name' field")

    def test_missing_runner_fails(self):
        self.define(drop=["runner"])
        self.assert_error("missing 'runner' field")

    def test_null_runner_is_valid(self):
        self.define(runner=None)
        self.assert_valid()

    def test_runner_must_be_an_existing_file(self):
        for value in ("benchmark/missing.sh", "benchmark"):
            with self.subTest(value=value):
                self.define(runner=value)
                self.assert_error("runner script not found")

    def test_runner_must_be_a_non_empty_string(self):
        for value in ("", 123):
            with self.subTest(value=value):
                self.define(runner=value)
                self.assert_error("runner path must be a non-empty string")

    # fixtures

    def test_absent_or_empty_fixtures_are_valid(self):
        self.define(fixtures=[])
        self.assert_valid()
        self.define(drop=["fixtures"])
        self.assert_valid()

    def test_missing_fixture_fails(self):
        self.define(fixtures=["benchmark/input.mzML", "benchmark/missing.mzML"])
        self.assert_error("fixture not found: benchmark/missing.mzML")

    def test_fixtures_must_be_a_list(self):
        self.define(fixtures="benchmark/input.mzML")
        self.assert_error("'fixtures' must be a list")

    # normalization

    def test_absent_normalization_is_valid(self):
        self.define(drop=["normalization"])
        self.assert_valid()

    def test_normalization_must_be_an_object(self):
        for value in ("benchmark/report.py", [], False, 0, "", None):
            with self.subTest(value=value):
                self.define(normalization=value)
                self.assert_error("'normalization' must be an object")

    def test_missing_normalization_script_fails(self):
        self.define(
            normalization={"script": "benchmark/missing.py", "function": "normalize_demo"}
        )
        self.assert_error("normalization script not found")

    def test_normalization_without_script_fails(self):
        for value in (
            {},
            {"function": "normalize_demo"},
            {"scirpt": "benchmark/report.py"},
        ):
            with self.subTest(value=value):
                self.define(normalization=value)
                self.assert_error("'normalization' has no 'script'")

    def test_top_level_functions_are_found(self):
        for source in (
            NORMALIZE,
            "def normalize_demo (args):\n    pass\n",
            "async def normalize_demo(args):\n    pass\n",
        ):
            with self.subTest(source=source):
                self.define()
                self.write("benchmark/report.py", source)
                self.assert_valid()

    def test_names_that_are_not_top_level_functions_fail(self):
        for source in (
            "",
            "# def normalize_demo(args):\n",
            '"""def normalize_demo(args):"""\n',
            "def outer():\n    def normalize_demo(args):\n        pass\n",
            "class Outer:\n    def normalize_demo(self):\n        pass\n",
            "def normalize_demo_v2(args):\n    pass\n",
        ):
            with self.subTest(source=source):
                self.define()
                self.write("benchmark/report.py", source)
                self.assert_error("normalization function not found: normalize_demo")

    def test_unparsable_normalization_script_fails(self):
        self.define()
        self.write("benchmark/report.py", NORMALIZE + "def broken(:\n")
        self.assert_error("could not check normalization function")

    # Repository boundary, for every kind of path

    def define_path(self, field, path):
        if field == "runner":
            self.define(runner=path)
        elif field == "fixture":
            self.define(fixtures=[path])
        else:
            self.define(normalization={"script": path, "function": "normalize_demo"})

    def test_paths_leaving_the_repository_fail(self):
        for field in ("runner", "fixture", "normalization script"):
            name = "outside.py" if field == "normalization script" else "outside.sh"
            for path in (f"../{name}", f"benchmark/../../{name}", f"../repo-old/{name}"):
                with self.subTest(field=field, path=path):
                    self.define_path(field, path)
                    self.assert_error(f"{field} path is outside the repository")

    def test_unresolvable_paths_fail(self):
        for field in ("runner", "fixture", "normalization script"):
            with self.subTest(field=field):
                self.define_path(field, "benchmark/run\0_demo.sh")
                self.assert_error(f"{field} path cannot be resolved")

    def test_file_with_trailing_slash_fails(self):
        for field in ("runner", "fixture", "normalization script"):
            with self.subTest(field=field):
                self.define_path(field, "benchmark/report.py/")
                self.assert_error("not found: benchmark/report.py/")

    def test_absolute_paths_fail(self):
        for field in ("runner", "fixture", "normalization script"):
            for path in (self.tmp / "outside.py", self.repo / "benchmark" / "report.py"):
                with self.subTest(field=field, path=path):
                    self.define_path(field, str(path))
                    self.assert_error(f"{field} path must be relative")

    def test_parent_segments_inside_the_repository_are_valid(self):
        for field in ("runner", "fixture", "normalization script"):
            with self.subTest(field=field):
                self.define_path(field, "benchmark/../benchmark/report.py")
                self.assert_valid()

    def test_symlink_leaving_the_repository_fails(self):
        try:
            os.symlink(self.tmp / "outside.sh", self.repo / "benchmark" / "link.sh")
        except OSError as exc:
            self.skipTest(f"cannot create symlinks here: {exc}")
        self.define(runner="benchmark/link.sh")
        self.assert_error("runner path is outside the repository")

    # Verdict line and exit code (run_validator checks there is exactly one)

    def test_warning_only_run_is_valid_with_one_verdict(self):
        self.define(normalization={"script": "benchmark/report.py"})
        ok, output = self.run_validator()
        self.assertTrue(ok, output)
        self.assertEqual(output.count("[WARN]"), 1, output)
        self.assertIn("[OK] All definitions valid, with 1 warning(s)", output)

    def test_exit_code_follows_the_verdict(self):
        for valid, code in ((True, 0), (False, 1)):
            with self.subTest(valid=valid), mock.patch.object(
                validator, "validate_definitions", return_value=valid
            ), self.assertRaises(SystemExit) as caught:
                validator.main()
            self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()
