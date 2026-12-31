"""Run from the checkout with python -m tools.bench_symbols."""
from pathlib import Path
from tempfile import TemporaryDirectory
from statistics import median
from time import perf_counter
import tracemalloc
import sys

if "--baseline" in sys.argv:
    from repoatlas.analyzer import analyze  # historical v0.1.5 baseline
else:
    from repotrellis.analyzer import analyze


def measure(root, scan):
    start = perf_counter()
    report = scan(root)
    elapsed = perf_counter() - start
    assert not report["diagnostics"], report["diagnostics"][:1]
    if "symbol_index" in report:
        calls = [r for r in report["symbol_index"]["references"] if r["kind"] == "call"]
        assert len(calls) == len(report["nodes"]) and all(r["status"] == "resolved" for r in calls)
    return elapsed


def generate(root, count):
    for i in range(count // 2):
        (root / f"p{i}.py").write_text(
            f"from p{(i+1) % (count//2)} import f as g\ndef f(x): return g(x)\n")
        (root / f"j{i}.ts").write_text(
            f"import {{f as g}} from './j{(i+1) % (count//2)}'; export function f(x:number){{return g(x)}}")


if __name__ == "__main__":
    for count in (20, 2000):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            generate(root, count)
            scans = [analyze]
            if "--baseline" not in sys.argv:
                from repotrellis.analyzer import analyze_symbols
                scans.append(analyze_symbols)
            for scan in scans:
                measure(root, scan)
                seconds = median(measure(root, scan) for _ in range(3))
                tracemalloc.start()
                measure(root, scan)
                peak = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
                print(count, scan.__name__, round(seconds, 4), round(peak / 1048576, 2))
