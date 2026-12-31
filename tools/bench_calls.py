"""python -m tools.bench_calls . [other checkouts ...]"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from repotrellis.calls import CALLS, analyze_calls
from .bench_symbols import generate


def measure(label, root):
    start = perf_counter()
    doc = analyze_calls(root).to_dict()
    elapsed = perf_counter() - start
    assert not doc["coverage"]["truncated"]
    edges = [e for e in doc["edges"] if e["kind"] in CALLS]
    size = len((json.dumps(doc, indent=2) + "\n").encode())
    tracemalloc.start()
    analyze_calls(root).to_dict()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(label, len(doc["nodes"]), sum(e["status"] == "resolved" for e in edges),
          sum(e["status"] == "candidate" for e in edges), len(doc["unresolved_calls"]),
          len(doc["resolved"]["cycles"]), len(doc["expanded"]["cycles"]),
          round(elapsed, 3), size, round(peak / 1048576, 2), doc["coverage"]["skipped"])


if __name__ == "__main__":
    print("Project Nodes Resolved Possible Missing SCC SCC+ Seconds Bytes MiB Skipped")
    for path in sys.argv[1:]:
        measure(path, path)
    for count in (20, 2000):
        with TemporaryDirectory() as directory:
            generate(Path(directory), count)
            measure(count, directory)
