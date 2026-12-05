"""Command line:  python -m checked_extraction read <folder or file> [options]

Reads every PDF, JPG and PNG in the folder with the AI model, checks every
number in code, and writes result.xlsx and result.csv into the output folder.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .compare import report
from .reader import FALLBACK_MODEL, MODEL, GeminiReader, ReadingFailed, load_key
from .run import run


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m checked_extraction")
    sub = parser.add_subparsers(dest="command", required=True)
    read = sub.add_parser("read", help="read and check the documents in a folder")
    read.add_argument("source", type=Path, help="a folder of documents, or one document")
    read.add_argument("--out", type=Path, help="where the results go (default: a folder named reading inside the source)")
    read.add_argument("--limit", type=int, help="read at most this many new documents in this run")
    read.add_argument("--whole-numbers", action="store_true", help="show amounts without decimals")
    read.add_argument("--truth", type=Path,
                      help="right answers of sample documents; a truth.json in the folder is used by itself")
    read.add_argument("--model", default=MODEL)
    read.add_argument("--second", action="store_true",
                      help="read with the second model, into a folder named second (to compare two readings)")
    args = parser.parse_args(argv)

    source = args.source
    if not source.exists():
        print(f"Not found: {source}")
        return 2
    if args.second:
        args.model = FALLBACK_MODEL
    out_dir = args.out or (source if source.is_dir() else source.parent) / ("second" if args.second else "reading")
    try:
        key = load_key(Path.cwd())
    except ReadingFailed as error:
        print(error)
        return 2
    reader = GeminiReader(api_key=key, model=args.model)
    print(f"Reading with {args.model}. Results go to {out_dir}")
    results, waiting = run(source, out_dir, reader, limit=args.limit, decimals=0 if args.whole_numbers else 2)
    ok = sum(1 for r in results if not r.flags)
    print(f"\nDone: {len(results)} documents, {ok} OK, {len(results) - ok} marked Check. "
          f"Requests sent to the model in this run: {reader.requests_made}.")
    if waiting:
        print(f"Still waiting to be read: {len(waiting)}. Run the same command again to carry on.")
    print(f"Excel: {out_dir / 'result.xlsx'}")
    truth = args.truth or (source / "truth.json" if source.is_dir() and (source / "truth.json").exists() else None)
    if truth:
        text = report(results, truth)
        (out_dir / "report.txt").write_text(text, encoding="utf-8")
        print(f"Report: {out_dir / 'report.txt'}\n")
        print("\n".join(text.splitlines()[:11]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
