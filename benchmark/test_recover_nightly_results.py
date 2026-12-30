#!/usr/bin/env python3
"""Tests for benchmark/recover_nightly_results.py (no network, no real gh).

Run: python benchmark/test_recover_nightly_results.py
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import recover_nightly_results as rnr  # noqa: E402
import provenance  # noqa: E402

BENCH_ID = "42333314804"
NEW_BENCH_ID = "50000000000"
MIN_RUN_AT = rnr.parse_run_at(rnr.DEFAULT_MIN_RUN_AT)


_DEFAULT_PACKAGE = {
    "filename": "OpenMS-3.7.0-pre-nightly-2026-11-06-Debian-Linux-x86_64.deb",
    "sha256": "0" * 64,
    "archive_dir": "2026.11.07",
    "date": "2026-11-06",
}
_OMIT = object()  # identity.runtime.package absent altogether
_DEFAULT = object()  # use the standard package object


def payload(
    bench_id: str,
    benchmark: str = "smoke",
    run_at: str = "2026-11-07T03:17:21Z",
    package=_DEFAULT,
) -> dict:
    pkg = _DEFAULT_PACKAGE if package is _DEFAULT else package
    runtime: dict = {"runtime_source": "package"}
    if pkg is not _OMIT:
        runtime["package"] = pkg
    return {
        "schema": rnr.SCHEMA,
        "identity": {
            "benchmark": benchmark,
            "benchmark_version": 1,
            "dataset": "fixture",
            "software": {"name": "OpenMS", "version": "5e974cdef84a778717bc156c842c9d46baecb604"},
            "configuration": {},
            "runtime": runtime,
        },
        "run": {"run_id": bench_id, "run_at": run_at, "cache": "none"},
        "performance": {
            "wall_time_s": 1.0,
            "cpu_time_s": 0.1,
            "peak_rss_kb": 1024,
            "build": {"wall_time_s": 0.0, "artifact_bytes": 1},
            "stages": [],
        },
        "metrics": {"verdict": "pass"},
    }


def provenance_payload(bench_id: str, benchmark: str, package: dict = _DEFAULT_PACKAGE) -> dict:
    return provenance.build_manifest(
        benchmark=benchmark,
        definition_path=Path(__file__).with_name("missing.json"),
        dataset_id=None, dataset_revision=None, dataset_files=[], metadata_file=None,
        parameters=["runtime_source=package"] + [
            f"package_{field}={value}" for field, value in package.items()
        ],
        openms_commit=None, benchmarking_repo=Path(__file__).parent,
        started_at="2026-11-07T03:17:21Z", completed_at="2026-11-07T03:18:21Z",
        run_id=bench_id, status="success", exit_code=0, failure_message=None,
    )


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


class ZipSafetyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def _zip(self, name: str, member: str, data: str = "{}") -> Path:
        path = self.tmp / name
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr(member, data)
        return path

    def test_rejects_parent_traversal(self) -> None:
        with self.assertRaises(rnr.RecoveryError):
            rnr.safe_extract(self._zip("a.zip", "../evil.json"), self.tmp / "a")

    def test_rejects_absolute_path(self) -> None:
        with self.assertRaises(rnr.RecoveryError):
            rnr.safe_extract(self._zip("b.zip", "/etc/evil.json"), self.tmp / "b")

    def test_rejects_symlink_member(self) -> None:
        path = self.tmp / "c.zip"
        with zipfile.ZipFile(path, "w") as zf:
            info = zipfile.ZipInfo("link")
            info.external_attr = (0o120777 << 16)  # symlink mode
            zf.writestr(info, "target")
        with self.assertRaises(rnr.RecoveryError):
            rnr.safe_extract(path, self.tmp / "c")

    def test_rejects_backslash_rooted_member(self) -> None:
        with self.assertRaises(rnr.RecoveryError):
            rnr.safe_extract(self._zip("e.zip", "\\outside.json"), self.tmp / "e")

    def test_rejects_unc_member(self) -> None:
        with self.assertRaises(rnr.RecoveryError):
            rnr.safe_extract(self._zip("f.zip", "//server/share/evil.json"), self.tmp / "f")

    def test_rejects_drive_letter_member(self) -> None:
        with self.assertRaises(rnr.RecoveryError):
            rnr.safe_extract(self._zip("g.zip", "C:\\temp\\evil.json"), self.tmp / "g")

    def test_rejects_backslash_traversal(self) -> None:
        with self.assertRaises(rnr.RecoveryError):
            rnr.safe_extract(self._zip("h.zip", "..\\evil.json"), self.tmp / "h")

    def test_extracts_nested_member(self) -> None:
        rnr.safe_extract(
            self._zip("d.zip", "smoke/openms/smoke-1.json", '{"ok": true}'), self.tmp / "d"
        )
        self.assertTrue((self.tmp / "d" / "smoke" / "openms" / "smoke-1.json").is_file())


class FindResultTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def test_finds_single_result_and_ignores_tools(self) -> None:
        (self.tmp / "smoke" / "openms").mkdir(parents=True)
        (self.tmp / "tools").mkdir()
        (self.tmp / "smoke" / "openms" / "smoke-1.json").write_text("{}")
        (self.tmp / "tools" / "smoke-1.json").write_text("{}")
        found = rnr.find_result_json(self.tmp, "smoke-")
        self.assertEqual(found.name, "smoke-1.json")
        self.assertIn("openms", found.parts)

    def test_missing_and_ambiguous_fail(self) -> None:
        with self.assertRaises(rnr.RecoveryError):
            rnr.find_result_json(self.tmp, "smoke-")
        (self.tmp / "a").mkdir()
        (self.tmp / "b").mkdir()
        (self.tmp / "a" / "smoke-1.json").write_text("{}")
        (self.tmp / "b" / "smoke-1.json").write_text("{}")
        with self.assertRaises(rnr.RecoveryError):
            rnr.find_result_json(self.tmp, "smoke-")


class ValidationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def _write(self, data, name=None) -> Path:
        path = self.tmp / (name or f"smoke-{BENCH_ID}.json")
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_accepts_valid_package_result(self) -> None:
        stamp = rnr.validate_result(self._write(payload(BENCH_ID)), BENCH_ID, "smoke", MIN_RUN_AT)
        self.assertEqual(stamp.year, 2026)

    def test_rejects_each_contract_violation(self) -> None:
        cases = {
            "schema": lambda d: d.__setitem__("schema", "v1"),
            "run_id": lambda d: d["run"].__setitem__("run_id", "999"),
            "runtime": lambda d: d["identity"]["runtime"].__setitem__("runtime_source", "source"),
            "benchmark": lambda d: d["identity"].__setitem__("benchmark", "openswath_dia"),
            "invalid_time": lambda d: d["run"].__setitem__("run_at", "not-a-time"),
            "naive_time": lambda d: d["run"].__setitem__("run_at", "2026-11-07T03:17:21"),
            "old_time": lambda d: d["run"].__setitem__("run_at", "2026-11-01T00:00:00Z"),
            "not_an_object": None,
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                if mutate is None:
                    path = self._write([payload(BENCH_ID)])
                else:
                    data = payload(BENCH_ID)
                    mutate(data)
                    path = self._write(data)
                with self.assertRaises(rnr.RecoveryError):
                    rnr.validate_result(path, BENCH_ID, "smoke", MIN_RUN_AT)

    def test_rejects_filename_that_does_not_match_run_id(self) -> None:
        data = payload(BENCH_ID)
        path = self._write(data, name="smoke-11111111111.json")
        with self.assertRaises(rnr.RecoveryError):
            rnr.validate_result(path, BENCH_ID, "smoke", MIN_RUN_AT)

    def test_validates_provenance_identity(self) -> None:
        path = self._write(
            provenance_payload(BENCH_ID, "smoke"), name="provenance-smoke.json"
        )
        rnr.validate_provenance(path, BENCH_ID, "smoke", _DEFAULT_PACKAGE)
        cases = {
            "truncated": lambda data: data.pop("environment"),
            "nested": lambda data: data["dataset"].pop("files"),
            "timestamp": lambda data: data["run"].update(started_at="invalid"),
            "failure": lambda data: data["run"].update(failure={"exit_code": 1, "message": "failed"}),
            "runtime": lambda data: data["benchmark"]["parameters"].update(runtime_source="source"),
            **{
                field: lambda data, key=field: data["benchmark"]["parameters"].pop("package_" + key)
                for field in _DEFAULT_PACKAGE
            },
            "schema": lambda data: data.__setitem__("schema", "wrong"),
            "benchmark": lambda data: data["benchmark"].__setitem__("id", "other"),
            "benchmark_shape": lambda data: data.__setitem__("benchmark", []),
            "run_id": lambda data: data["run"].__setitem__("id", "999"),
            "run_shape": lambda data: data.__setitem__("run", []),
            "status": lambda data: data["run"].__setitem__("status", "failure"),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                data = provenance_payload(BENCH_ID, "smoke")
                mutate(data)
                with self.assertRaises(rnr.RecoveryError):
                    rnr.validate_provenance(
                        self._write(data, name=f"{label}.json"), BENCH_ID, "smoke", _DEFAULT_PACKAGE
                    )


class DownloadArtifactTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    @staticmethod
    def _zip_bytes(member: str, data: str = '{"ok": true}') -> bytes:
        import io

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(member, data)
        return buffer.getvalue()

    def test_downloads_and_safely_extracts_artifact(self) -> None:
        archive_bytes = self._zip_bytes("smoke/openms/smoke-1.json")

        def fake_run(command, stdout, stderr, check):
            stdout.write(archive_bytes)
            return subprocess.CompletedProcess(command, 0, b"", b"")

        with mock.patch.object(rnr.subprocess, "run", side_effect=fake_run) as run:
            result = rnr.download_artifact(
                "OpenMS/OpenMS-benchmarking",
                BENCH_ID,
                {"id": 123, "name": "untrusted-name"},
                self.tmp,
            )

        self.assertEqual(
            run.call_args.args[0],
            [
                "gh",
                "api",
                "repos/OpenMS/OpenMS-benchmarking/actions/artifacts/123/zip",
            ],
        )
        self.assertEqual(
            (result / "smoke/openms/smoke-1.json").read_text(encoding="utf-8"),
            '{"ok": true}',
        )
        self.assertFalse((self.tmp / "artifact-123.zip").exists())

    def test_rejects_invalid_artifact_ids_before_download(self) -> None:
        for artifact_id in (None, True, 0, -1, "../123", "invalid"):
            with self.subTest(artifact_id=artifact_id):
                with mock.patch.object(rnr.subprocess, "run") as run:
                    with self.assertRaises(rnr.RecoveryError):
                        rnr.download_artifact(
                            "OpenMS/OpenMS-benchmarking",
                            BENCH_ID,
                            {"id": artifact_id},
                            self.tmp,
                        )
                    run.assert_not_called()

    def test_download_rejects_unsafe_zip_before_extraction(self) -> None:
        archive_bytes = self._zip_bytes("../outside.json")

        def fake_run(command, stdout, stderr, check):
            stdout.write(archive_bytes)
            return subprocess.CompletedProcess(command, 0, b"", b"")

        with mock.patch.object(rnr.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(rnr.RecoveryError):
                rnr.download_artifact(
                    "OpenMS/OpenMS-benchmarking",
                    BENCH_ID,
                    {"id": 124},
                    self.tmp,
                )

        self.assertFalse((self.tmp / "outside.json").exists())
        self.assertFalse((self.tmp / "artifact-124.zip").exists())

    def test_download_failure_reports_error_and_cleans_zip(self) -> None:
        def fake_run(command, stdout, stderr, check):
            return subprocess.CompletedProcess(
                command, 1, b"", b"authentication failed"
            )

        with mock.patch.object(rnr.subprocess, "run", side_effect=fake_run):
            with self.assertRaisesRegex(
                rnr.RecoveryError, "authentication failed"
            ):
                rnr.download_artifact(
                    "OpenMS/OpenMS-benchmarking",
                    BENCH_ID,
                    {"id": 125},
                    self.tmp,
                )

        self.assertFalse((self.tmp / "artifact-125.zip").exists())

class ArtifactSelectionTest(unittest.TestCase):
    def test_retry_ignores_diagnostics_but_requires_a_successful_artifact(self):
        artifacts = [
            {"name": "benchmark-results-abc", "id": 1},
            {"name": "benchmark-openswath-diagnostics-abc", "id": 2},
        ]
        with self.assertRaises(rnr.RecoveryError):
            rnr.select_artifacts(artifacts)
        artifacts.append({"name": "benchmark-openswath-abc", "id": 3})
        self.assertEqual(rnr.select_artifacts(artifacts)["openswath_dia"]["id"], 3)

    def test_requires_exactly_one_of_each(self) -> None:
        ok = [
            {"name": "benchmark-results-abc", "id": 1, "expired": False},
            {"name": "benchmark-openswath-abc", "id": 2, "expired": False},
            {"name": "benchmark-report-abc", "id": 3, "expired": False},
        ]
        selected = rnr.select_artifacts(ok)
        self.assertEqual(selected["smoke"]["id"], 1)
        self.assertEqual(selected["openswath_dia"]["id"], 2)

    def test_expired_and_duplicate_fail(self) -> None:
        expired = [
            {"name": "benchmark-results-abc", "id": 1, "expired": True},
            {"name": "benchmark-openswath-abc", "id": 2, "expired": False},
        ]
        with self.assertRaises(rnr.RecoveryError):
            rnr.select_artifacts(expired)
        duplicate = [
            {"name": "benchmark-results-abc", "id": 1, "expired": False},
            {"name": "benchmark-results-def", "id": 2, "expired": False},
            {"name": "benchmark-openswath-abc", "id": 3, "expired": False},
        ]
        with self.assertRaises(rnr.RecoveryError):
            rnr.select_artifacts(duplicate)


class RecoveryFlowTest(unittest.TestCase):
    """End-to-end dry run and apply against a temporary git repository."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "Test")
        (self.repo / "README.md").write_text("seed\n", encoding="utf-8")
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "-qm", "init")
        git(self.repo, "branch", "benchmark-results")

        # A local bare repository stands in for origin, so the fetch-based
        # freshness checks run for real without any network access.
        self.origin = self.tmp / "origin.git"
        subprocess.run(["git", "init", "--bare", "-q", str(self.origin)], check=True)
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "push", "-q", "origin", "main", "benchmark-results")
        git(self.repo, "fetch", "-q", "origin")
        self.staging = self.tmp / "staging"
        # Per-benchmark package override, used by the package-pair tests below.
        self.package_overrides: dict[str, object] = {}
        self.provenance_mode = "none"

        self._patches = [
            mock.patch.object(rnr, "list_artifacts", side_effect=self._artifacts),
            mock.patch.object(rnr, "download_artifact", side_effect=self._download),
        ]
        for patcher in self._patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    # -- fakes -------------------------------------------------------------
    @staticmethod
    def _artifacts(repo, run_id):
        return [
            {"name": "benchmark-results-abc", "id": 1, "expired": False},
            {"name": "benchmark-openswath-abc", "id": 2, "expired": False},
            {"name": "benchmark-report-abc", "id": 3, "expired": False},
        ]

    def _download(self, repo, run_id, artifact, workdir):
        dest = Path(workdir) / artifact["name"]
        dest.mkdir(parents=True, exist_ok=True)
        if artifact["name"].startswith("benchmark-results"):
            rel = Path("smoke") / "openms" / f"smoke-{run_id}.json"
            benchmark = "smoke"
        else:
            rel = Path("openswath_dia") / "openms" / f"openswath_dia-{run_id}.json"
            benchmark = "openswath_dia"
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        (dest / rel).write_text(
            json.dumps(payload(run_id, benchmark, package=self.package_overrides.get(benchmark, _DEFAULT))),
            encoding="utf-8",
        )
        write_manifest = self.provenance_mode in ("both", "mismatch", "truncated")
        if self.provenance_mode == "smoke-only":
            write_manifest = benchmark == "smoke"
        if write_manifest:
            manifest_name, _manifest_dir = rnr.PROVENANCE_FILES[benchmark]
            manifest_run_id = run_id
            if self.provenance_mode == "mismatch" and benchmark == "openswath_dia":
                manifest_run_id = "999"
            manifest = provenance_payload(manifest_run_id, benchmark)
            if self.provenance_mode == "truncated" and benchmark == "openswath_dia":
                del manifest["sources"], manifest["dataset"], manifest["environment"]
                manifest["benchmark"] = {"id": benchmark}
                manifest["run"] = {"id": run_id, "status": "success"}
            (dest / manifest_name).write_text(
                json.dumps(manifest),
                encoding="utf-8",
            )
        # Decoy that must be ignored by discovery.
        (dest / "tools").mkdir(exist_ok=True)
        (dest / "tools" / f"smoke-{run_id}.json").write_text("{}", encoding="utf-8")
        return dest

    def _args(self, *extra: str, run_id: str = BENCH_ID) -> list[str]:
        return [
            "--repo-dir",
            str(self.repo),
            "--staging-dir",
            str(self.staging),
            "--runs",
            run_id,
            *extra,
        ]

    # -- tests -------------------------------------------------------------
    def test_dry_run_stages_but_does_not_touch_the_repo(self) -> None:
        before = git(self.repo, "rev-list", "--count", "HEAD").strip()
        self.assertEqual(rnr.main(self._args()), 0)
        self.assertEqual(git(self.repo, "rev-list", "--count", "HEAD").strip(), before)
        self.assertEqual(git(self.repo, "status", "--porcelain").strip(), "")
        staged = self.staging / "validated"
        self.assertTrue((staged / "openms" / f"smoke-{BENCH_ID}.json").is_file())
        self.assertTrue(
            (staged / "openswath_dia" / "openms" / f"openswath_dia-{BENCH_ID}.json").is_file()
        )

    # -- package-pair contract (parity with the nightly persistence guard) ---
    def _assert_pair_rejected(self) -> None:
        """A bad pair fails closed before staging, committing, or recovery."""
        before = git(self.repo, "rev-list", "--count", "HEAD").strip()
        self.assertEqual(rnr.main(self._args()), 1)
        self.assertEqual(git(self.repo, "rev-list", "--count", "HEAD").strip(), before)
        self.assertEqual(git(self.repo, "status", "--porcelain").strip(), "")
        self.assertFalse((self.repo / "openms" / f"smoke-{BENCH_ID}.json").exists())
        self.assertFalse(
            (self.repo / "openswath_dia" / "openms" / f"openswath_dia-{BENCH_ID}.json").exists()
        )
        staged = self.staging / "validated"
        self.assertFalse((staged / "openms" / f"smoke-{BENCH_ID}.json").exists())
        self.assertFalse(
            (staged / "openswath_dia" / "openms" / f"openswath_dia-{BENCH_ID}.json").exists()
        )

    def test_new_format_run_commits_results_and_manifests_atomically(self) -> None:
        self.provenance_mode = "both"
        git(self.repo, "switch", "-q", "benchmark-results")
        self.assertEqual(rnr.main(self._args("--apply", run_id=NEW_BENCH_ID)), 0)
        expected = (
            f"openms/smoke-{NEW_BENCH_ID}.json",
            f"openswath_dia/openms/openswath_dia-{NEW_BENCH_ID}.json",
            f"provenance/smoke/{NEW_BENCH_ID}.json",
            f"provenance/openswath_dia/{NEW_BENCH_ID}.json",
        )
        for rel in expected:
            self.assertTrue((self.repo / rel).is_file(), rel)
        committed = {
            line
            for line in git(self.repo, "show", "--format=", "--name-only", "HEAD").splitlines()
            if line
        }
        self.assertEqual(committed, set(expected))
        body = git(self.repo, "log", "-1", "--format=%b")
        self.assertIn(f"Imported benchmark run {NEW_BENCH_ID}", body)
        self.assertNotIn("failed to persist", body)
        self.assertIn("contents unmodified", body)

    def test_rejects_truncated_manifest_before_staging(self) -> None:
        self.provenance_mode = "truncated"
        self._assert_pair_rejected()

    def test_rejects_different_package_in_both_manifests(self) -> None:
        self.provenance_mode = "both"
        self.package_overrides["smoke"] = self.package_overrides["openswath_dia"] = dict(
            _DEFAULT_PACKAGE, sha256="1" * 64
        )
        self._assert_pair_rejected()

    def test_rejects_single_missing_provenance_manifest(self) -> None:
        self.provenance_mode = "smoke-only"
        self._assert_pair_rejected()

    def test_rejects_mismatched_provenance(self) -> None:
        self.provenance_mode = "mismatch"
        self._assert_pair_rejected()

    def test_unrecognized_run_cannot_use_legacy_two_file_contract(self) -> None:
        self.assertEqual(rnr.main(self._args(run_id=NEW_BENCH_ID)), 1)
        staged = self.staging / "validated"
        self.assertFalse((staged / "openms" / f"smoke-{NEW_BENCH_ID}.json").exists())

    def test_rejects_mismatched_package_pair(self) -> None:
        self.package_overrides["openswath_dia"] = dict(_DEFAULT_PACKAGE, sha256="1" * 64)
        self._assert_pair_rejected()

    def test_rejects_missing_package_object(self) -> None:
        self.package_overrides["smoke"] = _OMIT
        self._assert_pair_rejected()

    def test_rejects_null_package_object(self) -> None:
        self.package_overrides["openswath_dia"] = None
        self._assert_pair_rejected()

    def test_rejects_empty_package_field(self) -> None:
        self.package_overrides["smoke"] = dict(_DEFAULT_PACKAGE, archive_dir="")
        self._assert_pair_rejected()

    def test_rejects_missing_package_field(self) -> None:
        partial = dict(_DEFAULT_PACKAGE)
        del partial["sha256"]
        self.package_overrides["openswath_dia"] = partial
        self._assert_pair_rejected()

    def test_rejects_non_string_package_field(self) -> None:
        self.package_overrides["openswath_dia"] = dict(_DEFAULT_PACKAGE, date=True)
        self._assert_pair_rejected()

    def test_accepts_unknown_extra_package_keys(self) -> None:
        extra = dict(_DEFAULT_PACKAGE, bytes=12345)
        self.package_overrides["smoke"] = extra
        self.package_overrides["openswath_dia"] = extra
        self.assertEqual(rnr.main(self._args()), 0)
        self.assertTrue(
            (self.staging / "validated" / "openms" / f"smoke-{BENCH_ID}.json").is_file()
        )

    def test_apply_commits_one_commit_with_both_files(self) -> None:
        git(self.repo, "switch", "-q", "benchmark-results")
        self.assertEqual(rnr.main(self._args("--apply")), 0)
        self.assertTrue((self.repo / "openms" / f"smoke-{BENCH_ID}.json").is_file())
        self.assertTrue(
            (self.repo / "openswath_dia" / "openms" / f"openswath_dia-{BENCH_ID}.json").is_file()
        )
        self.assertEqual(git(self.repo, "status", "--porcelain").strip(), "")
        self.assertEqual(git(self.repo, "rev-list", "--count", "HEAD").strip(), "2")
        subject = git(self.repo, "log", "-1", "--format=%s").strip()
        self.assertIn(f"benchmark run {BENCH_ID}", subject)
        body = git(self.repo, "log", "-1", "--format=%b")
        self.assertIn(f"Nightly run #{rnr.NIGHTLY_BY_BENCH[BENCH_ID]} failed to persist", body)
        self.assertIn("contents unmodified", body)

    def test_apply_requires_the_data_branch_checked_out(self) -> None:
        self.assertEqual(rnr.main(self._args("--apply")), 2)

    def test_apply_requires_a_clean_tree(self) -> None:
        git(self.repo, "switch", "-q", "benchmark-results")
        (self.repo / "dirty.txt").write_text("x", encoding="utf-8")
        self.assertEqual(rnr.main(self._args("--apply")), 2)

    def test_missing_local_branch_is_a_usage_error(self) -> None:
        git(self.repo, "branch", "-D", "benchmark-results")
        git(self.repo, "switch", "-q", "-c", "other")
        self.assertEqual(rnr.main(self._args("--apply")), 2)

    def test_collision_on_branch_refuses_to_overwrite(self) -> None:
        git(self.repo, "switch", "-q", "benchmark-results")
        target = self.repo / "openms" / f"smoke-{BENCH_ID}.json"
        target.parent.mkdir(parents=True)
        target.write_text('{"keep": "me"}', encoding="utf-8")
        # Committed collision: the clean-tree requirement passes and the
        # collision guard is what refuses the import.
        git(self.repo, "add", f"openms/smoke-{BENCH_ID}.json")
        git(self.repo, "commit", "-qm", "existing result")
        self.assertEqual(rnr.main(self._args("--apply")), 1)
        self.assertEqual(target.read_text(encoding="utf-8"), '{"keep": "me"}')

    def test_collision_on_main_ref_refuses(self) -> None:
        # Historical results live under benchmark/results/ on main (not at the
        # data branch's layout), so that is the path the guard must check.
        historical = "benchmark/results/openms/smoke-999.json"
        git(self.repo, "switch", "-q", "main")
        target = self.repo / historical
        target.parent.mkdir(parents=True)
        target.write_text("{}", encoding="utf-8")
        git(self.repo, "add", historical)
        git(self.repo, "commit", "-qm", "historical result")
        rel = "openms/smoke-999.json"
        self.assertEqual(rnr.main_result_path(rel), historical)
        self.assertTrue(rnr.path_on_ref(self.repo, "refs/heads/main", historical))
        with self.assertRaises(rnr.RecoveryError) as ctx:
            rnr.ensure_no_collision(self.repo, [rel])
        self.assertIn(historical, str(ctx.exception))

    def test_collision_on_fetched_origin_main_refuses_when_local_main_is_stale(self) -> None:
        rel = "openms/smoke-777.json"
        historical = "benchmark/results/openms/smoke-777.json"
        git(self.repo, "switch", "-q", "main")
        target = self.repo / historical
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}", encoding="utf-8")
        git(self.repo, "add", historical)
        git(self.repo, "commit", "-qm", "upstream only")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "reset", "-q", "--hard", "HEAD~1")  # local main now stale
        git(self.repo, "fetch", "-q", "origin")
        self.assertFalse(rnr.path_on_ref(self.repo, "refs/heads/main", historical))
        self.assertTrue(
            rnr.path_on_ref(self.repo, "refs/remotes/origin/main", historical)
        )
        with self.assertRaises(rnr.RecoveryError):
            rnr.ensure_no_main_collision(self.repo, [rel])

    def test_wrong_path_on_main_is_not_mistaken_for_the_guard(self) -> None:
        # A file at the data-branch layout on main is not a historical result,
        # so it must neither satisfy nor trigger the benchmark/results/ guard.
        git(self.repo, "switch", "-q", "main")
        wrong = self.repo / "openms" / "smoke-888.json"
        wrong.parent.mkdir(parents=True)
        wrong.write_text("{}", encoding="utf-8")
        git(self.repo, "add", "openms/smoke-888.json")
        git(self.repo, "commit", "-qm", "same name, wrong path")
        rnr.ensure_no_main_collision(self.repo, ["openms/smoke-888.json"])

        # The correctly placed historical result for another run is still caught.
        historical = "benchmark/results/openms/smoke-889.json"
        target = self.repo / historical
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}", encoding="utf-8")
        git(self.repo, "add", historical)
        git(self.repo, "commit", "-qm", "historical result")
        rnr.ensure_no_main_collision(self.repo, ["openms/smoke-888.json"])
        with self.assertRaises(rnr.RecoveryError) as ctx:
            rnr.ensure_no_main_collision(self.repo, ["openms/smoke-889.json"])
        self.assertIn(historical, str(ctx.exception))

    def test_partial_import_resumes_without_duplicating(self) -> None:
        other = "42442257487"
        git(self.repo, "switch", "-q", "benchmark-results")
        args = [
            "--repo-dir",
            str(self.repo),
            "--staging-dir",
            str(self.staging),
            "--runs",
            f"{BENCH_ID},{other}",
            "--apply",
        ]

        real_git = rnr.git

        def failing_git(repo_dir, *cmd, check=True):
            if cmd and cmd[0] == "commit" and other in " ".join(cmd):
                raise rnr.RecoveryError("simulated commit failure")
            return real_git(repo_dir, *cmd, check=check)

        with mock.patch.object(rnr, "git", side_effect=failing_git):
            self.assertEqual(rnr.main(args), 1)

        # The failed run was rolled back, so the checkout is clean and only the
        # first run is committed.
        self.assertEqual(git(self.repo, "status", "--porcelain").strip(), "")
        self.assertEqual(git(self.repo, "rev-list", "--count", "HEAD").strip(), "2")
        self.assertTrue((self.repo / "openms" / f"smoke-{BENCH_ID}.json").is_file())
        self.assertFalse((self.repo / "openms" / f"smoke-{other}.json").exists())

        # Re-running the same selection skips the completed run and imports the
        # remaining one exactly once.
        self.assertEqual(rnr.main(args), 0)
        self.assertEqual(git(self.repo, "rev-list", "--count", "HEAD").strip(), "3")
        self.assertTrue((self.repo / "openms" / f"smoke-{other}.json").is_file())
        subjects = git(self.repo, "log", "--format=%s").splitlines()
        self.assertEqual(sum(BENCH_ID in subject for subject in subjects), 1)
        self.assertEqual(sum(other in subject for subject in subjects), 1)

    def test_unreachable_remote_fails_closed_before_writing(self) -> None:
        git(self.repo, "switch", "-q", "benchmark-results")
        commits = git(self.repo, "rev-list", "--count", "HEAD").strip()
        git(self.repo, "remote", "set-url", "origin", str(self.tmp / "missing.git"))
        self.assertEqual(rnr.main(self._args("--apply")), 1)
        self.assertEqual(git(self.repo, "rev-list", "--count", "HEAD").strip(), commits)
        self.assertEqual(git(self.repo, "status", "--porcelain").strip(), "")

    def test_stale_local_data_branch_is_refused(self) -> None:
        git(self.repo, "switch", "-q", "benchmark-results")
        git(self.repo, "switch", "-q", "main")
        (self.repo / "upstream.txt").write_text("x", encoding="utf-8")
        git(self.repo, "add", "upstream.txt")
        git(self.repo, "commit", "-qm", "remote moved ahead")
        git(self.repo, "push", "-q", "origin", "main:benchmark-results")
        git(self.repo, "switch", "-q", "benchmark-results")
        commits = git(self.repo, "rev-list", "--count", "HEAD").strip()
        self.assertEqual(rnr.main(self._args("--apply")), 1)
        self.assertEqual(git(self.repo, "rev-list", "--count", "HEAD").strip(), commits)
        self.assertEqual(git(self.repo, "status", "--porcelain").strip(), "")


class CliValidationTest(unittest.TestCase):
    def test_all_built_in_runs_use_the_legacy_contract(self) -> None:
        self.assertEqual(
            set(rnr.NIGHTLY_BY_BENCH),
            set(rnr.LEGACY_RUNS_WITHOUT_PROVENANCE),
        )

    def test_valid_nightly_values_parse(self) -> None:
        self.assertEqual(rnr.parse_nightly("37, 38"), {37, 38})

    def test_invalid_nightly_values_are_usage_errors(self) -> None:
        for value in ("abc", "37.5", "37,abc", " ", ""):
            with self.subTest(value=value):
                stderr = io.StringIO()
                with mock.patch.object(rnr, "git") as git_call:
                    with contextlib.redirect_stderr(stderr):
                        result = rnr.main(["--nightly", value])

                self.assertEqual(result, 2)
                self.assertIn("invalid --nightly value", stderr.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())
                git_call.assert_not_called()

    def test_invalid_min_run_at_is_a_usage_error(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(rnr, "git") as git_call:
            with contextlib.redirect_stderr(stderr):
                result = rnr.main(["--min-run-at", "nope"])

        self.assertEqual(result, 2)
        self.assertIn("invalid --min-run-at value", stderr.getvalue())
        self.assertIn("nope", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())
        git_call.assert_not_called()

    def test_invalid_run_ids_are_usage_errors(self) -> None:
        for value in ("abc", "0", "-1", "1.5", "1,,2", "9" * 19, ""):
            with self.subTest(value=value):
                stderr = io.StringIO()
                with mock.patch.object(rnr, "git") as git_call:
                    with contextlib.redirect_stderr(stderr):
                        result = rnr.main(["--runs", value])
                self.assertEqual(result, 2)
                self.assertIn("invalid --runs", stderr.getvalue())
                git_call.assert_not_called()

    def test_duplicate_run_ids_fail_before_artifact_discovery(self) -> None:
        stderr = io.StringIO()

        with mock.patch.object(rnr, "list_artifacts") as list_artifacts:
            with contextlib.redirect_stderr(stderr):
                result = rnr.main(["--runs", f"{BENCH_ID},{BENCH_ID}"])

        self.assertEqual(result, 2)
        self.assertIn("duplicate benchmark run id(s)", stderr.getvalue())
        self.assertIn(BENCH_ID, stderr.getvalue())
        list_artifacts.assert_not_called()

if __name__ == "__main__":
    unittest.main(verbosity=2)
