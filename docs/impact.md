# Architecture impact · introduced in 0.2.0

Open **Impact Analysis · Dependency Path** from either inspector.
Select the start in the graph or explorer. For a path, search the endpoint
by file path or qualified symbol name and select it from a page of 40.
Use Downstream to follow dependencies and Upstream to follow dependents.
Expand a directory, file and result to see the highlighted chain. Arrows
retain the dependency direction. Click a node to navigate or a coordinate
to read the indexed source. A missing chain cannot rule out a dependency.

The file dialog initializes **Include type-only** from the inverse of **Hide type-only deps**.
Mixed edges survive exclusion and retain all recorded lines for the pair.
Full import SCCs and potential runtime SCCs are unchanged. Other explorer
exclusions do not constrain traversal. Responses echo graph, direction,
candidates and include_types (null for symbols). File edge dependency
is `potential-runtime`, `mixed` or `type-only`. If a resolved symbol search
returns no chains, `candidates_available` reports whether candidate links
exist. The UI then offers to include candidates; it does not enable them
automatically or present them as reliable paths. Direct results are one hop;
longer chains are transitive.

For symbol impact with Candidates, status describes the shortest chain.
A second linear BFS over resolved edges uses the remaining shared budget
and the same depth for all returned candidate endpoints. It stops when all
are matched. `resolvedSearch` is `found`, `limited` or `not-found-in-graph`.
If the shortest chain is uncertain and a resolved one was found, expand
**Show fully resolved static path**. Its `resolvedPath` holds distance, path
and edge indices in the same response. Each endpoint counts once.
Neither route guarantees execution. Missing edges and skipped files limit
conclusions even after exhaustive graph search.
Display filters apply to result endpoints only. Intermediate nodes remain
visible. Export all JSON includes the full bounded response and query.

## Python

```python
from repotrellis.analyzer import analyze_symbols
from repotrellis.impact import Architecture

report = analyze_symbols(".")
analysis = Architecture.from_report(report)
impact = analysis.query("repotrellis/graph.py", graph="file")
path = analysis.query("repotrellis/analyzer.py", graph="file",
                      end="repotrellis/graph.py", depth=5, limit=3)
for edge in analysis.resolved["calls"].edges[:1]:
    print(analysis.query(edge["source"], end=edge["target"]))
print(analysis.diagnostics()["calls"]["fanIn"])
```

Run this example from the project root. Reuse the object for repeated
queries. Build a new report and object after editing sources. Symbol and
site IDs belong to one scan. Use analysis.views["calls"].nodes for IDs.

## Local HTTP

Use the [local session and scan ID](interactive-symbols.md#loopback-api).
POST /api/impact takes scan and start. POST /api/path additionally requires
end. POST /api/architecture takes only scan. Unknown options, invalid IDs,
wrong types and stale generations return 400. The first indexed request
builds projections lazily. A mismatch between readable source fingerprints
at scan and index creation invalidates the scan for all endpoints. Source
windows repeat this check for the requested file. Rescan after editing,
since cached queries do not monitor the filesystem.

Optional query fields match Python keyword arguments.

| Field | Values and defaults |
| --- | --- |
| graph | calls (default), references (all indexed kinds including membership and heritage), file (resolved imports including type-only) |
| include_types | Boolean, true by default. Set false for file traversal without type-only edges |
| direction | upstream for impact, downstream for paths |
| candidates | false by default. Only indexed symbol candidates are available |
| depth | 1–32 edges, default 6 |
| limit | 1–200 impact endpoints, default 100. 1–8 paths, default 3 |
| budget | 1–50000 examined adjacency entries, default 25000 across both passes |

Breadth-first search visits each reachable vertex once and keeps a linked
predecessor record. Impact returns one shortest witness per other vertex.
Equal-length ties follow adjacency order. A candidate anywhere makes that
witness uncertain even if another resolved route exists. For Dependency Path, the first path
uses the same linear search. A second breadth-first pass explores simple
chains with path-local visited sets until a limit intervenes. Parallel
edges do not count as distinct vertex paths. A self-query has distance zero.
The first pass costs O(V+E). The second can grow exponentially without
limits. Its work is bounded by the shared edge budget times maximum depth.

items contain endpoint id, distance, status, path of node IDs and indices
into edges. Edge direction stays unchanged in upstream searches. Symbol
sites carry a snapshot index, file, line, column and target count. An
ambiguous expression retains one index across edges. File sites are unique
import lines. Membership has no call site. files and symbols describe
endpoints, with testFiles and testSymbols selected by file role. In file
mode symbols are declarations in reached files, with no inference that
each function is called. The test role does not imply coverage.

limits lists depth (frontier with adjacency), results, work, sites (first
20 per edge) or declarations (first 200 in file mode). Check skipped and
truncated too. Lexical fallback, runtime dispatch, external APIs and
unresolved references limit coverage even without a cutoff.

## Diagnostics

Open Diagnostics → Connectivity & recursion. Rankings count distinct
direct neighbors in resolved file and call graphs. Reach counts unique
upstream vertices within four hops and 5000 edge visits for each top
entry. A plus marks a boundary. Degree alone cannot establish a design
problem. Self-loops and multi-vertex strongly connected components
indicate possible recursion, without proving execution. Review candidates
exclude recorded exports and any indexed incoming references, including
candidates. Public APIs, callbacks and entry points can still appear.
Sample lists and totals are separate.

Run `python -m tools.bench_impact .` for warm query medians and serialized
sizes. Run `python -m tools.browser_impact .` with Playwright and Chrome
for local UI checks. Additional repository paths are optional.
