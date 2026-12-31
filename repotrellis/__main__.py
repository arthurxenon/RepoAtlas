"""Command-line interface for RepoTrellis."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .analyzer import analyze


def main(argv=None):
    parser = argparse.ArgumentParser(prog="repotrellis", description="Explore your repository's architecture locally.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="Check interpreter, Git and parser grammars")
    for name, help_text in (("scan", "Analyze a repository"), ("symbols", "Export symbol index"),
                            ("calls", "Export symbol graph")):
        scan = commands.add_parser(name, help=help_text)
        scan.add_argument("path", nargs="?", default=".")
        scan.add_argument("-o", "--output", type=Path, help="Output file (default: standard output)")
        scan.add_argument("--max-files", type=int, default=3000)
    serve = commands.add_parser("serve", help="Start the local interactive explorer")
    serve.add_argument("path", nargs="?", default=".")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--no-browser", action="store_true")
    serve.add_argument("--max-files", type=int, default=3000)
    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            from .doctor import doctor
            return doctor()
        if args.command in ("scan", "symbols", "calls"):
            from .analyzer import analyze_symbols
            scan = analyze if args.command == "scan" else analyze_symbols
            report = scan(args.path, args.max_files)
            for item in report["diagnostics"]:
                if item["message"].startswith("Tree-sitter unavailable"):
                    print(item["message"], file=sys.stderr)
            if args.command == "calls":
                from .calls import SymbolGraph
                graph = SymbolGraph.from_report(report)
                stats = graph.call_stats()
                print("Call index · {resolved} resolved · {candidate} candidate · {unresolved} unresolved".format(**stats),
                      file=sys.stderr)
                report = graph.to_dict()
            elif args.command == "symbols":
                if report["truncated"]:
                    print("Symbol index truncated", file=sys.stderr)
                report = report["symbol_index"]
            content = json.dumps(report, ensure_ascii=True, indent=2) + "\n"
            if args.output:
                args.output.write_text(content, encoding="utf-8")
                print(f"Report saved to {args.output}", file=sys.stderr)
            else:
                print(content, end="")
        else:
            from .server import serve_local

            serve_local(args.path, args.port, args.max_files, not args.no_browser)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"RepoTrellis: {exc}\n")
    except KeyboardInterrupt:
        print("\nStopped RepoTrellis.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
