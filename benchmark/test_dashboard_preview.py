#!/usr/bin/env python3
"""Tests for the PR-only dashboard preview (.github/workflows/dashboard-preview.yml).

The preview workflow exists so a reviewer can look at the dashboard built from
a pull request's own code plus the real stored results, without the production
Pages site being touched. These tests pin both halves of that promise:

  * behaviour -- the results-tree assembly step is byte-identical to the Pages
    workflow's, so a preview and the published site read exactly the same
    results (union of both sources, identical duplicates collapsed,
    conflicting duplicates fatal); and the extracted step is executed here
    against fixtures to prove those properties still hold;
  * safety -- `pull_request` only (never `pull_request_target`), read-only
    permissions, no secrets, no Pages upload/deploy, no writes back to the
    data branch.

The dashboard is then generated end to end from the assembled fixture tree,
and the artifact README is rendered from its template, so the artifact is
known to contain both the page and the instructions for viewing it.

Local only: no network, no token. Requires PyYAML and bash (same as the rest
of the CI test suites).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
PREVIEW_WF = REPO / ".github" / "workflows" / "dashboard-preview.yml"
PAGES_WF = REPO / ".github" / "workflows" / "pages.yml"
README_TEMPLATE = REPO / "benchmark" / "dashboard_preview_readme.md"
DASHBOARD = REPO / "benchmark" / "dashboard_generate.py"
ARTIFACT_NAME = "openms-dashboard-preview"

ASSEMBLE_PREFIX = "Assemble combined results tree"

FAILURES = []


def check(name, condition, detail=""):
    """Record one assertion; a failure is reported with its detail."""
    if condition:
        print(f"OK:   {name}")
        return True
    message = f"FAIL: {name}" + (f" -- {detail}" if detail else "")
    print(message, file=sys.stderr)
    FAILURES.append(name)
    return False


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def triggers(doc):
    """YAML 1.1 loads the `on` key as True, so accept either spelling."""
    if "on" in doc:
        return doc["on"]
    return doc.get(True)


def find_step(doc, job, prefix):
    steps = doc["jobs"][job]["steps"]
    return next(
        (s for s in steps if isinstance(s, dict) and str(s.get("name", "")).startswith(prefix)),
        None,
    )


def find_step_exact(doc, job, name):
    steps = doc["jobs"][job]["steps"]
    return next((s for s in steps if isinstance(s, dict) and s.get("name") == name), None)


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------

def result_json(run_id, benchmark, dataset="fixture", wall_time=1.0):
    return {
        "schema": "openms-benchmarking/report/v2",
        "identity": {
            "benchmark": benchmark,
            "benchmark_version": 1,
            "dataset": dataset,
            "software": {"name": "OpenMS", "version": "abc123"},
            "configuration": {},
            "runtime": {"runtime_source": "package"},
        },
        "run": {"run_id": str(run_id), "run_at": "2026-11-07T03:17:21Z", "cache": "none"},
        "performance": {
            "wall_time_s": wall_time,
            "cpu_time_s": 0.1,
            "peak_rss_kb": 1024,
            "build": {"wall_time_s": 0.0, "artifact_bytes": 1},
            "stages": [],
        },
        "metrics": {"verdict": "pass"},
    }


def write_result(path, run_id, benchmark, **kwargs):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result_json(run_id, benchmark, **kwargs)), encoding="utf-8")


def make_repo(root, *, data_runs=True, history=True, tools=True, conflict=False):
    """A fixture checkout: PR code layout + data-branch results layout."""
    write_result(root / "benchmark/results/openms/smoke-42155957466.json", 42155957466, "smoke")
    write_result(
        root / "benchmark/results/openswath_dia/openms/openswath_dia-42155957466.json",
        42155957466,
        "openswath_dia",
    )
    if tools:
        write_result(root / "benchmark/results/tools/proteobench-Exp-1.json", "Exp-1", "proteobench")
    if data_runs:
        write_result(root / "benchmark-data/openms/smoke-42333314804.json", 42333314804, "smoke")
        write_result(root / "benchmark-data/openms/smoke-42951989482.json", 42951989482, "smoke")
        write_result(
            root / "benchmark-data/openswath_dia/openms/openswath_dia-42333314804.json",
            42333314804,
            "openswath_dia",
        )
        write_result(
            root / "benchmark-data/openswath_dia/openms/openswath_dia-42951989482.json",
            42951989482,
            "openswath_dia",
        )
    if conflict:
        # Same relative path as a run on main, different bytes: the assembly
        # must fail instead of letting one copy silently win.
        write_result(
            root / "benchmark-data/openms/smoke-42155957466.json",
            42155957466,
            "smoke",
            wall_time=99.0,
        )
    return root


def run_script(script, cwd, extra_env=None):
    env = dict(os.environ)
    env.update(
        {
            "DATA_DIR": "benchmark-data",
            "HISTORY_DIR": "benchmark/results",
            "OUT_DIR": "site-results",
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", script],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


# ---------------------------------------------------------------------------

def main():
    print("== Dashboard preview workflow tests ==")
    print()

    if not PREVIEW_WF.is_file():
        print(f"FAIL: missing {PREVIEW_WF}", file=sys.stderr)
        return 1

    raw = PREVIEW_WF.read_text(encoding="utf-8")
    # Explanatory comments legitimately mention the things the workflow must
    # not do ("never pull_request_target", "no id-token"); only real YAML and
    # script lines are scanned below.
    code = "\n".join(
        line for line in raw.splitlines() if not line.lstrip().startswith("#")
    )
    preview = load(PREVIEW_WF)
    pages = load(PAGES_WF)

    # -- trigger -----------------------------------------------------------
    trig = triggers(preview)
    check("workflow parses and declares a trigger", isinstance(trig, dict), repr(trig))
    pr = (trig or {}).get("pull_request") if isinstance(trig, dict) else None
    check("triggers on pull_request only", pr is not None and set(trig) == {"pull_request"},
          f"triggers={sorted(trig) if isinstance(trig, dict) else trig}")
    check("pull_request targets main", pr and pr.get("branches") == ["main"], repr(pr))
    wanted = {"opened", "synchronize", "reopened"}
    have = set((pr or {}).get("types") or [])
    check("PR event types include opened, synchronize and reopened",
          wanted.issubset(have), f"missing {sorted(wanted - have)}")
    paths = (pr or {}).get("paths") or []
    check("path filters limit previews to dashboard inputs",
          "benchmark/dashboard_generate.py" in paths and ".github/workflows/dashboard-preview.yml" in paths,
          f"paths={paths}")

    # -- safety ------------------------------------------------------------
    check("never uses pull_request_target", "pull_request_target" not in code)
    check("references no secret", "secrets." not in code and "${{ secrets" not in code)
    check("read-only permissions", preview.get("permissions") == {"contents": "read"},
          repr(preview.get("permissions")))
    for job_name, job in preview["jobs"].items():
        check(f"job {job_name!r} adds no permissions of its own",
              "permissions" not in job, repr(job.get("permissions")))
    for forbidden in ("upload-pages-artifact", "deploy-pages", "id-token",
                      "pages: write", "github-pages", "environment:", "git push"):
        check(f"does not touch Pages or push ({forbidden!r})", forbidden not in code)

    steps = preview["jobs"]["preview"]["steps"]
    code_step = find_step(preview, "preview", "Checkout pull request code")
    check("checks out the PR's own code", code_step is not None)
    check("PR checkout leaves no credentials behind",
          code_step and code_step.get("with", {}).get("persist-credentials") is False,
          repr(code_step and code_step.get("with")))
    check("PR checkout does not pin ref (uses the PR merge commit)",
          code_step and "ref" not in code_step.get("with", {}), repr(code_step and code_step.get("with")))

    data_step = find_step(preview, "preview", "Checkout generated results (benchmark-results)")
    data_with = (data_step or {}).get("with", {})
    check("checks out benchmark-results read-only into benchmark-data",
          data_with.get("ref") == "benchmark-results"
          and data_with.get("path") == "benchmark-data"
          and data_with.get("fetch-depth") == 1
          and data_with.get("persist-credentials") is False,
          repr(data_with))
    verify = find_step(preview, "preview", "Verify benchmark-results checkout")
    check("missing data branch fails with a clear message",
          verify and "::error::could not check out branch 'benchmark-results'" in verify.get("run", ""),
          repr(verify and verify.get("run")))
    check("no step writes to the data checkout",
          not any(("git commit" in (s.get("run") or "") or "git add " in (s.get("run") or ""))
                  for s in steps if isinstance(s, dict)))

    # -- assembly is the production logic, verbatim -------------------------
    preview_assemble = find_step(preview, "preview", ASSEMBLE_PREFIX)
    pages_assemble = find_step(pages, "build", ASSEMBLE_PREFIX)
    check("preview has the assembly step", preview_assemble is not None)
    check("pages has the assembly step", pages_assemble is not None)
    if preview_assemble and pages_assemble:
        check("assembly step is byte-identical to the Pages workflow",
              preview_assemble.get("run") == pages_assemble.get("run"),
              "the two copies drifted; dashboard previews would no longer match the site")
        check("assembly step uses the same inputs as Pages",
              preview_assemble.get("env") == pages_assemble.get("env"),
              f"preview={preview_assemble.get('env')} pages={pages_assemble.get('env')}")
        run = preview_assemble["run"]
        check("conflict detection preserved (cmp + fatal error)",
              "cmp -s" in run and "::error::conflicting result at" in run)
        check("identical duplicates still collapsed", "keeping one copy" in run)
        check("both run sources still unioned",
              "$HISTORY_DIR/$family" in run and "$DATA_DIR/$family" in run)
        check("tool reference JSONs still come from main", "$HISTORY_DIR/tools" in run)

    # -- generation + artifact -------------------------------------------
    gen = find_step_exact(preview, "preview", "Generate dashboard")
    gen_run = (gen or {}).get("run", "")
    check("generates the dashboard from the assembled tree",
          "--results-dir site-results" in gen_run
          and "--out dashboard-preview/dashboard.html" in gen_run, repr(gen_run))
    check("does not render or assemble the full site",
          "pages_generate.py" not in gen_run and "report_generate.py render" not in gen_run)

    sanity = find_step_exact(preview, "preview", "Sanity-check the generated dashboard")
    check("sanity-checks the generated page", sanity is not None
          and "<!DOCTYPE html>" in sanity.get("run", ""))

    upload = find_step_exact(preview, "preview", "Upload dashboard preview artifact")
    up_with = (upload or {}).get("with", {})
    check("uploads a named artifact", upload is not None
          and str(upload.get("uses", "")).startswith("actions/upload-artifact@"),
          repr(upload and upload.get("uses")))
    check("artifact name is openms-dashboard-preview", up_with.get("name") == ARTIFACT_NAME,
          repr(up_with.get("name")))
    check("artifact contains the preview directory", up_with.get("path") == "dashboard-preview",
          repr(up_with.get("path")))
    retention = up_with.get("retention-days")
    check("artifact retention is a sensible number of days",
          isinstance(retention, int) and 1 <= retention <= 90, repr(retention))
    check("upload fails when the page is missing", up_with.get("if-no-files-found") == "error",
          repr(up_with.get("if-no-files-found")))

    readme_step = find_step_exact(preview, "preview", "Write preview instructions")
    check("writes viewing instructions into the artifact",
          readme_step is not None and "dashboard-preview/README.md" in readme_step.get("run", ""))
    check("README template is tracked", README_TEMPLATE.is_file())

    # -- behavioural: run the extracted assembly step ----------------------
    bash = shutil.which("bash")
    if not bash:
        print("FAIL: bash not found; cannot execute the assembly step", file=sys.stderr)
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="dashboard-preview-test-"))
    try:
        repo = tmp / "repo"
        make_repo(repo)
        step = repo / "assembly-step.sh"
        step.write_text(preview_assemble["run"], encoding="utf-8", newline="\n")
        proc = run_script(step.name, repo)
        check("assembly succeeds on a normal PR checkout", proc.returncode == 0,
              f"rc={proc.returncode} stderr={proc.stderr[:400]}")
        check("assembly reports both sources", "benchmark-results=4 file(s)" in proc.stdout,
              proc.stdout[-400:])
        check("assembly keeps main's historical run",
              (repo / "site-results/openms/smoke-42155957466.json").is_file())
        check("assembly keeps the data branch's run",
              (repo / "site-results/openms/smoke-42333314804.json").is_file())
        check("assembly keeps main's tool references",
              (repo / "site-results/tools/proteobench-Exp-1.json").is_file())

        conflict_repo = tmp / "conflict"
        make_repo(conflict_repo, conflict=True)
        step = conflict_repo / "assembly-step.sh"
        step.write_text(preview_assemble["run"], encoding="utf-8", newline="\n")
        proc = run_script(step.name, conflict_repo)
        check("conflicting duplicate fails the preview", proc.returncode != 0,
              f"rc={proc.returncode}")
        check("conflict failure names the path",
              "conflicting result at openms/smoke-42155957466.json" in (proc.stdout + proc.stderr),
              (proc.stdout + proc.stderr)[-400:])

        missing_repo = tmp / "missing"
        make_repo(missing_repo, data_runs=False)
        step = missing_repo / "assembly-step.sh"
        step.write_text(preview_assemble["run"], encoding="utf-8", newline="\n")
        proc = run_script(step.name, missing_repo)
        check("missing data tree fails clearly", proc.returncode != 0
              and "is missing" in (proc.stdout + proc.stderr),
              (proc.stdout + proc.stderr)[-300:])

        # -- end to end: the assembled tree renders a dashboard ------------
        out = tmp / "dashboard-preview" / "dashboard.html"
        proc = subprocess.run(
            [sys.executable, str(DASHBOARD), "--results-dir", str(repo / "site-results"),
             "--out", str(out)],
            capture_output=True, text=True, timeout=120,
        )
        check("dashboard generator succeeds on the assembled tree", proc.returncode == 0,
              f"rc={proc.returncode} stderr={proc.stderr[:400]}")
        page = out.read_text(encoding="utf-8") if out.is_file() else ""
        check("dashboard.html is written", bool(page))
        check("page is large enough for the sanity check", len(page.encode("utf-8")) >= 10000,
              f"{len(page.encode('utf-8'))} bytes")
        # Stable content markers of the dashboard page (titles come and go with
        # the design; these do not).
        for marker in ("<!DOCTYPE html>", "id=\"runs-table\"",
                       "data-panel=\"history\""):
            check(f"page contains marker {marker!r}", marker in page)
        check("page renders a fixture run id", "42333314804" in page)
        # These fixture runs store no identification or quantification metric:
        # the page must say so instead of drawing a zero.
        check("page states the missing metric instead of drawing 0",
              "records no identification or quantification metric" in page)

        # -- the artifact README renders from its template -----------------
        readme_repo = tmp / "readme"
        (readme_repo / "benchmark").mkdir(parents=True)
        shutil.copyfile(README_TEMPLATE, readme_repo / "benchmark/dashboard_preview_readme.md")
        # GitHub Actions supplies the step's env: mapping; bash on some hosts
        # (MSYS) drops variables inherited from a subprocess, so the same
        # values are exported in a wrapper instead of being passed via env.
        exports = "\n".join(
            [
                "export PR_NUMBER=38",
                "export HEAD_SHA=4af9ee441bef583b4e3835b9aecb873faf2c0b18",
                "export BASE_SHA=86ea502f1035990dc4f6eaa50abbafe89bdb6c39",
                "export RUN_URL=https://github.com/OpenMS/OpenMS-benchmarking/actions/runs/1",
                "export REPO_SLUG=OpenMS/OpenMS-benchmarking",
                "export GENERATED_AT=2026-12-05T09:06:39Z",
            ]
        )
        (readme_repo / "readme-step.sh").write_text(
            exports + "\n" + readme_step["run"], encoding="utf-8", newline="\n"
        )
        proc = subprocess.run(
            ["bash", "readme-step.sh"], cwd=readme_repo, capture_output=True, text=True,
            timeout=60,
        )
        check("README step succeeds", proc.returncode == 0,
              f"rc={proc.returncode} stderr={proc.stderr[:400]}")
        readme = readme_repo / "dashboard-preview/README.md"
        text = readme.read_text(encoding="utf-8") if readme.is_file() else ""
        check("artifact README is written", bool(text))
        check("README names the pull request", "pull request #38" in text, text[:200])
        check("README names the artifact", ARTIFACT_NAME in text)
        check("README explains how to open the page", "dashboard.html" in text)
        check("README links the workflow run", "actions/runs/1" in text)
        check("no template placeholder survives", "@PR_NUMBER@" not in text
              and "@RUN_URL@" not in text)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILURES:
        print(f"RESULT: FAIL - {len(FAILURES)} check(s) failed")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
