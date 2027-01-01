#!/usr/bin/env python3
"""Assemble the complete benchmark result tree used by CI and local reports."""

import argparse
import filecmp
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

# Result family -> file name pattern of the runs the renderer consumes.
RESULT_PATTERNS = {
    "openms": "smoke-*.json",
    "openswath_dia/openms": "openswath_dia-*.json",
}
FAMILIES = tuple(RESULT_PATTERNS)


class AssemblyError(Exception):
    """The requested result sources cannot be assembled safely."""


def _json_files(directory):
    return sorted(path for path in directory.rglob("*.json") if path.is_file())


def _count_runs(root, family):
    """Count a family's result files: direct children matching its pattern."""
    matches = (root / family).glob(RESULT_PATTERNS[family])
    return sum(1 for path in matches if path.is_file())


def _overlaps(left, right):
    return left == right or left in right.parents or right in left.parents


def _is_link_or_junction(path):
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        return is_junction()
    if os.name == "nt":
        try:
            attributes = getattr(path.lstat(), "st_file_attributes", 0)
        except FileNotFoundError:
            return False
        except OSError:
            return True
        reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return bool(attributes & reparse_point)
    return False


def _make_tree_writable(root):
    """Allow a copied tree to be replaced even if its source was read only."""
    if _is_link_or_junction(root):
        return
    for directory, dirnames, filenames in os.walk(
        root, topdown=True, followlinks=False
    ):
        directory = Path(directory)
        directory.chmod(directory.stat().st_mode | stat.S_IWUSR)
        dirnames[:] = [
            name
            for name in dirnames
            if not _is_link_or_junction(directory / name)
        ]
        for name in filenames:
            path = directory / name
            if os.name == "nt" and not _is_link_or_junction(path):
                path_stat = path.stat()
                if path_stat.st_nlink == 1:
                    path.chmod(path_stat.st_mode | stat.S_IWUSR)


def _install_output(staging, out_dir):
    """Install staging, restoring the previous output if installation fails."""
    backup = None
    if out_dir.exists():
        backup = Path(
            tempfile.mkdtemp(prefix=f".{out_dir.name}.previous.", dir=out_dir.parent)
        )
        backup.rmdir()
        os.replace(out_dir, backup)
    try:
        os.replace(staging, out_dir)
    except OSError as install_error:
        if backup is not None:
            try:
                os.replace(backup, out_dir)
            except OSError as restore_error:
                raise AssemblyError(
                    f"could not install {out_dir} or restore its previous tree; "
                    f"the previous tree remains at {backup}: {restore_error}"
                ) from install_error
        raise
    if backup is not None:
        _make_tree_writable(backup)
        shutil.rmtree(backup)


def assemble_results(history_dir, generated_dir, out_dir):
    """Merge historical, generated, and tool results into one result tree."""
    history_dir = Path(history_dir).resolve()
    generated_dir = Path(generated_dir).resolve()
    requested_out = Path(out_dir)
    if _is_link_or_junction(requested_out):
        raise AssemblyError(
            f"output directory must not be a symlink or junction: {requested_out}"
        )
    if requested_out.exists() and not requested_out.is_dir():
        raise AssemblyError(f"output directory must be a directory: {requested_out}")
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
    # Like the renderer, accept only visible files directly in tools/.
    tool_files = [
        path
        for path in tools_dir.glob("*.json")
        if path.is_file() and not path.name.startswith(".")
    ]
    if not tool_files:
        raise AssemblyError(f"{tools_dir} contains no tool-reference JSONs")

    # Count only result files, not every JSON: a stray notes.json or manifest
    # must not mask an empty run history.
    generated_counts = {
        family: _count_runs(generated_dir, family) for family in FAMILIES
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
        _make_tree_writable(staging / "tools")
        smoke = _count_runs(staging, "openms")
        openswath = _count_runs(staging, "openswath_dia/openms")
        tools = len(tool_files)

        _install_output(staging, out_dir)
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
            _make_tree_writable(staging)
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
