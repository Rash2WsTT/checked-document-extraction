"""Running the tool over a folder: read, check, write the Excel, keep what was read.

Every document's reading is saved as a small file as soon as it is done. If
the run stops (the daily limit, a closed laptop), starting it again carries on
from where it stopped and does not spend requests on documents already read.

A scan or a photo (a file with no text stored inside) gets three more protections:
- it is read by a second, different model as well, and the two readings are
  compared (crosscheck.py);
- the usual model can read it a second time: where its own two readings differ,
  the reading is not steady and the field is flagged;
- its softness is measured in code (picture.py). A soft picture has the values
  that no sum can prove flagged; a poor one is turned away.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from decimal import Decimal

from .checks import Flag, review
from .checks import terms_in_days
from .crosscheck import AGREEMENT_LINE, cross_check, turned_away_reason
from .export import Result, write_csv, write_excel
from .picture import POOR_LINE, SOFT_LINE, PictureQuality, quality_of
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


def _percent(share: float) -> int:
    return int(round(share * 100))


def too_soft_reason(quality: PictureQuality, line: float = POOR_LINE) -> str:
    return (f"The picture is too soft to rely on: the blurred edge of a letter is {quality.percent}% of the letter's "
            f"height (the line is {_percent(line)}%). At that point digits such as 6 and 8 or 3 and 5 look the same. "
            "A sharper scan or photo is needed.")


def soft_picture_flags(doc: ExtractedDocument, quality: PictureQuality, line: float = SOFT_LINE) -> list[Flag]:
    """A soft picture: only the values that nothing else proves are flagged, on this document only.

    Amounts are proven by the sums. The two dates are proven when the document prints its
    payment terms and the dates fit them. The document number, a date without terms, and
    numbers inside descriptions rest on reading alone.
    """
    flags = []
    if doc.document_number:
        flags.append(Flag(
            "document_number", "soft_picture",
            f"Soft picture: the blurred edge of a letter is {quality.percent}% of the letter's height (clear pictures "
            f"are at most {_percent(line)}%), so similar digits such as 6 and 8 can be mistaken. No sum proves the "
            "invoice / receipt number: compare it with the picture."))
    dates_proven = (terms_in_days(doc.payment_terms) is not None and doc.issue_date is not None
                    and doc.due_date is not None)          # check_terms has compared them; a mismatch is flagged there
    if not dates_proven:
        for name, words in (("issue_date", "the document date"), ("due_date", "the due date")):
            if getattr(doc, name) is not None:
                flags.append(Flag(name, "soft_picture",
                                  f"Soft picture: nothing proves {words}: compare it with the picture."))
    if any(line_item.description and any(ch.isdigit() for ch in line_item.description) for line_item in doc.line_items):
        flags.append(Flag("line_items", "soft_picture",
                          "Soft picture: numbers inside descriptions (for example 'pack of 25') are not proven either."))
    if not flags:
        flags.append(Flag("document", "soft_picture",
                          f"Soft picture: the blurred edge of a letter is {quality.percent}% of the letter's height."))
    return flags


def _waver_flags(check) -> list[Flag]:
    """The same reader, asked twice, gave two answers: say so in plain words."""
    return [Flag(f.field, "reading_wavers",
                 f.reason.replace("Two readers disagree on", "The usual reader, reading twice, gave two answers for"))
            for f in check.flags]


def run(source: Path | str, out_dir: Path | str, reader, limit: Optional[int] = None, decimals: int = 2,
        say: Callable[[str], None] = print, second=None,
        agreement_line: Decimal = AGREEMENT_LINE, read_twice: bool = False, measure_pictures: bool = True,
        soft_line: Optional[float] = SOFT_LINE, poor_line: Optional[float] = POOR_LINE,
        ) -> tuple[list[Result], list[Path]]:
    """Returns the results, and the documents still waiting (not read yet).

    second: a reader with a different model. When given, every document with no text
    inside (a scan or a photo) is read by it too and the two readings are compared.
    read_twice: the usual reader reads every scan and photo a second time (one more request).
    measure_pictures: measure how soft every scan and photo is. soft_line / poor_line: above
    the first, the values nothing proves are flagged; above the second, the picture is turned
    away. None switches a line off.
    """
    source, out_dir = Path(source), Path(out_dir)
    saved, saved_second, saved_again = out_dir / "readings", out_dir / "second_readings", out_dir / "repeat_readings"
    saved.mkdir(parents=True, exist_ok=True)
    files = documents_in(source)
    results: list[Result] = []
    waiting: list[Path] = []
    measured: dict[str, Optional[float]] = {}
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
        is_picture = not text.strip()
        flags = review(doc, text=text)
        agreement, note = None, ""
        away: list[str] = []                       # every reason for turning the picture away
        quality = None
        if is_picture and measure_pictures:
            quality = quality_of(path)
            measured[path.name] = quality.softness
        if is_picture and second is not None:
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
                    away.append(turned_away_reason(check, agreement_line))
                else:
                    flags += check.flags
                note = f"; two readers agree {agreement if agreement is not None else 0}%"
        if is_picture and read_twice:
            try:
                again, new_again = reading(reader, saved_again, path)
            except _NotYet:
                waiting.append(path)
                continue
            except ReadingFailed as error:
                flags.append(Flag("document", "not_read_twice",
                                  f"The second reading by the usual reader failed, so its steadiness was not checked ({error})."))
            else:
                new = new or new_again
                steady = cross_check(doc, again)
                if steady.agreement is None or steady.agreement < agreement_line:
                    away.append(f"The usual reader, reading this picture twice, gave the same value for only "
                                f"{steady.percent or 0}% of the fields (the line is {int(agreement_line * 100)}%). "
                                "The picture is too poor to rely on: a better scan or photo is needed.")
                else:
                    flags += _waver_flags(steady)
                if steady.flags:
                    note += f"; read twice: {len(steady.flags)} field(s) differ"
        if quality is not None:
            if quality.softness is None:
                flags.append(Flag("document", "picture_not_measured",
                                  "The sharpness of this picture could not be measured. Compare the invoice / receipt "
                                  "number and the dates with the picture."))
            elif poor_line is not None and quality.softness > poor_line:
                away.append(too_soft_reason(quality, poor_line))
            elif soft_line is not None and quality.softness > soft_line:
                flags += soft_picture_flags(doc, quality, soft_line)
            if quality.softness is not None:
                note += f"; blur {quality.percent}%"
        turned_away = bool(away)
        if turned_away:
            flags = [Flag("document", "better_picture", reason) for reason in away]
        results.append(Result(path.name, doc, flags, agreement=agreement, turned_away=turned_away,
                              has_text=not is_picture, blur=quality.percent if quality is not None else None))
        outcome = "Better picture needed" if turned_away else ("Check" if flags else "OK")
        say(f"  {n}/{len(files)} {path.name}: {outcome} ({'read now' if new else 'read earlier'}{note})")
    write_excel(results, out_dir / "result.xlsx", decimals=decimals)
    write_csv(results, out_dir / "result.csv", decimals=decimals)
    if measured:
        (out_dir / "picture_quality.json").write_text(json.dumps(measured, indent=1), encoding="utf-8")
    return results, waiting
