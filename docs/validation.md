# RepoAtlas 0.2.0 validation (historical)

This report records the pre-rename release of RepoTrellis. The commands and measurements below intentionally refer to the historical RepoAtlas package.

The release maintainer reported that RC.2 passed independent checks and GitHub
Actions on Windows and Ubuntu with Python 3.10 and 3.14. These results apply
to the candidate. The original local report below records what was still
pending at the time of that run.

## Historical local validation for 0.2.0rc2

Local Windows x64 run with Python 3.14.7, Node 26.15.0, Chrome and Playwright
1.66.1. The full suite passed 116 Python and 13 JavaScript tests. The isolated
fallback run passed six tests and skipped one grammar-dependent test.
Chrome exercised the file, symbol and impact views, including first selection
and synthetic file graphs up to 3,000 files. An exhaustive comparison against
mutual reachability passed for all 65,536 directed four-vertex graphs with loops.

The regression suite checks declaration identity, package collisions, root
imports, mixed forwarding, cached queries and concurrent invalidation.
Remote CI, Linux, Python 3.10 and independent RC.2 review remain outstanding.

## Reproduce RC.2

~~~sh
python -S -m unittest discover -s tests -p test_stability.py
python -m pip install . build
python -m unittest discover -s tests
node --test tests/views.test.js
python -m build
python tools/check_dist.py
# Optional with Playwright and Chrome installed
python -m tools.browser . . tests/fixtures --synthetic
python -m tools.browser_symbols .
python -m tools.browser_impact .
~~~

Local wheel installation, doctor, scan and frontend checks passed.
The distribution check compares package files in both archives with the
checkout, installs the built wheel in a fresh temporary environment and runs
dependency, doctor, scan and frontend resource checks outside the source tree.

# Historical validation for 0.1.5 and beta.1

Windows x64, CPython 3.14.7, Node 26.15, Git 2.56.1, Chrome via Playwright 1.66.1.
Tree-sitter 0.27.0, JavaScript 0.25.0 and TypeScript 0.23.2.
All runs used local files. The Actions matrix covers Ubuntu and Windows on Python 3.10 and 3.14.
Remote CI and Linux execution remain unverified. A pip dry run resolved Windows Python 3.10 wheels with Tree-sitter 0.26.1.

## Reproduce

Run these commands in a fresh activated environment from the checkout.

~~~sh
python -S -m unittest discover -s tests -p test_stability.py
python -m pip install . build
python -m pip check
repoatlas doctor
python -m unittest discover -s tests -v
node --test tests/views.test.js
python -m tools.bench --profile
python -m build
~~~

For optional browser checks install playwright explicitly with pip and use an installed Google Chrome.

~~~sh
python -m tools.browser . . tests/fixtures --synthetic
python -m tools.browser . "/path/to/Outpost Zero"
~~~

Pass the previous source directory as the first argument to run its UI against the same repository.
For the previous Python benchmark set PYTHONPATH to the absolute previous source directory and run
the current tools/bench.py with python -B tools/bench.py. Unset PYTHONPATH afterwards.
Use a workspace outside a Git repository or ensure temporary corpora are visible to git ls-files.
Run synthetic and self scans sequentially. Temporary generated TypeScript files count as source during a scan.

## Results

Baseline 37 Python tests with grammars, 34 passed and 3 skipped without. Seven Node tests.
Current 45 Python tests with grammars, 41 passed and 4 skipped without. Nine Node tests.
Only the two previous literal release assertions were bumped. Legacy snapshots remain unchanged.
A real Windows directory junction to a sibling fixture was excluded. Read denial was simulated.
Loopback tests exercised duplicate listeners, Host, Origin, missing token, invalid path payload and static asset traversal.
Filesystem checks assume the tree stays stable during the scan. A concurrently replaced path can race validation.

## Analysis timings

Ten folders, deterministic TS files, one arrow and up to four imports of preceding files each.
Totals are median wall milliseconds for three warm scans after one warmup.
Stage pairs show previous/current cumulative milliseconds from a separate cProfile run.
They exclude some work including file reads and cannot be summed to reproduce wall times.
JSON bytes use default json.dumps. Peak MiB covers Python allocations measured separately by tracemalloc,
excluding native allocations. Random temporary path characters have fixed length.

|Files|Edges|Total ms|Discovery|Parse|Resolve|Graph|Report|JSON bytes both|Peak MiB|
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|30|110|63.3/52.2|47.9/42.8|5.1/4.8|8.1/2.1|0.7/0.6|2.3/2.3|56079|1.18/0.30|
|100|390|117.3/100.2|65.2/66.6|17.3/17.6|27.1/5.8|2.0/2.0|8.1/7.8|192023|1.28/1.04|
|500|1990|420.7/272.6|145.1/141.2|87.5/84.1|134.4/24.1|9.4/9.5|39.6/39.8|976802|5.26/5.23|
|1000|3990|794.4/505.4|263.7/254.3|181.1/175.4|289.1/49.3|21.1/19.6|83.8/78.0|1957805|10.54/10.48|
|3000|11990|2403.6/1521.6|696/871.9|530.8/618.5|818/156.3|83.9/84.3|241.2/263.8|5921782|31.93/31.81|

The original 3000-file profile recorded 227810 normpath calls. Per-scan caching removes repeated
candidate expansion. Discovery and parsing remain substantial. Freshly written files were much slower.
One original first pass took 41.5 s. A new browser run took about 27 s between config and the first
scan response. These observations use different instruments and are unsuitable for a speedup estimate.

## Chrome

Mean synchronous rebuildGraph milliseconds over three invocations per mode at 1366 x 768 during development.
These exclude HTTP, compositor completion and initial list creation. Layout cost depends on the visible edge set.
Node-link views cap at 180 nodes. Matrix uses all rows. Focus uses the first file.

|Files|Overview|File graph|Hierarchical|Matrix|Focus|
|---:|---:|---:|---:|---:|---:|
|30|3.9|3.4|2.0|1.1|1.1|
|100|3.6|9.2|2.8|1.0|0.9|
|500|3.9|20.2|3.5|1.4|1.3|
|1000|4.2|18.3|4.1|1.9|1.1|
|3000|5.6|5.8|10.1|3.7|2.2|

Only the version field differed in the full Outpost Zero reports from the old source and installed wheel.
Outpost Zero retained 28 files, 10152 physical lines, 82 dependency pairs and one cyclic group.
Overview moved from 3 groups and 1 link to 10 groups and 20 links. Hierarchical retained 27 nodes
and 76 links. Proper intersections of straight center segments dropped from 333 to 269.
This metric excludes collinear overlaps and curved routes. Hierarchical rebuilding increased
from 1.8 ms to about 16 ms in an observed run. The bounded search trades time for legibility.
Both filters (tests and types) previously reset on rescan. They now survive rescan and reload.
Self scan included test fixtures (60 files, 73 pairs). Mixed fixtures had 32 files and 22 pairs.
Chrome checks also exercised expansion, collapse, matrix grouping, zoom, fit, narrow viewport width,
history clearing and settings reset. No exhaustive pixel-level or cross-browser audit was performed.

## Beta.1 local validation

Windows, Python 3.14, Chrome. The Python suite passed 94 tests and Node
passed 13. Browser automation exercised RepoAtlas, Outpost Zero and a
temporary ambiguous-call project. It checked import and call source
navigation, path export, test filtering, diagnostics, candidate opt-in
and returning to the explorer.

Warm Python medians from 50 queries after one warm-up. Sizes use the
server JSON encoding. Timings exclude indexing, encoding, HTTP and rendering.
Real inputs are local working trees and can change.

| Workload | ms | bytes |
| --- | ---: | ---: |
| RepoAtlas analyze upstream, 35 endpoints | 0.128 | 46010 |
| RepoAtlas path | 0.014 | 2471 |
| Outpost Zero WorldMap upstream, 49 endpoints | 0.173 | 73382 |
| Outpost Zero path | 0.013 | 2745 |
| 2000 incoming, 100 results | 0.639 | 101867 |
| 2000 outgoing, 100 results | 0.638 | 102127 |
| 2000-node ring, depth 32 | 0.234 | 46684 |
| Eight alternative chains | 3.169 | 8959 |
| Search stopped after 100 edge visits | 0.033 | 174 |
| One call with 50 candidates | 0.161 | 53009 |

See [impact analysis](impact.md) for reproduction commands and limits.
