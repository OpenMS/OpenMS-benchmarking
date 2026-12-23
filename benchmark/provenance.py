#!/usr/bin/env python3
"""Write the versioned provenance manifest for one benchmark run."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "openms-benchmarking/provenance/v1"
EXPECTED_TOOLS = {
    "smoke": (
        "FileConverter",
        "CometAdapter",
        "DecoyDatabase",
        "PercolatorAdapter",
        "comet_engine",
        "percolator_engine",
    ),
    "openswath_dia": ("openswath",),
    "prose_peptdeep": ("prose",),
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _known(value: str | None) -> str | None:
    value = (value or "").strip()
    return None if not value or value.lower() == "unknown" else value


def _commit(value: str | None) -> str | None:
    value = _known(value)
    return value if value and re.fullmatch(r"[0-9a-fA-F]{40}", value) else None


def _git_commit(repo: Path) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    return _commit(proc.stdout) if proc.returncode == 0 else None


def _key_values(values: list[str]) -> dict[str, str | None]:
    parsed: dict[str, str | None] = {}
    for value in values:
        key, separator, item = value.partition("=")
        if not separator or not key:
            raise ValueError(f"expected NAME=VALUE, got {value!r}")
        if key in parsed:
            raise ValueError(f"duplicate key: {key}")
        parsed[key] = _known(item)
    return parsed


def _definition(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _dataset_files(values: list[str]) -> list[dict]:
    files = []
    for value in values:
        name, separator, raw_path = value.partition("=")
        if not separator or not name:
            raise ValueError(f"expected NAME=PATH, got {value!r}")
        path = Path(raw_path)
        item = {"name": name, "file": path.name or None, "bytes": None, "sha256": None}
        try:
            file_stat = path.stat()
        except OSError:
            files.append(item)
            continue
        if not stat.S_ISREG(file_stat.st_mode):
            files.append(item)
            continue
        item["bytes"] = file_stat.st_size
        digest = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            files.append(item)
            continue
        item["sha256"] = digest.hexdigest()
        files.append(item)
    return files


def _tool_versions(metadata_file: Path | None, benchmark: str) -> dict[str, str | None]:
    tools = {name: None for name in EXPECTED_TOOLS.get(benchmark, ())}
    if metadata_file is None:
        return tools
    try:
        if not metadata_file.is_file():
            return tools
        lines = metadata_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return tools
    for line in lines:
        key, separator, value = line.partition("=")
        if separator and key.endswith("_version"):
            tools[key.removesuffix("_version")] = _known(value)
    return tools


def build_manifest(
    *,
    benchmark: str,
    definition_path: Path,
    dataset_id: str | None,
    dataset_revision: str | None,
    dataset_files: list[str],
    parameters: list[str],
    metadata_file: Path | None,
    openms_commit: str | None,
    benchmarking_repo: Path,
    started_at: str,
    completed_at: str,
    run_id: str | None,
    status: str,
    exit_code: int,
    failure_message: str | None,
) -> dict:
    failure = None
    if status == "failure":
        failure = {
            "exit_code": exit_code,
            "message": _known(failure_message) or f"benchmark runner exited with code {exit_code}",
        }
    dependencies = {
        "tools": _tool_versions(metadata_file, benchmark),
        "python_packages": {},
    }

    return {
        "schema": SCHEMA,
        "sources": {
            "openms": {"repository": "https://github.com/OpenMS/OpenMS", "commit": _commit(openms_commit)},
            "openms_benchmarking": {
                "repository": "https://github.com/OpenMS/OpenMS-benchmarking",
                "commit": _git_commit(benchmarking_repo),
            },
        },
        "benchmark": {
            "id": benchmark,
            "definition": _definition(definition_path),
            "parameters": _key_values(parameters),
        },
        "dataset": {
            "id": _known(dataset_id),
            "revision": _known(dataset_revision),
            "files": _dataset_files(dataset_files),
        },
        "run": {
            "id": _known(run_id),
            "started_at": started_at,
            "completed_at": completed_at,
            "status": status,
            "failure": failure,
        },
        "environment": {
            "operating_system": {
                "name": _known(platform.system()),
                "release": _known(platform.release()),
            },
            "architecture": _known(platform.machine()),
            "python": {
                "implementation": _known(platform.python_implementation()),
                "version": _known(platform.python_version()),
            },
            "dependencies": dependencies,
        },
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--benchmark", required=True)
    parser.add_argument("--definition", type=Path, required=True)
    parser.add_argument("--dataset-id", default="")
    parser.add_argument("--dataset-revision", default="")
    parser.add_argument("--dataset-file", action="append", default=[])
    parser.add_argument("--parameter", action="append", default=[])
    parser.add_argument("--metadata-file", type=Path)
    parser.add_argument("--openms-commit", default="")
    parser.add_argument("--benchmarking-repo", type=Path, required=True)
    parser.add_argument("--started-at", required=True)
    parser.add_argument("--run-id", default="")
    parser.add_argument("--status", choices=("success", "failure"), required=True)
    parser.add_argument("--exit-code", type=int, required=True)
    parser.add_argument("--failure-message", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        manifest = build_manifest(
            benchmark=args.benchmark,
            definition_path=args.definition,
            dataset_id=args.dataset_id,
            dataset_revision=args.dataset_revision,
            dataset_files=args.dataset_file,
            parameters=args.parameter,
            metadata_file=args.metadata_file,
            openms_commit=args.openms_commit,
            benchmarking_repo=args.benchmarking_repo,
            started_at=args.started_at,
            completed_at=_utc_now(),
            run_id=args.run_id or os.environ.get("GITHUB_RUN_ID"),
            status=args.status,
            exit_code=args.exit_code,
            failure_message=args.failure_message,
        )
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot create provenance manifest: {exc}", file=sys.stderr)
        return 2
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        print(f"ERROR: cannot write provenance manifest: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
