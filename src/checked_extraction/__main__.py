"""Command line:  python -m checked_extraction read <folder or file> [options]

Reads every PDF, JPG and PNG in the folder with the AI model, checks every
number in code, and writes result.xlsx and result.csv into the output folder.

Two more commands serve the public test collections (see public_sets.py):
  python -m checked_extraction prepare fatura|cord    100 pictures and their right answers into data\
  python -m checked_extraction score <folder> --out <results folder>    count again, sending nothing
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import public_sets
from .compare import report
from .reader import FALLBACK_MODEL, MODEL, GeminiReader, ReadingFailed, load_key
from .run import run


def _keep_usage(out_dir: Path, entries: list[dict]) -> None:
    """Add what Google reported for each request (tokens used) to usage.json, for working out the cost."""
    if not entries:
        return
    path = out_dir / "usage.json"
    try:
        earlier = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    except Exception:
        earlier = []
    path.write_text(json.dumps(earlier + entries, indent=1), encoding="utf-8")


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
    read.add_argument("--run", type=int, metavar="N",
                      help="read everything again into its own results folder (reading2, reading3, ...), "
                           "to see how steady the readings are")
    read.add_argument("--one-reader", action="store_true",
                      help="do not read scans and photos a second time (faster, but made-up values can pass)")
    read.add_argument("--read-once", action="store_true",
                      help="the usual model reads each scan and photo once instead of twice (one request less a picture, "
                           "but a reading that changes from one time to the next is not noticed)")
    read.add_argument("--second", action="store_true",
                      help="read with the second model, into a folder named second (to compare two readings)")
    prepare = sub.add_parser("prepare", help="take 100 pictures and their right answers out of a public test collection")
    prepare.add_argument("collection", choices=["fatura", "cord"])
    prepare.add_argument("--from", dest="origin", type=Path, help="the downloaded file (default: the one in data)")
    prepare.add_argument("--to", type=Path, help="where the pictures go (default: data/fatura_100 or data/cord_100)")
    score = sub.add_parser("score", help="count a public test collection again from its saved readings; sends nothing")
    score.add_argument("source", type=Path, help="the prepared folder, with answers.json in it")
    score.add_argument("--out", type=Path, required=True, help="the folder with the saved readings")
    args = parser.parse_args(argv)
    if args.command == "prepare":
        return _prepare(args)
    if args.command == "score":
        if not (args.source / public_sets.ANSWERS).exists():
            print(f"No {public_sets.ANSWERS} in {args.source}")
            return 2
        text, _ = public_sets.score_folder(args.source, args.out)
        (args.out / "public_report.txt").write_text(text, encoding="utf-8")
        print(text.split("\nEvery difference")[0].rstrip())
        print(f"\nReport: {args.out / 'public_report.txt'}")
        return 0

    source = args.source
    if not source.exists():
        print(f"Not found: {source}")
        return 2
    if args.second:
        args.model = FALLBACK_MODEL
    name = "second" if args.second else ("reading" if not args.run or args.run < 2 else f"reading{args.run}")
    out_dir = args.out or (source if source.is_dir() else source.parent) / name
    try:
        key = load_key(Path.cwd())
    except ReadingFailed as error:
        print(error)
        return 2
    reader = GeminiReader(api_key=key, model=args.model)
    second = None if (args.one_reader or args.second) else GeminiReader(api_key=key, model=FALLBACK_MODEL)
    print(f"Reading with {args.model}. Results go to {out_dir}")
    read_twice = second is not None and not args.read_once
    if second:
        print(f"Scans and photos are also read by {FALLBACK_MODEL}, and the two readings are compared.")
    if read_twice:
        print(f"{args.model} reads each scan and photo twice, to see whether its reading is steady.")
    results, waiting = run(source, out_dir, reader, limit=args.limit, decimals=0 if args.whole_numbers else 2,
                           second=second, read_twice=read_twice)
    ok = sum(1 for r in results if not r.flags)
    away = sum(1 for r in results if r.turned_away)
    requests = reader.requests_made + (second.requests_made if second else 0)
    print(f"\nDone: {len(results)} document{'' if len(results) == 1 else 's'}, {ok} OK, {len(results) - ok - away} marked Check, "
          f"{away} {'needs' if away == 1 else 'need'} a better picture. Requests sent to the models in this run: {requests}.")
    _keep_usage(out_dir, reader.usage_log + (second.usage_log if second else []))
    if waiting:
        print(f"Still waiting to be read: {len(waiting)}. Run the same command again to carry on.")
    print(f"Excel: {out_dir / 'result.xlsx'}")
    truth = args.truth or (source / "truth.json" if source.is_dir() and (source / "truth.json").exists() else None)
    if truth:
        text = report(results, truth)
        (out_dir / "report.txt").write_text(text, encoding="utf-8")
        print(f"Report: {out_dir / 'report.txt'}\n")
        print(text.split("\nBy field")[0].rstrip())
    if source.is_dir() and (source / public_sets.ANSWERS).exists():
        text = public_sets.report(results, public_sets.load_answers(source), waiting=len(waiting))
        (out_dir / "public_report.txt").write_text(text, encoding="utf-8")
        print(f"Report: {out_dir / 'public_report.txt'}\n")
        print(text.split("\nEvery difference")[0].rstrip())
    return 0


FATURA_FILE = "FATURA2.zip"
CORD_FILE = "test-00000-of-00001-9c204eb3f4e11791.parquet"


def _prepare(args) -> int:
    data = Path.cwd() / "data"
    origin = args.origin or data / (FATURA_FILE if args.collection == "fatura" else CORD_FILE)
    target = args.to or data / f"{args.collection}_100"
    if not origin.exists():
        print(f"Not found: {origin}")
        return 2
    if (target / public_sets.ANSWERS).exists():
        print(f"Already prepared: {target}. Nothing was changed.")
        return 0
    print(f"Taking the pictures out of {origin.name}. This takes up to a minute.")
    try:
        if args.collection == "fatura":
            made = public_sets.prepare_fatura(origin, target)
        else:
            made = public_sets.prepare_cord(origin, target)
    except ReadingFailed as error:
        print(error)
        return 2
    answers = public_sets.load_answers(target)["documents"]
    again = sum(1 for a in answers.values() if a.get("saved_again_as_jpeg"))
    print(f"Done: {made} pictures and {public_sets.ANSWERS} in {target}."
          + (f" {again} large pictures were saved again as JPEG." if again else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
