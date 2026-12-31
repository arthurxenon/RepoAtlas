"""Run from project root with python -m tools.bench."""
import cProfile
import json
import sys
import statistics
import tempfile
import time
import tracemalloc
from pathlib import Path

from repotrellis.analyzer import analyze


def measure(root):
    report = analyze(root)
    samples = []
    for _ in range(3):
        start = time.perf_counter()
        analyze(root)
        samples.append(time.perf_counter() - start)
    total = statistics.median(samples)
    with cProfile.Profile() as profile:
        analyze(root)
    stats = profile.getstats()
    def ms(name):
        return round(1000 * sum(s.totaltime for s in stats if getattr(s.code, "co_name", "") == name), 1)
    tracemalloc.start()
    analyze(root)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(len(report['nodes']), len(report['edges']), round(total*1000, 1),
          *map(ms, ['discover', 'parse', 'resolve', 'build_graph', 'make_report']),
          len(json.dumps(report)), round(peak/1048576, 2), flush=True)
    if len(report['nodes']) == 3000:
        if '--profile' in sys.argv:
            profile.print_stats('tottime')


def generate(root, size):
    for i in range(size):
        file = root / f'g{i%10}/{i}.ts'
        file.parent.mkdir(exist_ok=True)
        file.write_text(''.join(f"import '../g{j%10}/{j}';\n" for j in range(max(i-4, 0), i))
                        + f'export const f{i} = () => {i};', encoding='utf8')


if __name__ == '__main__':
    print('files edges total_ms discovery parse resolve graph report bytes peak_MiB')
    for size in (30, 100, 500, 1000, 3000):
        with tempfile.TemporaryDirectory(dir='.') as directory:
            generate(Path(directory), size)
            measure(directory)
