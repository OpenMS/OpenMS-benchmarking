#!/usr/bin/env python3
"""Assemble the complete benchmark result tree used by CI and local reports."""

import argparse
import filecmp
import os
import shutil
import sys
import tempfile
from pathlib import Path

FAMILIES = ("openms", "openswath_dia/openms")


class AssemblyError(Exception):
    """The requested result sources cannot be assembled safely."""


def _json_files(directory):
    return sorted(path for path in directory.rglob("*.json") if path.is_file())


def _overlaps(left, right):
    return left == right or left in right.parents or right in left.parents


def assemble_results(history_dir, generated_dir, out_dir):
    """Merge historical, generated, and tool results into one result tree."""
    history_dir = Path(history_dir).resolve()
    generated_dir = Path(generated_dir).resolve()
    requested_out = Path(out_dir)
    if requested_out.is_symlink():
        raise AssemblyError(f"output directory must not be a symlink: {requested_out}")
    out_dir = requested_out.resolve()

    for source in (history_dir, generated_dir):
        if _overlaps(source, out_dir):
            raise AssemblyError(
                f"output directory {out_dir} must not overlap source {source}"
            )

    generated_by_family = {}
    for family in FAMILIES:
        source = generated_dir / family
        if not source.is_dir():
            raise AssemblyError(
                f"{source} is missing: branch 'benchmark-results' must contain "
                f"generated results at {family}/"
            )
        generated_by_family[family] = _json_files(source)

    tools_dir = history_dir / "tools"
    if not tools_dir.is_dir():
        raise AssemblyError(
            f"{tools_dir} is missing; the local tool-reference JSONs must stay on main"
        )

    generated_counts = {
        family: len(generated_by_family[family]) for family in FAMILIES
    }
    if any(count == 0 for count in generated_counts.values()):
        raise AssemblyError(
            "branch 'benchmark-results' holds no usable history "
            f"(smoke={generated_counts['openms']}, "
            f"openswath={generated_counts['openswath_dia/openms']}); "
            "refusing to publish an empty report"
        )

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(
        tempfile.mkdtemp(prefix=f".{out_dir.name}.", dir=out_dir.parent)
    )
    history_total = 0
    generated_total = 0
    identical_duplicates = 0

    try:
        for family in FAMILIES:
            history_source = history_dir / family
            history_files = (
                _json_files(history_source) if history_source.is_dir() else []
            )
            if not history_source.is_dir():
                print(
                    f"{history_source} holds no historical results on main; "
                    f"{family} keeps the data branch's runs only"
                )
            generated_files = generated_by_family[family]
            print(
                f"source counts for {family}: main history={len(history_files)}, "
                f"benchmark-results={len(generated_files)}"
            )
            history_total += len(history_files)
            generated_total += len(generated_files)

            for source_dir, files in (
                (history_source, history_files),
                (generated_dir / family, generated_files),
            ):
                for source in files:
                    relative = Path(family) / source.relative_to(source_dir)
                    destination = staging / relative
                    if destination.exists():
                        if filecmp.cmp(source, destination, shallow=False):
                            identical_duplicates += 1
                            print(
                                "duplicate result with identical contents at "
                                f"{relative.as_posix()}; keeping one copy"
                            )
                            continue
                        raise AssemblyError(
                            f"conflicting result at {relative.as_posix()}: {source} "
                            "differs from the copy already assembled; refusing to "
                            "publish a report that would silently pick one"
                        )
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)

        shutil.copytree(tools_dir, staging / "tools")
        smoke = len(list((staging / "openms").glob("smoke-*.json")))
        openswath = len(
            list((staging / "openswath_dia" / "openms").glob("openswath_dia-*.json"))
        )
        tools = len(_json_files(staging / "tools"))

        if out_dir.exists():
            shutil.rmtree(out_dir)
        os.replace(staging, out_dir)
        print(
            f"assembled {smoke} smoke run(s), {openswath} openswath run(s), "
            f"{tools} tool reference(s)"
        )
        print(
            f"sources: main history={history_total} file(s), "
            f"benchmark-results={generated_total} file(s), "
            f"identical duplicate(s) collapsed={identical_duplicates}"
        )
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Assemble the complete result tree used by the Pages dashboard"
    )
    parser.add_argument(
        "--history-dir", default="benchmark/results",
        help="main checkout result directory (default: benchmark/results)",
    )
    parser.add_argument(
        "--generated-dir", default="benchmark-data",
        help="benchmark-results branch checkout (default: benchmark-data)",
    )
    parser.add_argument(
        "--out-dir", default="site-results",
        help="assembled result directory (default: site-results)",
    )
    args = parser.parse_args(argv)
    try:
        assemble_results(args.history_dir, args.generated_dir, args.out_dir)
    except (AssemblyError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
