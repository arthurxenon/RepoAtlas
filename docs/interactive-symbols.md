# Interactive Symbol Graph · introduced in 0.2.0

## Explore a declaration

1. Select a file in the list or graph, then **Explore symbols**. The toolbar's
   **Symbol Graph** opens the current selection or the whole index if no file is selected.
   The first list prefers recommended functions, classes and methods from that file,
   ranked by resolved links. If the file has none, the list stays empty and asks
   you to uncheck **Recommended symbols**. Uncheck that box or choose a kind to
   browse imports, parameters, variables and other declarations.
2. Search for a spelling or qualified name. The list follows scope order, with
   indentation for nested declarations, unless recommendations are active. File and line distinguish repeated names.
   Combine directory, exact file, language and kind filters. **Clear filters**
   searches the repository. The breadcrumb follows the graph selection. Click its
   repository, directory or file to scope the browser without moving the graph.
3. Select a function to see resolved call and construction edges. Arrows point
   from source to target. For a class, enable **member of** and incoming edges
   to see its methods. Enable **inherits**, **implements** or **extends type**
   for type relationships. **read** and **write** include non-call references.
   Colors match the checkboxes. Hover an edge to see its kind and status.
4. Change direction or depth, expand a frontier node with **+**, or select a
   neighbor to center it. Changing graph filters clears branch expansions.
   Drag the background, scroll to zoom or use **Fit**. Tab through buttons and
   nodes, activate with Enter or Space, and use arrow keys and +/- in the graph.
5. The inspector is independent of graph filters. Caller and target counts
   use distinct resolved endpoints. Calls count expressions once. Filter the
   inspector to incoming, outgoing, candidates or unresolved calls. Click a
   related declaration to navigate or a coordinate to open a numbered source
   window. Coordinates are one-based, columns in UTF-8 bytes. Escape closes
   the top dialog. Python lambda labels include scope and position. Synthetic module and class_init contexts have no
   declaration position. Their file link starts at line one.
6. **← Files** restores the previous file workspace including pan and zoom.
   **Show in file graph** explicitly selects the declaring file, clearing
   conflicting file filters if necessary.

Candidates are dashed and opt-in on the graph. All alternatives for a site
share its snapshot-local number and are grouped in the inspector. A single
candidate can still be uncertain. Unresolved expressions have no target node.
Resolved means a static binding under the [index rules](symbols.md). Runtime
dispatch and actual execution remain unknown. See [relation semantics](call-graph.md).

**Exclude tests** and **Exclude config** remove those declarations from search
and neighborhood traversal except for an already selected root. The inspector
still describes the complete index. Send `exclude` with any subset of
`["is_test","is_config"]` to either route. [Impact](impact.md) uses a separate
full-snapshot traversal.

## Loopback API

Use GET /api/config to obtain the local token. All requests below use POST,
Content-Type application/json and X-Xenoravel-Token (the legacy X-RepoAtlas-Token is still accepted), with the same Host and
Origin checks as the file scan. The server accepts bodies up to 65536 bytes.

- /api/scan accepts {"path":"."}. The file report includes an opaque scan ID
  under "scan". The UI excludes this field from exported file reports.
- /api/calls accepts {"scan":"…"} and returns call-index totals: resolved,
  candidate, unresolved, calls, skipped, truncated and ready. Candidate sites
  are not included in resolved.
- /api/symbols accepts {"scan":"…","q":"Scene.create","directory":"src",
  "language":"TypeScript","kind":"method","offset":0,"recommend":true}. Other than scan,
  all fields are optional. Use file for an exact repository-relative POSIX
  path. Search is a case-insensitive substring match. When recommend is true
  and kind is empty, functions, classes and methods are preferred and ranked
  by resolved links. Returns items with parent, level and language, total, types, skipped, truncated, recommended and call_stats.
- /api/neighborhood accepts {"scan":"…","id":"…","direction":"both","depth":1,
  "kinds":["call","new"],"candidates":false,"expand":[],"nodes":15,"edges":32,
  "section":"all","offset":0}. Use an ID from items. Directions are in, out
  and both. Depth is 1–4. Expand lists up to 40 reachable IDs to traverse
  beyond the frontier. Node limits are 1–40 and edge limits 1–80.
  Kinds are call, new, inherits, implements, extends_type, member_of, read,
  write. Returns ranked nodes (root first), grouped edges with firstSite,
  hiddenNodes, hiddenEdges, metrics, parent, items and total. Inspector section
  defaults to calls in the UI. The API accepts calls, all, in, out, candidate or missing. Items carry side, relation,
  status, caller, targets and site coordinates where available.
- Both lists use zero-based offsets in pages of 40. A site stays together
  even if the graph limit hides some targets.
- /api/source accepts {"scan":"…","file":"src/main.ts","line":12}.
  Returns start, total, lines and clipped. At most 101 lines and 2000 characters
  per line are returned. Only indexed scan files are eligible. The server
  rechecks link and reparse-point exclusions, canonical path, the 1 MiB file
  limit and content digest. Changed source requires a rescan. Text is inserted
  as DOM text nodes. No HTML interpretation or project execution is required.
- Invalid queries and stale scans return 400 with error. Session failures
  return 403. An unexpected analysis failure returns 500.

## Architecture and limits

The first symbol request runs the existing analysis pipeline with symbol
collection and content fingerprints. A lock serializes creation and replacement
of the single server snapshot. Successful scans replace its generation, including
when another tab analyzes a different project. Use Analyze after on-disk edits.
There is no background watcher. The first indexed request compares source
fingerprints with the scan. A mismatch then or when reading a source window
invalidates the entire scan, including in-flight queries that have yet to
finish validation. Run Analyze again to obtain a fresh scan ID.

The server reuses the full incoming/outgoing adjacency index and resolved
metrics. Breadth-first traversal visits only the requested neighborhood.
Hidden counts cover rejected neighbors and edges encountered within the
traversal, excluding unvisited descendants and filtered kinds. The browser
lays out SVG columns by signed discovery distance. Edges retain their actual
direction, including cycles. Dense cross-links can overlap. Fit can make labels
small, so zoom or re-center for detail. Name search scans the index, and
inspector grouping scales with incident expressions. Very large sets of
alternatives can increase a single page's size.

## Validation on Windows

Run from the project root with Playwright and Chrome installed.

    python -m unittest discover -s tests
    node --test tests/views.test.js
    python -X utf8 -m tools.browser . . "../example-project"
    python -X utf8 -m tools.browser_symbols . "../example-project"

89 Python and 11 JavaScript tests passed. Chrome 159 at 1366 × 768 exercised
all five file views, lazy loading, Focus round-trip, search, source highlighting,
depth changes, rescan reset, dashed alternatives, distinct same-name targets,
literal script text in a comment, keyboard expansion and file navigation.

| Project / center | Nodes / edges in index | Build s | Local query ms | Visible nodes / edges | Chrome median / max ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| RepoAtlas (historical baseline) / walk | 3428 / 2836 | 0.459 | 0.086 | 15 / 32 | 12.5 / 26.3 |
| Outpost Zero / MainScene.create | 3138 / 3217 | 0.339 | 0.093 | 15 / 27 | 12.6 / 16.8 |
| Synthetic / hub | 4006 / 4002 | 0.226 | 2.005 | 15 / 14 | 19.3 / 19.7 |

Build is a single in-process snapshot construction. Query is the median of
100 depth-two requests before JSON serialization. Chrome times measure ten
alternating depth-one and depth-two changes through HTTP, DOM update and two
animation frames on a warm snapshot. These are local observations, not latency
guarantees. The synthetic hub calls 4000 different functions. The default
budget hid 3986 neighbors. Outpost Zero hid 92 nodes and 117 edges at depth two.

Open [Impact Analysis](impact.md) from a symbol to compare a short candidate
chain with a fully resolved static route. Filters in that dialog are independent.

![Symbol Graph with candidate calls](assets/symbol-rc.png)
