#!/usr/bin/env python3
"""
Validate benchmark definition files.

Checks that:
- All definition files are valid JSON
- IDs are unique
- 'name' and 'runner' are present ('runner' may be null when there is none)
- Referenced runner scripts exist
- Referenced fixtures exist
- Referenced normalization scripts exist
- Referenced normalization functions are defined at the top level of the script
- Every referenced path is relative and stays inside the repository

Prints exactly one verdict line ([OK] or [FAIL]) per run and exits non-zero on
errors. Warnings alone do not fail the run.

Usage:
    python benchmark/validate_definitions.py
"""

import ast
import json
import os
import sys


def resolve_repo_path(repo_root, path):
    """Return (absolute path, None), or (None, reason) if path is not allowed."""
    if not isinstance(path, str) or not path:
        return None, "must be a non-empty string"
    if os.path.isabs(path):
        return None, "must be relative to the repository root"
    # Whether realpath raises on a NUL depends on the platform, so check it here.
    if '\0' in path:
        return None, "cannot be resolved (embedded NUL)"
    # realpath also resolves symlinks, so a link cannot lead outside either.
    root = os.path.realpath(repo_root)
    try:
        resolved = os.path.realpath(os.path.join(root, path))
    except (OSError, ValueError) as e:
        return None, f"cannot be resolved ({e})"
    try:
        inside = os.path.commonpath([root, resolved]) == root
    except ValueError:  # different drives on Windows
        inside = False
    if not inside:
        return None, "is outside the repository"
    # Not the resolved path: realpath also accepts "file/" and "missing/../file".
    return os.path.join(root, path), None


def has_top_level_function(script_path, name):
    """Return whether the script defines `name` at module level."""
    with open(script_path, 'rb') as fh:
        tree = ast.parse(fh.read())
    return any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
        for node in tree.body
    )


def validate_definitions(definitions_dir):
    """Validate all definition files in the given directory."""
    errors = []
    warnings = []
    definitions = []
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(definitions_dir)))
    
    # Find all JSON files
    if not os.path.isdir(definitions_dir):
        print(f"[FAIL] Definitions directory not found: {definitions_dir}")
        return False
    
    for filename in sorted(os.listdir(definitions_dir)):
        if not filename.endswith('.json'):
            continue
        
        filepath = os.path.join(definitions_dir, filename)
        try:
            with open(filepath, encoding='utf-8') as fh:
                data = json.load(fh)
        except json.JSONDecodeError as e:
            errors.append(f"Invalid JSON in {filename}: {e}")
            continue
        except Exception as e:
            errors.append(f"Error reading {filename}: {e}")
            continue
        
        if not isinstance(data, dict):
            errors.append(f"{filename}: definition must be a JSON object")
            continue

        # Check required fields
        if 'id' not in data:
            errors.append(f"{filename}: missing 'id' field")
            continue
        if not isinstance(data['id'], str) or not data['id']:
            errors.append(f"{filename}: 'id' must be a non-empty string")
            continue
        
        if 'name' not in data:
            errors.append(f"{filename}: missing 'name' field")
        
        if 'runner' not in data:
            errors.append(f"{filename}: missing 'runner' field (use null if there is no runner)")
        
        # Check runner script exists; an explicit null means there is none
        runner = data.get('runner')
        if runner is not None:
            runner_path, reason = resolve_repo_path(repo_root, runner)
            if reason:
                errors.append(f"{filename}: runner path {reason}: {runner!r}")
            elif not os.path.isfile(runner_path):
                errors.append(f"{filename}: runner script not found: {runner}")
        
        # Check fixtures exist
        fixtures = data.get('fixtures', [])
        if not isinstance(fixtures, list):
            errors.append(f"{filename}: 'fixtures' must be a list")
            fixtures = []
        for fixture in fixtures:
            fixture_path, reason = resolve_repo_path(repo_root, fixture)
            if reason:
                errors.append(f"{filename}: fixture path {reason}: {fixture!r}")
            elif not os.path.exists(fixture_path):
                errors.append(f"{filename}: fixture not found: {fixture}")
        
        # Check normalization script and function exist
        norm = data.get('normalization', {})
        if not isinstance(norm, dict):
            errors.append(f"{filename}: 'normalization' must be an object")
        elif 'script' in norm:
            script, function = norm['script'], norm.get('function')
            norm_path, reason = resolve_repo_path(repo_root, script)
            if reason:
                errors.append(f"{filename}: normalization script path {reason}: {script!r}")
            elif not os.path.isfile(norm_path):
                errors.append(f"{filename}: normalization script not found: {script}")
            elif 'function' not in norm:
                warnings.append(f"{filename}: normalization script has no 'function' to check: {script}")
            else:
                try:
                    if not has_top_level_function(norm_path, function):
                        errors.append(f"{filename}: normalization function not found: {function}")
                except (OSError, SyntaxError, ValueError) as e:
                    errors.append(f"{filename}: could not check normalization function: {e}")
        elif 'function' in norm:
            errors.append(f"{filename}: normalization function given without a 'script'")
        
        definitions.append(data)
    
    # Check for duplicate IDs
    ids = [d.get('id') for d in definitions]
    seen = set()
    for id_ in ids:
        if id_ in seen:
            errors.append(f"Duplicate ID: {id_}")
        seen.add(id_)
    
    # Print results
    if errors:
        print("ERRORS:")
        for error in errors:
            print(f"  [ERROR] {error}")
    
    if warnings:
        print("\nWARNINGS:")
        for warning in warnings:
            print(f"  [WARN] {warning}")
    
    print(f"\nValidated {len(definitions)} definitions")

    # Exactly one verdict line per run
    if errors:
        print(f"[FAIL] Definitions invalid: {len(errors)} error(s), {len(warnings)} warning(s)")
    elif warnings:
        print(f"[OK] All definitions valid, with {len(warnings)} warning(s)")
    else:
        print("[OK] All definitions valid")
    return len(errors) == 0


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    definitions_dir = os.path.join(script_dir, 'definitions')
    
    success = validate_definitions(definitions_dir)
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
