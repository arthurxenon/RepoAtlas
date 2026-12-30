"""Time warm Python queries and measure encoded HTTP payload size."""
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from repoatlas.symbol_api import Snapshot


def measure(label, analysis, **kwargs):
    times = []
    for _ in range(51):
        start = perf_counter_ns()
        result = analysis.query(**kwargs)
        times.append(perf_counter_ns()-start)
    print(label, round(median(times[1:])/1e6, 3), "ms",
          len(json.dumps(result).encode()), "bytes", len(result["items"]),
          "results", result["examined"], result["limits"])


def real(root):
    snapshot = Snapshot(root.resolve(), 3000)
    analysis = snapshot.analysis
    view = analysis.resolved["calls"]
    node = max(view.nodes, key=lambda uid: len(view.incoming(uid)))
    print(root.resolve().name, view.nodes[node]["name"])
    measure("upstream", analysis, start=node)
    items = analysis.query(node)["items"]
    if items:
        measure("paths", analysis, start=items[-1]["id"], end=node)


def synthetic(root, n=2000):
    code = "".join(f"def f{i}(): f{(i+1)%n}(); sink()\n" for i in range(n))
    code += "def sink(): pass\ndef hub():\n" + "".join(f"    f{i}()\n" for i in range(n))
    code += "def alt(): pass\n"*50 + "def choice(): alt()\n"
    (root / "generated.py").write_text(code)
    snapshot = Snapshot(root, 3000)
    a = snapshot.analysis
    ids = {node["name"]: node["id"] for node in snapshot.rows}
    measure("fan-in", a, start=ids["sink"])
    measure("fan-out", a, start=ids["hub"], direction="downstream")
    measure("cycle", a, start=ids["f0"], depth=32, direction="downstream")
    measure("alternatives", a, start=ids["hub"], end=ids["sink"], limit=8)
    measure("limited", a, start=ids["hub"], end=ids["sink"], budget=100)
    measure("ambiguous", a, start=ids["choice"], direction="downstream", candidates=True)
    assert len(a.resolved["calls"].recursion()["cycles"][0]) == n


if __name__ == "__main__":
    for path in sys.argv[1:]:
        real(Path(path))
    with TemporaryDirectory() as tmp:
        synthetic(Path(tmp).resolve())
