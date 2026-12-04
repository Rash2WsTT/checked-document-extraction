"""Running the tool over a folder: read, check, write the Excel, keep what was read.

Every document's reading is saved as a small file as soon as it is done. If
the run stops (the daily limit, a closed laptop), starting it again carries on
from where it stopped and does not spend requests on documents already read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from .checks import Flag, review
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


def run(source: Path | str, out_dir: Path | str, reader, limit: Optional[int] = None, decimals: int = 2,
        say: Callable[[str], None] = print) -> tuple[list[Result], list[Path]]:
    """Returns the results, and the documents still waiting (not read yet)."""
    source, out_dir = Path(source), Path(out_dir)
    saved = out_dir / "readings"
    saved.mkdir(parents=True, exist_ok=True)
    files = documents_in(source)
    results: list[Result] = []
    waiting: list[Path] = []
    new_readings = 0
    stopped = None
    for n, path in enumerate(files, start=1):
        cache = saved / (path.name + ".json")
        if cache.exists():
            doc, how = ExtractedDocument.model_validate_json(cache.read_text(encoding="utf-8")), "read earlier"
        elif stopped or (limit is not None and new_readings >= limit):
            waiting.append(path)
            continue
        else:
            try:
                doc, how = reader.read(path), "read now"
                new_readings += 1
                cache.write_text(doc.model_dump_json(indent=1), encoding="utf-8")
            except DailyLimitReached as error:
                stopped = str(error)
                say(f"  stopped: {error}")
                waiting.append(path)
                continue
            except ReadingFailed as error:
                results.append(Result(path.name, ExtractedDocument(),
                                      [Flag("document", "not_read", f"This document could not be read: {error}")]))
                say(f"  {n}/{len(files)} {path.name}: could not be read ({error})")
                continue
        flags = review(doc, text=text_inside(path))
        results.append(Result(path.name, doc, flags))
        say(f"  {n}/{len(files)} {path.name}: {'Check' if flags else 'OK'} ({how})")
    write_excel(results, out_dir / "result.xlsx", decimals=decimals)
    write_csv(results, out_dir / "result.csv", decimals=decimals)
    return results, waiting
