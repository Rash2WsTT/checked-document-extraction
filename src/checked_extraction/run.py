"""Running the tool over a folder: read, check, write the Excel, keep what was read.

Every document's reading is saved as a small file as soon as it is done. If
the run stops (the daily limit, a closed laptop), starting it again carries on
from where it stopped and does not spend requests on documents already read.

A scan or a photo (a file with no text stored inside) is read by a second,
different model as well, and the two readings are compared: see crosscheck.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from decimal import Decimal

from .checks import Flag, review
from .crosscheck import AGREEMENT_LINE, cross_check, turned_away_reason
from .export import Result, write_csv, write_excel
from .reader import FILE_TYPES, DailyLimitReached, ReadingFailed
from .schema import ExtractedDocument


def text_inside(path: Path) -> str:
    """The text stored inside a PDF (empty for scans and pictures)."""
    if path.suffix.lower() != ".pdf":
        return ""
    try:
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    except Exception:
        return ""


def documents_in(folder: Path) -> list[Path]:
    if folder.is_file():
        return [folder]
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in FILE_TYPES)


class _NotYet(Exception):
    """This document has to wait for a later run."""


def run(source: Path | str, out_dir: Path | str, reader, limit: Optional[int] = None, decimals: int = 2,
        say: Callable[[str], None] = print, second=None,
        agreement_line: Decimal = AGREEMENT_LINE) -> tuple[list[Result], list[Path]]:
    """Returns the results, and the documents still waiting (not read yet).

    second: a reader with a different model. When given, every document with no text
    inside (a scan or a photo) is read by it too and the two readings are compared.
    """
    source, out_dir = Path(source), Path(out_dir)
    saved, saved_second = out_dir / "readings", out_dir / "second_readings"
    saved.mkdir(parents=True, exist_ok=True)
    files = documents_in(source)
    results: list[Result] = []
    waiting: list[Path] = []
    state = {"new": 0}
    stopped: set[int] = set()              # readers that hit their daily limit (each model has its own)

    def reading(which, folder: Path, path: Path) -> tuple[ExtractedDocument, bool]:
        """What this reader read in this document, from the saved file if there is one. True = read just now."""
        cache = folder / (path.name + ".json")
        if cache.exists():
            return ExtractedDocument.model_validate_json(cache.read_text(encoding="utf-8")), False
        if which is None or id(which) in stopped or (limit is not None and state["new"] >= limit):
            raise _NotYet()
        try:
            doc = which.read(path)
        except DailyLimitReached as error:
            stopped.add(id(which))
            say(f"  stopped: {error}")
            raise _NotYet() from error
        state["new"] += 1
        folder.mkdir(parents=True, exist_ok=True)
        cache.write_text(doc.model_dump_json(indent=1), encoding="utf-8")
        return doc, True

    for n, path in enumerate(files, start=1):
        try:
            doc, new = reading(reader, saved, path)
        except _NotYet:
            waiting.append(path)
            continue
        except ReadingFailed as error:
            results.append(Result(path.name, ExtractedDocument(),
                                  [Flag("document", "not_read", f"This document could not be read: {error}")]))
            say(f"  {n}/{len(files)} {path.name}: could not be read ({error})")
            continue
        text = text_inside(path)
        flags = review(doc, text=text)
        agreement, turned_away, note = None, False, ""
        if second is not None and not text.strip():
            try:
                other, new_second = reading(second, saved_second, path)
            except _NotYet:
                waiting.append(path)               # the first reading is saved; the document is finished next run
                continue
            except ReadingFailed as error:
                flags.append(Flag("document", "not_cross_checked",
                                  f"The second reader could not read this document, so its values were not cross-checked ({error})."))
                note = "; second reader failed"
            else:
                new = new or new_second
                check = cross_check(doc, other)
                agreement = check.percent
                if check.agreement is None or check.agreement < agreement_line:
                    turned_away = True
                    flags = [Flag("document", "better_picture", turned_away_reason(check, agreement_line))]
                else:
                    flags += check.flags
                note = f"; two readers agree {agreement if agreement is not None else 0}%"
        results.append(Result(path.name, doc, flags, agreement=agreement, turned_away=turned_away,
                              has_text=bool(text.strip())))
        outcome = "Better picture needed" if turned_away else ("Check" if flags else "OK")
        say(f"  {n}/{len(files)} {path.name}: {outcome} ({'read now' if new else 'read earlier'}{note})")
    write_excel(results, out_dir / "result.xlsx", decimals=decimals)
    write_csv(results, out_dir / "result.csv", decimals=decimals)
    return results, waiting
