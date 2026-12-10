"""What the demo app does, kept apart from the screen so it can be tested without a browser.

The demo has two parts. "Examples" shows six sample documents with the readings
the real models gave for them, saved in the examples folder, so looking at them
costs no request. "Your own documents" reads a few uploaded files live, within
a daily allowance shared by all visitors.
"""

from __future__ import annotations

import datetime
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .export import AWAY_TITLES, DOC_COLUMNS, Result, build, words_for_empty
from .reader import FILE_TYPES, ReadingFailed
from .run import run

MAX_FILES = 5              # uploads in one go
MAX_MEGABYTES = 5          # per file
DAILY_REQUESTS = 60        # for all visitors together; a picture takes three requests
PER_FILE = 3               # the most one file can take: two readings by the usual model, one by the second


class _SavedReadingsOnly:
    """Stands where the second reader would: the examples only use readings saved earlier."""

    def read(self, path):
        raise ReadingFailed("no saved second reading for this example")


def example_results(examples: Path, work: Path) -> tuple[list[Result], Path]:
    """The six examples, checked from their saved readings. Nothing is sent to a model."""
    out = Path(work) / "reading"
    if not out.exists():
        shutil.copytree(Path(examples) / "reading", out)
    results, _ = run(examples, out, reader=None, second=_SavedReadingsOnly(), say=lambda line: None)
    return results, out


@dataclass
class Allowance:
    """How many requests the demo may still send today."""

    limit: int = DAILY_REQUESTS
    day: Optional[datetime.date] = None
    used: int = 0

    def left(self, today: datetime.date) -> int:
        if self.day != today:
            self.day, self.used = today, 0
        return max(0, self.limit - self.used)

    def spend(self, requests: int, today: datetime.date) -> None:
        self.left(today)
        self.used += requests


def refusal(files: list[tuple[str, int]], left: int) -> Optional[str]:
    """Why these uploads (name, size in bytes) cannot be read now; None when they can."""
    if not files:
        return "Choose at least one file."
    if len(files) > MAX_FILES:
        return f"Please upload at most {MAX_FILES} files at a time."
    for name, size in files:
        if Path(name).suffix.lower() not in FILE_TYPES:
            return f"{name}: only PDF, JPG and PNG files can be read."
        if size > MAX_MEGABYTES * 1024 * 1024:
            return f"{name} is larger than {MAX_MEGABYTES} MB."
    if PER_FILE * len(files) > left:
        return ("Today's free requests for this demo are used up or too few for these files. "
                "The examples still work, and the allowance starts again tomorrow.")
    return None


def read_uploads(files: list[tuple[str, bytes]], work: Path, reader, second,
                 say: Callable[[str], None] = lambda line: None) -> tuple[list[Result], Path, int]:
    """Save the uploads in a work folder, read and check them. Returns results, the results folder, how many still wait."""
    source = Path(work) / "uploads"
    source.mkdir(parents=True, exist_ok=True)
    for name, data in files:
        (source / Path(name).name).write_bytes(data)       # Path(name).name: never write outside the work folder
    out = Path(work) / "reading"
    results, waiting = run(source, out, reader, second=second, say=say, read_twice=True)
    return results, out, len(waiting)


def table(results: list[Result]) -> tuple[list[str], list[list]]:
    """The Documents sheet as titles and rows, for showing on the screen. Turned-away pictures are not in it."""
    return [title for title, *_ in DOC_COLUMNS], build(results).documents


def away_table(results: list[Result]) -> list[dict[str, str]]:
    """The pictures that were turned away: file, blur, and one sentence saying what to do."""
    return [{title: shown(value) for title, value in zip(AWAY_TITLES, row)} for row in build(results).away]


def shown(value) -> str:
    """One cell as the screen shows it: empty stays empty, amounts get two decimals."""
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:,.2f}"
    return str(value)


def screen_table(results: list[Result]) -> list[dict[str, str]]:
    """The rows for the screen. The files to download keep the real numbers."""
    titles, rows = table(results)
    kept = [r for r in results if not r.turned_away]
    return [{title: shown(value) or (words_for_empty(result, title) or "") for title, value in zip(titles, row)}
            for result, row in zip(kept, rows)]


ONE_LINE = "Your invoices and receipts in one spreadsheet, with every number checked."

# The limits a visitor of the demo page should know, in the words Rash approved (Draft 02, Part B: L1, L4, L5, L8).
PAGE_LIMITS = (
    ("Tested only on invented documents.",
     "Every test document so far was made by this project's own program: 42 invoices and receipts, 14 of them read "
     "as PDFs, and 154 scans and photos made from the 42. Real documents vary more: layouts, stamps, folds, shadows. "
     "No accuracy figure is claimed until the results on public test sets are published."),
    ("On a soft picture, only the number is marked.",
     "Between 20% and 22% blur, the tool marks the invoice or receipt number for you to compare with the picture. "
     "In the tests, dates on such pictures were read right every time, but nothing in the tool confirms them."),
    ("Some good pictures are turned away.",
     "Above 22% blur a picture is turned away even if it would have been read right, and so is a picture where the "
     "two readers agree on less than 90% of it. Of the 33 test pictures above 22%, 14 had a misread number or date; "
     "the other 19 were turned away too. The rule: better to ask for a new photo than to hand back a wrong number."),
    ("The demo uses Google's free service.",
     "Google may review what is sent, so upload only invented or public documents. All visitors share a daily "
     f"allowance of {DAILY_REQUESTS} requests: about {DAILY_REQUESTS // PER_FILE} pictures, or {DAILY_REQUESTS} PDFs "
     "with text inside, a day."),
)

TABLE_NOTE = ("\"none found\": no such value on the document. "
              "Picture blur %: how wide the blurred edge of a letter is, as a percent of its height (lower is clearer). "
              "\"not needed: PDF with text\": read once and checked against its own text. "
              "The Excel file colours the cells to look at and explains itself on its last sheet.")


def summary(results: list[Result]) -> str:
    ok = sum(1 for r in results if not r.flags)
    away = sum(1 for r in results if r.turned_away)
    return (f"{len(results)} document{'' if len(results) == 1 else 's'}: {ok} OK, {len(results) - ok - away} to check, "
            f"{away} {'needs' if away == 1 else 'need'} a better picture.")
