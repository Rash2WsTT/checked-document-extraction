"""The reading step: the AI model reads one document and copies what is printed.

One request per reading goes to Google's Gemini model. The model returns the
fields as text, exactly as printed; turning that text into numbers and dates
is done in code (amounts.py), and every check is done in code (checks.py).
The model is never asked to add, correct or judge anything.

The key that lets this program use the model is read from the computer it runs
on (see load_key). It is never written into this code or into the repository.
"""

from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path
from typing import Callable, Literal, Optional

from pydantic import BaseModel, Field

from .amounts import parse_amount, parse_date, parse_rate
from .schema import Adjustment, ExtractedDocument, LineItem, Section, Tax

MODEL = "gemini-3.5-flash-lite"            # free tier: 15 requests a minute, 500 a day (read 4 Dec 2026)
FALLBACK_MODEL = "gemini-3.1-flash-lite"   # has its own 500 a day
SECONDS_BETWEEN_REQUESTS = 4.5             # keeps under 15 requests a minute
REQUEST_TIMEOUT = 180                      # seconds one request may take; without a limit a lost connection waits for ever
BUSY_WAITS = (15, 45, 90)                  # seconds to wait, in turn, when Google answers that the model is busy (a 5xx answer)
BUSY_WAITS_AFTER_GIVING_UP = (15,)         # once a document was given up on a busy model: one short wait, until the model answers again
KEY_NAME = "GEMINI_API_KEY"

FILE_TYPES = {
    ".pdf": ("document", "application/pdf"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"),
}

INSTRUCTIONS = """You read one business document (an invoice, a credit note or a receipt) and copy what is printed on it into the fields you are given. You are a careful copyist, not an accountant.

Rules:
1. Copy every amount exactly as it is printed: the same digits, the same decimals, and its minus sign or brackets if it has them. Never calculate, never correct, never fill in a number that is not printed. If the document's own sums are wrong, copy them wrong.
2. If something is not printed on the document, give null for it (or an empty list). Do not guess. A short receipt that prints no subtotal has subtotal null.
3. Lines: one entry for each item row, in the order printed. Lines that only carry a running total across pages ("Carried forward", "Brought forward", "Balance b/f", a page subtotal) are not item rows: leave them out.
4. If the lines are grouped under headings, put the heading in each line's "section" and list each group's printed subtotal under "sections". Otherwise section is null and sections is empty.
5. subtotal is the sum of the lines as printed, before discounts, extra charges and tax (it may be labelled Subtotal, Net amount, Net total). total is the final amount of the document (Total, Invoice total, Amount due, Grand total).
6. Taxes: one entry for each tax line printed. label is the name as printed without the rate (GST, VAT, PST, Sales tax). rate is the percentage if printed. withheld is true only for a tax that is taken off the total (withholding tax).
7. tax_included: true only when the document prints words saying the prices already include tax (for example "Prices include VAT", "incl. tax", "tax inclusive"). false only when it prints words saying tax is not included in the prices (for example "excl. VAT", "prices exclude tax", "plus tax"). In every other case null. Do not work it out from the numbers or from the layout.
8. discounts: discounts on the whole document. charges: delivery, shipping, service charge, tip and similar additions. A discount on one line goes in that line's discount.
9. amount_paid and balance_due: only if printed (deposit received, paid, balance due).
10. Dates in the form YYYY-MM-DD. If the document does not let you tell the day from the month, give your best reading and add a note to outside_this_version.
11. currency: the three-letter code if printed or clearly stated; otherwise the symbol exactly as printed; null if neither is printed.
12. is_credit_note is true for a credit note or refund document.
13. payment_terms: the payment terms exactly as printed (for example "Net 30", "Payment within 14 days", "Due on receipt"); null if the document prints none. Copy them; do not work them out from the dates.
14. outside_this_version: list, in a few plain words each, anything on the document that these fields cannot hold or that you could not read with confidence. Examples: amounts in a second currency, handwritten changes, a tax charged on another tax, a part of the page that is cut off or unreadable, a document that is not in English, more than one document in the file. Do not list small print at the foot of the page, thank-you lines, slogans, bank or contact details, or a note saying that the document is a sample: these are not values and need no check. Leave the list empty when there is nothing of the kind.
"""

REQUEST = "Read the attached document and fill in the fields."


class ReadLine(BaseModel):
    section: Optional[str] = Field(description="Heading this line sits under, or null")
    description: Optional[str] = Field(description="What was sold, as printed")
    quantity: Optional[str] = Field(description="Quantity as printed")
    unit_price: Optional[str] = Field(description="Price of one unit, as printed")
    discount: Optional[str] = Field(description="Discount on this line as printed, or null")
    tax_rate: Optional[str] = Field(description="Tax rate printed on this line, for example 20%, or null")
    amount: Optional[str] = Field(description="Line amount as printed")


class ReadSection(BaseModel):
    name: str = Field(description="The heading as printed")
    subtotal: Optional[str] = Field(description="The subtotal printed for this group of lines")


class ReadTax(BaseModel):
    label: Optional[str] = Field(description="Name of the tax as printed, without the rate")
    rate: Optional[str] = Field(description="Rate as printed, for example 10%, or null")
    amount: Optional[str] = Field(description="Tax amount as printed")
    withheld: bool = Field(description="True only for a tax that is taken off the total")


class ReadAdjustment(BaseModel):
    label: Optional[str] = Field(description="Name as printed")
    amount: Optional[str] = Field(description="Amount as printed")


class Reading(BaseModel):
    """What the model returns: every value as text, exactly as printed."""

    doc_type: Literal["invoice", "receipt"] = Field(description="receipt for a till or shop receipt; invoice otherwise")
    is_credit_note: bool
    supplier_name: Optional[str] = Field(description="The business that issued the document")
    document_number: Optional[str] = Field(description="Invoice, credit note or receipt number as printed")
    issue_date: Optional[str] = Field(description="Date of the document, YYYY-MM-DD")
    due_date: Optional[str] = Field(description="Payment due date, YYYY-MM-DD, or null")
    payment_terms: Optional[str] = Field(description="Payment terms as printed, for example Net 30, or null")
    currency: Optional[str]
    line_items: list[ReadLine]
    sections: list[ReadSection]
    subtotal: Optional[str]
    discounts: list[ReadAdjustment]
    charges: list[ReadAdjustment]
    taxes: list[ReadTax]
    rounding: Optional[str] = Field(description="Rounding adjustment printed on the document, or null")
    total: Optional[str]
    tax_included: Optional[bool]
    amount_paid: Optional[str]
    balance_due: Optional[str]
    outside_this_version: list[str]


class ReadingFailed(Exception):
    """The model could not be reached, or what it returned could not be used."""


class DailyLimitReached(Exception):
    """The free daily number of requests is used up. Start again the next day; nothing is lost."""


def load_key(folder: Path | str = ".") -> str:
    """The key comes from the computer's environment, or from a file named .env in the folder.

    The .env file holds one line:  GEMINI_API_KEY=your key
    That file is listed in .gitignore, so git never sends it to GitHub.
    """
    key = os.environ.get(KEY_NAME, "").strip()
    env_file = Path(folder) / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == KEY_NAME:
                key = value.strip().strip('"').strip("'")
    if not key:
        raise ReadingFailed(
            f"No key found. Put one line, {KEY_NAME}=your key, in a file named .env in {Path(folder).resolve()}"
        )
    return key


def _text(value: Optional[str]) -> Optional[str]:
    value = (value or "").strip()
    return value or None


def to_document(reading: Reading) -> ExtractedDocument:
    """Turn the model's text into exact numbers and dates.

    Anything that cannot be turned into a number or a date is not guessed: it
    is left empty and named, so the document goes to a person.
    """
    problems: list[str] = []

    def number(text, where, parse=parse_amount, positive=False):
        try:
            value = parse(text)
        except ValueError:
            problems.append(f"the text '{text}' printed for {where} could not be read as a number")
            return None
        return abs(value) if positive and value is not None else value

    def day(text, where):
        try:
            return parse_date(text)
        except ValueError:
            problems.append(f"the text '{text}' given for {where} could not be read as a date")
            return None

    lines = [
        LineItem(
            section=_text(l.section), description=_text(l.description),
            quantity=number(l.quantity, f"the quantity of line {i}"),
            unit_price=number(l.unit_price, f"the unit price of line {i}"),
            discount=number(l.discount, f"the discount of line {i}", positive=True),
            tax_rate=number(l.tax_rate, f"the tax rate of line {i}", parse=parse_rate),
            amount=number(l.amount, f"the amount of line {i}"),
        )
        for i, l in enumerate(reading.line_items, start=1)
    ]
    return ExtractedDocument(
        doc_type=reading.doc_type, is_credit_note=reading.is_credit_note,
        supplier_name=_text(reading.supplier_name), document_number=_text(reading.document_number),
        issue_date=day(reading.issue_date, "the document date"), due_date=day(reading.due_date, "the due date"),
        payment_terms=_text(reading.payment_terms), currency=_text(reading.currency), line_items=lines,
        sections=[Section(name=s.name.strip(), subtotal=number(s.subtotal, f"the subtotal of section '{s.name}'"))
                  for s in reading.sections if s.name.strip()],
        subtotal=number(reading.subtotal, "the subtotal"),
        discounts=[Adjustment(label=_text(d.label), amount=number(d.amount, "a discount", positive=True))
                   for d in reading.discounts],
        charges=[Adjustment(label=_text(c.label), amount=number(c.amount, "a charge")) for c in reading.charges],
        taxes=[Tax(label=_text(t.label), rate=number(t.rate, "a tax rate", parse=parse_rate),
                   amount=number(t.amount, "a tax amount", positive=t.withheld), withheld=t.withheld)
               for t in reading.taxes],
        rounding=number(reading.rounding, "the rounding line"), total=number(reading.total, "the total"),
        tax_included=reading.tax_included, amount_paid=number(reading.amount_paid, "the amount paid"),
        balance_due=number(reading.balance_due, "the balance due"),
        outside_this_version=[note.strip() for note in reading.outside_this_version if note.strip()] + problems,
    )


def _status_code(error: Exception) -> Optional[int]:
    for name in ("status_code", "code", "status"):
        value = getattr(error, name, None)
        if isinstance(value, int):
            return value
    text = str(error)
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return 429
    return None


def _usage_of(interaction) -> Optional[dict]:
    """The token counts Google reports for a request, as plain data. Never allowed to break a reading."""
    try:
        usage = getattr(interaction, "usage", None)
        if usage is None:
            return None
        for how in ("model_dump", "to_dict", "dict"):
            if hasattr(usage, how):
                return json.loads(json.dumps(getattr(usage, how)(), default=str))
        if isinstance(usage, dict):
            return json.loads(json.dumps(usage, default=str))
        return {"text": str(usage)}
    except Exception:
        return None


class GeminiReader:
    """Reads documents with a Gemini model, at a pace the free tier allows."""

    def __init__(self, api_key: Optional[str] = None, model: str = MODEL,
                 pause: float = SECONDS_BETWEEN_REQUESTS, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.api_key, self.model, self.pause = api_key, model, pause
        self.http_options: dict = {}       # only the tests put something here (the address of a stand-in server)
        self._sleep, self._clock = sleep, clock
        self.say: Callable[[str], None] = print   # where a wait is announced; run() puts its own "say" here
        self._gave_up_on_busy = False      # True after a document used every wait on a busy model; False again at the next answer
        self._client = None
        self._last_request: Optional[float] = None
        self.requests_made = 0
        self.last_usage = None             # what Google says the last request used (tokens), if it says
        self.usage_log: list[dict] = []    # one entry per document read: file, model, usage

    def ask(self, data: bytes, kind: str, mime_type: str) -> str:
        """The only place that talks to Google. Returns the model's answer as JSON text."""
        if self._client is None:
            from google import genai       # imported here so the rest of the tool works without it
            from google.genai import types
            # Google's library, left to itself, answers a refusal (429) by waiting in silence for as long as
            # Google's "Retry-After" says, which can be hours. One attempt only: the waiting is done below, in read().
            options = types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1), **self.http_options)
            self._client = genai.Client(api_key=self.api_key or load_key(), http_options=options)
        interaction = self._client.interactions.create(
            model=self.model,
            system_instruction=INSTRUCTIONS,
            input=[
                {"type": kind, "data": base64.b64encode(data).decode("ascii"), "mime_type": mime_type},
                {"type": "text", "text": REQUEST},
            ],
            response_format={"type": "text", "mime_type": "application/json", "schema": Reading.model_json_schema()},
            generation_config={"temperature": 0},
            store=False,                   # ask Google not to keep the request for later retrieval
            timeout=REQUEST_TIMEOUT,       # then it counts as "could not be reached": tried again, and again at the next run
        )
        self.last_usage = _usage_of(interaction)
        return interaction.output_text

    def _safe(self, error: Exception) -> str:
        """Error text for people and files, with the key taken out if it ever appears in it."""
        text = str(error)
        return text.replace(self.api_key, "[key hidden]") if self.api_key else text

    def _wait_for_turn(self) -> None:
        if self._last_request is not None:
            remaining = self.pause - (self._clock() - self._last_request)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request = self._clock()

    def read(self, path: Path | str) -> ExtractedDocument:
        path = Path(path)
        if path.suffix.lower() not in FILE_TYPES:
            raise ReadingFailed(f"{path.name}: only PDF, JPG and PNG files can be read")
        kind, mime_type = FILE_TYPES[path.suffix.lower()]
        data = path.read_bytes()
        refused = busy = silent = 0
        waits = BUSY_WAITS_AFTER_GIVING_UP if self._gave_up_on_busy else BUSY_WAITS
        while True:
            self._wait_for_turn()
            self.requests_made += 1
            try:
                answer = self.ask(data, kind, mime_type)
                self._gave_up_on_busy = False
                break
            except ReadingFailed:
                raise
            except Exception as error:                     # the Google library raises its own error types
                code = _status_code(error)
                if code == 429:
                    refused += 1
                    if refused > 2:
                        raise DailyLimitReached(
                            "Google is refusing more requests for now. The free daily limit is probably used up; "
                            "it starts again in the early afternoon, Sri Lanka time. "
                            f"Google's own words: {' '.join(self._safe(error).split())[:300]}"
                        ) from error
                    self.say(f"  {path.name}: Google asks {self.model} to slow down. Waiting 65 seconds, then trying again.")
                    self._sleep(65)                        # the per-minute limit clears within a minute
                elif code is not None and code >= 500:     # Google answered: the model is busy or unavailable
                    if busy >= len(waits):
                        self._gave_up_on_busy = True       # the next documents wait only briefly, until the model answers again
                        raise ReadingFailed(f"{path.name}: the model could not be reached ({self._safe(error)[:300]})") from error
                    self.say(f"  {path.name}: Google says {self.model} is busy. Waiting {waits[busy]} seconds, "
                             f"then trying again (try {busy + 2} of {len(waits) + 1}).")
                    self._sleep(waits[busy])
                    busy += 1
                elif code is None:                         # no answer at all: a lost connection, or the time limit of a request
                    silent += 1
                    if silent > 2:
                        raise ReadingFailed(f"{path.name}: the model could not be reached ({self._safe(error)[:300]})") from error
                    self._sleep(10)
                else:
                    raise ReadingFailed(f"{path.name}: the request was refused ({code}: {self._safe(error)[:300]})") from error
        answer = (answer or "").strip()
        if answer.startswith("```"):
            answer = answer.strip("`").removeprefix("json").strip()
        self.usage_log.append({"file": path.name, "model": self.model, "usage": self.last_usage})
        try:
            return to_document(Reading.model_validate_json(answer))
        except Exception as error:
            raise ReadingFailed(f"{path.name}: the model's answer could not be used ({self._safe(error)[:200]})") from error
