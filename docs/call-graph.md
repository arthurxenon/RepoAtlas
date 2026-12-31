# Experimental symbol graph (introduced in 0.2.0)

## Usage

```sh
xenoravel symbols . -o symbols.json
xenoravel calls . --max-files 3000 -o calls.json
```

Both commands default to stdout. The first emits the [index](symbols.md) alone.
The second includes scan coverage. Ordinary scan and analyze reports stay file-level.
See [interactive symbols](interactive-symbols.md) for the additional HTTP queries.

```python
from xenoravel.calls import analyze_calls, SymbolGraph

graph = analyze_calls(".")
# Equivalent when a report from analyze_symbols is already available
# graph = SymbolGraph.from_report(report)
# graph = SymbolGraph(report["symbol_index"])  # scan coverage partly unknown
calls = graph.project()
possible = graph.project(expanded=True)
relationships = graph.project(None, expanded=True)
reads = graph.project(["read"])
local = graph.project(file="xenoravel/calls.py")
for edge in calls.edges[:1]:
    a, b = edge["source"], edge["target"]
    print(calls.outgoing(a), calls.incoming(b))
    print(calls.dependencies(a), calls.dependencies(b, depth=2, reverse=True))
    print(calls.shortest_path(a, b))
    print([graph.sites[i] for i in edge["sites"]])
for uid, node in graph.nodes.items():
    if node["kind"] == "class":
        members = graph.project(None, class_id=uid)
        break
print(calls.components(), possible.recursion())
document = graph.to_dict()
```

Treat returned records as read-only. Projections filter edges by kind and certainty.
All declarations remain available, including isolated vertices. File (one module per path)
and class (lexical descendants including nested classes) filters induce subgraphs with
both endpoints inside. Use incoming/outgoing on the full view for boundary edges.
Breadth-first dependencies exclude the start even on cycles. Depth counts edges.
Shortest paths include endpoints, return [start] for identity and [] if unreachable.
Iterative Kosaraju returns all strongly connected components (SCCs).
Use components(cycles_only=True) for nontrivial SCCs and singleton self-loops.
On call projections recursion() reports these groups and also every direct self-loop,
including loops inside larger groups. Mutual recursion is possible within larger groups.
A cycle describes structural possibility only. Reachability, runtime dispatch and
termination remain unknown. Candidate alternatives can even be mutually exclusive.

## JSON version 1

- `version` is 1. `coverage` contains skipped paths, truncated and diagnostics.
  The latter two are null for a bare index. Check coverage before inferring absence.
- `nodes` contains index symbol records unchanged, plus synthetic records with
  id, file, scope, name, kind and synthetic=true. IDs are snapshot-local.
  Synthetic IDs use the corresponding scope ID (path#sN). A module represents
  top-level evaluation, a lambda represents an anonymous Python function and
  class_init groups class body and field expressions without inferring execution time.
  Synthetic scope points to the parent scope for modules (null) and lambdas,
  and the class body scope for class_init. Blocks and comprehensions inherit
  their context. Python defaults and decorators stay in the enclosing context.
- `sites` is an array of index references plus source ID. The zero-based array
  index identifies a site, even when nested expressions share a coordinate.
  Fields include file, line and column (one-based UTF-8 bytes for columns), name,
  scope, syntax kind, status and sorted targets. Heritage also carries subject,
  the derived declaration, distinct from the lookup scope. Regenerate older
  indexes containing heritage without subject. Scope IDs refer to the companion index.
- `edges` groups by source ID, target ID, kind and status. cross_file compares
  endpoint paths. sites holds indices into the site table, count equals their length.
  Structural membership has zero sites. For coordinates follow each index into sites.
- `resolved` and `expanded` each contain direct (IDs) and cycles (arrays of IDs)
  for call and construction edges. Filter edges by status to retrieve each view.
  Resolved means a unique static binding under index rules. Expanded adds candidate
  edges, including uncertain single targets. Multiple alternatives share one site.
  `unresolved_calls` lists call/new site indices with empty targets. They have no edges.
- `metrics` maps IDs to resolved call metrics. fan_in and fan_out count incoming and
  outgoing grouped edges. callers and targets count distinct endpoint IDs.
  graph.metrics(expanded=True) includes possible edges in these four fields.
  The remaining counters always use the original source sites once each.
  calls includes construction and missing calls, ambiguous counts candidate calls
  (including uncertain singletons), unresolved counts all missing references and
  unresolved_calls counts the call/new subset.
- `call_stats` counts call and construction sites by status: `resolved`,
  `candidate`, `unresolved` and `calls`. Candidate sites are not included in
  `resolved`. `skipped` and `truncated` repeat coverage limits.

## Relationship direction and limits

| Kind | From | To |
| --- | --- | --- |
| call | Calling context | Referenced callable binding |
| new | JS/TS new or Python call to a class | Construction target, usually a class |
| member_of | Method, constructor or class arrow field | Declaring class or interface |
| inherits | Derived class | Base |
| implements | TS class | Implemented type |
| extends_type | TS interface | Extended type |
| read, write | Lexical context | Referenced binding |

Construction keeps the index target. No implicit edge to __init__ or constructor
is inferred. Constructor bodies still own calls. A JS class used without new retains
call syntax, which can fail at runtime. The graph inherits the index's lexical
limits, including type-only imports, generic heritage, dynamic properties,
decorators, untyped receivers and omitted implicit operations. A resolved name
does not establish that the call succeeds. No project code is executed.

## Validation on Windows

Run `python -m tools.bench_calls . "/path/to/Outpost Zero"`. The generated
Python and TypeScript halves each form one import and call ring. Times are
single scans through to_dict excluding serialization. Bytes use CLI indentation
and LF before Windows newline translation. Peak MiB is a separate tracemalloc
scan excluding native allocations and serialization. Edge counts include call
and new only. SCC columns count cyclic components.

| Project | All nodes | Resolved | Candidate | Missing calls | SCC | Expanded SCC | Seconds | Bytes | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| RepoAtlas (historical baseline) | 2913 | 310 | 149 | 2134 | 3 | 4 | 0.379 | 4636951 | 11.38 |
| Outpost Zero | 3138 | 363 | 324 | 3719 | 0 | 0 | 0.393 | 5971518 | 15.11 |
| Mixed 20 | 80 | 20 | 0 | 0 | 2 | 2 | 0.120 | 52025 | 0.28 |
| Mixed 2000 | 8000 | 2000 | 0 | 0 | 2 | 2 | 14.037 | 5281895 | 23.09 |

No truncation. The historical RepoAtlas checkout skipped two deliberately broken fixtures (broken.ts,
bad.py). No other skips. In a separate 2000-file run the index took 16.243 s
then 1.194 s on repeat. Graph construction through to_dict added 0.068 s and
0.050 s respectively. Filesystem effects make single runs variable. These
counts describe coverage only. Accuracy requires labeled examples.

Historical alpha.3 design note: start with resolved neighbors, group alternatives by site, expose
the source coordinates and coverage, and load reverse dependencies on demand.
Keep class membership and inheritance independently selectable.
