"""Shared words for the generated pages.

The landing page (pages_generate.py) and the dashboard
(dashboard_generate.py) show the same short introduction. It lives here
once, so the two pages cannot drift apart.
"""

#: Opening paragraph that says what the benchmarks do.
LEAD = (
    "OpenMS runs an automated test suite on every code change. These "
    "benchmarks run the same real workflow on a schedule and record what it "
    "finds, how long it takes and how much memory it uses. The charts track "
    "those numbers over time, so a change in stability or speed stays "
    "visible."
)

#: Muted note under the lead paragraph: how to read the numbers.
NOTE = (
    "Run time and memory are single measurements on shared CI hardware. "
    "Small changes are noise; a large jump is a reason to look, not a "
    "confirmed regression."
)

#: Where the site and its results are stored.
REPO_URL = "https://github.com/OpenMS/OpenMS-benchmarking"

#: Repository name as it is shown to a reader.
REPO_NAME = "OpenMS/OpenMS-benchmarking"
