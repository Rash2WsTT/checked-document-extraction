"""Running the tool over a folder: read, check, write the Excel, keep what was read.

Every document's reading is saved as a small file as soon as it is done. If
the run stops (the daily limit, a closed laptop), starting it again carries on
from where it stopped and does not spend requests on documents already read.

A scan or a photo (a file with no text stored inside) gets three more protections:
- it is read by a second, different model as well, and the two readings are
  compared (crosscheck.py);
- the usual model can read it a second time: where its own two readings differ,
  the reading is not steady and the field is flagged;
- its softness is measured in code (picture.py). On a soft picture the invoice /
  receipt number is flagged, the one value that readings of soft pictures got
  wrong without any other check noticing; a poor picture is turned away.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from decimal import Decimal

from .checks import Flag, review
from .crosscheck import AGREEMENT_LINE, cross_check, turned_away_cause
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


ASK = "please send a sharper scan or photo."


def better_picture_reason(causes: list[str]) -> str:
    """One sentence for a picture that is turned away, whatever the number of causes."""
    if len(causes) == 1 and causes[0].startswith("blur "):
        return f"Picture too soft ({causes[0]}): {ASK}"
    return f"Picture not clear enough to rely on ({'; '.join(causes)}): {ASK}"


def soft_picture_flags(doc: ExtractedDocument, quality: PictureQuality, line: float = SOFT_LINE) -> list[Flag]:
    """A soft picture: the invoice / receipt number is flagged, on this document only, in one sentence.

    Why only the number: in 347 readings of 83 pictures at or below the upper line, the only values
    read wrongly without another check noticing were two invoice numbers, both on soft pictures.
    No date and no digit inside a description was misread there. Amounts are covered by the sums.
    A soft picture with no number read on it gets no mark from here.
    """
    if not doc.document_number:
        return []
    word = "receipt" if doc.doc_type == "receipt" else "invoice"
    return [Flag("document_number", "soft_picture",
                 f"Soft picture (blur {quality.percent}%): compare the {word} number with the picture.")]


def _waver_flags(check, already: frozenset[str] = frozenset()) -> list[Flag]:
    """The same reader, asked twice, gave two answers: say so in plain words.

    A field on which the two readers already differ is not named a second time.
    """
    return [Flag(f.field, "reading_wavers",
                 f.reason.replace("Two readers disagree on", "The usual reader, reading twice, gave two answers for"))
            for f in check.flags if f.field not in already]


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
    the first, the invoice / receipt number is flagged; above the second, the picture is turned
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
    for which in (reader, second):
        if hasattr(which, "say"):
            which.say = say                # a reader that has to wait says so in the same place as everything else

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
        differing: frozenset[str] = frozenset()    # fields on which the two readers gave different values
        away: list[str] = []                       # every cause for turning the picture away, a few words each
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
                    away.append(turned_away_cause(check, agreement_line))
                else:
                    flags += check.flags
                    differing = frozenset(f.field for f in check.flags)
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
                    away.append(f"read twice, the usual reader gave the same value for only {steady.percent or 0}% "
                                f"of it, limit {int(agreement_line * 100)}%")
                else:
                    flags += _waver_flags(steady, differing)
                if steady.flags:
                    note += f"; read twice: {len(steady.flags)} field(s) differ"
        if quality is not None:
            if quality.softness is None:
                flags.append(Flag("document", "picture_not_measured",
                                  "The sharpness of this picture could not be measured: compare the invoice / receipt "
                                  "number with the picture."))
            elif poor_line is not None and quality.softness > poor_line:
                away.insert(0, f"blur {quality.percent}%, limit {_percent(poor_line)}%")
            elif soft_line is not None and quality.softness > soft_line:
                flags += soft_picture_flags(doc, quality, soft_line)
            if quality.softness is not None:
                note += f"; blur {quality.percent}%"
        turned_away = bool(away)
        if turned_away:
            flags = [Flag("document", "better_picture", better_picture_reason(away))]
        results.append(Result(path.name, doc, flags, agreement=agreement, turned_away=turned_away,
                              has_text=not is_picture, blur=quality.percent if quality is not None else None))
        outcome = "Better picture needed" if turned_away else ("Check" if flags else "OK")
        say(f"  {n}/{len(files)} {path.name}: {outcome} ({'read now' if new else 'read earlier'}{note})")
    write_excel(results, out_dir / "result.xlsx", decimals=decimals)
    write_csv(results, out_dir / "result.csv", decimals=decimals)
    if measured:
        (out_dir / "picture_quality.json").write_text(json.dumps(measured, indent=1), encoding="utf-8")
    return results, waiting
