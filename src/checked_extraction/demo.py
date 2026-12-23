"""What the demo app does, kept apart from the screen so it can be tested without a browser.

The demo has two parts. "Examples" shows six sample documents with the readings
the real models gave for them, saved in the examples folder, so looking at them
costs no request. "Your own documents" reads a few uploaded files live, within
a daily allowance shared by all visitors.

The same page can be someone's own page, on their own Google key: three settings
(PAGE_KIND, PAGE_MAX_FILES, PAGE_DAILY_REQUESTS) change what differs. With none
of them set, the page is the public demo.
"""

from __future__ import annotations

import datetime
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Optional

from .export import AWAY_TITLES, DOC_COLUMNS, Result, build, words_for_empty
from .reader import FILE_TYPES, ReadingFailed
from .run import run

MAX_FILES = 5              # uploads in one go, on the public demo
MAX_MEGABYTES = 5          # per file
DAILY_REQUESTS = 60        # on the public demo, for all visitors together; a picture takes three requests
PER_FILE = 3               # the most one file can take: two readings by the usual model, one by the second
MOST_FILES = 50            # the most a page's settings may allow in one go (about twelve minutes of reading)

SETTING_NAMES = ("PAGE_KIND", "PAGE_MAX_FILES", "PAGE_DAILY_REQUESTS")


class SettingsProblem(ValueError):
    """A setting is written in a way the page cannot use. The message names it, in plain words."""


@dataclass(frozen=True)
class Settings:
    """What differs between the public demo and someone's own page. With nothing set, it is the public demo."""

    own_page: bool = False                 # True: someone's own page, on their own Google key
    max_files: int = MAX_FILES
    daily_requests: int = DAILY_REQUESTS


def _whole_number(values: Mapping, name: str, usual: int, least: int, most: Optional[int], rule: str) -> int:
    written = values.get(name)
    if written is None or str(written).strip() == "":
        return usual
    text = str(written).strip()
    number = int(text) if text.isdigit() and not isinstance(written, bool) else None
    if number is None or number < least or (most is not None and number > most):
        raise SettingsProblem(f'{name} is set to "{text}". It must be {rule}.')
    return number


def settings_from(values: Mapping) -> Settings:
    """The page's settings, from the three names in SETTING_NAMES. A name left out keeps the demo's value."""
    kind = str(values.get("PAGE_KIND") or "demo").strip().lower()
    if kind not in ("demo", "own"):
        raise SettingsProblem(f'PAGE_KIND is set to "{kind}". It must be "demo" or "own".')
    return Settings(
        own_page=kind == "own",
        max_files=_whole_number(values, "PAGE_MAX_FILES", MAX_FILES, 1, MOST_FILES,
                                f"a whole number from 1 to {MOST_FILES}"),
        daily_requests=_whole_number(values, "PAGE_DAILY_REQUESTS", DAILY_REQUESTS, PER_FILE, None,
                                     f"a whole number, {PER_FILE} or more"),
    )


DEMO = Settings()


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


def refusal(files: list[tuple[str, int]], left: int, settings: Settings = DEMO) -> Optional[str]:
    """Why these uploads (name, size in bytes) cannot be read now; None when they can."""
    if not files:
        return "Choose at least one file."
    if len(files) > settings.max_files:
        return f"Please upload at most {settings.max_files} files at a time."
    for name, size in files:
        if Path(name).suffix.lower() not in FILE_TYPES:
            return f"{name}: only PDF, JPG and PNG files can be read."
        if size > MAX_MEGABYTES * 1024 * 1024:
            return f"{name} is larger than {MAX_MEGABYTES} MB."
    if PER_FILE * len(files) > left:
        if settings.own_page:
            return (f"Today's limit of {settings.daily_requests} requests for this page is used up or too few for "
                    "these files. It starts again tomorrow.")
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

# One line of the public demo (approved in Draft 05, Part C): Google's terms allow only its paid service where an
# application is offered to users in these countries, and the demo runs on a free key.
NOT_OFFERED = ("The live demo is not offered to visitors in the United Kingdom, the European Economic Area or "
               "Switzerland; the video and the published results show the same.")


def upload_notice(settings: Settings = DEMO) -> str:
    """What stands above the upload box."""
    if settings.own_page:
        return ("This is your own page. It runs on your own Google key: each document you upload here is sent to "
                "Google's AI service to be read, and any charge for the reading goes to your Google account.")
    return ("Demo only. Do not upload real or confidential documents, or anything with a real person's details. "
            "This demo uses Google's free service, where Google may review what is sent. "
            "Use invented or public documents.\n\n" + NOT_OFFERED)


def allowance_line(left: int, settings: Settings = DEMO) -> str:
    """The small line under the notice: how many files, and how many requests are left today."""
    files = f"Up to {settings.max_files} files, {MAX_MEGABYTES} MB each (PDF, JPG, PNG). "
    if settings.own_page:
        return files + f"Requests left today: {left} of {settings.daily_requests}. A scan or photo takes three."
    return files + f"Requests left for all visitors today: {left}. A scan or photo takes three."


def no_key(settings: Settings = DEMO) -> str:
    if settings.own_page:
        return ("No Google key is set up for this page, so it cannot read documents. "
                "The key goes where this page's settings are kept, under the name GEMINI_API_KEY.")
    return "No key is set up for this demo, so it cannot read new documents. The examples still work."


def waiting_line(waiting: int, settings: Settings = DEMO) -> str:
    """Said when Google would not read some of the uploads now."""
    if settings.own_page:
        return (f"{waiting} document(s) could not be read now: Google refused the request or its model was busy. "
                "Upload them again later.")
    return f"{waiting} document(s) could not be read now because Google's free limit was reached."


def page_limits(settings: Settings = DEMO) -> tuple[tuple[str, str], ...]:
    """The limits a visitor of the page should know, in the words Rash approved (Draft 02, Part B: L4, L5, L8;
    the first as changed in Draft 03, A3). On someone's own page the last one is about their own key."""
    daily = settings.daily_requests
    if settings.own_page:
        last = ("This page runs on your own Google key.",
                f"As a guard against a mistake, the page stops at {daily} requests a day: about {daily // PER_FILE} "
                f"pictures, or {daily} PDFs with text inside. The count starts again when the day changes or the "
                "page restarts, so it is a guard, not a guarantee.")
    else:
        last = ("The demo uses Google's free service.",
                "Google may review what is sent, so upload only invented or public documents. All visitors share a "
                f"daily allowance of {daily} requests: about {daily // PER_FILE} pictures, or {daily} PDFs "
                "with text inside, a day.")
    return (
        ("The tests are not your documents.",
         "The tool was tested on 120 invented invoices and receipts, 154 invented scans and photos, 100 public "
         "invoice pictures and 100 public receipt photos. The numbers, and what was turned away, are in the README "
         "on GitHub. Real documents vary more."),
        ("On a soft picture, only the number is marked.",
         "Between 20% and 22% blur, the tool marks the invoice or receipt number for you to compare with the picture. "
         "In the tests, dates on such pictures were read right every time, but nothing in the tool confirms them."),
        ("Some good pictures are turned away.",
         "Above 22% blur a picture is turned away even if it would have been read right, and so is a picture where "
         "the two readers agree on less than 90% of it. Of the 33 test pictures above 22%, 14 had a misread number "
         "or date; the other 19 were turned away too. The rule: better to ask for a new photo than to hand back a "
         "wrong number."),
        last,
    )


PAGE_LIMITS = page_limits()            # the public demo's

TABLE_NOTE = ("\"none found\": no such value on the document. "
              "Picture blur %: how wide the blurred edge of a letter is, as a percent of its height (lower is clearer). "
              "\"not needed: PDF with text\": read once and checked against its own text. "
              "The Excel file colours the cells to look at and explains itself on its last sheet.")


def summary(results: list[Result]) -> str:
    ok = sum(1 for r in results if not r.flags)
    away = sum(1 for r in results if r.turned_away)
    return (f"{len(results)} document{'' if len(results) == 1 else 's'}: {ok} OK, {len(results) - ok - away} to check, "
            f"{away} {'needs' if away == 1 else 'need'} a better picture.")
